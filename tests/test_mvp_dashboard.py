"""Guarded dashboard lifecycle for all new actions, with a mocked provider."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from bounded_response import agent, dashboard
from bounded_response.model_output import planning_decision_fields
from bounded_response.response_agent import execute_approved_response
from mcp_server import server
from test_mvp import JOB, simulation


@pytest.fixture
def mvp_operator(simulation, monkeypatch, tmp_path):
    controls, clock, source = simulation
    requests = []
    monkeypatch.setattr(server, "response_controls", controls)
    monkeypatch.setattr(agent, "_mcp_target", lambda *args: server.mcp)
    monkeypatch.setattr(agent, "load_api_key", lambda *args: "synthetic-test-key")
    monkeypatch.setattr(dashboard, "live_configuration", lambda: {
        "configured": True, "model": "mocked-provider", "max_output_tokens": 800, "message": "MOCKED; no real API calls"})
    monkeypatch.setattr(dashboard, "_live_args", lambda: SimpleNamespace(model="mocked-provider", api_key_file=None,
        base_url=None, trace_directory=str(tmp_path / "traces"), max_tool_calls=12, max_output_tokens=800))

    async def create(**kwargs):
        requests.append(kwargs)
        scenario = json.loads(kwargs["input"])["comparison"]["scenario_id"]
        decision = planning_decision_fields(controls.planner().simulate_response(scenario))
        return SimpleNamespace(id="mocked-mvp", status="completed", output=[],
            output_text=json.dumps({**decision, "explanation": "Synthetic mocked proposal; operator authority is separate."}),
            usage=SimpleNamespace(input_tokens=12, output_tokens=6, total_tokens=18))

    class Model:
        responses = SimpleNamespace(create=create)
        async def close(self): pass

    monkeypatch.setattr(agent, "_create_openai_client", lambda *args: Model())
    async def dispatch(target, approval, **kwargs):
        return await execute_approved_response(server.mcp, approval, sleep=clock.sleep, **kwargs)
    monkeypatch.setattr(dashboard, "execute_approved_response", dispatch)
    app = dashboard.add_dashboard(Starlette(), host="127.0.0.1", port=8000, mcp_path="/mcp", open_browser=False, controls=controls)
    app.state.dashboard.monitor_sleep = clock.sleep
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        client.headers["X-Dashboard-Token"] = app.state.dashboard.token
        yield client, app.state.dashboard, controls, clock, requests


def wait(client, controller):
    async def finished(): await asyncio.wait_for(controller.task, 4)
    client.portal.call(finished)
    return client.get("/api/state").json()


def start(operator, scenario, fault="none"):
    client, controller, *_ = operator
    assert client.post("/api/run", json={"action": "live", "case": scenario, "confirmed": True, "fault": fault}).status_code == 202
    return wait(client, controller)


def decide(client, approval, decision="approve"):
    return client.post("/api/run", json={"action": decision, "approval_id": approval["approval_id"], "job_id": approval["job_id"]})


@pytest.mark.parametrize("scenario", ["mvp-egress", "mvp-flows", "mvp-identity", "mvp-isolate", "mvp-backup"])
def test_mvp_live_review_execution_and_separate_undo_review(mvp_operator, scenario):
    client, controller, controls, _, requests = mvp_operator
    pending = start(mvp_operator, scenario)
    assert pending["job"]["completed_tools"] == 10
    assert len(pending["job"]["results"][0]["candidates"]) == 6
    approval = pending["response"]["approval"]
    assert approval["status"] == "pending" and not controls.modified()
    assert decide(client, approval).status_code == 202
    done = wait(client, controller)
    assert done["response"]["outcome"]["status"] == "verified"
    assert done["job"]["api_requests"] == len(requests) == 1
    assert client.post("/api/run", json={"action":"live", "case":"mvp-monitor", "confirmed":True}).status_code == 409
    payload = {"action":"request_undo", "action_id":approval["approval_id"], "job_id":approval["job_id"]}
    assert client.post("/api/run", json=payload).status_code == 202
    review = wait(client, controller)
    undo = review["response"]["approval"]
    assert undo["purpose"] == "undo" and undo["approval_id"] != approval["approval_id"]
    assert "threat access" in undo["warning"] and controls.modified()
    assert client.post("/api/run", json=payload).status_code == 409
    assert decide(client, undo).status_code == 202
    restored = wait(client, controller)
    assert restored["response"]["outcome"]["status"] == "undone"
    assert restored["response"]["state"]["threat_contained"] is False
    assert len(requests) == 1
    saved = json.loads(Path(restored["response"]["trace_path"]).read_text())
    assert saved["response_status"] == "undone" and saved["status"] == "completed"
    assert len(saved["approval_tool_calls"]) == 2
    assert saved["planning_status"] == "completed"


@pytest.mark.parametrize("scenario,fault,status", [("mvp-backup","backup_failure","rolled_back"),
    ("mvp-identity","delayed_mission_failure","rolled_back"), ("mvp-egress","rollback_failure","recovery_failed")])
def test_fixed_fault_presets_and_reset(mvp_operator, scenario, fault, status):
    client, controller, _, _, requests = mvp_operator
    pending = start(mvp_operator, scenario, fault)
    approval = pending["response"]["approval"]
    assert approval["fault"] == fault
    assert decide(client, approval).status_code == 202
    done = wait(client, controller)
    assert done["response"]["outcome"]["status"] == status
    assert done["job"]["status"] == "failed" and len(requests) == 1
    assert client.post("/api/run", json={"action":"reset"}).status_code == 200
    assert not controller.controls.modified()


@pytest.mark.parametrize("scenario", ["mvp-conflict", "mvp-unknown", "mvp-monitor"])
def test_nonexecuting_scenarios_never_gain_containment_approval(mvp_operator, scenario, simulation):
    state = start(mvp_operator, scenario)
    assert state["response"]["approval"] is None
    assert not mvp_operator[2].actions
    assert len(mvp_operator[4]) == (0 if scenario == "mvp-unknown" else 1)
    if scenario == "mvp-monitor":
        assert state["response"]["outcome"]["status"] == "observed"
        assert state["response"]["outcome"]["action_taken"] is False
        samples = state["response"]["outcome"]["observations"]
        assert len(samples) == 3 and len({sample["read_at"] for sample in samples}) == 3
        assert state["job"]["completed_tools"] == state["job"]["expected_tools"] == 12
    if scenario == "mvp-unknown":
        client, _, _, _, requests = mvp_operator
        assert simulation[2].is_file()
        assert client.post("/api/run", json={"action":"reset"}).status_code == 200
        reset = client.get("/api/state").json()
        assert "simulation evidence is unavailable" in reset["logs"][-1]["message"]
        assert "source unavailable" not in reset["logs"][-1]["message"]
        assert reset["response"]["approval"] is None and len(requests) == 0


def test_rejected_undo_can_be_requested_again_with_fresh_review(mvp_operator):
    client, controller, controls, _, requests = mvp_operator
    approval = start(mvp_operator, "mvp-identity")["response"]["approval"]
    assert decide(client, approval).status_code == 202
    wait(client, controller)
    payload = {"action": "request_undo", "action_id": approval["approval_id"], "job_id": approval["job_id"]}
    assert client.post("/api/run", json=payload).status_code == 202
    first = wait(client, controller)["response"]["approval"]
    assert decide(client, first, "reject").status_code == 200
    assert controls.modified()
    assert client.post("/api/run", json=payload).status_code == 202
    second = wait(client, controller)["response"]["approval"]
    assert second["approval_id"] != first["approval_id"]
    assert decide(client, second).status_code == 202
    assert wait(client, controller)["response"]["outcome"]["status"] == "undone"
    assert len(requests) == 1


def test_fault_and_undo_inputs_are_strict(mvp_operator):
    client = mvp_operator[0]
    for fault in (True, {}, "arbitrary", "backup_failure"):
        assert client.post("/api/run", json={"action":"live", "case":"mvp-identity", "confirmed":True, "fault":fault}).status_code == 400
    assert client.post("/api/run", json={"action":"request_undo", "action_id":"a"*32, "job_id":JOB, "approved":True}).status_code == 400


@pytest.mark.parametrize("scenario", ["mvp-monitor", "mvp-conflict", "mvp-unknown", "cooling-lateral"])
def test_nonexecuting_cases_reject_response_faults_before_contacting_provider(mvp_operator, scenario):
    client = mvp_operator[0]
    assert client.post("/api/run", json={"action":"live", "case":scenario, "confirmed":True,
        "fault":"delayed_mission_failure"}).status_code == 400
    assert not mvp_operator[4]
