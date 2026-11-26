"""What happens while Bounded Response writes (FIX-2), on a real dashboard over the sign-in test system.

A scan doesn't run while a control is applied and verified. The scan after it used to leave out every event
since the scan before, the Execution agent's own and anything else that happened in those seconds; now the
executor names its own control and probe events, only those are left out, and the rest is read and flagged."""

from __future__ import annotations

from dashboard import exact, log, tick
from signin_dashboard import analyze, ATTACKER, OTHER
from signin_dashboard import s  # noqa: F401 - a fixture


def test_what_happens_while_bounded_response_writes_is_read_and_its_own_events_are_not(s):
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    proposal = analyze(s)["response"]["proposal"]
    assert proposal["action"] == "disable_account"
    s.app.state.watch.mark_resync()  # as the review does, before the write
    reply = s.browser.post("/api/response/review", json={**exact(proposal), "choice": "approve", "execute": True})
    assert reply.status_code in (200, 202), reply.text
    s.browser.portal.call(lambda: s.app.state.executor_task)
    assert s.system.disabled == {"dana"}
    own = sorted(s.app.state.watch.own)
    assert len(own) == 1 and s.app.state.watch.named  # the control's own event, named by the executor
    s.system.failures(OTHER, 6)  # another client, in the seconds before the next scan
    tick(s.browser, s.app)
    lines = log(s.browser)
    assert any("Bounded Response's own 1 control and probe event(s) are left out" in line for line in lines), lines[-6:]
    assert any(line.startswith(f"flagged: 5 failed sign-ins from {OTHER}") for line in lines), lines[-8:]
    assert own[0] in s.app.state.watch.skipped and s.app.state.watch.own == set()
