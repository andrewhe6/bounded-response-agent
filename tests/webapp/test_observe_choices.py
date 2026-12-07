"""The choices that change nothing, on a real dashboard over the in-process sign-in app (OPT-5, decision D82): the
Response agent's pick of watch closer, a wait or escalation runs at once, with no grant and no request; the operator
may choose one instead of a waiting request; a person ends a watch closer or a wait, or clears an escalation, from the
page, the terminal or the hub; and a gather of evidence widens the next analysis's window."""

from __future__ import annotations

from dashboard import tick
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture
from product.detection import rules


def observing(s):
    return s.browser.get("/api/overview").json()["watch"]["observing"]


def test_the_response_agent_s_pick_of_watch_closer_runs_at_once_and_closes_the_incident(s):
    tick(s.browser, s.app)
    s.choice.update(action="watch_closer", target="", duration_seconds=600)
    s.system.failures(ATTACKER, 6)
    try:
        overview = analyze(s)
        assert s.app.state.dashboard.response_state["approval_request"] is None  # nothing waits for approval
        closer = observing(s)["closer"]
        assert closer["percent"] == 50 and ATTACKER in closer["subjects"]
        assert s.app.state.watch.scan_seconds == 2
        incidents = s.browser.get("/api/incidents").json()
        assert incidents["open"] is None and incidents["incidents"][0]["outcome"] == "watching"
        steps = s.browser.get(f"/api/incidents/{incidents['incidents'][0]['incident_id']}").json()
        assert any(item["kind"] == "watching_closer" and item["role"] == "response" for item in steps["timeline"])
        assert not overview["system"]["last_scan"].get("applied")  # nothing changed in the system
        ended = s.browser.post("/api/observe", json={"end": "end_closer"})
        assert ended.status_code == 200 and ended.json()["observing"]["closer"] is None
        assert s.browser.post("/api/observe", json={"end": "end_closer"}).status_code == 409
    finally:
        rules.closer_end()


def test_an_escalation_stops_proposing_until_a_person_clears_it(s):
    tick(s.browser, s.app)
    s.choice.update(action="escalate", target="")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    escalated = observing(s)["escalated"]
    assert len(escalated) == 1 and ATTACKER in escalated[0]["subjects"]
    calls = list(s.calls)
    s.system.failures(ATTACKER, 6)  # more of the same: held for the person, no analysis
    analyze(s)
    assert s.calls == calls  # no analysis, no model call
    watch = s.app.state.watch
    watch._flag("sgn-later")  # any flag while the escalated incident is open waits for the person
    assert watch._escalation_hold() is True and watch.pending == []
    assert observing(s)["escalated"][0]["held"] == 1
    bad = s.browser.post("/api/observe", json={"end": "clear_escalation", "extra": 1})
    assert bad.status_code == 400
    cleared = s.browser.post("/api/observe", json={"end": "clear_escalation"})
    assert cleared.status_code == 200 and cleared.json()["observing"]["escalated"] == []


def test_the_operator_may_choose_an_observe_option_instead_of_a_waiting_request(s):
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    proposal = s.browser.get("/api/response").json()["proposal"]
    assert proposal["approval_required"] is True
    chosen = s.browser.post("/api/response/choose", json={"proposal_id": proposal["proposal_id"],
                                                          "action": "wait_for_evidence", "target": ""})
    assert chosen.status_code == 200 and chosen.json()["operator_choice"] == "observe"
    assert observing(s)["wait"] is not None
    again = s.browser.post("/api/response/choose", json={"proposal_id": proposal["proposal_id"],
                                                         "action": "escalate", "target": ""})
    assert again.status_code == 409  # one choice per proposal
    ended = s.browser.post("/api/observe", json={"end": "end_wait"})
    assert ended.status_code == 200 and s.app.state.watch.pending[-1]["id"].startswith("wait-")


def test_a_gather_of_evidence_widens_the_next_analysis_s_window(s):
    dashboard = s.app.state.dashboard
    usual = s.app.state.watch.settings.window_minutes
    tick(s.browser, s.app)
    s.choice.update(action="gather_evidence", target="")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    assert s.app.state.watch.observing["gathered"]
    assert any(item["id"].startswith("gather-") for item in s.app.state.watch.pending)
    assert dashboard.observe_window(usual) == min(60, usual * 2) and dashboard.observe_gather == 2
    assert "gather_evidence" in dashboard.observe_unavailable()
