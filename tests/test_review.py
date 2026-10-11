"""Review regressions for transport contracts and honest dashboard recovery."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path

from mcp import Client
import pytest

from bounded_response import response_agent
from bounded_response import dashboard
from bounded_response.response_agent import execute_approved_response
from mcp_server import server
from test_mvp import JOB, approval_for, simulation, verify_window
from test_mvp_dashboard import decide, mvp_operator, start, wait


READ_CALLS = [
    ("list_security_events", {"limit": 1}),
    ("get_event", {"event_id": "evt-002"}),
    ("get_recent_user_activity", {"username": "demo-analyst", "minutes": 10}),
    ("get_source_ip_activity", {"source_ip": "192.0.2.10", "minutes": 10}),
    ("assess_command_behavior", {"event_id": "evt-002"}),
    ("recommend_bounded_response", {"event_id": "evt-002"}),
    ("get_response_context", {"scenario_id": "mvp-egress"}),
    ("get_response_policy", {"scenario_id": "mvp-egress"}),
    ("analyze_mission_impact", {"scenario_id": "mvp-egress", "action": "continue_monitoring"}),
    ("simulate_response", {"scenario_id": "mvp-egress"}),
]


@pytest.mark.parametrize("name,arguments", READ_CALLS)
def test_every_read_tool_rejects_undocumented_arguments(name, arguments):
    async def exercise():
        async with Client(server.mcp, raise_exceptions=False) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            result = await client.call_tool(name, {**arguments, "unexpected_field": True})
            assert result.is_error, f"{name} silently ignored an extra argument"
            assert tools[name].input_schema["additionalProperties"] is False
    asyncio.run(exercise())


def test_all_eighteen_argument_guards_match_registered_tool_schemas():
    async def exercise():
        async with Client(server.mcp) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        assert set(tools) == set(server.TOOL_ARGUMENTS) and len(tools) == 18
        for name, tool in tools.items():
            required, optional = server.TOOL_ARGUMENTS[name]
            assert set(tool.input_schema.get("required", [])) == required
            assert set(tool.input_schema["properties"]) == required | optional
            assert tool.input_schema["additionalProperties"] is False
    asyncio.run(exercise())


@pytest.mark.parametrize("corruption", ["previous_tool", "previous_state", "previous_samples"])
def test_later_reply_cannot_rewrite_a_verified_backup_checkpoint(simulation, monkeypatch, corruption):
    controls, clock, _ = simulation
    monkeypatch.setattr(server, "response_controls", controls)
    approval = approval_for(controls, "mvp-backup")
    original = response_agent.Client

    class ChangedHistory:
        async def __aenter__(self):
            self.client = original(server.mcp, raise_exceptions=False)
            await self.client.__aenter__()
            return self

        async def __aexit__(self, *args):
            return await self.client.__aexit__(*args)

        async def call_tool(self, name, arguments):
            reply = await self.client.call_tool(name, arguments)
            record = (reply.structured_content or {}).get("execution")
            if name == "verify_system_state" and record and len(record["steps"]) == 2:
                previous = record["steps"][0]
                if corruption == "previous_tool":
                    previous["tool"] = "disable_account"
                elif corruption == "previous_state":
                    previous["before_state"]["active_provider"] = "unknown-provider"
                else:
                    previous["samples"] = []
            return reply

    monkeypatch.setattr(response_agent, "Client", lambda *args, **kwargs: ChangedHistory())
    result = asyncio.run(execute_approved_response(server.mcp, approval, sleep=clock.sleep))
    assert result["status"] == "rolled_back"
    assert result["verification_passed"] is False and not controls.modified()


def test_delayed_reconciliation_accepts_only_actual_spaced_observations(simulation, monkeypatch):
    controls, clock, _ = simulation
    monkeypatch.setattr(server, "response_controls", controls)
    approval = approval_for(controls, "mvp-backup")
    original = response_agent.Client
    missed = False

    class DelayedReply:
        async def __aenter__(self):
            self.client = original(server.mcp, raise_exceptions=False)
            await self.client.__aenter__()
            return self

        async def __aexit__(self, *args):
            return await self.client.__aexit__(*args)

        async def call_tool(self, name, arguments):
            nonlocal missed
            reply = await self.client.call_tool(name, arguments)
            if name == "verify_system_state" and not missed:
                missed = True
                clock.seconds += 2
                raise TimeoutError("Synthetic lost reply after observation")
            return reply

    monkeypatch.setattr(response_agent, "Client", lambda *args, **kwargs: DelayedReply())
    result = asyncio.run(execute_approved_response(server.mcp, approval, sleep=clock.sleep))
    assert result["status"] == "verified", result["status"]
    assert result["reconciliation_attempted"] is True
    assert [call["name"] for call in result["tool_calls"]].count("transition_to_backup") == 1
    assert [call["name"] for call in result["tool_calls"]].count("isolate_endpoint") == 1
    assert all(len(step["samples"]) == 3 for step in controls.actions[approval["approval_id"]]["steps"])


def test_reading_a_completed_response_after_expiry_preserves_fresh_undo(simulation, monkeypatch):
    controls, clock, _ = simulation
    monkeypatch.setattr(server, "response_controls", controls)
    approval = approval_for(controls, "mvp-egress")
    action_id = approval["approval_id"]
    controls.block(action_id)
    assert verify_window(controls, clock, action_id)["status"] == "verified"
    observations = deepcopy(controls.actions[action_id]["samples"])
    clock.seconds += 301
    result = controls.verify(action_id)
    assert result["status"] == "verified"
    assert controls.actions[action_id]["samples"] == observations
    assert controls.rollback(action_id)["status"] == "denied"
    pending = controls.request_approval(controls.register_undo(action_id, JOB))["approval"]
    assert pending is not None
    undo = controls.decide(pending["approval_id"], JOB, "approve")["approval"]
    restored = asyncio.run(execute_approved_response(server.mcp, undo, sleep=clock.sleep))
    assert restored["status"] == "undone" and not controls.modified()


@pytest.mark.parametrize("provider", [[], {}])
def test_invalid_provider_state_reports_unavailable_instead_of_crashing_dashboard(simulation, provider):
    controls, _, _ = simulation
    controls.select_scenario("mvp-egress")
    controls.control_state["active_provider"] = provider
    assert controls.state()["status"] == "unavailable"


def test_pending_undo_trace_describes_a_pending_review(mvp_operator):
    client, controller, *_ = mvp_operator
    approval = start(mvp_operator, "mvp-backup")["response"]["approval"]
    assert decide(client, approval).status_code == 202
    wait(client, controller)
    assert client.post("/api/run", json={"action": "request_undo", "action_id": approval["approval_id"],
        "job_id": approval["job_id"]}).status_code == 202
    state = wait(client, controller)
    trace = json.loads(Path(state["response"]["trace_path"]).read_text())
    assert trace["response_status"] == "pending" and trace["status"] == "completed"
    assert "pending" in trace["final_answer"].lower()
    assert "unavailable" not in trace["final_answer"].lower()


@pytest.mark.parametrize("interval", [0, -2])
def test_monitoring_does_not_claim_three_observations_with_repeated_or_reversed_time(mvp_operator, interval):
    _, controller, _, clock, _ = mvp_operator
    async def invalid_sleep(seconds):
        clock.seconds += interval
    controller.monitor_sleep = invalid_sleep
    state = start(mvp_operator, "mvp-monitor")
    assert state["job"]["status"] == "failed"
    assert state["response"]["outcome"]["status"] == "monitoring_failed"
    assert len(state["response"]["outcome"]["observations"]) == 1


def test_partial_backup_undo_reports_reconnected_endpoint_without_restoration_success(simulation, monkeypatch):
    controls, clock, _ = simulation
    monkeypatch.setattr(server, "response_controls", controls)
    approval = approval_for(controls, "mvp-backup")
    assert asyncio.run(execute_approved_response(server.mcp, approval, sleep=clock.sleep))["status"] == "verified"
    pending = controls.request_approval(controls.register_undo(approval["approval_id"], JOB))["approval"]
    undo = controls.decide(pending["approval_id"], JOB, "approve")["approval"]
    restore = controls._restore
    restored_count = 0
    def fail_second_restore(flows):
        nonlocal restored_count
        restored_count += 1
        if restored_count == 2:
            raise ValueError("Synthetic primary restoration failure")
        restore(flows)
    monkeypatch.setattr(controls, "_restore", fail_second_restore)
    result = asyncio.run(execute_approved_response(server.mcp, undo, sleep=clock.sleep))
    assert result["status"] == "recovery_failed" and result["restoration_verified"] is False
    record = controls.actions[approval["approval_id"]]
    assert record["rollback"]["steps_restored"] == ["isolate_endpoint"]
    assert result["state"]["endpoint_isolated"] is False
    assert result["state"]["active_provider"] == approval["scope"]["backup_provider_id"]
    assert result["state"]["threat_contained"] is False
    assert [call["name"] for call in result["tool_calls"]] == ["rollback_action"]


def test_console_explains_checkpoints_and_reverse_restoration_without_raw_dump(mvp_operator):
    client, controller, *_ = mvp_operator
    approval = start(mvp_operator, "mvp-backup")["response"]["approval"]
    assert decide(client, approval).status_code == 202
    state = wait(client, controller)
    messages = [entry["message"] for entry in state["logs"]]
    assert any("Checkpoint 1/2" in message and "3/3" in message for message in messages)
    assert any("Checkpoint 2/2" in message and "containment" in message for message in messages)
    assert client.post("/api/run", json={"action": "request_undo", "action_id": approval["approval_id"],
        "job_id": approval["job_id"]}).status_code == 202
    undo = wait(client, controller)["response"]["approval"]
    assert decide(client, undo).status_code == 202
    messages = [entry["message"] for entry in wait(client, controller)["logs"]]
    assert any("Restored steps: isolate_endpoint → transition_to_backup" in message for message in messages)
    assert all(len(message) <= 600 for message in messages)


@pytest.mark.parametrize("name,result", [
    ("verify_system_state", {"execution": {"steps": None}, "approval": {"steps": 12}}),
    ("disable_account", {"execution": {"scope": {"session_ids": None, "account_id": {"secret": "synthetic-private-text"}}}}),
    ("rollback_action", {"execution": {"rollback": {"steps_restored": [{"secret": "synthetic-private-text"}]}}}),
    ("request_operator_approval", {"approval": {"steps": None}}),
])
def test_console_summary_handles_malformed_fields_without_echoing_private_values(name, result):
    summary = dashboard._tool_summary(name, result)
    assert isinstance(summary, str) and len(summary) < 600
    assert "synthetic-private-text" not in summary


def test_log_truncation_is_visible_and_reset_starts_a_new_window(mvp_operator):
    client, controller, *_ = mvp_operator
    for index in range(dashboard.MAX_LOGS + 5):
        controller.log(f"Synthetic log entry {index}.")
    info = client.get("/api/state").json()["log_info"]
    assert info["returned"] == dashboard.MAX_LOGS and info["omitted"] >= 5
    assert info["total"] == info["returned"] + info["omitted"]
    assert client.post("/api/run", json={"action": "reset"}).status_code == 200
    info = client.get("/api/state").json()["log_info"]
    assert info["omitted"] == 0 and info["returned"] == info["total"]


def test_missing_monitoring_reply_preserves_checked_planning_and_reports_failure(mvp_operator, monkeypatch):
    client, controller, controls, _, requests = mvp_operator
    original = dashboard.Client
    class MissingObservation:
        async def __aenter__(self):
            self.client = original(server.mcp, raise_exceptions=False)
            await self.client.__aenter__()
            return self
        async def __aexit__(self, *args):
            return await self.client.__aexit__(*args)
        async def call_tool(self, name, arguments):
            raise TimeoutError("synthetic-private-transport-text")
    monkeypatch.setattr(dashboard, "Client", lambda *args, **kwargs: MissingObservation())
    state = start(mvp_operator, "mvp-monitor")
    assert state["response"]["outcome"]["status"] == "monitoring_failed"
    assert state["job"]["status"] == "failed" and len(requests) == 1
    assert not controls.modified() and state["job"]["results"][0]["workflow"]["complete"]
    saved = json.loads(Path(state["response"]["trace_path"]).read_text())
    assert saved["response_status"] == "monitoring_failed" and saved["planning_status"] == "completed"
    assert "synthetic-private-transport-text" not in json.dumps(saved)


@pytest.mark.parametrize("corruption", ["missing_steps", "wrong_restoration_order", "integer_effect"])
def test_manual_undo_does_not_accept_malformed_restoration_evidence(simulation, monkeypatch, corruption):
    controls, clock, _ = simulation
    monkeypatch.setattr(server, "response_controls", controls)
    approval = approval_for(controls, "mvp-backup")
    assert asyncio.run(execute_approved_response(server.mcp, approval, sleep=clock.sleep))["status"] == "verified"
    pending = controls.request_approval(controls.register_undo(approval["approval_id"], JOB))["approval"]
    undo = controls.decide(pending["approval_id"], JOB, "approve")["approval"]
    original = response_agent.Client
    class ChangedRestoration:
        async def __aenter__(self):
            self.client = original(server.mcp, raise_exceptions=False)
            await self.client.__aenter__()
            return self
        async def __aexit__(self, *args):
            return await self.client.__aexit__(*args)
        async def call_tool(self, name, arguments):
            reply = await self.client.call_tool(name, arguments)
            record = reply.structured_content["execution"]
            if corruption == "missing_steps":
                record["steps"] = None
            elif corruption == "wrong_restoration_order":
                record["rollback"]["steps_restored"].reverse()
            else:
                record["before_state"]["endpoint_isolated"] = 0
            return reply
    monkeypatch.setattr(response_agent, "Client", lambda *args, **kwargs: ChangedRestoration())
    result = asyncio.run(execute_approved_response(server.mcp, undo, sleep=clock.sleep))
    assert result["status"] == "recovery_failed" and result["restoration_verified"] is False
    assert len(result["tool_calls"]) == 1 and not controls.modified()


@pytest.mark.parametrize("checkpoint", [1, 2])
def test_reset_during_either_backup_checkpoint_waits_for_failure_cleanup(mvp_operator, monkeypatch, checkpoint):
    client, controller, controls, _, requests = mvp_operator
    approval = start(mvp_operator, "mvp-backup")["response"]["approval"]
    original = response_agent.Client
    started = asyncio.Event()
    class PauseObservation:
        async def __aenter__(self):
            self.client = original(server.mcp, raise_exceptions=False)
            await self.client.__aenter__()
            return self
        async def __aexit__(self, *args):
            return await self.client.__aexit__(*args)
        async def call_tool(self, name, arguments):
            if name == "verify_system_state" and len(controls.actions[approval["approval_id"]]["steps"]) == checkpoint:
                started.set()
                await asyncio.Event().wait()
            return await self.client.call_tool(name, arguments)
    monkeypatch.setattr(response_agent, "Client", lambda *args, **kwargs: PauseObservation())
    assert decide(client, approval).status_code == 202
    async def waiting():
        await asyncio.wait_for(started.wait(), 4)
    client.portal.call(waiting)
    assert controls.modified() and controls.state()["endpoint_isolated"] is (checkpoint == 2)
    assert client.post("/api/run", json={"action": "reset"}).status_code == 200
    assert controller.job["status"] == "idle" and not controls.modified()
    record = controls.actions[approval["approval_id"]]
    assert record["status"] == "rolled_back" and record["rollback"]["restoration_verified"]
    assert len(record["rollback"]["steps_restored"]) == checkpoint and len(requests) == 1


def test_final_trace_reconciles_tool_counts_when_a_progress_observer_fails(mvp_operator, monkeypatch):
    client, controller, *_ = mvp_operator
    original = controller.progress
    def missing_finished_events(event):
        if event["event"] == "tool_finished" and event.get("actor") != "Operator approval":
            raise RuntimeError("Synthetic observer unavailable")
        original(event)
    monkeypatch.setattr(controller, "progress", missing_finished_events)
    state = start(mvp_operator, "mvp-egress")
    assert state["job"]["completed_tools"] == len(state["job"]["tools"]) == 10
    approval = state["response"]["approval"]
    assert decide(client, approval).status_code == 202
    state = wait(client, controller)
    assert state["response"]["outcome"]["status"] == "verified"
    assert state["job"]["completed_tools"] == state["job"]["expected_tools"] == len(state["job"]["tools"]) == 14


def test_expired_unfinished_checkpoint_marks_its_timeline_failed_without_restoring(simulation):
    controls, clock, _ = simulation
    approval = approval_for(controls, "mvp-egress")
    controls.block(approval["approval_id"])
    clock.seconds += 301
    result = controls.verify(approval["approval_id"])
    assert result["status"] == "verification_failed"
    assert result["execution"]["steps"][-1]["status"] == "verification_failed"
    assert result["execution"]["steps"][-1]["samples"] == []
    assert controls.rollback(approval["approval_id"])["status"] == "rollback_denied"
    assert controls.modified()
