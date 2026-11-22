"""A small sign-in service built on the contract kit, and its tokens."""

from __future__ import annotations
import json
from datetime import datetime, timezone
from contract_kit.system import ContractSystem, Health, TargetedAction
from notes_system import CONTROL_TOKEN, READ_TOKEN

READ = {"Authorization": f"Bearer {READ_TOKEN}"}
CONTROL = {"Authorization": f"Bearer {CONTROL_TOKEN}"}


class SignIn:
    """A small sign-in system on the kit: a rate limit on one client (temporary, at most 300
    seconds) and an account disable, each with a target the request names; the test moves the clock."""

    def __init__(self) -> None:
        self.now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
        self.limited: dict[str, int] = {}
        self.disabled: set[str] = set()
        self.contract = ContractSystem("signin", "sgn", "dep-signin-1", "sign_ins",
                                       lambda: Health(True, "People can sign in.", {"web": True}, 0),
                                       control_token=CONTROL_TOKEN, read_token=READ_TOKEN, event_types=["login"],
                                       clock=lambda: self.now)
        self.contract.add_action(TargetedAction(
            "rate_limit_logins", "rate_limit", "client", "ip_address", "one client address", "Limit one client's sign-ins.",
            1, self.limit, lambda target: target in self.limited, eligible=lambda target: target.startswith("198.51.100."),
            parameters={"per_minute": (1, 30, "Attempts allowed per minute")}, max_duration_seconds=300,
            reversal="lift_login_limit"))
        self.contract.add_action(TargetedAction(
            "disable_account", "disable_account", "account", "identifier", "one demo account", "Disable one account.",
            3, self.disable, lambda target: target in self.disabled, eligible=lambda target: target != "admin",
            reversal="enable_account"))
        self.contract.new_run()

    def limit(self, on: bool, target: str, parameters: dict[str, int]) -> None:
        if on:
            self.limited[target] = parameters["per_minute"]
        else:
            self.limited.pop(target, None)

    def disable(self, on: bool, target: str, parameters: dict[str, int]) -> None:
        if on:
            self.disabled.add(target)
        else:
            self.disabled.discard(target)

    def control(self, action, target, operation="OP-000000000001", **extra):
        body = {"operation_id": operation, "target": target, "run_id": self.contract.run_id, **extra}
        return self.contract.handle("POST", f"/controls/{action}", CONTROL, json.dumps(body).encode())

    def get(self, path):
        return self.contract.handle("GET", path, READ)[1]


LIMIT = {"parameters": {"per_minute": 3}, "duration_seconds": 300}
