"""The generic execution path takes everything from the registry; the block behaves as before (C5b)."""

import asyncio
import json
import sys
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from integrations.warehouse import actions
from integrations.warehouse import control
from integrations.warehouse import executor as execution
from warehouse_lab import approved, PROBE
from warehouse_lab import lab, lab_settings  # noqa: F401 - a fixture

RUN = "a" * 24


def test_transport_table_is_the_registry():
    assert control.PAIRS == {name: entry.target for name, entry in actions.REGISTRY.items() if entry.control}
    assert set(control.PROBE_OPERATIONS.values()) == actions.PROBES
    assert set(execution.CHECKS) <= {name for name, entry in actions.REGISTRY.items() if entry.reverses is None}
    assert set(execution.PEER_STATE) | {name for name in control.PAIRS if name not in execution.PEER_STATE} == set(
        control.PAIRS)


def run_program(monkeypatch, capsys, operation, response):
    import urllib.request
    sent = []
    monkeypatch.setattr(sys, "argv", ["-c", RUN, operation])
    monkeypatch.setattr(Path, "read_text", lambda *_a, **_k: "private credential")
    def opened(request, timeout):
        sent.append((request.full_url, json.loads(request.data)))
        stream = BytesIO(json.dumps(response).encode())
        stream.status = 200
        return stream
    monkeypatch.setattr(urllib.request, "build_opener", lambda *handlers: SimpleNamespace(open=opened))
    exec(control.CONTROL_PROGRAM, {})
    output = capsys.readouterr().out
    assert "private credential" not in output
    return sent, json.loads(output)


def view(**changes):
    state = {"run_id": RUN, "destination": {"name": "archive.example.test", "blocked": False},
             "flow": {"id": actions.FLOW, "restricted": False},
             "account": {"id": "svc-warehouse-helper", "enabled": True},
             "workstation": {"id": "workstation-07", "connected": True},
             "order_intake": {"active": "workstation-07"}}
    for part, (field, value) in changes.items():
        state[part][field] = value
    return state


RULE = {"run_id": RUN, "destination": "archive.example.test", "blocked": False}
STATION = {"run_id": RUN, "source_asset": "workstation-07", "healthy": True, "connected": True, "completed_steps": 3}
SERVICE = {"run_id": RUN, "available": True, "processed_orders": 6}
SHAPES = {"block_one_destination": RULE, "unblock_one_destination": RULE,
          "isolate_workstation": STATION, "reconnect_workstation": STATION, "restart_order_service": SERVICE}


@pytest.mark.parametrize("operation", sorted(control.PAIRS))
def test_every_registry_pair_is_sent_exactly_and_its_reply_shape_checked(monkeypatch, capsys, operation):
    shape = SHAPES.get(operation, view())
    body = {"run_id": RUN, "before": shape, "after": shape, "event_sequence": {"after": 4, "last": 5}}
    sent, result = run_program(monkeypatch, capsys, operation, body)
    assert sent == [("http://127.0.0.1:8001/control",
                     {"run_id": RUN, "action": operation, "target": actions.REGISTRY[operation].target})]
    assert result == {"status": 200, "result": body}
    assert control.valid_reply(operation, body, RUN)
    # Any other pair's shape is refused, in the container and again on the host.
    wrong = RULE if operation not in ("block_one_destination", "unblock_one_destination") else view()
    bad = {**body, "before": wrong, "after": wrong}
    assert run_program(monkeypatch, capsys, operation, bad)[1] == {"status": None}
    assert not control.valid_reply(operation, bad, RUN)


@pytest.mark.parametrize("activity", sorted(actions.PROBES))
def test_every_probe_activity_is_a_fixed_step(monkeypatch, capsys, activity):
    body = {"run_id": RUN, "orders_accepted": 2, "requests": [], "event_sequence": {"after": 4, "last": 9}}
    sent, result = run_program(monkeypatch, capsys, control.probe_operation(activity), body)
    assert sent == [("http://127.0.0.1:8001/operator/step", {"run_id": RUN, "activity": activity})]
    assert result["status"] == 200


@pytest.mark.parametrize("part,field,value", [("flow", "id", "other"), ("order_intake", "active", "laptop"),
                                              ("account", "enabled", "no")])
def test_controls_view_replies_are_exact(part, field, value):
    good = view()
    bad = view(**{part: (field, value)})
    body = {"run_id": RUN, "before": good, "after": bad, "event_sequence": {"after": 1, "last": 2}}
    assert not control.valid_reply("restrict_network_flow", body, RUN)
    assert not control.valid_reply("restrict_network_flow", {**body, "after": {**good, "run_id": "b" * 24}}, RUN)


@pytest.mark.parametrize("action", [name for name, entry in actions.REGISTRY.items()
                                    if not entry.executable or entry.reverses or entry.control is None])
def test_non_executable_or_reversal_action_is_refused_before_any_write(lab, action):
    async def check():
        executor, grant, proposal, report, evidence = await approved(lab)
        forged = {**proposal, "action": action, "target": actions.REGISTRY[action].target}
        result = await executor.execute(grant, forged, report, evidence)
        assert result["status"] == "denied" and result["reason"] == "denied_precondition", result
        assert executor.grants.expiry(grant) is not None  # the block's grant is not spent
    asyncio.run(check())
    assert not lab.transport.sent


def test_snapshot_reads_and_binds_the_control_state(lab):
    seen = []
    original = lab.transport.read
    def read(route, run_id):
        seen.append(route)
        return original(route, run_id)
    lab.transport.read = read
    async def check():
        executor, grant, proposal, report, evidence = await approved(lab)
        snapshot = await executor.snapshot(lab.run)
        assert snapshot["controls"] == evidence.controls and "controls" in seen
        lab.transport.after_read = lambda route, result: (
            {**result, "destination": {**result["destination"], "blocked": True}} if route == "controls" else result)
        with pytest.raises(execution.Stopped, match="incomplete"):
            await executor.snapshot(lab.run)  # /rules and /controls disagree
    asyncio.run(check())


def test_block_still_sends_exactly_one_control_and_one_helper_probe(lab):
    async def check():
        executor, grant, proposal, report, evidence = await approved(lab)
        result = await executor.execute(grant, proposal, report, evidence)
        assert result["status"] == "verified" and result["message"].startswith("Exact block_one_destination")
    asyncio.run(check())
    assert lab.transport.sent == [(control.BLOCK, lab.run), (PROBE, lab.run)]
    records = [json.loads(line) for line in (lab.journal.directory / "audit.jsonl").read_text().splitlines()]
    phases = [json.loads(record["details"])["phase"] for record in records if record["event_type"] == "warehouse_execution"]
    assert phases == ["execution_started", control.BLOCK, PROBE, "probe_checked", "outcome"]
