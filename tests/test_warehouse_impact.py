"""Mission impact and simulation for the six alternatives: pure, bounded, honest (C4c)."""

import ast
import json
from copy import deepcopy
from pathlib import Path

import pytest

import warehouse_actions as actions
from reference_store import ReferenceStore
from warehouse_impact import analyze_mission_impact, simulate_response

REPO = Path(__file__).resolve().parents[1]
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
    tree = ast.parse((REPO / "warehouse_impact.py").read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported == {"__future__", "copy", "typing", "warehouse_actions"}
    json.dumps(analyze_mission_impact("isolate_workstation", given, DEPENDENCIES))
