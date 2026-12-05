"""The decision history's wiring (section U), over the in-process sign-in app with fake replies.

Every decision has a record from before it is judged, and each later step settles it: the answer and its
reason, the outcome, the follow-up's finding, an undo, and whether the same activity came back.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from dashboard import exact, log, tick
from fakes import FakeModel, final_report, settings
from product import decision_history
from product.investigation import InvestigationRunner
from signin_dashboard import ATTACKER, analyze, follow_investigation
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for, waiting_disable
from bounded_agent import terminal
from bounded_agent.ask import Asker
from webapp import deps

SURE = Asker({}, interactive=False, assume_yes=True)


def decisions(s):
    return s.app.state.store.decisions()


def proposed(s):
    return s.browser.get("/api/response").json()["proposal"]


def limited(s):
    """An automatic rate limit on the attacker, verified; its decision's record."""
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    assert s.system.limits == {ATTACKER: 3}
    return decisions(s)[0]


def lift(s, **fields):
    """Ask for the undo of the limit in effect and approve it."""
    tick(s.browser, s.app)
    row = next(item for item in s.browser.get("/api/rollback").json()["candidates"] if item["kind"] == "rollback")
    reply = s.browser.post("/api/rollback/request", json={**{k: row[k] for k in ("key", "action", "target")}, **fields})
    assert reply.status_code == 200, reply.text
    return approve_undo(s)


def approve_undo(s):
    made = s.browser.get("/api/rollback").json()["proposal"]
    reply = s.browser.post("/api/rollback/review", json={
        **{k: made[k] for k in ("rollback_id", "action", "target")}, "choice": "approve"})
    assert reply.status_code == 202, reply.text
    s.browser.portal.call(lambda: s.app.state.rollback_task)
    assert s.browser.get("/api/rollback").json()["status"] == "restored"
    return made


# ----- U1: the record -----

def test_an_automatic_actions_record_has_its_evidence_checks_answer_and_outcome(s):
    item = limited(s)
    response = s.browser.get("/api/response").json()
    assert item["decision_id"] == response["proposal"]["proposal_id"] and item["system"] == "contract/signin"
    assert item["action"] == "rate_limit_logins" and item["target"] == ATTACKER and item["acts_on"] == [{"client": ATTACKER}]
    assert item["flags"] and item["evidence_digest"] == response["proposal"]["evidence_digest"]
    assert {entry["action"] for entry in item["options"]} >= {"rate_limit_logins", "disable_account"}
    assert item["gate"]["outcome"] == "automatic" and item["automatic"] == {"authorized": True, "reason": None, "failed": []}
    assert item["answer"]["choice"] == "automatic" and item["answer"]["by"] == "policy" and item["selected_by"] == "model"
    assert item["outcome"]["status"] == "verified" and item["outcome"]["ends_at"] and item["state"] == "applied"
    assert item["caution"] is None and item["incident_id"] == s.app.state.incidents.list()[0]["incident_id"]


def test_its_capture_is_kept_and_holds_what_the_digest_binds(s):
    item = limited(s)
    kept = s.app.state.store.capture(item["decision_id"])
    assert kept["digest"] == item["evidence_digest"] and kept["capture"]["mode"] == "contract"
    assert kept["capture"]["data"]["events"] and "token" not in json.dumps(kept["capture"]).lower()


def test_a_rejection_is_recorded_with_who_where_and_why_and_counts(s):
    waiting_disable(s)
    item = decisions(s)[0]
    assert item["state"] == "approval" and item["automatic"]["authorized"] is False and item["automatic"]["failed"]
    reply = s.browser.post("/api/response/review", json={**exact(proposed(s)), "choice": "reject", "reason": "Not dana."})
    assert reply.status_code == 200
    item = s.app.state.store.decision(item["decision_id"])
    assert item["answer"]["choice"] == "rejected" and item["answer"]["reason"] == "Not dana."
    assert item["answer"]["source"] == "dashboard" and item["caution"]["kind"] == "rejected"


def test_the_option_the_operator_chose_has_its_own_record_and_the_replaced_one_doesnt_count(s):
    waiting_disable(s)
    first = proposed(s)
    reply = s.browser.post("/api/response/choose", json={"proposal_id": first["proposal_id"], "action": "rate_limit_logins",
                                                        "target": ATTACKER})
    assert reply.status_code == 200, reply.text
    newest, replaced = decisions(s)[:2]
    assert newest["selected_by"] == "operator" and newest["replaces"] == first["proposal_id"]
    assert replaced["state"] == "cleared" and replaced["caution"] is None


def test_continued_monitoring_is_a_decision_too(s, monkeypatch):
    async def routine(client, run_id, minutes, progress):
        cited = [client.evidence.data["events"][-1]["event_id"]]
        return await InvestigationRunner(FakeModel(final_report(
            event_ids=cited, reference_ids=["BASE-SIGNIN"], risk_level="routine", response_review=False)), client,
            settings(), progress).run(run_id=run_id, minutes=minutes)
    monkeypatch.setattr(deps, "run_live_investigation", routine)
    tick(s.browser, s.app)
    s.system.failures("203.0.113.40", 1)
    s.browser.post("/api/analysis/start", json={"minutes": 60, "mode": "contract"})
    s.browser.portal.call(lambda: s.app.state.analysis_task)
    item = decisions(s)[0]
    assert item["state"] == "monitoring" and item["action"] == "continue_monitoring" and item["caution"] is None
    assert s.app.state.store.capture(item["decision_id"]) is None  # no model weighed it
    incidents = s.browser.get("/api/incidents").json()["incidents"]
    assert item["incident_id"] == incidents[0]["incident_id"]  # USE-4's live check: its report had no decision


def outcome_of(s, status, result, **state):
    dashboard = s.app.state.dashboard
    made = {**proposed(s), "proposal_id": f"DEC-{status.upper()}{len(decisions(s))}"}
    dashboard.record_decision(made)
    for key, value in state.items():
        setattr(dashboard, key, value)
    dashboard.history_outcome(made, status, result)
    return s.app.state.store.decision(made["proposal_id"])


@pytest.mark.parametrize("status,result,pending,found,counts", [
    ("rolled_back", {"reason": "mission_failed"}, False, "rolled_back", "rolled_back"),
    ("failed", {"reason": "containment_failed"}, False, "failed", "failed"),
    ("failed", {}, False, "unknown", "unknown"),
    ("failed", {"reason": "inconclusive_execution_error"}, False, "unknown", "unknown"),
    ("failed", {}, True, "pending", None),       # an operation left to reconcile: not known yet
    ("denied", {"reason": "denied_grant"}, False, "not_sent", None)])
def test_each_reported_outcome_is_recorded_and_the_bad_ones_count(s, status, result, pending, found, counts):
    waiting_disable(s)
    item = outcome_of(s, status, result, reconcile_pending=pending)
    assert item["outcome"]["status"] == found
    assert (item["caution"] or {}).get("kind") == counts


@pytest.mark.parametrize("verdict,found,counts", [("applied", "applied", None), ("not_applied", "not_sent", None),
                                                  ("not_sent", "not_sent", None), ("unknown", "unknown", "unknown"),
                                                  ("reversed", "rolled_back", "rolled_back")])
def test_reconciling_a_left_operation_settles_its_decision(s, verdict, found, counts):
    waiting_disable(s)
    item = outcome_of(s, "failed", {}, reconcile_pending=True)
    s.app.state.dashboard.history_reconciled({"kind": "control", "subject_id": item["decision_id"]}, verdict)
    item = s.app.state.store.decision(item["decision_id"])
    assert item["outcome"]["status"] == found and (item["caution"] or {}).get("kind") == counts


def test_an_early_undo_by_the_operator_counts_and_one_while_disabling_doesnt(s):
    item = limited(s)
    lift(s, cleanup=True)
    item = s.app.state.store.decision(item["decision_id"])
    assert item["undo"]["cleanup"] is True and item["undo"]["status"] == "restored" and item["caution"] is None


def test_an_early_undo_by_the_operator_counts(s):
    item = limited(s)
    lift(s)
    item = s.app.state.store.decision(item["decision_id"])
    assert item["undo"]["early"] is True and item["undo"]["asked_by"] == "operator"
    assert item["caution"]["kind"] == "operator_undo"
    assert s.browser.post("/api/rollback/request", json={"key": "x", "action": "y", "target": "z", "cleanup": "yes"}
                          ).status_code == 400


def test_an_undo_bounded_response_proposed_itself_doesnt_count(s):
    action_id = waiting_disable(s)
    assert terminal.approve(action_id, SURE, lambda line: None, found=[agent_for(s)],
                            sleep=lambda seconds: None) == 0
    tick(s.browser, s.app)
    watch = s.app.state.watch
    watch.quiet_since = watch.clock() - watch.undo_quiet
    tick(s.browser, s.app)
    approve_undo(s)
    item = next(entry for entry in decisions(s) if entry["action"] == "disable_account")
    assert item["undo"]["asked_by"] == "bounded_response" and item["caution"] is None


def test_an_undo_for_a_side_effect_counts(s):
    item = limited(s)
    s.app.state.store.settle_decision(item["decision_id"], {"follow_up": {"finding": "side_effect"}})
    s.app.state.dashboard.history_undo_approved({
        "rollback_id": "RBK-1", "source_proposal_id": item["decision_id"], "proposed_by": "agent",
        "control_event_id": "x"}, "dashboard")
    assert s.app.state.store.decision(item["decision_id"])["caution"]["kind"] == "side_effect"


def test_a_follow_up_that_still_flags_the_target_says_the_activity_came_back(s, monkeypatch):
    clock = [s.app.state.watch.clock()]
    s.app.state.watch.clock = lambda: clock[0]
    item = limited(s)
    monkeypatch.setattr(deps, "run_live_investigation", follow_investigation([{"finding": "contained"}], []))
    s.system.tick(61)
    s.system.failures(ATTACKER, 6)
    clock[0] += timedelta(seconds=31)
    tick(s.browser, s.app)
    item = s.app.state.store.decision(item["decision_id"])
    assert item["follow_up"]["finding"] == "continuing" and item["came_back"]["seen_by"] == "follow_up"
    assert "the activity came back" in decision_history.outcome_words(item, datetime.now(timezone.utc))


def test_recording_fails_closed_and_says_so(s, monkeypatch):
    monkeypatch.setattr(s.app.state.store, "save_decision", lambda record: False)
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    assert "nothing runs automatically until this instance is restarted" in " ".join(log(s.browser, "warn"))
    assert s.browser.get("/api/overview").json()["history"]["available"] is False


def test_a_decision_judged_again_keeps_its_one_record(s):
    waiting_disable(s)
    dashboard, before = s.app.state.dashboard, len(decisions(s))
    assert dashboard.record_decision(proposed(s)) is True
    assert len(decisions(s)) == before and dashboard.history_problem is None


def test_a_bad_outcome_with_no_record_to_keep_it_fails_closed(s):
    dashboard = s.app.state.dashboard
    dashboard.history_reconciled({"kind": "control", "subject_id": "DEC-GONE"}, "unknown")
    assert dashboard.history_problem == "the outcome of DEC-GONE"
    assert dashboard.history_check({"action": "x"}, None)["recorded"] is False


def test_the_list_and_one_decision_need_the_token_and_are_bounded(s):
    item = limited(s)
    listed = s.browser.get("/api/history").json()
    assert listed["status"] == "ok" and listed["total"] == 1 and listed["more"] is False
    (row,) = listed["decisions"]
    assert row["decision_id"] == item["decision_id"] and row["result"] == "ran automatically, verified"
    detail = s.browser.get(f"/api/history/{item['decision_id']}").json()
    assert detail["has_capture"] is True and detail["came_back"] == "pending" and detail["options"]
    assert s.browser.get("/api/history?action=disable_account").json()["decisions"] == []
    assert s.browser.get(f"/api/history?before={item['decision_id']}").json()["decisions"] == []
    assert s.browser.get("/api/history/DEC-NONE").status_code == 404
    assert s.browser.get("/api/history?limit=51").status_code == 400
    assert s.browser.get("/api/history?limit=x").status_code == 400
    del s.browser.headers["X-Dashboard-Token"]
    assert s.browser.get("/api/history").status_code == 403
    assert s.browser.get(f"/api/history/{item['decision_id']}").status_code == 403
