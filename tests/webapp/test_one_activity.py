"""One analysis for one activity (FIX-7), on a real dashboard over the sign-in test system with fake models.

Found live: the same activity was analyzed again and again, each time re-proposing a request that waited or a
control already in effect. A flag on the target of a request that waits, by a rule and techniques its analysis
covered, now joins it with no model call; a proposal whose control already holds there asks nothing."""

from __future__ import annotations

from dashboard import log, tick
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture


def test_the_same_activity_on_a_waiting_request_joins_it_with_no_model_call(s):
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    made = analyze(s)["response"]["proposal"]
    assert made["action"] == "disable_account" and s.calls == ["investigation", "response"]
    s.system.tick(61)
    s.system.failures(ATTACKER, 6)  # the same client, the same account: the same activity
    for _ in range(4):
        tick(s.browser, s.app)
    assert s.calls == ["investigation", "response"]  # no new analysis
    assert any("flagged event(s) join disable_account -> dana, which waits for your approval" in line
               for line in log(s.browser)), log(s.browser)[-6:]
    waiting = s.browser.get("/api/response").json()["proposal"]
    assert waiting["action_id"] == made["action_id"]  # the same request, still waiting
    timeline = s.browser.get(f"/api/incidents/{s.app.state.incidents.current['incident_id']}").json()["timeline"]
    assert any(entry["kind"] == "joined" for entry in timeline)


def test_another_account_is_new_activity_and_is_analyzed(s):
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    s.system.tick(61)
    s.choice.update(action="disable_account", target="erin")
    s.system.failures(ATTACKER, 6, user="erin")
    analyze(s)
    assert s.calls == ["investigation", "response", "investigation", "response"]


def test_a_proposal_whose_control_already_holds_asks_nothing(s):
    """Found live: a block approved while the next analysis ran was proposed again from that analysis's capture.
    Before the gate, a proposal whose control holds on its target now asks nothing, and the incident says so."""
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    first = analyze(s)  # the fake Response picks the rate limit, which runs automatically
    assert first["execution"]["status"] == "verified" and s.system.limits == {ATTACKER: 3}
    state = s.app.state.dashboard
    again = {**first["response"]["proposal"], "proposal_id": "DEC-AGAIN0000000"}  # the same control, from older evidence
    state.response_state.update(status="completed", proposal=again)
    assert state.already_held() is True
    assert state.response_state["proposal"] is None
    assert state.response_state["message"] == "Already in effect: rate_limit_logins -> 198.51.100.7, so nothing is asked."
    timeline = s.browser.get(f"/api/incidents/{state.incidents.current['incident_id']}").json()["timeline"]
    assert any(entry["kind"] == "already_in_effect" for entry in timeline)
    state.response_state.update(status="completed", proposal={**again, "target": "198.51.100.8"})
    assert state.already_held() is False  # another client: nothing holds there
