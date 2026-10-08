"""Operator buttons drive real in-process MCP with mocked provider replies only."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from bounded_response import agent, dashboard, response_agent
from bounded_response.model_output import planning_decision_fields
from bounded_response.planning import ResponsePlanner
from bounded_response.trace import write_trace
from mcp_server import server
from test_response import APPROVAL_SECONDS, FaultControls, ResponseControls, SOURCE


@pytest.fixture
def operator(monkeypatch: Any, tmp_path: Path) -> Any:
    source = tmp_path / "scenarios.json"
    source.write_bytes(SOURCE.read_bytes())
    controls = ResponseControls(lambda: source)
    monkeypatch.setattr(server, "response_controls", controls)
    monkeypatch.setenv(server.SCENARIO_PATH_ENV, str(source))
    monkeypatch.setattr(dashboard, "live_configuration", lambda: {"configured": True, "model": "synthetic-mocked-model",
        "message": "Mocked provider; no paid requests.", "max_output_tokens": 800})
    monkeypatch.setattr(agent, "_mcp_target", lambda *a: server.mcp)
    monkeypatch.setattr(agent, "load_api_key", lambda *a: "synthetic-key")
    monkeypatch.setattr(dashboard, "_live_args", lambda: SimpleNamespace(model="synthetic-mocked-model", api_key_file=None,
        base_url=None, trace_directory=str(tmp_path / "planning"), max_tool_calls=8, max_output_tokens=800))
    monkeypatch.setattr(dashboard, "write_trace", lambda trace, directory: write_trace(trace, tmp_path / "audit"))
    requests, closed = [], []
    scenario = ["cooling-egress"]
    async def create(**kwargs: Any) -> Any:
        requests.append(kwargs)
        simulation = ResponsePlanner(source).simulate_response(scenario[0])
        return SimpleNamespace(id="mocked-response", status="completed", output=[],
            output_text=json.dumps({**planning_decision_fields(simulation), "explanation": "Mocked proposal: preserve cooling; approval required."}),
            usage=SimpleNamespace(input_tokens=12, output_tokens=6, total_tokens=18))
    class Model:
        responses = SimpleNamespace(create=create)
        async def close(self) -> None: closed.append(True)
    monkeypatch.setattr(agent, "_create_openai_client", lambda *a: Model())
    async def dispatch(target: Any, approval: Any, **kwargs: Any) -> Any:
        controller = app.state.dashboard
        saved = json.loads(Path(controller.response_trace_path).read_text())
        assert saved["response_phase"] == "operator_decision"
        assert saved["operator_response"]["approval"]["status"] == "approved"
        assert saved["status"] == "running" and saved["response_status"] == "approved"
        assert saved["planning_status"] == "completed"
        return await response_agent.execute_approved_response(server.mcp, approval, **kwargs)
    monkeypatch.setattr(dashboard, "execute_approved_response", dispatch)
    app = dashboard.add_dashboard(Starlette(), host="127.0.0.1", port=8000, mcp_path="/mcp", open_browser=False, controls=controls)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        client.headers["X-Dashboard-Token"] = app.state.dashboard.token
        yield client, app.state.dashboard, controls, source, requests, closed, scenario


def finish(client: Any, controller: Any) -> None:
    async def wait() -> None: await asyncio.wait_for(controller.task, 5)
    client.portal.call(wait)


def run_live(operator: Any, case: str = "cooling-egress") -> dict[str, Any] | None:
    client, controller, _, _, _, _, scenario = operator
    scenario[0] = case
    assert client.post("/api/run", json={"action": "live", "case": case, "confirmed": True}).status_code == 202
    finish(client, controller)
    return client.get("/api/state").json()["response"]["approval"]


def decision(approval: dict[str, Any], action: str = "approve") -> dict[str, Any]:
    return {"action": action, "approval_id": approval["approval_id"], "job_id": approval["job_id"]}


def test_approve_executes_verifies_saves_bound_audit_with_no_extra_model_request(operator: Any) -> None:
    client, controller, controls, source, requests, closed, _ = operator
    original = source.read_bytes()
    approval = run_live(operator)
    assert approval["status"] == "pending" and len(requests) == len(closed) == 1
    assert controls.state()["threat_contained"] is False
    assert client.post("/api/run", json=decision(approval)).status_code == 202
    finish(client, controller)
    snapshot = client.get("/api/state").json()
    assert snapshot["job"]["status"] == "completed"
    assert snapshot["job"]["api_requests"] == len(requests) == 1 and snapshot["job"]["total_tokens"] == 18
    assert snapshot["job"]["completed_tools"] == snapshot["job"]["expected_tools"] == 7
    assert snapshot["response"]["outcome"]["status"] == "verified"
    assert snapshot["response"]["state"]["cooling_monitoring_available"] is True
    saved = json.loads(Path(snapshot["response"]["trace_path"]).read_text())
    assert saved["response_api_requests"] == 0 and saved["api_usage"]["total_tokens"] == 18
    assert saved["operator_response"]["approval"]["operator"] == "local-dashboard-operator"
    assert saved["operator_response"]["execution"]["verification"]["status"] == "passed"
    assert saved["status"] == "completed" and saved["response_status"] == "verified"
    assert saved["planning_status"] == "completed"
    assert saved["planning_final_answer"] == controller.planning_trace["final_answer"]
    assert "verified" in saved["final_answer"].lower()
    assert len(saved["tool_calls"]) == 5  # Original alternatives/policy/evidence retained.
    assert [call["name"] for call in saved["response_outcome"]["tool_calls"]] == ["block_network_flow", "verify_system_state"]
    assert "synthetic-key" not in json.dumps(saved)
    assert source.read_bytes() == original
    assert client.post("/api/run", json=decision(approval)).status_code == 409
    assert client.post("/api/run", json={"action": "reset"}).status_code == 200
    assert controller.controls.state()["threat_contained"] is False
    assert client.get("/api/state").json()["response"]["approval"] is None
    assert Path(snapshot["response"]["trace_path"]).is_file()


def test_reject_records_operator_and_makes_no_control_calls(operator: Any) -> None:
    client, controller, controls, _, requests, _, _ = operator
    approval = run_live(operator)
    before = controls.state()["active_flow_ids"]
    assert client.post("/api/run", json=decision(approval, "reject")).status_code == 200
    assert controller.job["completed_tools"] == 5 and len(requests) == 1 and not controls.actions
    assert controls.state()["active_flow_ids"] == before
    saved = json.loads(Path(controller.response_trace_path).read_text())
    assert saved["operator_response"]["approval"]["status"] == "rejected"
    assert saved["status"] == "completed" and saved["response_status"] == "rejected"
    assert "rejected" in saved["final_answer"].lower()
    assert client.post("/api/run", json=decision(approval)).status_code == 409


@pytest.mark.parametrize("case", ["cooling-lateral", "cooling-unknown"])
def test_other_scenarios_have_no_executable_approval(operator: Any, case: str) -> None:
    client, _, controls, _, requests, _, _ = operator
    assert run_live(operator, case) is None
    assert len(requests) == (0 if case == "cooling-unknown" else 1)
    assert not controls.actions
    assert client.post("/api/run", json={"action": "approve", "approval_id": "a" * 32, "job_id": "deadbeef"}).status_code == 409


@pytest.mark.parametrize("change", ["job", "id", "extra-authority", "no-token", "external-origin", "expired", "source", "reset", "new-job"])
def test_operator_binding_and_access_guards_reject_changes(operator: Any, change: str) -> None:
    client, controller, controls, source, _, _, _ = operator
    approval = run_live(operator)
    payload = decision(approval)
    headers = {}
    expected = 409
    if change == "job": payload["job_id"] = "deadbeef"
    elif change == "id": payload["approval_id"] = "a" * 32
    elif change == "extra-authority": payload["approved"] = True; expected = 400
    elif change == "no-token": client.headers.pop("X-Dashboard-Token"); expected = 403
    elif change == "external-origin": headers["Origin"] = "https://untrusted.example"; expected = 403
    elif change == "expired":
        deadline = controls.clock() + timedelta(seconds=APPROVAL_SECONDS + 1)
        controls.clock = lambda: deadline
    elif change == "source": source.write_text(source.read_text() + "\n")
    elif change == "reset": client.post("/api/run", json={"action": "reset"})
    else:
        async def scripted(case: str) -> Any:
            return {"status": "completed", "final_answer": "Scripted test."}
        controller.run_demo = scripted
        client.post("/api/run", json={"action": "demo", "case": "dependent"})
        finish(client, controller)
    assert client.post("/api/run", json=payload, headers=headers).status_code == expected
    assert not controls.actions and controls.flows["external-suspect"] is True


def test_missing_decision_audit_blocks_dispatch(operator: Any, monkeypatch: Any) -> None:
    client, controller, controls, _, _, _, _ = operator
    approval = run_live(operator)
    def unavailable(*args: Any) -> None: raise OSError("synthetic-private-path")
    monkeypatch.setattr(dashboard, "write_trace", unavailable)
    assert client.post("/api/run", json=decision(approval)).status_code == 409
    assert controls.view(approval["approval_id"])["status"] == "revoked"
    assert not controls.actions and controls.state()["threat_contained"] is False
    assert "synthetic-private-path" not in json.dumps(controller.snapshot())


def test_duplicate_clicks_and_reset_wait_for_recovery(operator: Any, monkeypatch: Any) -> None:
    client, controller, controls, source, requests, _, _ = operator
    approval = run_live(operator)
    started = asyncio.Event()
    original = response_agent.Client
    class BlockingVerifier:
        async def __aenter__(self) -> Any:
            self.client = original(server.mcp, raise_exceptions=False)
            await self.client.__aenter__()
            return self
        async def __aexit__(self, *args: Any) -> Any: return await self.client.__aexit__(*args)
        async def call_tool(self, name: str, arguments: Any) -> Any:
            if name == "verify_system_state":
                started.set()
                await asyncio.Event().wait()
            return await self.client.call_tool(name, arguments)
    monkeypatch.setattr(response_agent, "Client", lambda *a, **kw: BlockingVerifier())
    assert client.post("/api/run", json=decision(approval)).status_code == 202
    async def wait_started() -> None:
        await asyncio.wait_for(started.wait(), 5)
    client.portal.call(wait_started)
    assert controls.state()["threat_contained"] is True
    assert client.post("/api/run", json=decision(approval)).status_code == 409
    assert client.post("/api/run", json=decision(approval, "reject")).status_code == 409
    assert client.post("/api/run", json={"action": "all"}).status_code == 409
    assert client.post("/api/run", json={"action": "reset"}).status_code == 200
    assert controller.job["status"] == "idle" and controls.state()["threat_contained"] is False
    assert controls.actions[approval["approval_id"]]["status"] == "rolled_back"
    assert len(requests) == 1
    traces = [json.loads(path.read_text()) for path in (source.parent / "audit").glob("*.json")]
    finished = next(trace for trace in traces if trace["response_phase"] == "response_finished")
    assert finished["status"] == finished["response_status"] == "cancelled"
    assert finished["planning_status"] == "completed"
    assert "cancelled" in finished["final_answer"].lower()
    reset = next(trace for trace in traces if trace["response_phase"] == "system_reset")
    assert reset["status"] == reset["response_status"] == "cancelled"
    assert reset["operator_response"]["state"]["threat_contained"] is False


def test_dashboard_failure_restores_scope_and_reports_failed_containment(operator: Any, monkeypatch: Any) -> None:
    client, controller, _, source, requests, _, _ = operator
    controls = FaultControls(lambda: source)
    controls.fault = "scope"
    controller.controls = controls
    monkeypatch.setattr(server, "response_controls", controls)
    approval = run_live(operator)
    assert client.post("/api/run", json=decision(approval)).status_code == 202
    finish(client, controller)
    snapshot = client.get("/api/state").json()
    assert snapshot["job"]["status"] == "failed"
    assert snapshot["job"]["completed_tools"] == snapshot["job"]["expected_tools"] == 8
    assert snapshot["response"]["outcome"]["status"] == "rolled_back"
    assert snapshot["response"]["state"]["cooling_monitoring_available"] is True
    assert snapshot["response"]["state"]["threat_contained"] is False and len(requests) == 1
    saved = json.loads(Path(snapshot["response"]["trace_path"]).read_text())
    assert saved["status"] == "failed" and saved["response_status"] == "rolled_back"
    assert saved["planning_status"] == "completed"
    assert saved["planning_final_answer"] == controller.planning_trace["final_answer"]
    assert "containment failed" in saved["final_answer"].lower()
    assert "restoration was verified" in saved["final_answer"].lower()
    assert saved["response_outcome"]["restoration_verified"] is True


def test_controller_failure_trace_never_inherits_planning_success(operator: Any, monkeypatch: Any) -> None:
    client, controller, controls, _, requests, _, _ = operator
    approval = run_live(operator)
    async def unavailable(*args: Any, **kwargs: Any) -> Any:
        raise TimeoutError("synthetic-private-controller-error")
    monkeypatch.setattr(dashboard, "execute_approved_response", unavailable)
    assert client.post("/api/run", json=decision(approval)).status_code == 202
    finish(client, controller)
    saved = json.loads(Path(controller.response_trace_path).read_text())
    assert saved["status"] == "failed" and saved["response_status"] == "unavailable"
    assert saved["planning_status"] == "completed"
    assert "could not be verified" in saved["final_answer"].lower()
    assert saved["response_api_requests"] == 0 and len(requests) == 1
    assert not controls.actions and "synthetic-private-controller-error" not in json.dumps(saved)


def test_reset_pending_review_trace_records_revoked_authority(operator: Any) -> None:
    client, _, controls, source, requests, _, _ = operator
    run_live(operator)
    assert client.post("/api/run", json={"action": "reset"}).status_code == 200
    saved = next(json.loads(path.read_text()) for path in (source.parent / "audit").glob("*.json"))
    assert saved["response_phase"] == "system_reset"
    assert saved["status"] == "cancelled" and saved["response_status"] == "revoked"
    assert saved["planning_status"] == "completed" and saved["response_outcome"] is None
    assert not controls.actions and len(requests) == 1


def test_dashboard_reconciles_lost_verification_reply_and_saves_observed_success(operator: Any, monkeypatch: Any) -> None:
    client, controller, controls, _, requests, _, _ = operator
    approval = run_live(operator)
    original = response_agent.Client
    calls = []
    class LostVerifierReply:
        async def __aenter__(self) -> Any:
            self.client = original(server.mcp, raise_exceptions=False)
            await self.client.__aenter__()
            return self
        async def __aexit__(self, *args: Any) -> Any:
            return await self.client.__aexit__(*args)
        async def call_tool(self, name: str, arguments: Any) -> Any:
            calls.append(name)
            reply = await self.client.call_tool(name, arguments)
            if name == "verify_system_state" and calls.count(name) == 1:
                raise TimeoutError("synthetic-private-transport-error")
            return reply
    monkeypatch.setattr(response_agent, "Client", lambda *a, **kw: LostVerifierReply())
    assert client.post("/api/run", json=decision(approval)).status_code == 202
    finish(client, controller)
    snapshot = client.get("/api/state").json()
    assert snapshot["job"]["status"] == "completed"
    assert snapshot["job"]["expected_tools"] == snapshot["job"]["completed_tools"] == 8
    assert len(requests) == 1 and snapshot["job"]["api_requests"] == 1
    assert snapshot["response"]["outcome"]["reconciliation_attempted"] is True
    assert any("Rechecking the same action once" in entry["message"] for entry in snapshot["logs"])
    assert controls.state()["threat_contained"] is True and controls.state()["cooling_monitoring_available"] is True
    saved = json.loads(Path(snapshot["response"]["trace_path"]).read_text())
    assert saved["status"] == "completed" and saved["response_status"] == "verified"
    assert calls == ["block_network_flow", "verify_system_state", "verify_system_state"]
    assert saved["response_outcome"]["tool_calls"][1]["reply_unavailable"] is True
    assert saved["response_outcome"]["tool_calls"][2]["reply_unavailable"] is False


def test_failed_recovery_trace_separates_completed_planning_from_failed_response(operator: Any, monkeypatch: Any) -> None:
    client, controller, _, source, requests, _, _ = operator
    class FailedRecovery(FaultControls):
        def _restore(self, before: Any) -> None:
            raise RuntimeError("synthetic-private-recovery-error")
    controls = FailedRecovery(lambda: source)
    controller.controls = controls
    monkeypatch.setattr(server, "response_controls", controls)
    approval = run_live(operator)
    assert client.post("/api/run", json=decision(approval)).status_code == 202
    finish(client, controller)
    saved = json.loads(Path(controller.response_trace_path).read_text())
    assert saved["status"] == "failed" and saved["response_status"] == "recovery_failed"
    assert saved["planning_status"] == "completed"
    assert saved["response_outcome"]["restoration_verified"] is False
    assert "restoration was not verified" in saved["final_answer"].lower()
    assert "synthetic-private-recovery-error" not in json.dumps(saved)
    assert len(requests) == 1 and saved["response_api_requests"] == 0
