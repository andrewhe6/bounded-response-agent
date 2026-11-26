"""The attack range for tests (section L): the lab's own `range_app.py` and `catalogue.py`, vendored with SOURCE.json.

The lab's range (bounded-response-docker `range/`, served over HTTP in Docker) runs here in process, over this
repository's `contract_kit`, with a clock the test moves and its ordinary work off. A catalogue entry runs with no
waits (`pace=0`) and a short tail. The contract connector reads it through a transport that calls the kit's
handler, with the reviewed manifest this repository ships (`manifests/range/`). Nothing here touches a real system,
and nothing a catalogue entry knows (its ID, its name, what would counter it) reaches an event.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

VENDORED = Path(__file__).resolve().parents[1] / "fixtures" / "range"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, VENDORED / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # catalogue.py imports range_app by this name
    spec.loader.exec_module(module)
    return module


range_app = sys.modules.get("range_app") or _load("range_app")
catalogue = sys.modules.get("catalogue") if hasattr(sys.modules.get("catalogue"), "BY_ID") else _load("catalogue")

READ_TOKEN = "range-read-token-0123456789"
CONTROL_TOKEN = "range-control-token-9876543210"
READ_URL, CONTROL_URL = "http://127.0.0.1:8785", "http://127.0.0.1:8785"


class RangeSystem(range_app.Range):
    """The range with a clock a test moves and its ordinary work off."""

    def __init__(self, *, read_token: str | None = READ_TOKEN) -> None:
        # Ten minutes ago: a capture's window ends now, and a test moves this clock on by seconds.
        self.now = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=10)
        super().__init__(read_token=read_token, control_token=CONTROL_TOKEN, deployment_id="range-dep-0001",
                         clock=lambda: self.now)
        self.traffic = False
        self.launcher = range_app.Launcher(self, catalogue, pace=0)

    def tick(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)
        self.contract.sweep()

    def launch(self, *ids: str, seed: int = 7) -> list:
        """Run catalogue entries to their end, in this thread's time (no waits)."""
        return self.launcher.launch(list(ids), seed=seed, wait=True)

    def routine_work(self, count: int, seed: int = 1) -> None:
        import random
        rng = random.Random(seed)
        for _ in range(count):
            self.routine(rng)
            self.tick(2)

    def events(self) -> list[dict]:
        return list(self.contract._events)  # noqa: SLF001 - the test reads its own in-process range


def connect(tmp_path: Path, system: RangeSystem | None = None) -> SimpleNamespace:
    """The contract connector over an in-process range, with the shipped, pinned manifest."""
    from integrations.contract.client import ContractProblem
    from integrations.contract.connector import ContractConnector
    from integrations.contract.settings import ContractSettings
    system = system or RangeSystem()
    secrets = tmp_path / "secrets"
    secrets.mkdir(parents=True, exist_ok=True)
    (secrets / "read.token").write_text(READ_TOKEN + "\n", encoding="utf-8")
    (secrets / "control.token").write_text(CONTROL_TOKEN + "\n", encoding="utf-8")
    settings = ContractSettings(system="range", read_url=READ_URL, control_url=CONTROL_URL,
                                read_token_file=secrets / "read.token", control_token_file=secrets / "control.token")

    def transport(method, url, headers, body):
        parts = urlsplit(url)
        status, answer = system.contract.handle(method, parts.path + (f"?{parts.query}" if parts.query else ""),
                                                headers, body)
        # The range's `lose_answer` fault: over HTTP the connection closes unanswered, which the client
        # reports as a system that doesn't answer.
        if method == "POST" and parts.path.startswith("/controls/") and system.take_lost_answer(status, answer):
            sent.append(parts.path)
            raise ContractProblem("unreachable", "The system doesn't answer.")
        if method == "POST" and parts.path.startswith("/controls/"):
            sent.append(parts.path)
        return status, answer
    sent: list[str] = []
    return SimpleNamespace(system=system, sent=sent,
                           connector=ContractConnector(settings, transport=transport))
