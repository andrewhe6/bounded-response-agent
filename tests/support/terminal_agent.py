"""An attached system's instance, as the terminal reaches it."""

from __future__ import annotations
from bounded_agent import systems, terminal
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from dashboard import tick

RECORD = systems.Attached(system="signin", kind="url", read_url="http://127.0.0.1:8780",
                          control_url="http://127.0.0.1:8780", port=8000)


def agent_for(s, *, source: str = "terminal", token: str | None = None) -> terminal.Agent:
    """The terminal's view of Bounded Response: its HTTP routes, through the in-process app."""
    def transport(method, path, headers, body):
        reply = s.browser.request(method, path, headers=headers, content=body)
        try:
            return reply.status_code, reply.json()
        except ValueError:
            return reply.status_code, None
    return terminal.Agent(RECORD, transport, token or s.app.state.api_token, source)


def waiting_disable(s) -> str:
    """Repeated failed sign-ins; Response proposes disabling an account, which needs a person."""
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    return s.browser.get("/api/response").json()["proposal"]["action_id"]
