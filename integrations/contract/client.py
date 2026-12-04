"""The contract connector's transport (O5c, O9): fixed reads, and controls under a grant.

Every answer is checked against the agent contract's schema (`contract_kit`) and against the run
it should describe; anything else is a `ContractProblem` with a `kind` the watch shows, never a
default. The HTTP transport talks to the URLs the private settings name (loopback or one Compose
service), follows no redirect, uses no proxy, reads at most 256 KiB, and sends a token only to
its own listener. Tests hand the client an in-process transport instead (a `ContractSystem`'s
`handle`). No exception text, header or token ever leaves this module.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any, Callable, Mapping

import contract_kit

from integrations.contract import docker_local
from integrations.contract.settings import ContractSettings, read_token

MAX_ANSWER = 256 * 1024
MAX_PAGES = 11              # 1,100 events per scan; more waits for the next scan
MAX_WAIT = 3                # SPEED-2: the longest a read of /events waits (contract 1.4.0), within the 5-s timeout
TIMEOUT = 5                 # seconds an answer may take; past it the system is unreachable for that read
SCHEMAS = {"/ready": "ready", "/capabilities": "capabilities", "/health": "health", "/controls": "controls",
           "/metrics": "metrics"}
# The HTTP status a control program's error answer stands for; any other error is the system unavailable.
ERROR_STATUS: dict[Any, int] = {"stale_run": 409, "operation_conflict": 409, "invalid_target": 422, "unknown_action": 422,
                                "invalid_parameters": 422, "forbidden": 403, "unauthorized": 401}
KINDS = frozenset({"unreachable", "unauthorized", "invalid", "incompatible", "no_run", "between_runs", "settings"})

# (method, url, headers, body) -> (status, parsed JSON answer or None)
Transport = Callable[[str, str, dict[str, str], bytes], tuple[int, Any]]


class ContractProblem(ValueError):
    """A read or a control that failed, classified; the message is safe to show."""

    fix: str  # what to do about it, set where the problem is reported (scan.problem)

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind if kind in KINDS else "invalid"


def unrecorded(page: Mapping[str, Any]) -> bool:
    """The system could not record some events. The ones that left its log on a long run, which
    `contract_kit` counts in `dropped_events`, are those before its first retained event (D45); any
    other count is a loss."""
    return page["dropped_events"] not in (0, page["first_retained"] - 1)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def http_transport(method: str, url: str, headers: dict[str, str], body: bytes) -> tuple[int, Any]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    request = urllib.request.Request(url, data=body or None, method=method,
                                     headers={**headers, **({"Content-Type": "application/json"} if body else {})})
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            status, raw = response.status, response.read(MAX_ANSWER + 1)
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read(MAX_ANSWER + 1)
    except (OSError, ValueError):
        raise ContractProblem("unreachable", "The system doesn't answer.") from None
    if len(raw) > MAX_ANSWER:
        raise ContractProblem("invalid", "An answer exceeded the contract's size limit.")
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, None


class ContractClient:
    """One system's reads and controls, over a transport."""

    def __init__(self, settings: ContractSettings, transport: Transport = http_transport,
                 runner: docker_local.Runner = docker_local.run) -> None:
        self.settings, self.transport, self.runner = settings, transport, runner

    def _headers(self, token_file: Any) -> dict[str, str]:
        try:
            token = read_token(token_file)
        except ValueError as error:
            raise ContractProblem("settings", str(error)) from None
        return {"Authorization": f"Bearer {token}"} if token else {}

    def read(self, route: str) -> dict[str, Any]:
        """One read route, its answer checked against its schema."""
        path = route.split("?", 1)[0]
        schema = "events" if path == "/events" else "operation" if path.startswith("/operations/") else SCHEMAS.get(path)
        if schema is None:
            raise ContractProblem("invalid", "Not a read route of the agent contract.")
        status, answer = self.transport("GET", self.settings.read_url + route, self._headers(
            self.settings.read_token_file), b"")
        if status != 200:
            raise self._failure(status, answer)
        try:
            return contract_kit.check(answer, schema)
        except ValueError:
            raise ContractProblem("invalid", f"The system's {path} answer is outside the agent contract.") from None

    __call__ = read  # the watch's reader: a GET route reader

    def events_after(self, after: int, run_id: str) -> dict[str, Any]:
        """Every event after `after` in `run_id`, up to MAX_PAGES pages: one merged page."""
        merged: dict[str, Any] | None = None
        for _ in range(MAX_PAGES):
            page = self.read(f"/events?after={after}&limit=100")
            if page["run_id"] != run_id:
                raise ContractProblem("between_runs", "The system started a new run while it was read.")
            if merged is not None and page["deployment_id"] != merged["deployment_id"]:  # RUN-4
                raise ContractProblem("between_runs", "The system was deployed again while it was read.")
            if merged is None:
                merged = {**page, "events": list(page["events"])}
            else:
                # `first_retained` and `dropped_events` stay the first page's: on a long run both move
                # with each new event, and the events read begin where that page said (D45).
                merged["events"] += page["events"]
                merged.update({key: page[key] for key in ("latest_sequence", "truncated")})
            if not page["truncated"] or not page["events"]:
                break
            after = page["events"][-1]["sequence"]
        assert merged is not None  # the first page always is read
        return merged

    def wait_for_events(self, after: int, seconds: float) -> None:
        """SPEED-2 (contract 1.4.0): one read of /events that the system answers as soon as an event after `after`
        is recorded, or after `seconds` (whole, at most MAX_WAIT, so the read stays within its timeout)."""
        wait = max(1, min(MAX_WAIT, int(seconds)))
        self.read(f"/events?after={int(after)}&limit=1&wait={wait}")

    def held_events(self, run_id: str) -> dict[str, Any]:
        """The events of `run_id` that the system still holds: one merged page. A log longer than
        MAX_PAGES pages is read from its newest ones, with two pages to spare for events that arrive
        while it is read (D45)."""
        page = self.events_after(0, run_id)
        if page["truncated"]:
            page = self.events_after(page["latest_sequence"] - (MAX_PAGES - 2) * 100, run_id)
        return page

    def send(self, kind: str, name: str, body: dict[str, Any]) -> dict[str, Any]:
        """One control (`kind` "controls") or probe ("probes") under the control identity, its
        answer checked against the contract. Called only by the executor, after a grant."""
        if kind not in {"controls", "probes"} or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
            raise ContractProblem("invalid", "Not a control route of the agent contract.")
        payload = json.dumps(body, separators=(",", ":")).encode()
        if self.settings.control_via == "exec":
            status, answer = self.exec_control(kind, name, payload)
        else:
            status, answer = self.transport("POST", f"{self.settings.control_url}/{kind}/{name}",
                                            self._headers(self.settings.control_token_file), payload)
        if status != 200:
            raise self._failure(status, answer)
        try:
            return contract_kit.check(answer, "control-result" if kind == "controls" else "probe-result")
        except ValueError:
            raise ContractProblem("invalid", "The system's control answer is outside the agent contract.") from None

    def exec_control(self, kind: str, name: str, payload: bytes) -> tuple[int, Any]:
        """The fixed program in the fixed service of the system's local Compose project (O9):
        `docker compose exec -T <service> <program> <kind> <name>`, the request on standard input,
        one JSON answer on standard output. Never a shell, never another engine."""
        refused = docker_local.refusal(self.runner)
        compose = self.settings.exec_dir / "compose.yaml" if self.settings.exec_dir else None
        if refused or compose is None or not compose.is_file():
            raise ContractProblem("settings", refused or "contract.exec_dir has no compose.yaml.")
        command = ["docker", "compose", "exec", "-T", self.settings.exec_service, self.settings.exec_program, kind, name]
        try:
            result = self.runner(command, cwd=self.settings.exec_dir, input=payload.decode(), timeout=30)
        except (OSError, ValueError):
            raise ContractProblem("unreachable", "The control program didn't run.") from None
        try:
            answer = json.loads(result.stdout) if len(result.stdout or "") <= MAX_ANSWER else None
        except ValueError:
            answer = None
        if result.returncode == 0:
            return 200, answer
        code = answer.get("error") if type(answer) is dict else None
        return ERROR_STATUS.get(code, 503), answer

    @staticmethod
    def _failure(status: int, answer: Any) -> ContractProblem:
        code = answer.get("error") if type(answer) is dict else None
        code = code if type(code) is str and re.fullmatch(r"[a-z_]{1,30}", code) else None
        if status in {401, 403}:
            return ContractProblem("unauthorized", "The system refused Bounded Response's identity.")
        if code == "no_run":
            return ContractProblem("no_run", "The system has no active run.")
        if code == "stale_run":
            return ContractProblem("between_runs", "The system is on another run.")
        if status >= 500:
            return ContractProblem("unreachable", "The system couldn't answer.")
        return ContractProblem("invalid", f"The system refused the request ({code or status}).")
