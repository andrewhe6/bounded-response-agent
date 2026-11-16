"""Authentication, the dashboard page and the route table; `create_app` builds the whole app.

Every API route needs the loopback Host, a same-origin Origin (when sent) and the per-start
dashboard token from the page; the page itself needs only the first two.
"""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from webapp.analysis import Analysis
from webapp.autonomy_wiring import AutonomyWiring
from webapp.execution import Execution
from webapp.mcp_tools import mcp
from webapp.overview import Overview
from webapp.restore import Restore
from webapp.review import Review
from webapp.state import State
from webapp.watch_wiring import WatchWiring

PAGE = Path(__file__).resolve().parent.parent / "dashboard.html"


class Dashboard(State, Analysis, Review, Execution, Restore, WatchWiring, AutonomyWiring, Overview):
    """One dashboard app: the shared state with every stage's behavior."""

    def __init__(self, app: Any, port: int, watch_loop: bool) -> None:
        State.__init__(self, app, port, watch_loop)
        self.bind_desk()
        self.build_watch()
        self.init_autonomy()
        # Test seams for Monitor alone and Decision alone; no route reaches them.
        app.state.monitor_only = self.monitor_only
        app.state.decision_only = self.decision_only

    def routes(self) -> list[Route]:
        return [Route("/", self.home),
                Route("/api/overview", self.overview),
                Route("/api/incidents", self.incidents_list),
                Route("/api/incidents/{incident_id}", self.incident_detail),
                Route("/api/evidence", self.evidence),
                Route("/api/monitor", self.monitor_status),
                Route("/api/analysis/start", self.analysis_start, methods=["POST"]),
                Route("/api/decision", self.decision_status),
                Route("/api/decision/review", self.decision_review, methods=["POST"]),
                Route("/api/decision/choose", self.decision_choose, methods=["POST"]),
                Route("/api/executor", self.executor_status),
                Route("/api/executor/start", self.executor_start, methods=["POST"]),
                Route("/api/rollback", self.rollback_status),
                Route("/api/rollback/request", self.rollback_request, methods=["POST"]),
                Route("/api/rollback/review", self.rollback_review, methods=["POST"]),
                Route("/api/watch", self.watch_status),
                Route("/api/watch", self.watch_toggle, methods=["POST"]),
                Route("/api/autonomy", self.autonomy_status),
                Route("/api/autonomy", self.autonomy_toggle, methods=["POST"])]

    def authorized(self, request: Request, *, require_token: bool = True) -> bool:
        return (request.headers.get("host") in self.allowed_hosts
                and ("origin" not in request.headers or request.headers["origin"] in self.allowed_origins)
                and (not require_token or secrets.compare_digest(
                    request.headers.get("x-dashboard-token", ""), self.token)))

    async def home(self, request: Request) -> Any:
        if not self.authorized(request, require_token=False):
            return JSONResponse({"error": "Local dashboard only."}, status_code=403)
        nonce = secrets.token_urlsafe(16)
        bootstrap = json.dumps({"token": self.token}).replace("<", "\\u003c")
        html = (PAGE.read_text(encoding="utf-8")
                .replace("__BOOTSTRAP__", bootstrap).replace("__NONCE__", nonce))
        return HTMLResponse(html, headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY",
            "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; "
                                       f"style-src 'nonce-{nonce}'; connect-src 'self'; frame-ancestors 'none'; "
                                       "base-uri 'none'; form-action 'none'"})

    async def read_body(self, request: Request, limit: int = 512) -> Any:
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > limit:
                raise ValueError("Request too large.")
            body.extend(chunk)
        return json.loads(body)


def create_app(*, port: int = 8000, watch_loop: bool = True) -> Any:
    """Add a token-protected local UI to the same HTTP server as MCP.

    `watch_loop` starts the automatic warehouse watch's background loop on the dashboard's first
    poll; tests turn it off and call the watch's tick directly.
    """

    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("port must be 1-65535")
    app = mcp.streamable_http_app(streamable_http_path="/mcp", stateless_http=True,
                                  json_response=True, host="127.0.0.1")
    dashboard = Dashboard(app, port, watch_loop)
    app.state.dashboard = dashboard
    app.router.routes.extend(dashboard.routes())
    return app
