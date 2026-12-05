"""Authentication, the dashboard page and the route table; `create_app` builds the whole app.

Every API route needs the loopback Host, a same-origin Origin (when sent) and the per-start
dashboard token from the page, or the per-run local API token the terminal and the hub read from
the instance's runtime folder (Q20a), naming themselves in `X-Bounded-Source` (`terminal` or `hub`;
the page is `dashboard`, and any other value is refused). The page and its static modules need only
the first two. The page
is static ES modules under `webapp/static/` with no build step and no external resource; its CSP
allows only same-origin scripts and styles, and the token reaches it in a `<meta>` tag.
"""

from __future__ import annotations

import contextlib
import json
import secrets
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from webapp import deps
from webapp.analysis import Analysis
from webapp.answers import Answers
from webapp.contain import Contain
from webapp.side import SideBySide
from webapp.autonomy_wiring import AutonomyWiring
from webapp.everyday import Everyday
from webapp.execution import Execution
from webapp.follow_up import FollowUp
from webapp.history import DecisionHistory
from webapp.inbox import Inbox
from webapp.mapping import Mapping
from webapp.mcp_tools import mcp_for
from webapp.overview import Overview
from webapp.pause import Pause
from webapp.restore import Restore
from webapp.review import Review
from webapp.state import State
from webapp.watch_wiring import WatchWiring

STATIC = Path(__file__).resolve().parent / "static"
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
PAGE_HEADERS = {"Cache-Control": "no-store", "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer", "Content-Security-Policy": CSP}
SOURCES = ("dashboard", "terminal", "hub")  # who answers a request (Q20a), recorded with each answer
API_TOKEN_FILE = "agent.token"
MCP_PATH = "/mcp"


def write_api_token(folder: Path, token: str) -> Path:
    """The per-run local API token, in the instance's runtime folder, readable by this user alone
    (POSIX 0600; on Windows the profile folder is the user's own already). Never printed."""
    import os

    folder.mkdir(parents=True, exist_ok=True)
    path = folder / API_TOKEN_FILE
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(handle, "wb") as target:
        target.write((token + "\n").encode())
    if os.name == "posix":
        path.chmod(0o600)
    return path


def remove_api_token(folder: Path) -> None:
    with contextlib.suppress(OSError):
        (folder / API_TOKEN_FILE).unlink()


def static_files() -> dict[str, Path]:
    """Every file the page may load, by its path under /static/; nothing else is ever served."""
    return {path.relative_to(STATIC).as_posix(): path for path in sorted(STATIC.rglob("*"))
            if path.is_file() and path.suffix in TYPES}


class Dashboard(Answers, SideBySide, Contain, Analysis, Review, Execution, Restore, WatchWiring, AutonomyWiring, Mapping, Overview, Inbox, Pause,
                FollowUp, DecisionHistory, Everyday, State):
    """One dashboard app: the shared state with every stage's behavior."""

    def __init__(self, app: Any, port: int, watch_loop: bool, connector: Any, mcp: Any) -> None:
        State.__init__(self, app, port, watch_loop, connector, mcp)
        self.bind_desk()
        self.init_follow_up()
        self.init_history()
        self.build_watch()
        self.init_autonomy()
        self.init_mapping()
        self.init_pause()
        self.static = static_files()
        # Test seams for Investigation alone and Response alone; no route reaches them.
        app.state.investigation_only = self.investigation_only
        app.state.response_only = self.response_only

    def routes(self) -> list[Route]:
        return [Route("/", self.home),
                Route("/favicon.ico", self.favicon),
                Route("/static/{path:path}", self.asset),
                Route("/api/agent", self.agent),
                Route("/api/agent/pause", self.pause_toggle, methods=["POST"]),
                Route("/api/controls", self.controls_status),
                Route("/api/overview", self.overview),
                Route("/api/incidents", self.incidents_list),
                Route("/api/incidents/{incident_id}", self.incident_detail),
                Route("/api/incidents/{incident_id}/report", self.incident_report_route),  # USE-3
                Route("/api/expected", self.expected_list),  # USE-5
                Route("/api/expected", self.expected_mark, methods=["POST"]),
                Route("/api/trends", self.trends_route),  # USE-6
                Route("/api/history", self.history_list),
                Route("/api/history/export", self.history_export),
                Route("/api/history/{decision_id}", self.history_detail),
                Route("/api/system-check", self.system_check),
                Route("/api/policy", self.policy_status),
                Route("/api/policy", self.policy_draft, methods=["POST"]),
                Route("/api/evidence", self.evidence),
                Route("/api/audit", self.audit),
                Route("/api/model-use", self.model_use),
                Route("/api/investigation", self.investigation_status),
                Route("/api/analysis/start", self.analysis_start, methods=["POST"]),
                Route("/api/response", self.response_status),
                Route("/api/response/review", self.response_review, methods=["POST"]),
                Route("/api/response/choose", self.response_choose, methods=["POST"]),
                Route("/api/inbox", self.inbox_status),
                Route("/api/inbox/review", self.inbox_review, methods=["POST"]),
                Route("/api/inbox/dismiss", self.inbox_dismiss, methods=["POST"]),
                Route("/api/executor", self.executor_status),
                Route("/api/executor/start", self.executor_start, methods=["POST"]),
                Route("/api/rollback", self.rollback_status),
                Route("/api/rollback/request", self.rollback_request, methods=["POST"]),
                Route("/api/rollback/review", self.rollback_review, methods=["POST"]),
                Route("/api/watch", self.watch_status),
                Route("/api/watch", self.watch_toggle, methods=["POST"]),
                Route("/api/autonomy", self.autonomy_status),
                Route("/api/autonomy", self.autonomy_toggle, methods=["POST"]),
                Route("/api/detection", self.detection_status),
                Route("/api/detection", self.detection_relearn, methods=["POST"]),
                Route("/api/map", self.map_status),
                Route("/api/map/start", self.map_start, methods=["POST"])]

    def authorized(self, request: Request, *, require_token: bool = True) -> bool:
        if not (request.headers.get("host") in self.allowed_hosts
                and ("origin" not in request.headers or request.headers["origin"] in self.allowed_origins)):
            return False
        if not require_token:
            return True
        given, source = request.headers.get("x-dashboard-token", ""), request.headers.get("x-bounded-source")
        if source is not None and source not in SOURCES:
            return False
        if secrets.compare_digest(given, self.token):
            return source in (None, "dashboard")       # the page's own token speaks for the page
        return secrets.compare_digest(given, self.api_token) and source in ("terminal", "hub")

    def mcp_authorized(self, request: Request) -> bool:
        """Whether a request may reach `/mcp` (Z3): the loopback Host, a same-origin Origin and the
        per-run local API token, as a bearer token or in `X-Dashboard-Token`. The page's token doesn't
        open it: the page never calls it, and any local program can load the page."""
        scheme, _, bearer = request.headers.get("authorization", "").partition(" ")
        given = bearer.strip() if scheme.lower() == "bearer" else request.headers.get("x-dashboard-token", "")
        return (self.authorized(request, require_token=False)
                and secrets.compare_digest(given.encode(), self.api_token.encode()))

    @staticmethod
    def source_of(request: Request) -> str:
        """Who answered: the dashboard, the terminal or the hub (Q20a); `authorized` checked it."""
        source = request.headers.get("x-bounded-source")
        return source if source in SOURCES else "dashboard"

    def where(self, request: Request) -> str:
        """The same, for a sentence: nothing for the dashboard, else ` from the terminal` (or hub)."""
        source = self.source_of(request)
        return "" if source == "dashboard" else f" from the {source}"

    async def home(self, request: Request) -> Any:
        if not self.authorized(request, require_token=False):
            return JSONResponse({"error": "Local dashboard only."}, status_code=403)
        # The token is URL-safe base64, so it needs no escaping inside the attribute.
        html = (STATIC / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", self.token)
        return HTMLResponse(html, headers=PAGE_HEADERS)

    async def agent(self, request: Request) -> Any:
        """Which agent answers on this port (Q2e: `bounded-agent start`, `list` and `stop` ask before they act
        on a process): its version and its system's short name. No token, as for the page itself; no secret."""
        if not self.authorized(request, require_token=False):
            return JSONResponse({"error": "Local dashboard only."}, status_code=403)
        from product import __version__
        return JSONResponse({"agent": "bounded-response-agent", "version": __version__,
                             "system": self.system_name()}, headers=PAGE_HEADERS)

    async def favicon(self, request: Request) -> Any:
        """No icon: the browser's request gets an empty answer instead of a 404."""
        return Response(status_code=204, headers=PAGE_HEADERS)

    async def asset(self, request: Request) -> Any:
        """One of the page's own modules, stylesheets or images; anything else is not found."""
        if not self.authorized(request, require_token=False):
            return JSONResponse({"error": "Local dashboard only."}, status_code=403)
        path = self.static.get(request.path_params.get("path", ""))
        if path is None:
            return JSONResponse({"error": "Not found."}, status_code=404)
        return Response(path.read_bytes(), media_type=TYPES[path.suffix], headers=PAGE_HEADERS)

    async def read_body(self, request: Request, limit: int = 512) -> Any:
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > limit:
                raise ValueError("Request too large.")
            body.extend(chunk)
        return json.loads(body)


def behind_token(endpoint: Any, dashboard: Dashboard) -> Any:
    """The MCP endpoint, answering only a request that `mcp_authorized` lets through (Z3)."""
    async def guarded(scope: Any, receive: Any, send: Any) -> None:
        if not dashboard.mcp_authorized(Request(scope)):
            refused = JSONResponse({"error": "Local API token required (agent.token in the runtime folder)."},
                                   status_code=403, headers=PAGE_HEADERS)
            await refused(scope, receive, send)
            return
        await endpoint(scope, receive, send)
    return guarded


def create_app(*, port: int = 8000, watch_loop: bool = True, connector: Any = None) -> Any:
    """Add a token-protected local UI to the same HTTP server as MCP.

    `connector` is the connected system; by default the configured one (product.registry).
    `watch_loop` starts the automatic watch's background loop on the dashboard's first poll; tests
    turn it off and call the watch's tick directly.
    """

    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("port must be 1-65535")
    connector = connector or deps.connector()
    server = mcp_for(connector)
    app = server.streamable_http_app(streamable_http_path=MCP_PATH, stateless_http=True,
                                     json_response=True, host="127.0.0.1")
    dashboard = Dashboard(app, port, watch_loop, connector, server)
    app.state.dashboard = dashboard
    for route in app.router.routes:
        if isinstance(route, Route) and route.path == MCP_PATH:
            route.app = behind_token(route.app, dashboard)
    app.router.routes.extend(dashboard.routes())
    original = app.router.lifespan_context

    @contextlib.asynccontextmanager
    async def lifespan(scope_app: Any):
        """The MCP session manager's lifespan, plus N7's: reconcile at startup, release the lease at the end."""
        async with original(scope_app) as state:
            await dashboard.startup()
            try:
                yield state
            finally:
                dashboard.shutdown()
    app.router.lifespan_context = lifespan
    return app
