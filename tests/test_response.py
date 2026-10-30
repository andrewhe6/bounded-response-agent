"""Authority, mission health, single-use execution, and recovery in synthetic memory."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from mcp import Client
import pytest

from bounded_response import agent, response_agent
from bounded_response.model_output import planning_decision_fields
from bounded_response.planning import ResponsePlanner
from bounded_response.response import APPROVAL_SECONDS, ResponseControls
from bounded_response.workflow import planning_calls
from mcp_server import server


SOURCE = Path(__file__).resolve().parents[1] / "examples" / "response_scenarios.json"
JOB = "aabbccdd"


def live_trace(source: Path = SOURCE, scenario_id: str = "cooling-egress") -> dict[str, Any]:
    planner = ResponsePlanner(source)
    calls = [{"name": name, "arguments": arguments, "result": getattr(planner, name)(**arguments), "selected_by": "workflow"}
             for name, arguments in planning_calls(scenario_id)]
    return {"execution_mode": "live", "status": "completed", "tool_calls": calls,
        "prompt": "Synthetic test operator: preserve cooling.", "host_name": "synthetic-test-host", "model_name": "synthetic-model",
        "final_answer": "Human approval required; planning changed no flows.",
        "model_response": {"status": "accepted", "proposal_verified": True,
            "proposal": planning_decision_fields(calls[-1]["result"]), "explanation": "Synthetic mocked proposal."},
        "api_usage": {"requests_attempted": 1, "responses": [], "usage_available": True,
            "input_tokens": 12, "output_tokens": 6, "total_tokens": 18}}


@pytest.fixture
def control(tmp_path: Path) -> Any:
    path = tmp_path / "synthetic-scenarios.json"
    path.write_bytes(SOURCE.read_bytes())
    now = [datetime(2026, 10, 6, 20, 0, tzinfo=timezone.utc)]
    controls = ResponseControls(lambda: path, clock=lambda: now[0])
    return controls, path, now


def approve(controls: ResponseControls, source: Path = SOURCE) -> dict[str, Any]:
    pending = controls.prepare(live_trace(source), JOB)
    assert pending is not None and pending["status"] == "pending"
    decision = controls.decide(pending["approval_id"], JOB, "approve")
    assert decision["status"] == "approved"
    return decision["approval"]


def test_exact_scope_block_verify_and_reset_leave_evidence_unchanged(control: Any) -> None:
    controls, path, _ = control
    original = path.read_bytes()
    baseline = controls.state()
    approval = approve(controls, path)
    assert approval["flow_id"] == "external-suspect" and approval["destination_ip"] == "203.0.113.66"
    assert approval["rollback_authorized"] is True
    blocked = controls.block(approval["approval_id"])
    assert blocked["status"] == "applied" and blocked["action_taken"] is True
    assert blocked["state"]["active_flow_ids"] == ["cooling-telemetry", "engineering-peer"]
    assert blocked["state"]["cooling_monitoring_available"] is True
    assert controls.block(approval["approval_id"])["status"] == "already_executed"
    controls.verify(approval["approval_id"])
    control[2][0] += timedelta(seconds=2)
    controls.verify(approval["approval_id"])
    control[2][0] += timedelta(seconds=2)
    verified = controls.verify(approval["approval_id"])
    assert verified["status"] == "verified"
    assert verified["execution"]["verification"]["scope_preserved"] is True
    assert verified["state"]["threat_contained"] is True
    assert controls.prepare(live_trace(path), JOB) is None  # Historical planning cannot approve an inactive flow.
    assert controls.rollback(approval["approval_id"])["status"] == "denied"
    reset = controls.reset()
    assert reset["active_flow_ids"] == baseline["active_flow_ids"]
    assert reset["cooling_monitoring_available"] is True and reset["threat_contained"] is False
    assert path.read_bytes() == original
    assert controls.block(approval["approval_id"])["status"] == "already_executed"


@pytest.mark.parametrize("bad", [None, [], "", True, 12, "../file", "a" * 33, "b" * 32])
def test_no_lookup_identifier_can_grant_approval(control: Any, bad: Any) -> None:
    controls, _, _ = control
    before = controls.state()["active_flow_ids"]
    assert controls.block(bad)["status"] == "denied"
    assert controls.state()["active_flow_ids"] == before


def test_pending_and_rejected_decisions_cannot_execute(control: Any) -> None:
    controls, path, _ = control
    pending = controls.prepare(live_trace(path), JOB)
    assert controls.block(pending["approval_id"])["status"] == "denied"
    assert controls.decide(pending["approval_id"], "deadbeef", "approve")["status"] == "denied"
    assert controls.decide(pending["approval_id"], JOB, ["approve"])["status"] == "denied"
    assert controls.decide(pending["approval_id"], JOB, "reject")["status"] == "rejected"
    assert controls.decide(pending["approval_id"], JOB, "approve")["status"] == "denied"
    assert controls.block(pending["approval_id"])["status"] == "denied"
    assert controls.state()["threat_contained"] is False
    assert [item["event"] for item in controls.evidence(pending["approval_id"])["audit"]] == ["approval_requested", "operator_decision"]


@pytest.mark.parametrize("change", ["offline", "model-error", "forged-proposal", "wrong-scope", "missing-calls", "wrong-job", "bad-model"])
def test_untrusted_or_unchecked_proposals_have_no_approval(control: Any, change: str) -> None:
    controls, path, _ = control
    trace = live_trace(path)
    job = JOB
    if change == "offline": trace["execution_mode"] = "scripted_offline"
    elif change == "model-error": trace["model_response"]["status"] = "rejected"
    elif change == "forged-proposal": trace["model_response"]["proposal"]["automatic_action_taken"] = True
    elif change == "wrong-scope": trace["model_response"]["proposal"]["scenario_id"] = "cooling-lateral"
    elif change == "missing-calls": trace["tool_calls"] = []
    elif change == "wrong-job": job = "unbounded/job"
    else: trace["model_response"] = ["accepted"]
    assert controls.prepare(trace, job) is None
    assert not controls.approvals and not controls.actions


@pytest.mark.parametrize("scenario", ["cooling-lateral", "cooling-unknown"])
def test_other_scenarios_cannot_prepare_execution(control: Any, scenario: str) -> None:
    controls, path, _ = control
    assert controls.prepare(live_trace(path, scenario), JOB) is None


@pytest.mark.parametrize("phase", ["pending", "approved"])
def test_expired_authority_never_changes_state(control: Any, phase: str) -> None:
    controls, path, now = control
    pending = controls.prepare(live_trace(path), JOB)
    if phase == "approved": controls.decide(pending["approval_id"], JOB, "approve")
    now[0] += timedelta(seconds=APPROVAL_SECONDS)
    assert controls.view(pending["approval_id"])["status"] == "expired"
    assert controls.block(pending["approval_id"])["status"] == "denied"
    assert controls.state()["threat_contained"] is False


@pytest.mark.parametrize("change", ["policy", "evidence", "stale-mission", "unavailable", "invalid", "state", "cooling"])
def test_preconditions_rechecked_immediately_before_execution(control: Any, change: str) -> None:
    controls, path, _ = control
    approval = approve(controls, path)
    document = json.loads(path.read_text())
    if change == "policy": document["policy"]["allowed_actions"].remove("block_external_destination")
    elif change == "evidence": document["scenarios"][0]["snapshot_version"] += 1
    elif change == "stale-mission": document["scenarios"][0]["mission"]["observed_at"] = "2026-09-27T18:00:00Z"
    elif change == "state": controls.revision += 1
    elif change == "cooling": controls.flows["cooling-telemetry"] = False
    if change == "unavailable": controls.source = lambda: path.parent / "absent.json"
    elif change == "invalid": path.write_text("invalid-json")
    elif change not in {"state", "cooling"}: path.write_text(json.dumps(document))
    assert controls.block(approval["approval_id"])["status"] == "denied"
    assert controls.flows["external-suspect"] is True and not controls.actions


def test_new_run_and_reset_revoke_unused_authority(control: Any) -> None:
    controls, path, _ = control
    first = approve(controls, path)
    controls.revoke_pending()
    assert controls.block(first["approval_id"])["status"] == "denied"
    second = approve(controls, path)
    controls.reset()
    assert controls.block(second["approval_id"])["status"] == "denied"


class FaultControls(ResponseControls):
    fault = "scope"

    def _apply(self, flow_id: str) -> None:
        super()._apply(flow_id)
        if self.fault in {"scope", "rollback"}: self.flows["cooling-telemetry"] = False
        if self.fault == "partial": raise RuntimeError("synthetic-private-error")

    def _verify(self, record: Any) -> Any:
        if self.fault == "telemetry": raise RuntimeError("synthetic-private-error")
        return super()._verify(record)

    def _restore(self, before: Any) -> None:
        if self.fault == "rollback": raise RuntimeError("synthetic-private-error")
        super()._restore(before)


@pytest.mark.parametrize("fault", ["scope", "partial", "telemetry", "rollback"])
def test_execution_verification_and_rollback_failures_are_honest(fault: str) -> None:
    controls = FaultControls(lambda: SOURCE)
    controls.fault = fault
    approval = approve(controls)
    action_id = approval["approval_id"]
    executed = controls.block(action_id)
    if fault == "partial": assert executed["status"] == "execution_failed" and executed["action_taken"] is True
    else:
        assert controls.verify(action_id)["status"] == "verification_failed"
    outcome = controls.rollback(action_id)
    if fault == "rollback":
        assert outcome["status"] == "rollback_failed" and outcome["state"]["cooling_monitoring_available"] is False
        assert outcome["execution"]["rollback"]["restoration_verified"] is False
    else:
        assert outcome["status"] == "rolled_back" and outcome["execution"]["rollback"]["restoration_verified"] is True
        assert outcome["state"]["cooling_monitoring_available"] is True and outcome["state"]["threat_contained"] is False
        assert controls.rollback(action_id)["status"] == "already_rolled_back"
    assert "synthetic-private-error" not in json.dumps(outcome)


@pytest.mark.parametrize("change", ["state", "source", "expiry"])
def test_changed_recovery_preconditions_prevent_stale_restore(control: Any, change: str) -> None:
    controls, path, now = control
    approval = approve(controls, path)
    controls.block(approval["approval_id"])
    if change == "state": controls.revision += 1
    elif change == "source": path.write_text(path.read_text() + "\n")
    else: now[0] += timedelta(seconds=APPROVAL_SECONDS)
    assert controls.verify(approval["approval_id"])["status"] == "verification_failed"
    rollback = controls.rollback(approval["approval_id"])
    assert rollback["status"] == "rollback_denied"
    assert controls.flows["external-suspect"] is False


def test_invalid_internal_state_is_not_reported_as_healthy(control: Any) -> None:
    controls, _, _ = control
    controls.state()
    controls.flows.pop("external-suspect")
    assert controls.state()["status"] == "unavailable"
    assert controls.state()["threat_contained"] is None


def test_partial_rollback_failure_tracks_state_change_without_claiming_success() -> None:
    class PartialRestore(FaultControls):
        fault = "partial"
        def _restore(self, before: Any) -> None:
            self.flows["external-suspect"] = True
            raise RuntimeError("synthetic-private-error")
    controls = PartialRestore(lambda: SOURCE)
    approval = approve(controls)
    applied = controls.block(approval["approval_id"])
    failed = controls.rollback(approval["approval_id"])
    assert failed["status"] == "rollback_failed"
    assert failed["state"]["revision"] == applied["state"]["revision"] + 1
    assert failed["execution"]["rollback"]["restoration_verified"] is False


@pytest.mark.parametrize("fault,status", [(None, "verified"), ("scope", "rolled_back"), ("partial", "rolled_back"),
                                           ("telemetry", "rolled_back"), ("rollback", "recovery_failed")])
def test_deterministic_dispatch_over_real_in_process_mcp(fault: Any, status: str, monkeypatch: Any) -> None:
    class Failure(FaultControls):
        def _apply(self, flow_id: str) -> None:
            super()._apply(flow_id)
            if self.fault == "rollback": self.flows["cooling-telemetry"] = False
    controls = Failure(lambda: SOURCE)
    controls.fault = fault
    monkeypatch.setattr(server, "response_controls", controls)
    monkeypatch.setattr(agent, "_create_openai_client", lambda *a: pytest.fail("Response dispatch must make zero API requests"))
    approval = approve(controls)
    progress = []
    outcome = asyncio.run(response_agent.execute_approved_response(server.mcp, approval, progress=progress.append))
    assert outcome["status"] == status
    names = [item["name"] for item in outcome["tool_calls"]]
    assert names == (["block_network_flow", "rollback_action"] if fault == "partial" else
        ["block_network_flow"] + ["verify_system_state"] * (3 if fault is None else 1) + ([] if fault is None else ["rollback_action"]))
    assert all(item["selected_by"] == "approved_workflow" for item in outcome["tool_calls"])
    assert all(event["actor"] for event in progress)
    assert outcome["verification_passed"] is (status == "verified")


@pytest.mark.parametrize("failure,expected", [
    ("lost-reply", "verified"), ("not-delivered", "verified"),
    ("scope", "rolled_back"), ("lost-again", "rolled_back"),
    ("changed-revision", "recovery_failed"), ("expired", "recovery_failed"),
    ("malformed-recheck", "rolled_back"),
])
def test_lost_verification_reply_has_one_bound_read_only_recheck(
    monkeypatch: Any, failure: str, expected: str,
) -> None:
    controls = FaultControls(lambda: SOURCE)
    controls.fault = "scope" if failure == "scope" else None
    approval = approve(controls)
    monkeypatch.setattr(server, "response_controls", controls)
    monkeypatch.setattr(agent, "_create_openai_client", lambda *a: pytest.fail("Reconciliation cannot call the LLM"))
    original_client = response_agent.Client
    verification_calls = []

    class LostReplyClient:
        async def __aenter__(self) -> Any:
            self.client = original_client(server.mcp, raise_exceptions=False)
            await self.client.__aenter__()
            return self

        async def __aexit__(self, *args: Any) -> Any:
            return await self.client.__aexit__(*args)

        async def call_tool(self, name: str, arguments: Any) -> Any:
            if name == "verify_system_state":
                verification_calls.append(arguments)
                if failure == "not-delivered" and len(verification_calls) == 1:
                    raise TimeoutError("synthetic-private-transport-error")
            reply = await self.client.call_tool(name, arguments)
            if name == "verify_system_state":
                if len(verification_calls) == 1:
                    if failure == "changed-revision": controls.revision += 1
                    if failure == "expired":
                        expired = controls.clock() + timedelta(seconds=APPROVAL_SECONDS + 1)
                        controls.clock = lambda: expired
                    raise TimeoutError("synthetic-private-transport-error")
                if failure == "lost-again": raise TimeoutError("synthetic-private-transport-error")
                if failure == "malformed-recheck": reply.structured_content["state"] = ["untrusted"]
            return reply

    monkeypatch.setattr(response_agent, "Client", lambda *a, **kw: LostReplyClient())
    outcome = asyncio.run(response_agent.execute_approved_response(server.mcp, approval))
    assert outcome["status"] == expected
    assert outcome["verification_passed"] is (expected == "verified")
    assert verification_calls == [{"action_id": approval["approval_id"]}] * (4 if expected == "verified" else 2)
    assert [call["name"] for call in outcome["tool_calls"]] == [
        "block_network_flow", *(["verify_system_state"] * (4 if expected == "verified" else 2)),
        *([] if expected == "verified" else ["rollback_action"]),
    ]
    assert len(controls.actions) == 1
    assert sum(item["event"] == "execution_finished" for item in controls.audit) == 1
    assert "synthetic-private-transport-error" not in json.dumps(outcome)
    if expected == "verified":
        assert controls.actions[approval["approval_id"]]["status"] == "verified"
        assert outcome["state"]["cooling_monitoring_available"] is True
        assert outcome["state"]["blocked_flow_ids"] == ["external-suspect"]


@pytest.mark.parametrize("name,key", [("block_network_flow", "approval_id"), ("verify_system_state", "action_id"), ("rollback_action", "action_id")])
@pytest.mark.parametrize("arguments", [{}, {"id": "a" * 32}, {"identifier": 1}, {"identifier": "../file"},
    {"identifier": "a" * 33}, {"identifier": "a" * 32, "approved": True}, {"identifier": "a" * 32, "destination_ip": "203.0.113.90"}])
def test_control_mcp_schemas_reject_unbounded_or_authority_arguments(name: str, key: str, arguments: Any) -> None:
    payload = {key if item == "identifier" else item: value for item, value in arguments.items()}
    async def call() -> None:
        async with Client(server.mcp, raise_exceptions=False) as client:
            catalog = {tool.name: tool for tool in (await client.list_tools()).tools}
            schema = catalog[name].input_schema
            assert schema["properties"][key]["maxLength"] == schema["properties"][key]["minLength"] == 32
            assert set(schema["properties"]) == ({key, "approval_id"} if name == "rollback_action" else {key})
            result = await client.call_tool(name, payload)
            assert result.is_error is True
    asyncio.run(call())


def test_model_allowlist_never_includes_execution_or_approval_tools() -> None:
    assert len(agent.ALLOWED_TOOLS) == 10
    assert not agent.ALLOWED_TOOLS & {"block_network_flow", "verify_system_state", "rollback_action", "request_operator_approval"}


@pytest.mark.parametrize("bad_field", ["execution", "verification", "state", "scope", "flows", "revision", "before"])
def test_malformed_control_results_never_become_verified_and_attempt_recovery(monkeypatch: Any, bad_field: str) -> None:
    controls = ResponseControls(lambda: SOURCE)
    approval = approve(controls)
    class MalformedClient:
        async def __aenter__(self) -> Any: return self
        async def __aexit__(self, *args: Any) -> None: pass
        async def call_tool(self, name: str, arguments: Any) -> Any:
            result = {"block_network_flow": controls.block, "verify_system_state": controls.verify, "rollback_action": controls.rollback}[name](approval["approval_id"])
            if name == "block_network_flow" and bad_field == "execution": result["execution"] = ["untrusted"]
            if name == "verify_system_state":
                # Keep the underlying attempt rollback-eligible: simulate unusable verification evidence.
                controls.actions[approval["approval_id"]]["status"] = "verification_failed"
                if bad_field == "verification": result["execution"]["verification"] = ["untrusted"]
                elif bad_field == "state": result["state"] = "untrusted"
                elif bad_field == "scope": result["execution"]["destination_ip"] = "203.0.113.90"
                elif bad_field == "flows": result["state"]["active_flow_ids"] = ["engineering-peer"]
                elif bad_field == "revision": result["state"]["revision"] += 1
                elif bad_field == "before": result["execution"]["before_flows"]["engineering-peer"] = False
            return SimpleNamespace(is_error=False, structured_content=result, content=[])
    monkeypatch.setattr(response_agent, "Client", lambda *a, **kw: MalformedClient())
    result = asyncio.run(response_agent.execute_approved_response("synthetic-target", approval))
    assert result["status"] == "rolled_back" and result["verification_passed"] is False
    assert result["tool_calls"][-1]["name"] == "rollback_action"
