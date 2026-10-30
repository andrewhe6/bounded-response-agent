"""Adapter contracts and end-to-end regressions for a repeatable local demo."""
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import json

import pytest

from bounded_response import agent, dashboard, response
from bounded_response.control_backend import SyntheticControlBackend
from bounded_response.planning import ResponsePlanner
from bounded_response.response import ResponseControls
from bounded_response.response_agent import execute_approved_response
from bounded_response.scenario_source import FileScenarioSource, MemoryScenarioSource, MAX_SOURCE_BYTES, load_scenarios
from mcp_server import server
from test_mvp import SOURCE, JOB, Clock, approval_for, simulation, verify_window
from test_mvp_dashboard import mvp_operator, start, decide, wait


@pytest.mark.parametrize("scenario", ["mvp-egress", "mvp-flows", "mvp-identity", "mvp-isolate", "mvp-backup", "mvp-monitor", "mvp-unknown"])
def test_file_and_memory_evidence_adapters_have_the_same_validated_contract(scenario):
    clock = lambda: datetime(2026, 10, 10, tzinfo=timezone.utc)
    file = ResponsePlanner(FileScenarioSource(SOURCE), clock=clock)
    memory = ResponsePlanner(MemoryScenarioSource(SOURCE.read_bytes()), clock=clock)
    assert file.get_response_context(scenario) == memory.get_response_context(scenario)
    assert file.simulate_response(scenario) == memory.simulate_response(scenario)


@pytest.mark.parametrize("content", [b"{" , b"x" * (MAX_SOURCE_BYTES + 1), b' {"schema_version":2,"schema_version":2}', "not bytes"],
    ids=["malformed", "oversized", "duplicate", "wrong-type"])
def test_every_evidence_adapter_passes_through_the_same_strict_validation(content):
    result = ResponsePlanner(MemoryScenarioSource(content)).simulate_response("mvp-egress")
    assert result["status"] == "insufficient_evidence" and result["recommendation"] is None


def test_changed_or_unavailable_adapter_evidence_blocks_previously_approved_effects():
    source = MemoryScenarioSource(SOURCE.read_bytes())
    controls = ResponseControls(source)
    approval = approval_for(controls, "mvp-egress")
    before = deepcopy(controls.control_state)
    source.content += b"\n"
    assert controls.block(approval["approval_id"])["status"] == "denied"
    assert controls.control_state == before
    source.content = b"{"
    assert controls.block(approval["approval_id"])["status"] == "denied"
    assert controls.state()["status"] == "unavailable"


@pytest.mark.parametrize("scenario", ["mvp-egress", "mvp-flows", "mvp-identity", "mvp-isolate", "mvp-backup"])
def test_adapter_partial_write_failure_is_owned_audited_and_restored(scenario, monkeypatch):
    class PartialBackend(SyntheticControlBackend):
        def __init__(self):
            self.applies = self.restores = 0

        def apply(self, state, scope, tool):
            self.applies += 1
            super().apply(state, scope, tool)
            raise OSError("synthetic-private-adapter-detail")

        def restore(self, state, before):
            self.restores += 1
            super().restore(state, before)

    backend, clock = PartialBackend(), Clock()
    controls = ResponseControls(MemoryScenarioSource(SOURCE.read_bytes()), backend=backend, clock=clock.now)
    monkeypatch.setattr(server, "response_controls", controls)
    assert controls.block("0" * 32)["status"] == "denied" and backend.applies == 0
    approval = approval_for(controls, scenario)
    result = asyncio.run(execute_approved_response(server.mcp, approval, sleep=clock.sleep))
    assert result["status"] == "rolled_back" and not controls.modified()
    assert backend.applies == backend.restores == 1
    assert result["tool_calls"][0]["result"]["status"] == "execution_failed"
    assert "synthetic-private-adapter-detail" not in json.dumps(result)


def test_adapter_restore_failure_is_never_reported_as_verified(monkeypatch):
    class FailedRestore(SyntheticControlBackend):
        def restore(self, state, before):
            raise OSError("synthetic-private-restore-detail")

    clock = Clock()
    controls = ResponseControls(MemoryScenarioSource(SOURCE.read_bytes()), backend=FailedRestore(), clock=clock.now)
    monkeypatch.setattr(server, "response_controls", controls)
    approval = approval_for(controls, "mvp-egress", "delayed_mission_failure")
    result = asyncio.run(execute_approved_response(server.mcp, approval, sleep=clock.sleep))
    assert result["status"] == "recovery_failed" and result["restoration_verified"] is False
    assert sum(call["name"] == "rollback_action" for call in result["tool_calls"]) == 1
    assert controls.modified() and "synthetic-private-restore-detail" not in json.dumps(result)


def test_many_reset_cycles_retire_old_authority_without_exhausting_the_demo(monkeypatch):
    monkeypatch.setattr(response, "MAX_RECORDS", 3)
    controls = ResponseControls(MemoryScenarioSource(SOURCE.read_bytes()))
    first = None
    for _ in range(10):
        approval = approval_for(controls, "mvp-egress")
        first = first or approval["approval_id"]
        assert controls.block(approval["approval_id"])["status"] == "applied"
        controls.reset()
        assert len(controls.approvals) <= 3 and len(controls.actions) <= 3
    assert controls.block(first)["status"] == "denied"
    assert any(row["event"] == "historical_authority_retired" for row in controls.audit)
    assert not controls.modified()


def test_capacity_keeps_current_verified_action_for_fresh_undo(monkeypatch):
    monkeypatch.setattr(response, "MAX_RECORDS", 3)
    clock = Clock()
    controls = ResponseControls(MemoryScenarioSource(SOURCE.read_bytes()), clock=clock.now)
    approval = approval_for(controls, "mvp-egress")
    controls.block(approval["approval_id"])
    assert verify_window(controls, clock, approval["approval_id"])["status"] == "verified"
    for _ in range(8):
        pending = controls.request_approval(controls.register_undo(approval["approval_id"], JOB))["approval"]
        assert controls.decide(pending["approval_id"], JOB, "reject")["status"] == "rejected"
    assert controls.actions[approval["approval_id"]]["status"] == "verified"
    pending = controls.request_approval(controls.register_undo(approval["approval_id"], JOB))["approval"]
    controls.decide(pending["approval_id"], JOB, "approve")
    assert controls.rollback(approval["approval_id"], pending["approval_id"])["status"] == "undone"
    controls.reset()
    approval_for(controls, "mvp-egress")
    for key in controls.approvals:
        assert controls.view(key) is not None  # No dangling undo/action references.


def test_paid_comparison_survives_trace_failure_but_decision_audit_still_gates_execution(mvp_operator, monkeypatch):
    def unavailable(*args):
        raise OSError("synthetic-private-filesystem-detail")

    monkeypatch.setattr(agent, "write_trace", unavailable)
    state = start(mvp_operator, "mvp-egress")
    client, controller, controls, _, requests = mvp_operator
    result = state["job"]["results"][0]
    assert result["model_status"] == "accepted" and result["workflow"]["complete"]
    assert result["trace_path"] is None and "session only" in result["trace_warning"]
    assert len(requests) == state["job"]["api_requests"] == 1
    monkeypatch.setattr(dashboard, "write_trace", unavailable)
    assert decide(client, state["response"]["approval"]).status_code == 409
    assert not controls.modified() and not controls.actions
    assert "synthetic-private-filesystem-detail" not in json.dumps(controller.snapshot())


def test_non_utf8_credential_and_invalid_configuration_never_echo_contents(tmp_path, monkeypatch, capsys):
    key = tmp_path / "synthetic.key"
    key.write_bytes(b"synthetic-private-credential\xff")
    with pytest.raises(ValueError, match="UnicodeDecodeError"):
        agent.load_api_key(key)
    monkeypatch.setattr(agent, "run_agent", lambda *args, **kwargs: pytest.fail("No API request allowed"))
    with pytest.raises(SystemExit, match="credential could not be loaded"):
        agent.main(["Review synthetic event.", "--model", "synthetic-model", "--api-key-file", str(key), "--yes"])
    config = tmp_path / "broken.toml"
    config.write_text('model = "synthetic-private-setting', encoding="utf-8")
    with pytest.raises(SystemExit, match="Live settings could not be read"):
        agent.main(["--config", str(config)])
    assert "synthetic-private" not in capsys.readouterr().err
