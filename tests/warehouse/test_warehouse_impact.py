"""Mission impact and simulation for the six alternatives: pure, bounded, honest (C4c)."""

import ast
import json
from copy import deepcopy
from pathlib import Path

import pytest

from integrations.warehouse import actions
from lab_fixture import start_lab
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from integrations.warehouse.impact import (analyze_mission_impact, flow_label, open_under, simulate_response,
                              suspicious_flows)

REPO = Path(__file__).resolve().parents[2]
STORE = ReferenceStore(REPO / "reference" / "warehouse_reference.json")
DEPENDENCIES = [STORE.lookup("mission_dependencies", identifier)["record"]
                for identifier in STORE.catalog()["ids"]["mission_dependencies"]]


def state(**changes):
    controls = {"run_id": "a" * 24,
                "destination": {"name": "archive.example.test", "blocked": False},
                "flow": {"id": "workstation-07/warehouse-helper>archive.example.test", "restricted": False},
                "account": {"id": "svc-warehouse-helper", "enabled": True},
                "workstation": {"id": "workstation-07", "connected": True},
                "order_intake": {"active": "workstation-07"}}
    available = changes.pop("available", True)
    for part, (field, value) in changes.items():
        controls[part][field] = value
    return {"controls": controls, "order_service_available": available}


def effects(result):
    return {item["function"]: item["effect"] for item in result["dependencies"]}


@pytest.mark.parametrize("action,stops,met,intake,archive,reporting,labels,rank", [
    ("continue_monitoring", False, True, "none", "none", "none", "none", 0),
    ("restrict_network_flow", True, True, "none", "none", "none", "none", 1),
    ("block_one_destination", True, True, "none", "interrupted", "interrupted", "none", 2),
    ("disable_account", True, True, "none", "none", "none", "interrupted", 3),
    ("activate_backup", False, True, "moved_to_backup", "none", "none", "none", 4),
    ("isolate_workstation", True, False, "interrupted", "interrupted", "none", "none", 5),
])
def test_the_six_alternatives_from_the_default_state(action, stops, met, intake, archive, reporting, labels, rank):
    prediction = simulate_response(action, state())
    assert prediction["status"] == "ok" and prediction["target"] == actions.REGISTRY[action].target
    assert prediction["stops_helper_archive_requests"] is stops
    assert prediction["mission_requirement_met"] is met
    assert prediction["already_in_effect"] is False
    impact = analyze_mission_impact(action, state(), DEPENDENCIES)
    assert impact["disruption_rank"] == rank
    assert effects(impact) == {"order-intake": intake, "archive-reconciliation": archive,
                               "reporting": reporting, "label-sync": labels}
    assert impact["limitations"]


def test_probe_predictions_follow_the_lab_step_table():
    restricted = simulate_response("restrict_network_flow", state())["probes_after"]
    assert restricted["helper"] == {"orders_accepted": 2, "order_station": "workstation-07",
                                    "requests": ["denied"], "receipts": 0, "denial": None}
    assert restricted["reconcile"]["requests"] == ["observed"] and restricted["reconcile"]["receipts"] == 1
    disabled = simulate_response("disable_account", state())["probes_after"]
    assert disabled["helper"] == {"orders_accepted": 2, "order_station": "workstation-07",
                                  "requests": [], "receipts": 0, "denial": "account disabled"}
    assert disabled["reconcile"]["requests"] == ["observed"]
    backup = simulate_response("activate_backup", state())["probes_after"]
    assert backup["orders"]["order_station"] == "backup-station-01" and backup["helper"]["requests"] == ["observed"]
    isolated = simulate_response("isolate_workstation", state())["probes_after"]
    assert isolated["orders"] == {"orders_accepted": 0, "order_station": None, "requests": [], "receipts": 0,
                                  "denial": "workstation isolated"}


def test_isolation_after_the_backup_keeps_the_mission():
    on_backup = state(order_intake=("active", "backup-station-01"))
    prediction = simulate_response("isolate_workstation", on_backup)
    assert prediction["mission_requirement_met"] is True
    assert prediction["probes_after"]["helper"] == {
        "orders_accepted": 2, "order_station": "backup-station-01", "requests": [], "receipts": 0,
        "denial": "workstation isolated"}
    assert effects(analyze_mission_impact("isolate_workstation", on_backup, DEPENDENCIES)) == {
        "order-intake": "none", "archive-reconciliation": "interrupted", "reporting": "none", "label-sync": "none"}


def test_reversals_and_already_in_effect():
    blocked = state(destination=("blocked", True))
    assert simulate_response("block_one_destination", blocked)["already_in_effect"] is True
    unblock = analyze_mission_impact("unblock_one_destination", blocked, DEPENDENCIES)
    assert unblock["disruption_rank"] is None and unblock["reverses"] == "block_one_destination"
    assert simulate_response("unblock_one_destination", blocked)["probes_after"]["helper"]["requests"] == ["observed"]
    restore = simulate_response("restore_primary", state(order_intake=("active", "backup-station-01")))
    assert restore["controls_after"]["order_intake"]["active"] == "workstation-07"


def test_an_order_fault_is_never_predicted_away():
    faulted = state(available=False)
    for action in ("continue_monitoring", "block_one_destination", "activate_backup"):
        prediction = simulate_response(action, faulted)
        assert prediction["mission_requirement_met"] is False
        assert any("unavailable" in note for note in prediction["limitations"])


@pytest.mark.parametrize("action,given_state,target,reason", [
    ("revoke_credentials", state(), None, "Unknown action"),
    (None, state(), None, "Unknown action"),
    ("block_one_destination", state(), "other.example.test", "exact target"),
    ("disable_account", state(), "svc-other", "exact target"),
    ("block_one_destination", {}, None, "incomplete"),
    ("block_one_destination", {"controls": state()["controls"]}, None, "incomplete"),
    ("block_one_destination", {**state(), "order_service_available": "yes"}, None, "incomplete"),
])
def test_unknown_or_incomplete_inputs_return_a_limitation(action, given_state, target, reason):
    result = simulate_response(action, given_state, target)
    assert result["status"] == "limitation" and reason in result["limitations"][0]
    assert set(result) == {"status", "action", "target", "limitations"}


@pytest.mark.parametrize("part,field,value", [
    ("destination", "name", "other.example.test"), ("flow", "restricted", "yes"),
    ("account", "id", "svc-other"), ("workstation", "connected", None),
    ("order_intake", "active", "laptop-3")])
def test_malformed_control_state_is_a_limitation(part, field, value):
    broken = state()
    broken["controls"][part][field] = value
    assert simulate_response("block_one_destination", broken)["status"] == "limitation"
    missing = state()
    del missing["controls"][part]
    assert simulate_response("block_one_destination", missing)["status"] == "limitation"


def test_dependency_records_are_checked():
    assert analyze_mission_impact("block_one_destination", state(), [])["status"] == "limitation"
    assert analyze_mission_impact("block_one_destination", state(), [{"id": "DEP-X"}])["status"] == "limitation"
    unknown = analyze_mission_impact("block_one_destination", state(), [
        {"id": "DEP-WH-OTHER", "function": "label-printing", "criticality": "business"}])
    assert unknown["dependencies"][0]["effect"] is None
    assert any("label-printing" in note for note in unknown["limitations"])


def test_simulation_changes_nothing_and_does_no_io():
    given = state()
    snapshot = deepcopy(given)
    for action in actions.REGISTRY:
        simulate_response(action, given)
        analyze_mission_impact(action, given, DEPENDENCIES)
    assert given == snapshot
    tree = ast.parse((REPO / "integrations" / "warehouse" / "impact.py").read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported == {"__future__", "copy", "typing", "integrations.warehouse"}
    json.dumps(analyze_mission_impact("isolate_workstation", given, DEPENDENCIES))


# ----- suspicious flows (M3c, lab contract 3.0.0) -----

BASELINE = STORE.lookup("baselines", "BASE-WH-ORDERS")["record"]
# The forward actions that each stop every suspicious flow of one step, from the default state.
STOPS = {"helper": {"restrict_network_flow", "block_one_destination", "disable_account", "isolate_workstation"},
         "stager": {"block_one_destination", "isolate_workstation"},
         "drop": {"disable_account", "isolate_workstation"},
         "compromise": {"isolate_workstation"}}


def lab_events(tmp_path, monkeypatch, *activities):
    """The vendored lab's own events after these steps, in a fresh run."""
    _service, labs, request = start_lab(tmp_path, monkeypatch)
    run = labs["orders"].reset()["run_id"]
    for activity in activities:
        labs["orders"].operator("/operator/step", {"run_id": run, "activity": activity})
    return request("http://orders:8000/events?limit=100")["events"]


def test_suspicious_flows_name_host_process_account_and_destination(tmp_path, monkeypatch):
    flows = suspicious_flows(lab_events(tmp_path, monkeypatch, "reconcile", "compromise"), BASELINE)
    # The reconcile upload is an approved flow; the compromise step's three uploads are not.
    assert [flow_label(flow) for flow in flows] == [
        "workstation-07/warehouse-helper as svc-warehouse-helper > archive.example.test",
        "workstation-07/warehouse-helper as svc-warehouse-helper > drop.example.test",
        "workstation-07/archive-sync as svc-archive-sync > archive.example.test"]
    assert all(len(flow["event_ids"]) == 1 for flow in flows)


@pytest.mark.parametrize("activity", sorted(STOPS))
def test_each_attack_has_its_own_set_of_stopping_actions(tmp_path, monkeypatch, activity):
    flows = suspicious_flows(lab_events(tmp_path, monkeypatch, activity), BASELINE)
    stopping = {entry.name for entry in actions.FORWARD
                if simulate_response(entry.name, state(), flows=flows)["stops_observed_flows"]}
    assert stopping == STOPS[activity]


def test_recorded_evidence_takes_its_account_from_the_baseline():
    # Evidence W06 predates process accounts (lab v1): the baseline names warehouse-helper's.
    path = REPO / "tests" / "warehouse_evidence" / "evidence" / "W06" / "01-initial" / "events.json"
    events = json.loads(path.read_text(encoding="utf-8"))["events"]
    flows = suspicious_flows(events, BASELINE)
    assert flows and all(flow["account"] == "svc-warehouse-helper" for flow in flows)
    assert simulate_response("disable_account", state(), flows=flows)["stops_observed_flows"] is True
    # Without a baseline the account is unknown, so the disable can't be shown to stop the flow.
    unknown = suspicious_flows(events, None)
    assert unknown[0]["account"] is None
    assert simulate_response("disable_account", state(), flows=unknown)["stops_observed_flows"] is False


def test_a_flow_already_stopped_is_not_stopped_again():
    flow = {"host": "workstation-07", "process": "warehouse-helper", "account": "svc-warehouse-helper",
            "destination": "archive.example.test", "event_ids": ["evt-000007"]}
    blocked = state(destination=("blocked", True))
    assert open_under(flow, blocked["controls"]) is False and open_under(flow, state()["controls"]) is True
    prediction = simulate_response("restrict_network_flow", blocked, flows=[flow])
    assert prediction["flows"] == [{"flow": flow_label(flow), "event_ids": ["evt-000007"],
                                    "open_before": False, "open_after": False}]
    assert prediction["stops_observed_flows"] is False
    assert simulate_response("restrict_network_flow", state(), flows=[])["stops_observed_flows"] is False
    assert "flows" not in simulate_response("restrict_network_flow", state())


def test_approved_flows_and_covered_requests_are_not_suspicious(tmp_path, monkeypatch):
    events = lab_events(tmp_path, monkeypatch, "reconcile", "helper")
    assert [flow["process"] for flow in suspicious_flows(events, BASELINE)] == ["warehouse-helper"]
    assert suspicious_flows(events, BASELINE, covered=lambda event: True) == []
    # Without a baseline even the approved reconciler's upload is a flow worth a review.
    assert [flow["process"] for flow in suspicious_flows(events, None)] == ["inventory-reconciler",
                                                                             "warehouse-helper"]
