"""Synthetic MVP contracts: authority, observed outcomes, sequencing and recovery."""
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from mcp import Client
import pytest

from bounded_response.planning import ACTIONS, ResponsePlanner, load_scenarios
from bounded_response.response import ResponseControls
from bounded_response.response_agent import execute_approved_response
from bounded_response import response_agent
from bounded_response.model_output import planning_decision_fields
from bounded_response.workflow import PlanningWorkflow, check_planning_trace
from mcp_server import server

SOURCE = Path(__file__).resolve().parents[1] / "examples" / "mvp_scenarios.json"
JOB = "aabbccdd"


class Clock:
    def __init__(self):
        self.seconds = 0

    def now(self):
        return datetime(2026, 10, 9, tzinfo=timezone.utc) + timedelta(seconds=self.seconds)

    async def sleep(self, seconds):
        self.seconds += seconds


@pytest.fixture
def simulation(tmp_path):
    path = tmp_path / "scenarios.json"
    path.write_bytes(SOURCE.read_bytes())
    clock = Clock()
    controls = ResponseControls(lambda: path, clock=clock.now, monotonic=lambda: clock.seconds)
    return controls, clock, path


def trace_for(controls, scenario):
    planner = controls.planner()
    workflow = PlanningWorkflow(scenario)
    calls = []
    for name, arguments in workflow.calls:
        result = getattr(planner, name)(**arguments)
        assert workflow.accept(name, arguments, result), workflow.limitation
        calls.append({"name": name, "arguments": arguments, "result": result})
    return {"execution_mode": "live", "status": "completed", "tool_calls": calls,
        "model_response": {"status": "accepted", "proposal_verified": True,
                           "proposal": planning_decision_fields(workflow.simulation)}}


def approval_for(controls, scenario, fault="none"):
    proposal = controls.register_proposal(trace_for(controls, scenario), JOB, fault)
    assert proposal
    result = controls.request_approval(proposal)
    assert result["status"] == "pending" and result["action_taken"] is False
    assert controls.request_approval(proposal) == result
    decision = controls.decide(result["approval"]["approval_id"], JOB, "approve")
    assert decision["status"] == "approved"
    return decision["approval"]


def verify_window(controls, clock, action_id):
    first = controls.verify(action_id)
    assert first["status"] == "monitoring"
    assert controls.verify(action_id)["execution"]["verification"]["sample_count"] == 1
    clock.seconds += 2
    second = controls.verify(action_id)
    if second["status"] == "verification_failed":
        return second
    assert second["status"] == "monitoring"
    clock.seconds += 2
    return controls.verify(action_id)


@pytest.mark.parametrize("scenario,action", [
    ("mvp-monitor", "continue_monitoring"), ("mvp-egress", "block_external_destination"),
    ("mvp-flows", "restrict_selected_flows"), ("mvp-identity", "disable_account"),
    ("mvp-isolate", "isolate_workstation"), ("mvp-backup", "transition_to_backup_and_isolate"),
    ("mvp-conflict", None), ("mvp-unknown", None),
    ("cooling-lateral", None), ("cooling-unknown", None),
])
def test_six_alternatives_and_honest_refusals(simulation, scenario, action):
    controls, _, path = simulation
    before = path.read_bytes()
    trace = trace_for(controls, scenario)
    result = trace["tool_calls"][-1]["result"]
    assert result["recommendation"] == action
    assert len(trace["tool_calls"]) == 9
    if result["status"] != "insufficient_evidence":
        assert [row["action"] for row in result["candidates"]] == list(ACTIONS)
    assert path.read_bytes() == before and not controls.modified()


@pytest.mark.parametrize("scenario", ["mvp-egress", "mvp-flows", "mvp-identity", "mvp-isolate", "mvp-backup"])
def test_each_executor_observation_manual_undo_and_audit_over_mcp(simulation, monkeypatch, scenario):
    controls, clock, path = simulation
    monkeypatch.setattr(server, "response_controls", controls)
    before = path.read_bytes()
    approval = approval_for(controls, scenario)

    async def exercise():
        result = await execute_approved_response(server.mcp, approval, sleep=clock.sleep)
        assert result["status"] == "verified", result
        assert result["state"]["cooling_monitoring_available"] is True
        assert result["state"]["threat_contained"] is True
        assert result["state"]["telemetry_fresh"] is True
        if scenario == "mvp-identity":
            assert result["state"]["accounts"] == {"synthetic-suspect": False, "synthetic-monitor": True}
            assert result["state"]["sessions"] == {"suspect-session": False, "monitor-session": True}
            assert result["state"]["active_flow_ids"] == ["cooling-telemetry", "engineering-peer", "external-suspect"]
        if scenario == "mvp-flows":
            assert result["state"]["blocked_flow_ids"] == ["engineering-peer", "external-suspect"]
            assert result["state"]["active_flow_ids"] == ["cooling-telemetry"]
        assert len(result["tool_calls"]) == 4 * len(approval["steps"])
        assert controls.rollback(approval["approval_id"])["status"] == "denied"
        proposal = controls.register_undo(approval["approval_id"], JOB)
        assert proposal
        async with Client(server.mcp, raise_exceptions=False) as client:
            pending = (await client.call_tool("request_operator_approval", {"proposal_id": proposal})).structured_content
            assert pending["status"] == "pending"
            audit = (await client.call_tool("get_response_audit", {"approval_id": approval["approval_id"], "limit": 2})).structured_content
            assert audit["returned"] == 2 and audit["truncated"]
        undo = controls.decide(pending["approval"]["approval_id"], JOB, "approve")["approval"]
        restored = await execute_approved_response(server.mcp, undo, sleep=clock.sleep)
        assert restored["status"] == "undone", restored
        assert restored["state"]["threat_contained"] is False
        assert restored["restoration_verified"] is True
        assert not controls.modified()
        assert controls.rollback(approval["approval_id"], undo["approval_id"])["status"] == "already_rolled_back"
    asyncio.run(exercise())
    assert path.read_bytes() == before


def test_backup_cannot_skip_checkpoint_and_repeated_reads_do_not_add_samples(simulation):
    controls, clock, _ = simulation
    approval = approval_for(controls, "mvp-backup")
    identifier = approval["approval_id"]
    assert controls.execute(identifier, "isolate_endpoint")["status"] == "denied"
    assert controls.execute(identifier, "transition_to_backup")["status"] == "applied"
    assert controls.execute(identifier, "isolate_endpoint")["status"] == "denied"
    result = verify_window(controls, clock, identifier)
    assert result["status"] == "checkpoint_verified"
    assert result["state"]["threat_contained"] is False
    assert result["state"]["endpoint_isolated"] is False
    assert controls.execute(identifier, "isolate_endpoint")["status"] == "applied"
    assert verify_window(controls, clock, identifier)["status"] == "verified"


@pytest.mark.parametrize("fault,scenario,status", [
    ("delayed_mission_failure", "mvp-identity", "rolled_back"),
    ("backup_failure", "mvp-backup", "rolled_back"),
    ("rollback_failure", "mvp-egress", "recovery_failed"),
])
def test_fixed_delayed_faults_and_honest_recovery(simulation, monkeypatch, fault, scenario, status):
    controls, clock, _ = simulation
    monkeypatch.setattr(server, "response_controls", controls)
    approval = approval_for(controls, scenario, fault)
    result = asyncio.run(execute_approved_response(server.mcp, approval, sleep=clock.sleep))
    assert result["status"] == status, result
    assert result["verification_passed"] is False
    assert result["restoration_verified"] is (status == "rolled_back")
    if fault == "backup_failure":
        assert not any(call["name"] == "isolate_endpoint" for call in result["tool_calls"])
    controls.reset()
    assert not controls.modified()


@pytest.mark.parametrize("scenario", ["mvp-flows", "mvp-identity", "mvp-isolate", "mvp-backup"])
@pytest.mark.parametrize("failure", ["reject", "expiry", "source", "state", "wrong_tool"])
def test_new_controls_fail_closed(simulation, scenario, failure):
    controls, clock, path = simulation
    proposal = controls.register_proposal(trace_for(controls, scenario), JOB)
    pending = controls.request_approval(proposal)["approval"]
    before = deepcopy(controls.control_state)
    controls.decide(pending["approval_id"], JOB, "reject" if failure == "reject" else "approve")
    if failure == "expiry": clock.seconds += 301
    if failure == "source": path.write_text(path.read_text() + "\n")
    if failure == "state": controls.revision += 1
    tool = pending["steps"][0] if failure != "wrong_tool" else "unknown_executor"
    assert controls.execute(pending["approval_id"], tool)["status"] == "denied"
    assert controls.control_state == before


def test_scenario_switch_requires_reset_and_replanning_observes_changes(simulation):
    controls, clock, _ = simulation
    approval = approval_for(controls, "mvp-identity")
    controls.execute(approval["approval_id"], "disable_account")
    assert verify_window(controls, clock, approval["approval_id"])["status"] == "verified"
    assert not controls.select_scenario("mvp-backup")
    current = trace_for(controls, "mvp-identity")["tool_calls"][-1]["result"]
    assert current["recommendation"] == "continue_monitoring"
    assert current["state_revision"] == 1
    controls.reset()
    assert controls.select_scenario("mvp-backup")


@pytest.mark.parametrize("domain", ["accounts", "sessions", "flows", "provider_health"])
def test_foreign_state_changes_block_failure_recovery_even_without_revision_change(simulation, domain):
    controls, _, _ = simulation
    approval = approval_for(controls, "mvp-identity")
    controls.execute(approval["approval_id"], "disable_account")
    key = next(key for key, value in controls.control_state[domain].items() if value)
    controls.control_state[domain][key] = False
    changed = deepcopy(controls.control_state)
    result = controls.rollback(approval["approval_id"])
    assert result["status"] == "rollback_denied"
    assert controls.control_state == changed


@pytest.mark.parametrize("change", ["source", "state", "expiry"])
def test_manual_undo_rechecks_fresh_authority_and_never_restores_stale_state(simulation, change):
    controls, clock, path = simulation
    approval = approval_for(controls, "mvp-backup")
    identifier = approval["approval_id"]
    controls.execute(identifier, "transition_to_backup")
    assert verify_window(controls, clock, identifier)["status"] == "checkpoint_verified"
    controls.execute(identifier, "isolate_endpoint")
    assert verify_window(controls, clock, identifier)["status"] == "verified"
    undo = controls.request_approval(controls.register_undo(identifier, JOB))["approval"]
    assert controls.decide(undo["approval_id"], JOB, "approve")["status"] == "approved"
    if change == "source": path.write_text(path.read_text() + "\n")
    if change == "state": controls.control_state["accounts"]["synthetic-monitor"] = False
    if change == "expiry": clock.seconds += 301
    before = deepcopy(controls.control_state)
    assert controls.rollback(identifier, undo["approval_id"])["status"] == "rollback_denied"
    assert controls.control_state == before


@pytest.mark.parametrize("change", ["unknown_session_account", "duplicate_account", "unknown_provider_dependency", "missing_capabilities", "old_identity", "no_backup", "stale_backup"])
def test_versioned_evidence_is_validated_without_inventing_capabilities(simulation, change):
    _, _, path = simulation
    document = json.loads(path.read_text())
    row = next(row for row in document["scenarios"] if row["scenario_id"] == "mvp-backup")
    cap = row["capabilities"]
    if change == "unknown_session_account": cap["sessions"][0]["account_id"] = "unknown"
    if change == "duplicate_account": cap["accounts"].append(cap["accounts"][0])
    if change == "unknown_provider_dependency": cap["providers"][0]["flow_ids"] = ["unknown"]
    if change == "missing_capabilities": row["capabilities"] = None
    if change == "old_identity": cap["identity_observed_at"] = "2026-01-01T00:00:00Z"
    if change == "no_backup": cap["backup_provider_id"] = None
    if change == "stale_backup": cap["providers"][1]["observed_at"] = "2026-01-01T00:00:00Z"
    path.write_text(json.dumps(document))
    result = ResponsePlanner(path).simulate_response("mvp-backup")
    assert result["recommendation"] is None
    assert result["status"] in {"no_safe_action", "insufficient_evidence"}


@pytest.mark.parametrize("tool,key", [("request_operator_approval", "proposal_id"), ("isolate_endpoint", "approval_id"),
    ("disable_account", "approval_id"), ("transition_to_backup", "approval_id"), ("get_response_audit", "approval_id")])
def test_mcp_new_tools_cannot_assert_authority_or_scope(tool, key):
    async def exercise():
        async with Client(server.mcp, raise_exceptions=False) as client:
            reply = await client.call_tool(tool, {key: "a" * 32, "approved": True})
            assert reply.is_error
    asyncio.run(exercise())


def test_mvp_catalog_has_eighteen_tools_and_legacy_sources_remain_supported():
    async def exercise():
        async with Client(server.mcp) as client:
            tools = (await client.list_tools()).tools
            assert len(tools) == 18
    asyncio.run(exercise())
    legacy = SOURCE.with_name("response_scenarios.json")
    assert all(row.schema_version == 1 for row in load_scenarios(legacy)[1])
    assert ResponsePlanner(legacy).simulate_response("cooling-lateral")["status"] == "no_safe_action"


def test_missing_new_capabilities_cannot_inherit_healthy_legacy_state_or_permission(simulation):
    controls, _, _ = simulation
    context = controls.planner().get_response_context("mvp-unknown")
    assert context["observation"] is None
    assert context["control_state"]["provider_health"] == {"unavailable": False}
    assert any("unavailable" in item for item in context["limitations"])
    assert controls.planner().get_response_policy("mvp-unknown")["policy"]["allowed_actions"] == []


@pytest.mark.parametrize("corruption", ["missing_samples", "sample_health", "sample_state", "sample_spacing", "sample_count", "telemetry", "unbounded_time"])
def test_malformed_or_unspaced_observations_never_become_success(simulation, monkeypatch, corruption):
    controls, clock, _ = simulation
    monkeypatch.setattr(server, "response_controls", controls)
    approval = approval_for(controls, "mvp-egress")
    original = response_agent.Client
    class CorruptObservation:
        async def __aenter__(self):
            self.client = original(server.mcp, raise_exceptions=False)
            await self.client.__aenter__()
            return self
        async def __aexit__(self, *args): return await self.client.__aexit__(*args)
        async def call_tool(self, name, arguments):
            reply = await self.client.call_tool(name, arguments)
            if name == "verify_system_state":
                data, record = reply.structured_content, reply.structured_content["execution"]
                if corruption == "missing_samples": record["samples"] = []
                if corruption == "sample_health": record["samples"][0]["cooling_preserved"] = False
                if corruption == "sample_state": record["samples"][0]["state"]["revision"] += 1
                if corruption == "sample_spacing" and len(record["samples"]) == 2:
                    record["samples"][1]["monotonic"] = record["samples"][0]["monotonic"] + .1
                if corruption == "sample_count": record["verification"]["sample_count"] = float(record["verification"]["sample_count"])
                if corruption == "telemetry": data["state"]["telemetry_fresh"] = False
                if corruption == "unbounded_time": record["samples"][0]["monotonic"] = 10 ** 400
            return reply
    monkeypatch.setattr(response_agent, "Client", lambda *args, **kwargs: CorruptObservation())
    result = asyncio.run(execute_approved_response(server.mcp, approval, sleep=clock.sleep))
    assert result["status"] == "rolled_back" and result["verification_passed"] is False
    assert not controls.modified()


def test_two_lost_final_replies_require_review_without_replaying_or_undoing_verified_action(simulation, monkeypatch):
    controls, clock, _ = simulation
    monkeypatch.setattr(server, "response_controls", controls)
    approval = approval_for(controls, "mvp-egress")
    original = response_agent.Client
    calls = []
    class LostFinalReply:
        async def __aenter__(self):
            self.client = original(server.mcp, raise_exceptions=False)
            await self.client.__aenter__()
            return self
        async def __aexit__(self, *args): return await self.client.__aexit__(*args)
        async def call_tool(self, name, arguments):
            calls.append(name)
            reply = await self.client.call_tool(name, arguments)
            if name == "verify_system_state" and calls.count(name) >= 3: raise TimeoutError("synthetic lost reply")
            return reply
    monkeypatch.setattr(response_agent, "Client", lambda *args, **kwargs: LostFinalReply())
    result = asyncio.run(execute_approved_response(server.mcp, approval, sleep=clock.sleep))
    assert result["status"] == "recovery_failed" and result["human_review_required"] is True
    assert result["reconciliation_attempted"] is True
    assert calls == ["block_network_flow", *(["verify_system_state"] * 4), "rollback_action"]
    assert controls.actions[approval["approval_id"]]["status"] == "verified"
    assert controls.modified()  # Failure authority cannot silently undo a verified action.


def test_failed_manual_undo_stops_without_recursive_recovery(simulation, monkeypatch):
    controls, clock, _ = simulation
    monkeypatch.setattr(server, "response_controls", controls)
    approval = approval_for(controls, "mvp-backup")
    assert asyncio.run(execute_approved_response(server.mcp, approval, sleep=clock.sleep))["status"] == "verified"
    pending = controls.request_approval(controls.register_undo(approval["approval_id"], JOB))["approval"]
    undo = controls.decide(pending["approval_id"], JOB, "approve")["approval"]
    def fail_restore(*args): raise ValueError("synthetic restoration fault")
    monkeypatch.setattr(controls, "_restore", fail_restore)
    result = asyncio.run(execute_approved_response(server.mcp, undo, sleep=clock.sleep))
    assert result["status"] == "recovery_failed" and result["restoration_verified"] is False
    assert [call["name"] for call in result["tool_calls"]] == ["rollback_action"]
    assert controls.modified()


@pytest.mark.parametrize("scenario", ["mvp-egress", "mvp-flows", "mvp-identity", "mvp-isolate", "mvp-backup"])
def test_reset_restores_all_domains_of_selected_scenario_and_preserves_audit(simulation, monkeypatch, scenario):
    controls, clock, _ = simulation
    monkeypatch.setattr(server, "response_controls", controls)
    approval = approval_for(controls, scenario)
    assert asyncio.run(execute_approved_response(server.mcp, approval, sleep=clock.sleep))["status"] == "verified"
    restored = controls.reset()
    assert restored["scenario_id"] == scenario and restored["status"] == "ready"
    assert restored["accounts"] == approval["before_state"]["accounts"]
    assert restored["sessions"] == approval["before_state"]["sessions"]
    assert restored["active_provider"] == approval["before_state"]["active_provider"]
    assert restored["provider_health"] == approval["before_state"]["provider_health"]
    assert restored["endpoint_isolated"] is False and restored["threat_contained"] is False
    assert not controls.modified() and controls.audit_page(approval["approval_id"])["records"]


def test_reset_reports_unavailable_when_selected_source_is_removed(simulation):
    controls, _, path = simulation
    controls.select_scenario("mvp-identity")
    document = json.loads(path.read_text())
    document["scenarios"] = [row for row in document["scenarios"] if row["scenario_id"] != "mvp-identity"]
    path.write_text(json.dumps(document))
    result = controls.reset()
    assert result["status"] == "unavailable" and result["scenario_id"] == "mvp-identity"


def test_legacy_replanning_observes_declared_health_fault_instead_of_original_healthy_baseline():
    clock = Clock()
    controls = ResponseControls(lambda: SOURCE.with_name("response_scenarios.json"), clock=clock.now,
        monotonic=lambda: clock.seconds)
    approval = approval_for(controls, "cooling-egress", "delayed_mission_failure")
    controls.block(approval["approval_id"])
    clock.seconds += 2
    context = controls.planner().get_response_context("cooling-egress")
    assert context["observation"]["cooling_monitoring_available"] is False
    assert context["control_state"]["provider_health"] == {"legacy-primary": False}
    assert trace_for(controls, "cooling-egress")["tool_calls"][-1]["result"]["status"] == "no_safe_action"


@pytest.mark.parametrize("scenario", ["mvp-egress", "mvp-flows", "mvp-identity", "mvp-isolate", "mvp-backup"])
def test_sorted_json_round_trip_preserves_validated_plan_and_registration(simulation, scenario):
    controls, _, _ = simulation
    trace = json.loads(json.dumps(trace_for(controls, scenario), sort_keys=True))
    checked = check_planning_trace(trace["tool_calls"])
    assert checked and checked.complete
    assert controls.register_proposal(trace, JOB)


def test_flow_effect_set_order_is_immaterial_but_step_order_and_duplicates_are_rejected(simulation):
    controls, _, _ = simulation
    trace = trace_for(controls, "mvp-backup")
    for call in trace["tool_calls"]:
        candidates = [call["result"]["candidate"]] if call["name"] == "analyze_mission_impact" else call["result"].get("candidates", [])
        for candidate in candidates:
            candidate["predicted_removed_flow_ids"].reverse()
            candidate["predicted_remaining_flow_ids"].reverse()
    assert check_planning_trace(trace["tool_calls"]).complete
    unordered = deepcopy(trace)
    unordered["tool_calls"][-2]["result"]["candidate"]["steps"].reverse()
    assert not check_planning_trace(unordered["tool_calls"]).complete
    duplicate = deepcopy(trace)
    flow_ids = duplicate["tool_calls"][2]["result"]["candidate"]["predicted_remaining_flow_ids"]
    flow_ids.append(flow_ids[0])
    assert not check_planning_trace(duplicate["tool_calls"]).complete
