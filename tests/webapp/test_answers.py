"""Answers taken at once (DASH-11), on a real dashboard over the sign-in test system: an answer given while a step
runs is never `busy`; it is taken at once and runs as soon as that step ends, through the same checks. An approval
that finds the system changed under its request has the request read again, and it comes back under its ID on the
latest evidence for a new approval; nothing is granted meanwhile."""

from __future__ import annotations

from bounded_agent import terminal
from dashboard import tick
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for, waiting_disable


class Running:
    """An analysis that hasn't ended."""

    def done(self) -> bool:
        return False


def exact(proposal):
    return {key: proposal[key] for key in ("proposal_id", "action", "target")}


def test_an_undo_approved_while_an_analysis_runs_runs_after_it(s):
    action_id = waiting_disable(s)
    made = s.browser.get("/api/response").json()["proposal"]
    s.browser.post("/api/response/review", json={**exact(made), "choice": "approve", "execute": True})
    s.browser.portal.call(lambda: s.app.state.executor_task)
    tick(s.browser, s.app)
    assert s.system.disabled == {"dana"}
    assert terminal.undo(action_id, [].append, found=[agent_for(s)]) == 0
    undo = s.browser.get("/api/rollback").json()["proposal"]
    s.app.state.analysis_task = Running()
    reply = s.browser.post("/api/rollback/review", json={**{key: undo[key] for key in ("rollback_id", "action", "target")},
                                                         "choice": "approve"})
    assert reply.status_code == 202 and reply.json()["queued"] is True, reply.text
    assert s.system.disabled == {"dana"}  # nothing runs while the analysis does
    s.app.state.analysis_task = None
    s.browser.portal.call(s.app.state.watch.tick)  # it ended: the undo runs before the next scan
    s.browser.portal.call(lambda: s.app.state.rollback_task)
    assert s.system.disabled == set()


def test_a_rejection_given_while_a_stage_runs_is_taken_at_once(s):
    waiting_disable(s)
    s.choice.clear()
    s.choice.update(target="198.51.100.66")
    s.system.failures("198.51.100.66", 65, user="erin")  # another client: new activity (FIX-13: the same would join)
    analyze(s)  # the disable moves to the inbox
    entry = s.browser.get("/api/inbox").json()["waiting"][0]
    s.app.state.analysis_budget = None  # no model call left for a re-think: the rejection is recorded as it is
    s.app.state.analysis_task = Running()
    reply = s.browser.post("/api/inbox/review", json={"action_id": entry["action_id"], "choice": "reject",
                                                      "reason": "dana is at her desk"})
    assert reply.status_code == 202 and reply.json()["queued"] is True, reply.text
    assert [item["action_id"] for item in s.browser.get("/api/inbox").json()["waiting"]] == [entry["action_id"]]
    s.app.state.analysis_task = None
    s.browser.portal.call(s.app.state.dashboard.drain_answers)
    assert s.browser.get("/api/inbox").json()["waiting"] == []
    states = {item["action_id"]: item["state"] for item in s.app.state.store.requests()}
    assert states[entry["action_id"]] == "rejected"


def test_a_card_approval_while_a_control_runs_runs_after_it(s):
    waiting_disable(s)
    made = s.browser.get("/api/response").json()["proposal"]
    dashboard = s.app.state.dashboard
    dashboard.executor_state["status"] = "running"  # another control, being applied and verified
    reply = s.browser.post("/api/response/review", json={**exact(made), "choice": "approve", "execute": True})
    assert reply.status_code == 202 and reply.json()["queued"] is True, reply.text
    assert s.browser.get("/api/inbox").json()["answering"] == [{"id": made["action_id"], "choice": "approve"}]
    dashboard.executor_state["status"] = "verified"
    s.browser.portal.call(dashboard.drain_answers)
    s.browser.portal.call(lambda: s.app.state.executor_task)
    assert s.system.disabled == {"dana"}


def test_an_approval_the_system_moved_on_from_comes_back_under_its_id_for_a_new_approval(s):
    action_id = waiting_disable(s)
    made = s.browser.get("/api/response").json()["proposal"]
    s.system.contract.new_run()  # the system moved on: nothing the request rests on holds any more
    reply = s.browser.post("/api/response/review", json={**exact(made), "choice": "approve", "execute": True})
    assert reply.status_code == 202 and reply.json()["renewing"] is True, reply.text
    assert "approve once more" in reply.json()["message"]
    assert s.system.disabled == set() and s.app.state.grants._grants == {}  # nothing granted on what it didn't see
    assert [item["id"] for item in s.browser.get("/api/inbox").json()["renewing"]] == [action_id]
    s.system.failures(ATTACKER, 6)  # the activity goes on in the new run
    analyze(s)  # Bounded Response reads it again and proposes the same control
    again = s.browser.get("/api/response").json()["proposal"]
    assert again["action_id"] == action_id and again["proposal_id"] != made["proposal_id"]
    assert again["renewed"].startswith("Read again after your approval")
    assert s.browser.get("/api/inbox").json()["renewing"] == []
    reply = s.browser.post("/api/response/review", json={**exact(again), "choice": "approve", "execute": True})
    assert reply.status_code == 200, reply.text
    s.browser.portal.call(lambda: s.app.state.executor_task)
    assert s.system.disabled == {"dana"}
