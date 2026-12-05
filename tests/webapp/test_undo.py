"""Undo what is in effect (Z4, D47), on the in-process sign-in app, portal and warehouse connector.

Each lasting control's undo is offered, Bounded Response's own newest first, and proposed by itself once,
one at a time; one that a later control or the mission needs waits for that, at the proposal and again
before the write. A targeted control applied outside is offered target by target, and a temporary one
may be lifted early, only when a person asks. Every undo still needs an exact approval.
"""

from __future__ import annotations

import json
import time

import pytest

from bounded_agent import terminal
from bounded_agent.ask import Asker
from dashboard import log, tick
from integrations.warehouse.connector import WarehouseConnector
from integrations.warehouse.executor import needed_by as warehouse_needed_by
from portal_dashboard import p  # noqa: F401 - a fixture
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from signin_system import CONTROL_TOKEN
from terminal_agent import agent_for

SURE = Asker({}, interactive=False, assume_yes=True)


def outside(system, action, target, operation, **fields):
    """A control applied outside Bounded Response, with the control token."""
    body = {"operation_id": operation, "target": target, "run_id": system.contract.run_id, **fields}
    reply = system.contract.handle("POST", f"/controls/{action}", {"Authorization": f"Bearer {CONTROL_TOKEN}"},
                                   json.dumps(body).encode())
    assert reply[0] == 200, reply[1]


def candidates(s):
    return s.browser.get("/api/rollback").json()["candidates"]


def disable(s, account, client):
    """Bounded Response disables an account, with an approval."""
    tick(s.browser, s.app)
    s.choice.clear()
    s.choice.update(action="disable_account", target=account)
    s.system.failures(client, 6, user=account)
    analyze(s)
    made = s.browser.get("/api/response").json()["proposal"]
    assert (made["action"], made["target"]) == ("disable_account", account), made["reason"]
    said = []
    assert terminal.approve(made["action_id"], SURE, said.append, found=[agent_for(s)],
                            sleep=lambda seconds: time.sleep(0.02)) == 0, said
    tick(s.browser, s.app)
    return made["action_id"]


def undo(s, row_or_key):
    """Ask for one candidate's undo, and approve it exactly."""
    reply = s.browser.post("/api/rollback/request", json={k: row_or_key[k] for k in ("key", "action", "target")})
    assert reply.status_code == 200, reply.text
    made = reply.json()["proposal"]
    reply = s.browser.post("/api/rollback/review", json={
        **{k: made[k] for k in ("rollback_id", "action", "target")}, "choice": "approve"})
    assert reply.status_code == 202, reply.text
    s.browser.portal.call(lambda: s.app.state.rollback_task)
    state = s.browser.get("/api/rollback").json()
    tick(s.browser, s.app)
    return state


def quiet(s):
    """The quiet period passes, with a scan."""
    watch = s.app.state.watch
    watch.quiet_since = watch.clock() - watch.undo_quiet
    tick(s.browser, s.app)


def test_each_lasting_control_is_offered_newest_first_and_any_can_be_undone(s):
    disable(s, "dana", "198.51.100.8")
    disable(s, "bob", "198.51.100.9")
    rows = candidates(s)
    assert [(row["reverses"], row["target"], row["origin"], row["needed_by"]) for row in rows
            if row["reverses"] == "disable_account"] == [("disable_account", "bob", "agent", []),
                                                         ("disable_account", "dana", "agent", [])]
    assert s.browser.get("/api/overview").json()["system"]["last_scan"]["outside"] == []  # both are ours
    older = next(row for row in rows if row["target"] == "dana")
    assert undo(s, older)["status"] == "restored"  # the older one, while the newer stays
    assert s.system.disabled == {"bob"}
    assert [row["target"] for row in candidates(s) if row["auto"]] == ["bob"]
    assert s.app.state.dashboard.agent_controls["disable_account"]["targets"].keys() == {"bob"}


def test_each_is_proposed_by_itself_once_one_at_a_time(s):
    disable(s, "dana", "198.51.100.8")
    disable(s, "bob", "198.51.100.9")
    quiet(s)
    first = s.browser.get("/api/rollback").json()["proposal"]
    assert first["target"] == "bob" and first["proposed_by"] == "agent"
    quiet(s)
    assert s.browser.get("/api/rollback").json()["proposal"]["rollback_id"] == first["rollback_id"]  # one at a time
    s.browser.post("/api/rollback/review", json={**{k: first[k] for k in ("rollback_id", "action", "target")},
                                                 "choice": "reject"})
    tick(s.browser, s.app)
    assert s.browser.get("/api/rollback").json()["proposal"] is None  # the next quiet period first
    quiet(s)
    second = s.browser.get("/api/rollback").json()["proposal"]
    assert second["target"] == "dana"
    s.browser.post("/api/rollback/review", json={**{k: second[k] for k in ("rollback_id", "action", "target")},
                                                 "choice": "reject"})
    quiet(s)
    quiet(s)
    assert s.browser.get("/api/rollback").json()["proposal"] is None  # each once
    assert s.system.disabled == {"dana", "bob"} and len(candidates(s)) == 2  # and any can still be asked for


def test_a_targeted_control_applied_outside_is_undone_from_the_target_it_names(s):
    tick(s.browser, s.app)
    outside(s.system, "disable_account", "alice", "OP-00000000EE01", parameters={})
    outside(s.system, "disable_account", "bob", "OP-00000000EE02", parameters={})
    tick(s.browser, s.app)
    rows = candidates(s)
    assert {(row["target"], row["origin"], row["auto"]) for row in rows} == {("alice", "outside", True),
                                                                            ("bob", "outside", True)}
    assert len({row["key"] for row in rows}) == 2 and all(row["proposal_id"] is None for row in rows)
    assert undo(s, next(row for row in rows if row["target"] == "alice"))["status"] == "restored"
    assert s.system.disabled == {"bob"}
    quiet(s)  # and Bounded Response proposes the other one itself
    proposed = s.browser.get("/api/rollback").json()["proposal"]
    assert (proposed["target"], proposed["origin"], proposed["proposed_by"]) == ("bob", "outside", "agent")


def test_our_own_and_an_outside_control_of_the_same_action_are_told_apart(s):
    disable(s, "dana", "198.51.100.8")
    outside(s.system, "disable_account", "alice", "OP-00000000EE01", parameters={})
    tick(s.browser, s.app)
    assert [(row["target"], row["origin"]) for row in candidates(s)] == [("dana", "agent"), ("alice", "outside")]


def test_a_control_someone_else_changed_since_is_theirs(s):
    action_id = disable(s, "dana", "198.51.100.8")
    outside(s.system, "enable_account", "dana", "OP-00000000EE01")
    outside(s.system, "disable_account", "dana", "OP-00000000EE02", parameters={})
    tick(s.browser, s.app)
    (row,) = candidates(s)
    assert row["origin"] == "outside" and row["proposal_id"] is None
    said = []
    assert terminal.undo(action_id, said.append, found=[agent_for(s)]) == 1  # it is no longer that action's


def test_a_temporary_control_is_lifted_early_only_when_asked(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    assert s.system.limits == {ATTACKER: 3}
    tick(s.browser, s.app)
    (row,) = candidates(s)
    assert (row["reverses"], row["target"], row["auto"]) == ("rate_limit_logins", ATTACKER, False) and row["ends_at"]
    s.app.state.dashboard.follow_ups.clear()
    quiet(s)
    quiet(s)
    assert s.browser.get("/api/rollback").json()["proposal"] is None and s.system.limits == {ATTACKER: 3}
    assert undo(s, row)["status"] == "restored" and s.system.limits == {}
    assert candidates(s) == []


def test_a_temporary_control_applied_outside_can_be_lifted_too(s):
    tick(s.browser, s.app)
    outside(s.system, "rate_limit_logins", "203.0.113.5", "OP-00000000EE01", parameters={"per_minute": 2},
            duration_seconds=600)
    tick(s.browser, s.app)
    (row,) = candidates(s)
    assert (row["origin"], row["auto"], row["target"]) == ("outside", False, "203.0.113.5")
    assert undo(s, row)["status"] == "restored" and s.system.limits == {}


def test_it_survives_a_restart(s):
    disable(s, "dana", "198.51.100.8")
    disable(s, "bob", "198.51.100.9")
    controls, executions = s.app.state.store.load_controls()
    assert controls["disable_account"]["targets"].keys() == {"dana", "bob"} and len(executions) == 2
    dashboard = s.app.state.dashboard
    dashboard.agent_controls.clear()
    dashboard.executions.clear()
    dashboard.restore_controls()
    tick(s.browser, s.app)
    assert [row["target"] for row in candidates(s)] == ["bob", "dana"]
    assert s.browser.get("/api/overview").json()["system"]["last_scan"]["outside"] == []


# ----- what a later control or the mission needs -----

def portal_controls(p, *names):
    """The portal's controls in effect, oldest first, each with its own event's number."""
    changed = {name: f"prt-{number:06d}" for number, name in enumerate(names, 10)}
    return {"controls": {name: True for name in names}, "services": {}, "healthy": True}, changed


@pytest.mark.parametrize("applied,action,needed", [
    (("restrict_helper_flow", "block_partner_destination"), "restrict_helper_flow", ["block_partner_destination"]),
    (("restrict_helper_flow", "block_partner_destination"), "block_partner_destination", []),
    (("block_partner_destination", "restrict_helper_flow"), "block_partner_destination", []),  # the later one is narrower
    (("block_partner_destination", "restrict_helper_flow"), "restrict_helper_flow", []),       # the broad one came first
    (("restrict_helper_flow", "revoke_reporting_key"), "restrict_helper_flow", []),            # nothing in common
])
def test_a_later_control_that_stops_all_of_it_comes_first(p, applied, action, needed):
    state, changed = portal_controls(p, *applied)
    assert p.env.connector.needed_by(action, state, changed) == needed


def test_the_mission_can_need_a_control(p):
    connector = p.env.connector
    mission = connector.model.mission
    try:
        connector.model.mission = lambda state: state["controls"].get("set_read_only") is True
        state, changed = portal_controls(p, "set_read_only")
        assert connector.needed_by("set_read_only", state, changed) == ["mission"]
    finally:
        connector.model.mission = mission


def test_an_undo_a_later_control_needs_is_refused_at_the_proposal_and_before_the_write(p):
    """An older restriction under a later block of its whole destination."""
    from portal_fixture import apply_outside
    tick(p.browser, p.app)
    apply_outside(p.env, "restrict_helper_flow", "sync-worker/share-helper>partner.example.test", "OP-0000000000A1")
    apply_outside(p.env, "block_partner_destination", "partner.example.test", "OP-0000000000A2")
    tick(p.browser, p.app)
    rows = {row["reverses"]: row for row in candidates(p)}
    assert rows["restrict_helper_flow"]["needed_by"] == ["block_partner_destination"]
    reply = p.browser.post("/api/rollback/request", json={
        k: rows["restrict_helper_flow"][k] for k in ("key", "action", "target")})
    assert reply.status_code == 409 and "undo that first" in reply.json()["error"]
    executor = p.env.connector.executor(p.app.state.grants, None)
    refusal = p.browser.portal.call(executor.check_rollback, {
        "run_id": p.app.state.watch.scanner.run_id, "action": "allow_helper_flow", "reverses": "restrict_helper_flow",
        "target": rows["restrict_helper_flow"]["target"], "control_event_id": rows["restrict_helper_flow"]["key"]})
    assert refusal == "denied_needed_by_later"
    quiet(p)  # the flags are analyzed first
    quiet(p)  # by itself, Bounded Response proposes the block's undo, never the one that must wait
    assert p.browser.get("/api/rollback").json()["proposal"]["reverses"] == "block_partner_destination"


@pytest.mark.parametrize("applied,action,needed", [
    ({"activate_backup": 5, "isolate_workstation": 9}, "activate_backup", ["isolate_workstation"]),
    ({"activate_backup": 5, "isolate_workstation": 9}, "isolate_workstation", []),
    ({"restrict_network_flow": 5, "block_one_destination": 9}, "restrict_network_flow", ["block_one_destination"]),
    ({"block_one_destination": 5, "restrict_network_flow": 9}, "block_one_destination", []),
    ({"restrict_network_flow": 5, "activate_backup": 9}, "restrict_network_flow", []),
])
def test_the_warehouses_rules(applied, action, needed):
    assert warehouse_needed_by(action, applied) == needed


def test_the_warehouse_offers_each_of_its_own_controls():
    records = [{"action": "activate_backup", "reversal": "restore_primary", "target": "order-intake", "run_id": "r",
                "proposal_id": "DEC-1", "control_event_id": "evt-000005"},
               {"action": "isolate_workstation", "reversal": "reconnect_workstation", "target": "workstation-07",
                "run_id": "r", "proposal_id": "DEC-2", "control_event_id": "evt-000009"}]
    found = WarehouseConnector().restore_candidates({"run_id": "r", "outside_events": {}}, records)
    assert [(row["reverses"], row["needed_by"]) for row in found] == [
        ("isolate_workstation", []), ("activate_backup", ["isolate_workstation"])]


def test_the_log_says_nothing_is_lifted_without_an_answer(s):
    disable(s, "dana", "198.51.100.8")
    quiet(s)
    assert any("proposes its undo, for your approval" in line for line in log(s.browser, "agent"))
    assert s.system.disabled == {"dana"}


def test_activity_flagged_while_an_undo_waits_is_an_incident_of_its_own_and_the_undo_stays_offered(s):
    """FIX-16: found in the demo's first rehearsal, activity flagged while an undo waited joined that undo's incident
    and took its title, and the undo was withdrawn when the new control ran. Now the activity opens an incident of its
    own, the undo's stays open beside it, and the undo stays offered: the new control holds another target."""
    incidents = s.app.state.incidents
    disable(s, "dana", "198.51.100.8")
    incidents.close("contained", "closed by the test: the follow-up found it contained")
    quiet(s)
    first = s.browser.get("/api/rollback").json()["proposal"]
    restore = first["incident_id"]
    assert first["target"] == "dana" and incidents.get(restore)["kind"] == "restore"
    assert incidents.get(restore)["title"].startswith("Restore the system")
    disable(s, "bob", "198.51.100.9")  # new activity, analyzed and approved while the undo waits
    activity = incidents.current
    assert activity["incident_id"] != restore and activity["title"].startswith("Flagged")
    assert restore in incidents.side and incidents.get(restore)["status"] == "open"
    assert incidents.get(restore)["title"].startswith("Restore the system")  # its own title kept
    assert not any(entry["kind"] == "flagged" for entry in incidents.get(restore)["timeline"])
    state = s.browser.get("/api/rollback").json()
    assert state["status"] == "proposed" and state["proposal"]["rollback_id"] == first["rollback_id"]  # still offered
    assert not any("withdrawn" in line for line in log(s.browser, "info"))
    assert s.browser.get("/api/incidents").json()["beside"] == [restore]
    reply = s.browser.post("/api/rollback/review", json={**{k: first[k] for k in ("rollback_id", "action", "target")},
                                                         "choice": "approve"})
    assert reply.status_code == 202, reply.text
    s.browser.portal.call(lambda: s.app.state.rollback_task)
    record = incidents.get(restore)  # answered on its own incident, which closes as restored
    assert record["status"] == "closed" and record["outcome"] == "restored"
    assert [entry["kind"] for entry in record["timeline"]][-3:] == ["undo_approved", "restored", "closed"]
    assert incidents.current["incident_id"] == activity["incident_id"]  # the activity's stays as it was
    assert s.system.disabled == {"bob"}


def test_an_undo_of_the_new_controls_target_or_a_repair_is_withdrawn_when_it_runs(s):
    dashboard = s.app.state.dashboard
    control = {"action": "disable_account", "target": "dana"}
    assert dashboard.keeps_undo({"kind": "rollback", "target": "bob"}, control)
    assert not dashboard.keeps_undo({"kind": "rollback", "target": "dana"}, control)
    assert not dashboard.keeps_undo({"kind": "repair", "target": "web"}, control)
