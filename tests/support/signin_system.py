"""The demo sign-in app for tests (Q11-Q14): the lab's own `signin.py`, vendored with SOURCE.json.

The lab's app (bounded-response-docker `signin/`, served over HTTP in Docker) runs here in process,
over this repository's `contract_kit`, with a clock the test moves: every attempt is a standard
`login` event; `rate_limit_logins` limits one client for a while and the app lifts it itself;
`disable_account` disables one demo account; the health checker and `admin` are refused. Nothing
here touches a real system.
"""

from __future__ import annotations

import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

VENDORED = Path(__file__).resolve().parents[1] / "fixtures" / "signin"
_spec = importlib.util.spec_from_file_location("signin_vendored", VENDORED / "signin.py")
signin = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(signin)

READ_TOKEN = "signin-read-token-0123456789"
CONTROL_TOKEN = "signin-control-token-9876543210"
ACCOUNTS = signin.ACCOUNTS


class SignInSystem(signin.SignInApp):
    def __init__(self, *, read_token: str | None = READ_TOKEN) -> None:
        # Ten minutes ago: a capture's window ends now, and a test moves this clock on by seconds.
        self.now = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=10)
        super().__init__(read_token=read_token, control_token=CONTROL_TOKEN, deployment_id="signin-dep-0001",
                         clock=lambda: self.now)

    def tick(self, seconds: float) -> None:
        """Time passes; the app's own clock lifts a limit whose time is up."""
        self.now += timedelta(seconds=seconds)
        self.contract.sweep()

    def failures(self, client: str, count: int, *, user: str = "dana", every: float = 1.0) -> None:
        for _ in range(count):
            self.sign_in(user, "wrong-password", client)
            self.tick(every)
