"""`bounded-agent dashboard`: one page for every attached system (Q22a, decision D39).

    bounded-agent dashboard [--port N]     in the foreground; Ctrl+C stops it

It serves one page on a free loopback port and opens it in the browser. The page lists every attached
system: whether its instance is watching, disabled or not running, and its mode, which can be switched;
what waits for a person, with Approve, Reject (which asks for the reason) and the other options to choose;
what expired unanswered; what can be undone or repaired; Analyze now and Map again; Disable and Enable;
and a link to the system's own dashboard. Each system keeps its own instance, store and lease (D22): the hub reaches each instance as the
terminal does, with Bounded Response's local API token and `X-Bounded-Source: hub`, sends only those fixed
requests, and never gives the browser an instance's token. The page has its own per-run token, a Host
and Origin check, a `script-src 'self'` CSP and no external resource, as an instance's dashboard has.

With operators listed (TRUST-1, D77), the hub serves its page once its viewer signs in, checks the role each change
needs (`ROLES`), and names its signed-in operator to the instance it reaches, which checks that operator's role again.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable

from bounded_agent import agents, systems, terminal
from product import operators, paths

STATIC = Path(__file__).resolve().parent / "hub_static"
SIGNIN_STATIC = Path(__file__).resolve().parents[1] / "webapp" / "static"  # the sign-in page's script and style
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
HEADERS = {"Cache-Control": "no-store", "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
           "Referrer-Policy": "no-referrer", "Content-Security-Policy": CSP}
PORTS = range(8100, 8200)


def notice(watch: dict[str, Any]) -> str | None:
    """Flags that wait for a try, or that got no analysis (Z1b), in one line; None for neither."""
    retry, gave_up = watch.get("retry"), watch.get("gave_up")
    if retry:
        return f"{retry['why']}: {retry['kept']} flagged event(s) kept, tried again at {retry['at'][11:19]} UTC"
    if gave_up:
        return f"{gave_up['count']} flagged event(s) got no {gave_up['what']}: {gave_up['why']}"
    return None


def autostarts(system: str) -> bool:
    """Whether its instance starts when you log in (`autostart on|off`)."""
    try:
        from bounded_agent import autostart
        return system in autostart.wanted()
    except Exception:  # noqa: BLE001 - unknown: the button offers to switch it on
        return False


def describe(record: systems.Attached, agent: terminal.Agent | None) -> dict[str, Any]:
    """One system as the page shows it: never a token."""
    from bounded_agent.pausing import paused

    row: dict[str, Any] = {"system": record.system, "state": "not running", "mode": None, "waiting": [],
                           "link": None, "problem": None, "notice": None, "expired": [],
                           "options": [], "undo": [], "analyzing": False, "mapping": False, "timing": None,
                           "watch": False, "autostart": autostarts(record.system), "blockers": [], "trends": None,
                           "observing": None, "model_today": None, "health": None, "unclean": False}
    from bounded_agent import why
    if agent is None:
        row["state"] = "disabled, not running" if paused(record) else "not running"
        row["blockers"] = [item.view() for item in why.blockers(record)]  # USE-2, from its files
        # FINAL-04: its token is still there, so its last run ended without a clean stop
        row["unclean"] = record.mode != "container" and (agents.runtime(record.system) / agents.TOKEN).exists()
        return row
    try:
        overview = agent.get("/api/overview?log_after=0")
    except terminal.Unreachable as problem:
        row.update(state="not answering", problem=str(problem), blockers=[])
        return row
    row["blockers"] = [item.view() for item in why.blockers(record, overview=overview)]  # USE-2, in its own words
    row["model_today"] = (overview.get("budgets") or {}).get("day")  # FINAL-02: today's model use and its budget
    try:  # FINAL-04: the instance's own health, behind the local API token
        row["health"] = agent.get("/api/health")
    except terminal.Unreachable:
        row["health"] = None
    try:  # USE-6: the last week's trends, the numbers its dashboard and `trends` show
        found = agent.get("/api/trends?days=7")
        row["trends"] = found if found.get("available") else None
    except terminal.Unreachable:
        row["trends"] = None
    row["state"] = "paused" if overview.get("paused") else "watching"
    row["mode"] = (overview.get("autonomy") or {}).get("mode")
    row["headless"] = bool((overview.get("watch") or {}).get("analyze_headless"))
    row["window"] = (overview.get("watch") or {}).get("window_minutes", 60)
    row["stage"] = overview.get("stage")
    row["notice"] = notice(overview.get("watch") or {})
    row["expired"] = list((overview.get("inbox") or {}).get("expired") or [])
    row["link"] = f"http://127.0.0.1:{record.port}" if record.port else None
    # Z2: what its own dashboard's buttons would do, each sent with exactly what this page shows.
    row["options"] = [{**item, "proposal_id": (overview.get("response") or {}).get("proposal", {}).get("proposal_id")}
                      for item in terminal.options(overview.get("response") or {})]
    row["undo"] = [{key: item.get(key) for key in ("key", "kind", "origin", "action", "target", "reverses", "ends_at",
                                                   "needed_by")}
                   for item in (overview.get("restore") or {}).get("candidates") or []]
    row["analyzing"] = bool((overview.get("analysis") or {}).get("running"))
    row["mapping"] = bool(((overview.get("flowmap") or {}).get("mapper") or {}).get("running"))
    row["watch"] = (overview.get("watch") or {}).get("enabled") is not False  # D71: its watch's switch
    row["observing"] = (overview.get("watch") or {}).get("observing")  # OPT-5: a watch closer, a wait, escalations
    timed = overview.get("timing") or {}  # SPEED-1: the newest incident's stage times, in words
    row["timing"] = {"incident_id": timed.get("incident_id"), "lines": list(timed.get("lines") or [])[:20]} if timed else None
    waiting = terminal.waiting(record.system, overview.get("response") or {}, overview.get("inbox") or {},
                               overview.get("restore") or {})
    # DASH-11: what can be answered now, an answer taken while a step ran, a request read again, and how many more
    # show once the Response agent is done deciding their incident (D69)
    inbox = overview.get("inbox") or {}
    answered = {item.get("id"): item.get("choice") for item in inbox.get("answering") or []}
    ready = terminal.answerable(waiting)
    row["waiting"] = [{**{key: item.get(key) for key in ("id", "where", "action", "target", "values", "why", "past",
                                                         "techniques", "events", "expires_at", "joined", "no_undo")},
                       "renewed": (item.get("proposal") or {}).get("renewed"), "answered": answered.get(item["id"])}
                      for item in ready]
    row["deciding"] = len(waiting) - len(ready)
    row["renewing"] = [{key: item.get(key) for key in ("id", "action", "target")} for item in inbox.get("renewing") or []]
    return row


class Hub:
    """The hub's state: its port, its page token and how it reaches each attached system's instance."""

    def __init__(self, port: int, *, connect: Callable[[systems.Attached], terminal.Agent | None] | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.port = port
        self.token = secrets.token_urlsafe(32)
        self.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.allowed_origins = {f"http://{host}" for host in self.allowed_hosts}
        self.connect = connect or (lambda record: terminal.connect(record, source="hub"))
        self.sleep = sleep  # an approval waits for a running stage (FIX-10)
        from webapp.signin import SignIn
        self.signin = SignIn(port, "X-Hub-Token")

    def authorized(self, headers: Any, *, token: bool = True) -> bool:
        return (headers.get("host") in self.allowed_hosts
                and ("origin" not in headers or headers["origin"] in self.allowed_origins)
                and (not token or secrets.compare_digest(headers.get("x-hub-token", "").encode(), self.token.encode())))

    def agents(self) -> dict[str, tuple[systems.Attached, terminal.Agent | None]]:
        return {record.system: (record, self.connect(record)) for record in systems.attached()}

    def systems_view(self) -> list[dict[str, Any]]:
        return [describe(record, agent) for record, agent in self.agents().values()]

    def answer(self, data: Any) -> tuple[int, dict[str, Any]]:
        """Approve or reject one waiting request of one listed system's instance."""
        from webapp.review import clean_reason  # Bounded Response cleans it again; the hub sends no more than it may

        if (type(data) is not dict or not {"system", "id", "choice"} <= set(data)
                or set(data) - {"system", "id", "choice", "reason", "acknowledged"}
                or data["choice"] not in {"approve", "reject"} or type(data.get("acknowledged", False)) is not bool
                or any(type(data[key]) is not str for key in ("system", "id"))):
            return 400, {"error": "Name a listed system, a waiting request's ID and a choice."}
        try:
            reason = clean_reason(data.get("reason")) if data["choice"] == "reject" else None
        except ValueError:
            return 400, {"error": "A reason is text."}
        found = self.agents().get(data["system"])
        if found is None or found[1] is None:
            return 404, {"error": "No running instance of that name is listed."}
        agent = found[1]
        try:
            row = next((item for item in terminal.waiting_in(agent) if item["id"] == data["id"]), None)
        except terminal.Unreachable as problem:
            return 502, {"error": str(problem)}
        if row is None:
            return 409, {"error": "Nothing waits with that ID: it was answered, replaced or expired."}
        if row.get("deciding"):  # D69: it shows once the Response agent is done deciding its incident
            return 409, {"error": "The Response agent is still deciding this incident: answer it once it shows again."}
        if data["choice"] == "approve" and row.get("no_undo") and data.get("acknowledged") is not True:  # D74
            return 409, {"error": "This change can't be undone: tick that you understand, then approve it."}
        status, reply = terminal.send(agent, row, data["choice"], reason, acknowledged=data.get("acknowledged") is True)
        if status not in (200, 202):
            return 409, {"error": (reply or {}).get("error", "Bounded Response refused it.") if type(reply) is dict
                         else "Bounded Response didn't answer."}
        said = reply.get("message") if type(reply) is dict and (reply.get("queued") or reply.get("renewing")) else None
        return 200, {"answered": data["choice"], "system": agent.system, "id": row["id"],
                     "message": said or ("Approved: Bounded Response applies and verifies it." if data["choice"] == "approve"
                                         else "Rejected: nothing changes.")}

    def dismiss(self, data: Any) -> tuple[int, dict[str, Any]]:
        """Z1d: one expired request of one listed system has been seen."""
        if (type(data) is not dict or set(data) != {"system", "id"}
                or any(type(data[key]) is not str for key in data)):
            return 400, {"error": "Name a listed system and an expired request's ID."}
        return self.send(data["system"], "/api/inbox/dismiss", {"action_id": data["id"]})

    @staticmethod
    def named(data: Any, *keys: str) -> bool:
        return (type(data) is dict and set(data) == {"system", *keys}
                and all(type(data[key]) is str and len(data[key]) <= 200 for key in data))

    def mode(self, data: Any) -> tuple[int, dict[str, Any]]:
        if not self.named(data, "mode") or data["mode"] not in terminal.MODES:
            return 400, {"error": "Name a listed system and a mode."}
        return self.send(data["system"], "/api/autonomy", {"mode": data["mode"]}, f"{data['system']} is in "
                         f"{terminal.words(data['mode'])}.")

    def choose(self, data: Any) -> tuple[int, dict[str, Any]]:
        if not self.named(data, "proposal_id", "action", "target"):
            return 400, {"error": "Name a listed system, its proposal, and the option and target to choose."}
        return self.send(data["system"], "/api/response/choose", {
            key: data[key] for key in ("proposal_id", "action", "target")}, "Chosen: it waits for your approval.")

    def undo(self, data: Any) -> tuple[int, dict[str, Any]]:
        if not self.named(data, "key", "action", "target"):
            return 400, {"error": "Name a listed system and what to undo or repair."}
        return self.send(data["system"], "/api/rollback/request", {
            key: data[key] for key in ("key", "action", "target")}, "Proposed: it waits for your approval.")

    def analyze(self, data: Any) -> tuple[int, dict[str, Any]]:
        if not self.named(data):
            return 400, {"error": "Name a listed system."}
        found = self.agents().get(data["system"])
        try:
            overview = found[1].get("/api/overview?log_after=0") if found and found[1] else {}
        except terminal.Unreachable as problem:
            return 502, {"error": str(problem)}
        return self.send(data["system"], "/api/analysis/start", {
            "minutes": (overview.get("watch") or {}).get("window_minutes", 60),
            "mode": (overview.get("connector") or {}).get("id", "")}, "An analysis started.")

    def observe(self, data: Any) -> tuple[int, dict[str, Any]]:
        """OPT-5 (D82): end a watch closer or a wait, or clear an escalation, on one system."""
        incident = {"incident"} if type(data) is dict and "incident" in data else set()
        if not self.named(data, "end", *incident) or data["end"] not in terminal.OBSERVE_ENDS:
            return 400, {"error": "Name a listed system and what to end (end_closer, end_wait or clear_escalation)."}
        return self.send(data["system"], "/api/observe", {key: data[key] for key in ("end", *incident)},
                         terminal.OBSERVE_ENDS[data["end"]])

    def map(self, data: Any) -> tuple[int, dict[str, Any]]:
        if not self.named(data):
            return 400, {"error": "Name a listed system."}
        return self.send(data["system"], "/api/map/start", {"map": True}, "A mapping started.")

    def send(self, system: str, path: str, body: dict[str, Any], message: str | None = None
             ) -> tuple[int, dict[str, Any]]:
        """One fixed request to one listed system's running instance, and its answer."""
        found = self.agents().get(system)
        if found is None or found[1] is None:
            return 404, {"error": "No running instance of that name is listed."}
        status, reply = found[1].call("POST", path, body)
        done = {"system": system, "message": message} if message else reply
        return (200, done) if status in (200, 202) and type(reply) is dict else (
            409, {"error": (reply or {}).get("error", "Bounded Response refused it.") if type(reply) is dict
                  else "Bounded Response didn't answer."})

    # ----- D71 (DASH-6a): what the terminal does for one system, here too, with the same functions and checks -----

    def record_of(self, data: Any, *keys: str) -> systems.Attached | None:
        if not self.named(data, *keys):
            return None
        return systems.load(data["system"])

    def watch(self, data: Any) -> tuple[int, dict[str, Any]]:
        """`watch <system> on|off`."""
        if type(data) is not dict or set(data) != {"system", "enabled"} or type(data["enabled"]) is not bool:
            return 400, {"error": "Name a listed system and whether its watch is on."}
        return self.send(data["system"], "/api/watch", {"enabled": data["enabled"]},
                         f"{data['system']}'s watch is {'on' if data['enabled'] else 'off'}.")

    def lifecycle(self, data: Any) -> tuple[int, dict[str, Any]]:
        """`start <system>` and `stop <system>`: its instance in the background."""
        record = self.record_of(data, "act")
        if record is None or data["act"] not in {"start", "stop"}:
            return 400, {"error": "Name an attached system, and start or stop."}
        from bounded_agent import agents
        state = agents.start(record) if data["act"] == "start" else agents.stop(record)
        words = getattr(state, "detail", None) or str(state)
        return 200, {"system": record.system, "message": f"{record.system}: {words}"}

    def autostart(self, data: Any) -> tuple[int, dict[str, Any]]:
        """`autostart on|off <system>`."""
        if type(data) is not dict or set(data) != {"system", "on"} or type(data["on"]) is not bool                 or type(data["system"]) is not str or systems.load(data["system"]) is None:
            return 400, {"error": "Name an attached system and whether it starts when you log in."}
        from bounded_agent import autostart
        said: list[str] = []
        code = autostart.set_for(data["system"], data["on"], said.append)
        return (200 if code == 0 else 409), {"system": data["system"], "message": " ".join(said)[:400]}

    def detach(self, data: Any) -> tuple[int, dict[str, Any]]:
        """`detach <system>`, answered with the page's confirmation: it removes the system's folders, and keeps a copy
        of its decisions first unless the person said not to."""
        if type(data) is not dict or set(data) != {"system", "keep_copy"} or type(data["keep_copy"]) is not bool                 or type(data["system"]) is not str:
            return 400, {"error": "Name an attached system, and whether to keep a copy of its decisions."}
        from bounded_agent import detach
        from bounded_agent.ask import Asker
        said: list[str] = []
        asker = Asker({"remove": True, "export": data["keep_copy"]}, interactive=False)
        code = detach.detach(data["system"], asker, said.append)
        return (200 if code == 0 else 409), {"system": data["system"], "message": " ".join(said)[-600:]}

    @staticmethod
    def demo(data: Any) -> tuple[int, dict[str, Any]]:
        """`demo` and `demo stop`: the built-in demo's sign-in app and its instance, started (with the page's yes for
        the question `demo` asks) or stopped. Its attack stays in the terminal (D71)."""
        if type(data) is not dict or set(data) != {"act"} or data["act"] not in {"start", "stop"}:
            return 400, {"error": "Start or stop the built-in demo."}
        from bounded_agent import demo
        from bounded_agent.ask import Asker
        said: list[str] = []
        code = (demo.start(said.append, asker=Asker({}, interactive=False, assume_yes=True)) if data["act"] == "start"
                else demo.stop(said.append))
        return (200 if code == 0 else 409), {"message": " ".join(said)[-400:]}

    @staticmethod
    def check(data: Any) -> tuple[int, dict[str, Any]]:
        """`check <system>`: read-only, and it prints no secret; its lines as the terminal shows them."""
        if type(data) is not dict or set(data) != {"system"} or type(data["system"]) is not str                 or systems.load(data["system"]) is None:
            return 400, {"error": "Name an attached system."}
        import contextlib
        import io
        from bounded_agent import cli
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["check", data["system"]])
        return 200, {"system": data["system"], "passed": code == 0, "lines": out.getvalue().splitlines()[-60:]}

    @staticmethod
    def notify_test(data: Any) -> tuple[int, dict[str, Any]]:
        """Send only the fixed test email, with recipients taken from private settings."""
        if (type(data) is not dict or set(data) != {"system"} or type(data["system"]) is not str
                or not paths.SYSTEM_NAME.fullmatch(data["system"])):
            return 400, {"error": "Name an attached system."}
        from bounded_agent import notify
        said: list[str] = []
        code = notify.test(data["system"], said.append)
        return (200 if code == 0 else 409), {"message" if code == 0 else "error": " ".join(said)}

    # ----- DASH-7: attach and review from the page, with the terminal's own flows, checks and questions -----

    @staticmethod
    def notify_status(data: Any) -> tuple[int, dict[str, Any]]:
        if (type(data) is not dict or set(data) != {"system"} or type(data["system"]) is not str
                or not paths.SYSTEM_NAME.fullmatch(data["system"])):
            return 400, {"error": "Name an attached system."}
        from bounded_agent import notify
        said: list[str] = []
        code = notify.status(data["system"], said.append)
        return (200 if code == 0 else 409), {"message" if code == 0 else "error": "\n".join(said)}

    @staticmethod
    def page_answers(data: Any, *keys: str) -> dict[str, Any] | None:
        """The page's answers to the flow's questions: at most 40, each a short text or a yes/no."""
        answers = data.get("answers", {}) if type(data) is dict else None
        if (type(data) is not dict or set(data) - {"answers", *keys} or type(answers) is not dict or len(answers) > 40
                or any(type(key) is not str or len(key) > 80 or type(value) not in (str, bool)
                       or (type(value) is str and len(value) > 300) for key, value in answers.items())):
            return None
        return dict(answers)

    @staticmethod
    def run_flow(work: Callable[[Any, Callable[[str], None]], int], answers: dict[str, Any]) -> dict[str, Any]:
        """One run of a terminal flow with the page's answers: what it said, how it ended, and the first question it
        still needs answered (the page asks it, and runs the flow again with the answer)."""
        from bounded_agent.ask import Asker

        class PageAsker(Asker):
            needed: tuple[str, str] | None = None

            def _refuse(self, key: str, question: str) -> Any:
                if self.needed is None:
                    self.needed = (key, question)
                return super()._refuse(key, question)
        asker = PageAsker(answers, interactive=False)
        said: list[str] = []
        try:
            code = work(asker, said.append)
        except Exception as problem:  # noqa: BLE001 - the page shows what stopped it, as the terminal would
            said.append(str(problem)[:300])
            code = 1
        needs = {"key": asker.needed[0], "question": asker.needed[1]} if asker.needed else None
        return {"code": code, "lines": "\n".join(said).splitlines()[-200:], "needs": needs}

    def attach_page(self, data: Any) -> tuple[int, dict[str, Any]]:
        """`attach [<location>]` from the page. The page sends the person's answers; `run_up` is their yes to run the
        `docker compose ... up -d` attach shows (D26), and without it attach stops before starting anything."""
        answers = self.page_answers(data, "location")
        location = data.get("location") if type(data) is dict else None
        if answers is None or (location is not None and (type(location) is not str or not 0 < len(location) <= 300)):
            return 400, {"error": "Name a Compose project, its folder or a loopback contract URL, and your answers."}
        answers.setdefault("run_up", False)
        if answers["run_up"] is not True:
            answers.setdefault("started", False)  # nothing runs without the person's yes, and attach says what to run
        from bounded_agent import attach
        return 200, self.run_flow(lambda asker, say: attach.attach(location or None, asker, say=say,
                                                                   open_page=lambda _url: None), answers)

    def review_page(self, data: Any) -> tuple[int, dict[str, Any]]:
        """`review <system>` from the page: its five parts as the terminal shows them, and the one confirmation, `act`,
        which pins the manifest and lets Bounded Response act. `restart` is the person's yes to the restart it asks."""
        answers = self.page_answers(data, "system")
        if answers is None or type(data.get("system")) is not str or systems.load(data["system"]) is None:
            return 400, {"error": "Name an attached system, and your answers."}
        answers.setdefault("act", False)
        answers.setdefault("restart", False)
        from bounded_agent import review
        return 200, self.run_flow(lambda asker, say: review.review(data["system"], asker, say), answers)

    def pause(self, data: Any) -> tuple[int, dict[str, Any]]:
        if (type(data) is not dict or set(data) != {"system", "paused"} or type(data["system"]) is not str
                or type(data["paused"]) is not bool):
            return 400, {"error": "Name a listed system and whether to disable it."}
        return self.send(data["system"], "/api/agent/pause", {"paused": data["paused"]})


def version_lines() -> list[str]:
    """D71: what `bounded-agent version` prints, for the hub's page: never a secret."""
    from bounded_agent import lockfile, release_key
    from product import __version__
    return [f"bounded-response-agent {__version__}", f"private folder: {paths.config_hint()}",
            f"runtime folder: {paths.runtime_hint()}", lockfile.summary(), release_key.summary(__version__)]


# TRUST-1 (D77): the role each of the hub's changes needs; reading the page needs a viewer.
ROLES = {"/api/answer": "approver", "/api/dismiss": "approver", "/api/choose": "approver", "/api/undo": "approver",
         "/api/analyze": "approver", "/api/check": "viewer", "/api/mode": "admin", "/api/map": "admin",
         "/api/watch": "admin", "/api/pause": "admin", "/api/lifecycle": "admin", "/api/autostart": "admin",
         "/api/detach": "admin", "/api/demo": "admin", "/api/attach": "admin", "/api/review": "admin",
         "/api/observe": "approver", "/api/notify/test": "admin", "/api/notify/status": "viewer"}


def create_app(hub: Hub) -> Any:
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.responses import HTMLResponse, JSONResponse, Response
    from starlette.routing import Route

    refused = JSONResponse({"error": "Local hub only."}, status_code=403)

    async def page(request: Request) -> Any:
        if not hub.authorized(request.headers, token=False):
            return refused
        try:
            operator = hub.signin.session(request) if hub.signin.on() else None
            if hub.signin.on() and operator is None:  # TRUST-1: the sign-in page, at the same address
                return hub.signin.page(hub.token, "the hub: all attached systems", HEADERS)
        except ValueError:
            return JSONResponse({"error": "The list of operators can't be read: see operators.json in the private "
                                          "folder."}, status_code=503, headers=HEADERS)
        html = ((STATIC / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", hub.token)
                .replace("__OPERATOR__", hub.signin.meta(operator)))
        return HTMLResponse(html, headers=HEADERS)

    async def asset(request: Request) -> Any:
        if not hub.authorized(request.headers, token=False):
            return refused
        name = request.path_params.get("name", "")
        path = (SIGNIN_STATIC if name in {"signin.js", "signin.css"} else STATIC) / name
        if name not in {"hub.js", "hub.css", "signin.js", "signin.css"} or not path.is_file():
            return JSONResponse({"error": "Not found."}, status_code=404)
        return Response(path.read_bytes(), media_type=TYPES[path.suffix], headers=HEADERS)

    async def body(request: Request) -> Any:
        raw = bytearray()
        async for chunk in request.stream():  # FINAL-08: no more than the limit is ever held
            raw.extend(chunk)
            if len(raw) > 2048:
                raise ValueError
        return json.loads(raw)

    async def listed(request: Request) -> Any:
        if not hub.authorized(request.headers):
            return refused
        found = hub.signin.acting(request, "viewer")
        if isinstance(found, Response):
            return found
        return JSONResponse({"systems": hub.systems_view(), "version": version_lines()}, headers=HEADERS)

    def posted(work: Callable[[Any], tuple[int, dict[str, Any]]], path: str) -> Any:
        role = ROLES.get(path, "admin")

        async def endpoint(request: Request) -> Any:
            if not hub.authorized(request.headers):
                return refused
            found = hub.signin.acting(request, role)  # TRUST-1: who, and whether their role may
            if isinstance(found, Response):
                return found
            acting = operators.CURRENT.set(found)  # the thread below takes it, and names it to the instance
            try:
                # Off the event loop: an approval may wait up to a minute for a running stage (FIX-10).
                status, reply = await asyncio.to_thread(work, await body(request))
            except (ValueError, UnicodeError):
                status, reply = 400, {"error": "The body is JSON."}
            finally:
                operators.CURRENT.reset(acting)
            return JSONResponse(reply, status_code=status, headers=HEADERS)
        return endpoint

    async def sign_in(request: Request) -> Any:
        return await hub.signin.sign_in(request) if hub.authorized(request.headers) else refused

    async def sign_out(request: Request) -> Any:
        return hub.signin.sign_out(request) if hub.authorized(request.headers) else refused

    async def me(request: Request) -> Any:
        return hub.signin.me(request) if hub.authorized(request.headers) else refused

    return Starlette(routes=[Route("/", page), Route("/static/{name}", asset), Route("/api/systems", listed),
                             Route("/api/sign-in", sign_in, methods=["POST"]),
                             Route("/api/sign-out", sign_out, methods=["POST"]), Route("/api/me", me),
                             Route("/api/answer", posted(hub.answer, "/api/answer"), methods=["POST"]),
                             Route("/api/watch", posted(hub.watch, "/api/watch"), methods=["POST"]),
                             Route("/api/lifecycle", posted(hub.lifecycle, "/api/lifecycle"), methods=["POST"]),
                             Route("/api/autostart", posted(hub.autostart, "/api/autostart"), methods=["POST"]),
                             Route("/api/detach", posted(hub.detach, "/api/detach"), methods=["POST"]),
                             Route("/api/demo", posted(hub.demo, "/api/demo"), methods=["POST"]),
                             Route("/api/check", posted(hub.check, "/api/check"), methods=["POST"]),
                             Route("/api/notify/test", posted(hub.notify_test, "/api/notify/test"), methods=["POST"]),
                             Route("/api/notify/status", posted(hub.notify_status, "/api/notify/status"), methods=["POST"]),
                             Route("/api/attach", posted(hub.attach_page, "/api/attach"), methods=["POST"]),
                             Route("/api/review", posted(hub.review_page, "/api/review"), methods=["POST"]),
                             Route("/api/dismiss", posted(hub.dismiss, "/api/dismiss"), methods=["POST"]),
                             Route("/api/mode", posted(hub.mode, "/api/mode"), methods=["POST"]),
                             Route("/api/choose", posted(hub.choose, "/api/choose"), methods=["POST"]),
                             Route("/api/undo", posted(hub.undo, "/api/undo"), methods=["POST"]),
                             Route("/api/analyze", posted(hub.analyze, "/api/analyze"), methods=["POST"]),
                             Route("/api/map", posted(hub.map, "/api/map"), methods=["POST"]),
                             Route("/api/observe", posted(hub.observe, "/api/observe"), methods=["POST"]),
                             Route("/api/pause", posted(hub.pause, "/api/pause"), methods=["POST"])])


def free_port() -> int:
    from product import localhost

    taken = agents.taken_ports()
    return next(port for port in PORTS if port not in taken and not localhost.listening(port))


def look_at_instances(say: Callable[[str], None] = lambda _line: None) -> list[str]:
    """FINAL-04: each attached system whose instance stopped without a clean stop, said once through its channels."""
    said = []
    for record in systems.attached():
        try:
            if agents.notice_unclean(record, say):
                said.append(record.system)
        except Exception:  # one system's trouble never stops the hub's look at the others
            continue
    return said


def watch_instances(every: float = 60.0) -> threading.Thread:
    """The hub's look at every attached system's instance, each minute while it runs."""
    def run() -> None:
        while True:
            time.sleep(every)
            look_at_instances()
    thread = threading.Thread(target=run, name="instances", daemon=True)
    thread.start()
    return thread


def main(port: int | None = None, *, open_page: Callable[[str], object] = webbrowser.open) -> int:
    import uvicorn

    hub = Hub(port or free_port())
    watch_instances()  # FINAL-04: an instance that stopped without a clean stop is said, while the hub runs
    url = f"http://127.0.0.1:{hub.port}"
    print(f"Every attached system's instance: {url} (Ctrl+C stops this page; the instances go on)", flush=True)
    open_page(url)
    uvicorn.run(create_app(hub), host="127.0.0.1", port=hub.port, access_log=False, log_level="warning")
    return 0
