"""Planning stage, source binding, and decision checks over synthetic records."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from typing import Any

import pytest

from bounded_response.planning import ACTIONS, ResponsePlanner
from bounded_response.workflow import PlanningWorkflow, check_planning_trace, planning_calls


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "response_scenarios.json"


def records(scenario_id: str = "cooling-egress", source: Path = EXAMPLE) -> list[dict[str, Any]]:
    planner = ResponsePlanner(source)
    return [
        planner.get_response_context(scenario_id),
        planner.get_response_policy(scenario_id),
        *(planner.analyze_mission_impact(scenario_id, action) for action in ACTIONS),
        planner.simulate_response(scenario_id),
    ]


def accept_records(data: list[dict[str, Any]], scenario_id: str = "cooling-egress") -> PlanningWorkflow:
    workflow = PlanningWorkflow(scenario_id)
    for (name, arguments), result in zip(workflow.calls, data):
        if not workflow.accept(name, arguments, result):
            break
    return workflow


@pytest.mark.parametrize("scenario_id,status,recommendation", [
    ("cooling-egress", "ok", "block_external_destination"),
    ("cooling-lateral", "no_safe_action", None),
    ("cooling-unknown", "insufficient_evidence", None),
])
def test_all_stages_accept_coherent_planner_outputs_without_changing_source(scenario_id: str, status: str, recommendation: Any) -> None:
    source = EXAMPLE.read_bytes()
    workflow = accept_records(records(scenario_id), scenario_id)
    assert workflow.complete is True
    assert workflow.simulation["status"] == status
    assert workflow.trace_summary()["recommendation"] == recommendation
    assert workflow.trace_summary()["completed_steps"] == workflow.trace_summary()["required_steps"] == 9
    assert workflow.trace_summary()["automatic_action_taken"] is False
    assert EXAMPLE.read_bytes() == source


@pytest.mark.parametrize("scenario_id", [None, True, 1, "", "../example.json", "C:\\scenario.json", "x" * 129])
def test_workflow_rejects_non_bounded_identifiers(scenario_id: Any) -> None:
    with pytest.raises(ValueError, match="bounded identifier"):
        PlanningWorkflow(scenario_id)


@pytest.mark.parametrize("field,value", [
    ("scenario_id", "cooling-lateral"), ("source_revision", "0" * 64),
    ("asset_id", "other-workstation"), ("snapshot_version", 2),
    ("reference_time", "2026-09-27T20:07:00Z"),
    ("evidence", {"policy_id": "other-policy", "finding_id": "other-finding", "event_ids": ["other-event"], "mission_function_id": "cooling"}),
])
def test_workflow_rejects_changed_snapshot_identity(field: str, value: Any) -> None:
    data = records()
    data[1][field] = value
    workflow = accept_records(data)
    assert workflow.complete is False
    assert workflow.simulation is None
    assert workflow.trace_summary()["recommendation"] is None
    assert workflow.failure_status == ("invalid_evidence" if field == "scenario_id" else "inconsistent_evidence")


@pytest.mark.parametrize("field,value", [
    ("status", ["ok"]), ("simulation_only", "true"), ("historical_replay", 1),
    ("automatic_action_taken", True), ("source_revision", None),
    ("reference_time", "not-a-time"), ("reference_time", "2026-09-27T20:06:00"),
    ("snapshot_version", True), ("snapshot_version", -1), ("asset_id", "../workstation"),
    ("recommendation", "isolate_workstation"), ("human_approval_required", False),
])
def test_invalid_policy_output_cannot_start_workflow(field: str, value: Any) -> None:
    data = records()
    data[0][field] = value
    workflow = accept_records(data)
    assert workflow.failure_status == "invalid_evidence"
    assert workflow.results == []


@pytest.mark.parametrize("change", ["approval", "duplicate-actions", "policy-reference", "age", "event-references"])
def test_policy_semantic_validation(change: str) -> None:
    data = records()
    policy = data[1]["policy"]
    if change == "approval":
        policy["approval_required_actions"] = []
    elif change == "duplicate-actions":
        policy["allowed_actions"].append("continue_monitoring")
    elif change == "policy-reference":
        policy["policy_id"] = "other-policy"
    elif change == "age":
        policy["max_evidence_age_minutes"] = 0
    else:
        data[0]["evidence"]["event_ids"] = ["../event"]
    assert accept_records(data).failure_status == "invalid_evidence"


@pytest.mark.parametrize("change", ["approval", "action", "eligible", "mission", "policy", "duplicate-flow", "flow-count", "connectivity", "destination", "missing-mission"])
def test_conflicting_impact_cannot_reach_simulation(change: str) -> None:
    data = records()
    impact = data[3]  # External blocking.
    candidate = impact["candidate"]
    if change == "approval":
        impact["human_approval_required"] = candidate["human_approval_required"] = False
    elif change == "action":
        candidate["action"] = "isolate_workstation"
    elif change == "eligible":
        candidate["eligible"] = False
    elif change == "mission":
        candidate["mission_safe"] = False
    elif change == "policy":
        candidate["policy_eligible"] = False
    elif change == "duplicate-flow":
        candidate["predicted_removed_flow_ids"] = candidate["predicted_remaining_flow_ids"][:1]
    elif change == "flow-count":
        candidate["predicted_remaining_flow_ids"] = [f"flow-{index}" for index in range(101)]
    elif change == "connectivity":
        data[2]["candidate"]["predicted_removed_flow_ids"] = ["invented-flow"]
    elif change == "destination":
        candidate["target_destination_ip"] = None
    else:
        for item in data:
            item["evidence"]["mission_function_id"] = None
    workflow = accept_records(data)
    assert workflow.failure_status == "invalid_evidence"
    assert workflow.simulation is None


@pytest.mark.parametrize("change", ["recommendation", "approval", "candidates", "status", "flow-sets"])
def test_simulation_must_match_impact_results_and_least_disruptive_choice(change: str) -> None:
    data = records()
    simulation = data[-1]
    if change == "recommendation":
        simulation["recommendation"] = "isolate_workstation"
    elif change == "approval":
        simulation["human_approval_required"] = False
    elif change == "candidates":
        simulation["candidates"].reverse()
    elif change == "status":
        simulation["status"] = "no_safe_action"
    else:
        data[3]["candidate"]["predicted_remaining_flow_ids"].append("invented-flow")
        simulation["candidates"][1] = deepcopy(data[3]["candidate"])
    workflow = accept_records(data)
    assert workflow.failure_status == "invalid_evidence"
    assert workflow.trace_summary()["recommendation"] is None


def test_insufficient_evidence_cannot_gain_a_recommendation_from_simulation() -> None:
    data = records("cooling-unknown")
    data[-1]["recommendation"] = "isolate_workstation"
    assert accept_records(data, "cooling-unknown").failure_status == "invalid_evidence"


@pytest.mark.parametrize("result,status", [(None, "invalid_evidence"), ({"status": "tool_error"}, "tool_error")])
def test_malformed_or_failed_tool_output_stops_the_chain(result: Any, status: str) -> None:
    workflow = PlanningWorkflow("cooling-egress")
    assert workflow.accept(*workflow.calls[0], result) is False
    assert workflow.failure_status == status
    assert workflow.accept(*workflow.calls[0], records()[0]) is False


def test_unknown_scenario_or_unavailable_source_stops_before_impact(tmp_path: Path) -> None:
    for planner, scenario_id, status in (
        (ResponsePlanner(EXAMPLE), "unknown-scenario", "not_found"),
        (ResponsePlanner(tmp_path / "missing.json"), "cooling-egress", "unavailable"),
    ):
        workflow = PlanningWorkflow(scenario_id)
        assert workflow.accept(*workflow.calls[0], planner.get_response_context(scenario_id)) is False
        assert workflow.failure_status == status
        assert workflow.trace_summary()["recommendation"] is None


def test_legacy_planning_trace_cannot_finish_without_final_simulation() -> None:
    calls = [{"name": name, "arguments": arguments, "result": result} for (name, arguments), result in zip(planning_calls("cooling-egress"), records())]
    assert check_planning_trace(calls).complete is True
    workflow = check_planning_trace(calls[:-1])
    assert workflow.failure_status == "workflow_incomplete"
    assert workflow.trace_summary()["recommendation"] is None
    assert check_planning_trace([{"name": "get_event"}]) is None


def test_skipped_or_repeated_stage_cannot_complete() -> None:
    data = records()
    workflow = PlanningWorkflow("cooling-egress")
    assert workflow.accept(*workflow.calls[0], data[0]) is True
    assert workflow.accept(*workflow.calls[-1], data[-1]) is False
    assert workflow.failure_status == "workflow_incomplete"
    complete = accept_records(data)
    assert complete.accept(*complete.calls[-1], data[-1]) is False
    assert complete.trace_summary()["recommendation"] is None


def test_monitoring_is_selected_when_no_active_threat_is_declared(tmp_path: Path) -> None:
    document = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    document["scenarios"][0]["finding"].update(active_threat=False, threat_flow_ids=[])
    source = tmp_path / "inactive-threat.json"
    source.write_text(json.dumps(document), encoding="utf-8")
    workflow = accept_records(records(source=source))
    assert workflow.complete is True
    assert workflow.simulation["recommendation"] == "continue_monitoring"
    assert workflow.simulation["human_approval_required"] is False
    assert workflow.simulation["automatic_action_taken"] is False


@pytest.mark.parametrize("location", ["root", "policy", "evidence", "candidate"])
def test_unknown_output_fields_cannot_be_silently_discarded(location: str) -> None:
    data = records()
    record = data[2] if location == "candidate" else data[1]
    target = record if location == "root" else record[location]
    target["operator_approved"] = True
    workflow = accept_records(data)
    assert workflow.failure_status == "invalid_evidence"
    assert workflow.trace_summary()["recommendation"] is None


@pytest.mark.parametrize("limitations", [["x"] * 101, ["x" * 4097]])
def test_unbounded_output_limitations_are_rejected(limitations: list[str]) -> None:
    data = records()
    data[0]["limitations"] = limitations
    assert accept_records(data).failure_status == "invalid_evidence"


@pytest.mark.parametrize("change", ["isolation-ineffective", "removed-flows-restore-cooling", "no-effect-block"])
def test_coherent_but_impossible_predictions_are_rejected(change: str) -> None:
    data = records()
    if change == "isolation-ineffective":
        data[6]["candidate"]["effective"] = False
    elif change == "removed-flows-restore-cooling":
        data[2]["candidate"].update(predicted_cooling_monitoring_available=False, mission_safe=False, eligible=False)
    else:
        block = data[3]["candidate"]
        block["predicted_remaining_flow_ids"] += block["predicted_removed_flow_ids"]
        block["predicted_removed_flow_ids"] = []
    for index in range(6):
        data[-1]["candidates"][index] = deepcopy(data[index + 2]["candidate"])
    workflow = accept_records(data)
    assert workflow.complete is False and workflow.failure_status == "invalid_evidence"
    assert workflow.trace_summary()["recommendation"] is None
