"""A system that misbehaves (RUN-4): any contract system's `handle`, served on loopback HTTP with faults put in its
way, so the contract connector's own transport (`http_transport`) meets them as it would meet a real system.

    faulty = FaultySystem(notes.contract.handle)
    with faulty.served() as (read_url, control_url):
        faulty.fault("/events", "timeout")          # the next read of /events never answers in time
        faulty.fault("/controls/revoke_key", "applied_then_lost", method="POST")
        faulty.rewrite("/controls", lambda answer: ...)   # every answer of /controls changed, until cleared

The faults: `timeout` (no answer within the client's timeout), `slow` (an answer `seconds` late, within it),
`oversized` (an answer past the contract's 256 KiB), `malformed` (not JSON), `off_contract` (JSON with a key the
contract doesn't have), `reset` (the connection closed with no answer), `error` (a 500), and `applied_then_lost`
(the system does what was asked, and its answer is lost on the way back). `rewrite` changes answers (a contract,
a deployment or a `/controls` that disagrees with the events). `requests` records every request the system got.
Everything is synthetic, on 127.0.0.1, and gone when the `with` block ends.
"""

from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterator

from integrations.contract import client as contract_client

KINDS = frozenset({"timeout", "slow", "oversized", "malformed", "off_contract", "reset", "error", "applied_then_lost"})


@dataclass
class Fault:
    route: str
    kind: str
    method: str | None
    times: int
    seconds: float


@dataclass
class FaultySystem:
    handle: Callable[[str, str, dict[str, str], bytes], tuple[int, Any]]
    faults: list[Fault] = field(default_factory=list)
    rewrites: dict[str, Callable[[Any], Any]] = field(default_factory=dict)
    requests: list[tuple[str, str]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def fault(self, route: str, kind: str, *, method: str | None = None, times: int = 1, seconds: float = 0.0) -> None:
        """The next `times` requests to `route` (a path, or its start) meet `kind`."""
        assert kind in KINDS, kind
        with self.lock:
            self.faults.append(Fault(route, kind, method, times, seconds))

    def rewrite(self, route: str, change: Callable[[Any], Any] | None) -> None:
        """Every answer of `route` passes through `change` (None stops it)."""
        with self.lock:
            if change is None:
                self.rewrites.pop(route, None)
            else:
                self.rewrites[route] = change

    def sent(self, method: str, path: str) -> int:
        """How many times the system got this request."""
        return sum(1 for item in self.requests if item == (method, path))

    def _take(self, method: str, path: str) -> Fault | None:
        with self.lock:
            for item in self.faults:
                if path.startswith(item.route) and item.method in (None, method) and item.times > 0:
                    item.times -= 1
                    return item
        return None

    def answer(self, method: str, target: str, headers: dict[str, str], body: bytes
               ) -> tuple[str, int, bytes, float]:
        """What the system sends back: (what happens, status, body, delay)."""
        path = target.split("?", 1)[0]
        with self.lock:
            self.requests.append((method, path))
        found = self._take(method, path)
        if found is not None and found.kind in {"timeout", "reset", "error"}:
            delay = contract_client.TIMEOUT + 1.0 if found.kind == "timeout" else 0.0
            return found.kind, 500, b'{"error":"internal"}', delay
        status, answer = self.handle(method, target, headers, body)
        change = self.rewrites.get(path)
        if change is not None and status == 200:
            answer = change(json.loads(json.dumps(answer)))
        raw = json.dumps(answer).encode()
        if found is None:
            return "answer", status, raw, 0.0
        if found.kind == "slow":
            return "answer", status, raw, found.seconds
        if found.kind == "oversized":
            return "answer", status, raw[:-1] + b',"padding":"' + b"x" * contract_client.MAX_ANSWER + b'"}', 0.0
        if found.kind == "malformed":
            return "answer", status, b"<html>not the contract</html>", 0.0
        if found.kind == "off_contract":
            return "answer", status, json.dumps({**answer, "unexpected": True}).encode(), 0.0
        return "reset", status, raw, 0.0  # applied_then_lost: the system acted; the answer never arrives

    @contextmanager
    def served(self) -> Iterator[tuple[str, str]]:
        """The system on two loopback listeners (reads, controls); their URLs."""
        system = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                return None

            def _serve(self) -> None:
                size = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(size) if size else b""
                headers = {name: value for name, value in self.headers.items()}
                what, status, raw, delay = system.answer(self.command, self.path, headers, body)
                if delay:
                    time.sleep(delay)
                if what in {"timeout", "reset"}:
                    self.close_connection = True
                    try:
                        self.connection.shutdown(2)
                    except OSError:
                        pass
                    return
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                try:
                    self.wfile.write(raw)
                except OSError:
                    pass

            do_GET = do_POST = _serve

        servers = [ThreadingHTTPServer(("127.0.0.1", 0), Handler) for _ in range(2)]
        threads = [threading.Thread(target=server.serve_forever, daemon=True) for server in servers]
        for thread in threads:
            thread.start()
        try:
            yield tuple(f"http://127.0.0.1:{server.server_address[1]}" for server in servers)  # type: ignore[misc]
        finally:
            for server in servers:
                server.shutdown()
                server.server_close()


@contextmanager
def notes_over_http(tmp_path: Path, notes: Any = None) -> Iterator[SimpleNamespace]:
    """The notes service (tests/support/notes_system.py) behind a FaultySystem, and a contract connector that reaches
    it over loopback HTTP with its own transport, as it reaches a real system."""
    from contract_fixture import MANIFESTS
    from notes_system import CONTROL_TOKEN, READ_TOKEN, NotesSystem

    from integrations.contract.connector import ContractConnector
    from integrations.contract.settings import ContractSettings

    notes = notes or NotesSystem()
    faulty = FaultySystem(notes.contract.handle)
    secrets = tmp_path / "secrets"
    secrets.mkdir(parents=True, exist_ok=True)
    (secrets / "read.token").write_text(READ_TOKEN + "\n", encoding="utf-8")
    (secrets / "control.token").write_text(CONTROL_TOKEN + "\n", encoding="utf-8")
    with faulty.served() as (read_url, control_url):
        settings = ContractSettings(system="notes", read_url=read_url, control_url=control_url,
                                    read_token_file=secrets / "read.token",
                                    control_token_file=secrets / "control.token")
        connector = ContractConnector(settings, manifests=MANIFESTS)
        yield SimpleNamespace(notes=notes, faulty=faulty, settings=settings, connector=connector, secrets=secrets)
