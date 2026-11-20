"""Shared end-to-end helpers for C5c-C5f: approval to outcome on the vendored lab, offline.

Investigation and Response run with fake model replies; the grant authority, the Executor and the lab's
real state machine (tests/fixtures/warehouse_lab/service.py, in process) are the real ones.
"""

import asyncio
import json
from pathlib import Path

from integrations.warehouse import actions
from product.response import ResponseRunner
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from fakes import FakeModel, final, settings
from test_warehouse import model_for
from test_warehouse_response import selection
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import NEEDS_SUSPICIOUS_TRANSFER, WarehouseResponseEvidence, reviewed_baseline
from integrations.warehouse.impact import closes, suspicious_flows
from integrations.warehouse.executor import WarehouseExecutor
from integrations.warehouse.grant import WarehouseGrantAuthority


async def propose(lab, action):
    """Investigation and Response on the lab's current state; Response's fake model chooses `action`."""
    lab.refs.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(lab.refs)
    investigation = await WarehouseEvidence(lab.transport.reader, refs).capture(5)
    report = (await InvestigationRunner(model_for(), investigation, settings()).run(run_id=lab.run))["report"]
    evidence = await WarehouseResponseEvidence(lab.transport.reader, refs).capture(5, end=report["window_end"])
    # A containment cites suspicious transfers on the flows within its scope: ones it would stop.
    flows = suspicious_flows(evidence.data["events"], reviewed_baseline(refs))
    suspicious = [event_id for flow in flows if closes(action, flow) for event_id in flow["event_ids"]]
    choice = selection(action, event_ids=suspicious[-12:] if action in NEEDS_SUSPICIOUS_TRANSFER else ["evt-000001"])
    result = await ResponseRunner(FakeModel(final(choice)), evidence, settings()).run(
        report=report, evidence_digest=evidence.digest())
    assert result["status"] == "completed", result["message"]
    return result["proposal"], report, evidence


async def approve(lab, action):
    proposal, report, evidence = await propose(lab, action)
    grants = WarehouseGrantAuthority()
    grant = await grants.issue(proposal, report, evidence)
    assert grant is not None, "the approved proposal got no grant"
    return WarehouseExecutor(grants, lab.transport, lab.journal), grant, proposal, report, evidence


def execute(lab, action, change=None):
    """Approve `action`, optionally change something, then run the Executor once."""
    async def run():
        executor, grant, proposal, report, evidence = await approve(lab, action)
        if change:
            change(executor, grant, proposal, report, evidence)
        result = await executor.execute(grant, proposal, report, evidence)
        records = [json.loads(line) for line in (lab.journal.directory / "audit.jsonl").read_text().splitlines()]
        assert all(len(record["details"]) <= 500 for record in records)
        assert json.loads(records[-1]["details"])["phase"] == "outcome"
        assert lab.service.token() not in json.dumps(result) + json.dumps(records)
        return result
    return asyncio.run(run())


def sent_controls(lab):
    return [operation for operation, _ in lab.transport.sent if operation in actions.REGISTRY]


def arm_fault(lab):
    """The lab's own fault: it fires on the next forward control (never on activate_backup)."""
    lab.orders.operator("/operator/fault", {"run_id": lab.run, "operation": "arm_after_action"})


def fresh_run(lab, setup=None):
    """Reset the lab to a new run with three helper steps, then apply `setup` (trusted test code)."""
    lab.run = lab.orders.reset()["run_id"]
    for _ in range(3):
        lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "helper"})
    if setup:
        setup(lab)


def lab_state(lab):
    return lab.orders.get("/controls", {})


def assert_nothing_changes(lab, action, setup=None):
    """C5's third done-when: stale evidence, a foreign control, a spent grant or another
    action's grant changes nothing. Each case starts from a fresh run."""
    foreign_action = "restrict_network_flow" if action == "block_one_destination" else "block_one_destination"

    async def stale():
        executor, grant, proposal, report, evidence = await approve(lab, action)
        lab.orders.emit("order-service", "health_condition", {"available": True})
        return await executor.execute(grant, proposal, report, evidence)

    async def foreign():
        executor, grant, proposal, report, evidence = await approve(lab, action)
        lab.orders.operator("/control", {"run_id": lab.run, "action": foreign_action,
                                         "target": actions.REGISTRY[foreign_action].target})
        return await executor.execute(grant, proposal, report, evidence)

    async def spent():
        executor, grant, proposal, report, evidence = await approve(lab, action)
        assert await executor.grants.consume(grant, proposal, report, evidence)
        return await executor.execute(grant, proposal, report, evidence)

    async def other_grant():
        executor, grant, _, _, _ = await approve(lab, foreign_action)
        proposal, report, evidence = await propose(lab, action)
        return await executor.execute(grant, proposal, report, evidence)

    for case in (stale, foreign, spent, other_grant):
        fresh_run(lab, setup)
        sent = len(lab.transport.sent)
        before = lab_state(lab)
        result = asyncio.run(case())
        assert result["status"] == "denied", (case.__name__, result)
        assert result["control_took_effect"] is None and result["mission_requirements_met"] is None
        assert len(lab.transport.sent) == sent, case.__name__
        after = lab_state(lab)
        if case is foreign:  # only the foreign control itself changed the lab
            part = "flow" if foreign_action == "restrict_network_flow" else "destination"
            after = {**after, part: before[part]}
        assert after == before, case.__name__
