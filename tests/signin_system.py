"""A small synthetic sign-in app on contract_kit, for tests (Q11-Q13): the plan's demo web app.

People sign in with a name and a password from a client address; every attempt is a standard
`login` event (contract 1.1.0). Two targeted operations: `rate_limit_logins` limits one client's
attempts per minute for a while (temporary: the app lifts it itself) and `disable_account` disables
one demo account; the app refuses its own health checker's address and the admin account whatever
the agent asks. Everything is in memory, with a clock the test moves; nothing here touches a real
system. The lab's `signin/` app (Q14) is the same, served over HTTP in Docker.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from contract_kit.system import ContractSystem, Health, TargetedAction

READ_TOKEN = "signin-read-token-0123456789"
CONTROL_TOKEN = "signin-control-token-9876543210"
ACCOUNTS = {"alice": "alice-pass", "bob": "bob-pass", "dana": "dana-pass", "admin": "admin-pass"}
HEALTH_CHECKER = "127.0.0.1"   # the app's own health checker: never limited
ADMIN = "admin"                # never disabled


class SignInSystem:
    def __init__(self, *, read_token: str | None = READ_TOKEN) -> None:
        # Ten minutes ago: a capture's window ends now, and a test moves this clock on by seconds.
        self.now = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=10)
        self.limits: dict[str, int] = {}               # client -> attempts allowed per minute
        self.attempts: dict[str, list[datetime]] = {}  # client -> its recent attempts
        self.disabled: set[str] = set()
        self.signed_in = 0
        self.contract = ContractSystem(
            system="signin", event_prefix="sgn", deployment_id="signin-dep-0001", business_unit="sign_ins",
            health=self.health, control_token=CONTROL_TOKEN, read_token=read_token, event_types=["login"],
            functions=[{"id": "sign-in", "label": "Signing in"}],
            counters=[{"series": "logins", "labels": ["outcome"], "unit": "attempts"}], clock=lambda: self.now)
        self.contract.add_action(TargetedAction(
            name="rate_limit_logins", kind="rate_limit", target_type="client", target_format="ip_address",
            target_description="one client address, named in the request",
            description="Limit how often one client may try to sign in, for a while.", disruption=1,
            switch=self._limit, state=lambda client: client in self.limits,
            eligible=lambda client: client not in {HEALTH_CHECKER, "::1"},
            parameters={"per_minute": (1, 30, "Sign-in attempts allowed per minute")}, max_duration_seconds=3600,
            reversal="lift_login_limit", reversal_description="Lift one client's sign-in limit."))
        self.contract.add_action(TargetedAction(
            name="disable_account", kind="disable_account", target_type="account", target_format="identifier",
            target_description="one demo account, named in the request", description="Disable one demo account.",
            disruption=3, switch=self._disable, state=lambda account: account in self.disabled,
            eligible=lambda account: account in ACCOUNTS and account != ADMIN,
            reversal="enable_account", reversal_description="Enable the account again."))
        self.contract.new_run()

    def _limit(self, on: bool, client: str, parameters: dict[str, int]) -> None:
        if on:
            self.limits[client] = parameters["per_minute"]
        else:
            self.limits.pop(client, None)

    def _disable(self, on: bool, account: str, parameters: dict[str, int]) -> None:
        if on:
            self.disabled.add(account)
        else:
            self.disabled.discard(account)

    def health(self) -> Health:
        return Health(True, "People can sign in to the demo app.", {"web": True}, self.signed_in)

    def tick(self, seconds: float) -> None:
        """Time passes; the app's own clock lifts a limit whose time is up."""
        self.now += timedelta(seconds=seconds)
        self.contract.sweep()

    def sign_in(self, user: str, password: str, client: str) -> str:
        """One attempt: `allowed`, or `denied` for a wrong password, an unknown or disabled account, or
        a client over its limit. Recorded as a standard `login` event."""
        self.contract.sweep()
        recent = [moment for moment in self.attempts.get(client, []) if self.now - moment < timedelta(minutes=1)]
        self.attempts[client] = [*recent, self.now]
        limited = client in self.limits and len(recent) >= self.limits[client]
        ok = not limited and user in ACCOUNTS and user not in self.disabled and ACCOUNTS[user] == password
        outcome = "allowed" if ok else "denied"
        self.signed_in += ok
        self.contract.record("login", "web", outcome, user=user, address=client, method="password",
                             reason=None if ok else "limited" if limited else "disabled" if user in self.disabled
                             else "bad_credentials")
        self.contract.count("logins", outcome=outcome)
        return outcome

    def failures(self, client: str, count: int, *, user: str = "dana", every: float = 1.0) -> None:
        for _ in range(count):
            self.sign_in(user, "wrong-password", client)
            self.tick(every)
