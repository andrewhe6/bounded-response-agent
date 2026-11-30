"""P2.6: operator-approved rollback of this instance's own verified action, on the vendored lab, offline."""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from starlette.testclient import TestClient

import server
from integrations.warehouse import actions
from integrations.warehouse import control
from integrations.warehouse.grant import REVIEWED_REFERENCE_VERSION
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from fakes import settings
from warehouse_lab import lab  # noqa: F401 - a fixture
from warehouse_backup import on_backup
from warehouse_e2e import approve, sent_controls
from webapp import deps
from integrations.warehouse import deps as warehouse_deps

FORWARD = ["restrict_network_flow", "block_one_destination", "disable_account", "activate_backup",
           "isolate_workstation"]


def rollback_for(result, *, minutes=15):
    entry = actions.forward(result["action"])
    created = datetime.now(timezone.utc)
    return {"rollback_id": "RBK-TEST01", "mode": "warehouse", "kind": "rollback",
            "action": entry.reversal, "target": entry.target, "reverses": entry.name,
            "run_id": result["run_id"], "source_proposal_id": result["proposal_id"],
            "control_event_id": result["control_event_id"], "created_at": created.isoformat(),
            "expires_at": (created + timedelta(minutes=minutes)).isoformat(), "approval_required": True}


async def verified(lab, action):
    if action == "isolate_workstation":
        on_backup(lab)
    executor, grant, proposal, report, evidence = await approve(lab, action)
    result = await executor.execute(grant, proposal, report, evidence)
    assert result["status"] == "verified", result
    assert result["control_event_id"] and result["run_id"] == lab.run
    return executor, result, evidence.references


def roll_back(lab, action, change=None):
    async def run():
        executor, result, references = await verified(lab, action)
        rollback = rollback_for(result)
        assert await executor.check_rollback(rollback) is None or change
        if change:
            rollback = change(lab, executor, rollback) or rollback
        grant = executor.grants.issue_rollback(rollback, references)
        sent = len(lab.transport.sent)
        outcome = await executor.rollback(grant, rollback) if grant else None
        return outcome, lab.transport.sent[sent:], executor, grant, rollback
    return asyncio.run(run())


@pytest.mark.parametrize("action", FORWARD)
def test_each_verified_action_rolls_back_with_path_and_mission_verified_separately(lab, action):
    outcome, sent, executor, grant, rollback = roll_back(lab, action)
    reversal = actions.REGISTRY[action].reversal
    assert outcome["status"] == "restored", outcome
    assert outcome["path_restored"] is True and outcome["mission_requirements_met"] is True
    assert outcome["action"] == reversal and outcome["reverses"] == action
    assert [operation for operation, _ in sent] == [reversal] + [
        control.probe_operation(probe) for probe in actions.REGISTRY[reversal].probes]
    assert executor.grants.expiry(grant) is None  # spent
    records = [json.loads(line) for line in (lab.journal.directory / "audit.jsonl").read_text().splitlines()]
    phases = [json.loads(r["details"])["phase"] for r in records if r["subject_id"] == "RBK-TEST01"]
    assert phases[0] == "rollback_execution_started" and phases[-1] == "rollback_outcome"
    assert lab.service.token() not in json.dumps(outcome) + json.dumps(records)


def test_an_undo_while_another_control_closes_the_path_is_verified_by_its_own_effect(lab):
    """FIX-12 on the warehouse, found in the demo's rehearsal: with the archive blocked, the account's undo probed
    the helper's path, which the block refused, and read as unverified though the account was enabled."""
    async def run():
        await verified(lab, "block_one_destination")
        lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "drop"})  # the demo's third attack
        executor, result, references = await verified(lab, "disable_account")
        rollback = rollback_for(result)
        assert await executor.check_rollback(rollback) is None
        grant = executor.grants.issue_rollback(rollback, references)
        sent = len(lab.transport.sent)
        return await executor.rollback(grant, rollback), lab.transport.sent[sent:]
    outcome, sent = asyncio.run(run())
    assert outcome["status"] == "restored" and outcome["held_by"] == ["block_one_destination"], outcome
    assert outcome["path_restored"] is True and outcome["mission_requirements_met"] is True
    assert outcome["message"] == ("Its control lifted, and the mission holds; the path stays closed by "
                                  "block_one_destination.")
    assert [operation for operation, _ in sent] == ["enable_account"]  # no probe the block would refuse
    controls = lab.transport.reader("/controls")
    assert controls["account"]["enabled"] is True and controls["destination"]["blocked"] is True
    records = [json.loads(line) for line in (lab.journal.directory / "audit.jsonl").read_text().splitlines()]
    skipped = [json.loads(r["details"]) for r in records if r["subject_id"] == "RBK-TEST01"
               and json.loads(r["details"])["phase"] == "probe_skipped"]
    assert len(skipped) == 1 and skipped[0]["held_by"] == ["block_one_destination"]


def test_a_failed_mission_is_reported_apart_from_the_restored_path(lab):
    def fail_orders(lab, executor, rollback):
        lab.orders.fault = True  # the order service fails after the verified block
    outcome, sent, *_ = roll_back(lab, "block_one_destination", fail_orders)
    assert outcome["status"] == "path_restored_mission_not_restored", outcome
    assert outcome["path_restored"] is True and outcome["mission_requirements_met"] is False
    assert not lab.labs["gateway"].blocked


@pytest.mark.parametrize("case,reason", [
    ("foreign_control", "denied_foreign_control"), ("not_in_effect", "denied_not_in_effect"),
    ("other_event", "denied_not_own_control"), ("other_run", "denied_precondition"),
    ("wrong_reversal", "denied_precondition"), ("spent", "denied_grant"),
    ("changed_after_grant", "denied_grant")])
def test_refusals_change_nothing(lab, case, reason):
    def change(lab, executor, rollback):
        if case == "foreign_control":  # undone and applied again from the lab CLI
            for action in ("unblock_one_destination", "block_one_destination"):
                lab.orders.operator("/control", {"run_id": lab.run, "action": action,
                                                 "target": actions.DESTINATION})
        elif case == "not_in_effect":
            lab.labs["gateway"].blocked = False  # changed outside any control
        elif case == "other_event":
            return {**rollback, "control_event_id": "evt-000001"}
        elif case == "other_run":
            lab.run = lab.orders.reset()["run_id"]
        elif case == "wrong_reversal":
            return {**rollback, "action": "allow_network_flow",
                    "target": actions.REGISTRY["allow_network_flow"].target}
    async def run():
        executor, result, references = await verified(lab, "block_one_destination")
        rollback = rollback_for(result)
        rollback = change(lab, executor, rollback) or rollback
        grant = executor.grants.issue_rollback(rollback, references)
        if case == "wrong_reversal":
            assert grant is None  # the grant authority refuses it too
            grant = executor.grants.issue_rollback(rollback_for(result), references)
        if case == "spent":
            assert await executor.grants.consume_rollback(grant, rollback)
        if case == "changed_after_grant":
            rollback = {**rollback, "rollback_id": "RBK-OTHER"}
        before = lab.orders.get("/controls", {}) if case != "other_run" else None
        sent = len(lab.transport.sent)
        outcome = await executor.rollback(grant, rollback)
        assert lab.transport.sent[sent:] == []
        if before:
            assert lab.orders.get("/controls", {}) == before
        return outcome
    outcome = asyncio.run(run())
    assert outcome["status"] == "denied" and outcome["reason"] == reason, outcome
    assert outcome["path_restored"] is None and outcome["mission_requirements_met"] is None


def test_forward_and_rollback_grants_never_cross(lab):
    async def run():
        executor, result, references = await verified(lab, "block_one_destination")
        rollback = rollback_for(result)
        # A rollback grant cannot run a forward action (the backup: with the helper's flow blocked,
        # no other control is eligible) ...
        _, _, proposal, report, evidence = await approve(lab, "activate_backup")
        grant = executor.grants.issue_rollback(rollback, references)
        assert not await executor.grants.consume(grant, proposal, report, evidence)
        # ... and a forward grant cannot run a rollback.
        executor2, forward_grant, *_ = await approve(lab, "activate_backup")
        assert not await executor2.grants.consume_rollback(forward_grant, rollback)
        # An expired rollback proposal gets no grant.
        assert executor.grants.issue_rollback(rollback_for(result, minutes=-1), references) is None
    asyncio.run(run())
    assert sent_controls(lab) == ["block_one_destination"]


def test_a_changed_policy_gets_no_rollback_grant(lab, tmp_path):
    async def run():
        executor, result, _ = await verified(lab, "block_one_destination")
        changed = tmp_path / "changed.json"
        changed.write_text(Path("reference/warehouse_reference.json").read_text(encoding="utf-8")
                           .replace(REVIEWED_REFERENCE_VERSION, "9.9.9-test"), encoding="utf-8")
        assert executor.grants.issue_rollback(rollback_for(result), ReferenceStore(changed)) is None
    asyncio.run(run())


@pytest.fixture
def dashboard(lab, monkeypatch):
    """A verified block through the dashboard, with the lab's Execution agent and journal."""
    executor, grant, proposal, report, evidence = asyncio.run(approve(lab, "block_one_destination"))
    monkeypatch.setattr(deps, "grant_authority", lambda connector: executor.grants)
    monkeypatch.setattr(warehouse_deps, "WarehouseExecutor", lambda *a, **k: executor)
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: lab.journal)
    monkeypatch.setattr(warehouse_deps, "WarehouseResponseEvidence", lambda: evidence)
    monkeypatch.setattr(deps, "load_settings", settings)
    async def response(*_):
        return {"status": "completed", "message": "Reviewed", "proposal": proposal, "trace": [],
                "api_rounds": 1, "model_tool_calls": 0, "model": "test"}
    monkeypatch.setattr(deps, "run_live_response", response)
    app = server.create_app()
    app.state.investigation_state.update(status="completed", mode="warehouse", report=report)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        assert browser.portal.call(app.state.response_only).status_code == 202
        browser.portal.call(lambda: app.state.response_task)
        exact = {k: proposal[k] for k in ("proposal_id", "action", "target")}
        assert browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
        browser.portal.call(lambda: app.state.executor_task)
        assert browser.get("/api/executor").json()["status"] == "verified"
        # What Request rollback sends: the undo candidate's key, action and target.
        app.state.undo_request = {k: browser.get("/api/rollback").json()["source"][k]
                                  for k in ("key", "action", "target")}
        yield browser, app, exact


def audit_types(lab):
    return [json.loads(line)["event_type"] for line in (lab.journal.directory / "audit.jsonl").read_text().splitlines()]


def test_dashboard_rollback_needs_an_exact_operator_approval(lab, dashboard):
    browser, app, exact = dashboard
    state = browser.get("/api/rollback").json()
    assert state["status"] == "available" and state["available"] is True
    assert browser.post("/api/rollback/request", json={**app.state.undo_request, "action": "isolate_workstation"}).status_code == 409
    assert browser.post("/api/rollback/request", json={**app.state.undo_request, "extra": 1}).status_code == 400
    proposed = browser.post("/api/rollback/request", json=app.state.undo_request)
    assert proposed.status_code == 200, proposed.text
    rollback = proposed.json()["proposal"]
    assert rollback["action"] == "unblock_one_destination" and rollback["reverses"] == "block_one_destination"
    assert rollback["control_event_id"] and "grant" not in json.dumps(proposed.json())
    assert len(lab.transport.sent) == 2  # proposing changed nothing
    review = {k: rollback[k] for k in ("rollback_id", "action", "target")}
    assert browser.post("/api/rollback/review", json={**review, "target": "other", "choice": "approve"}).status_code == 409
    started = browser.post("/api/rollback/review", json={**review, "choice": "approve"})
    assert started.status_code == 202 and "grant" not in json.dumps(started.json()).replace("grant_", "")
    browser.portal.call(lambda: app.state.rollback_task)
    done = browser.get("/api/rollback").json()
    assert done["status"] == "restored", done
    assert done["result"]["path_restored"] is True and done["result"]["mission_requirements_met"] is True
    assert sent_controls(lab) == ["block_one_destination", "unblock_one_destination"]
    assert not lab.labs["gateway"].blocked
    assert app.state.investigation_state["status"] == "stale_evidence"
    # One use: nothing is left to roll back or approve.
    assert browser.post("/api/rollback/review", json={**review, "choice": "approve"}).status_code == 409
    assert browser.post("/api/rollback/request", json=app.state.undo_request).status_code == 409
    types = audit_types(lab)
    assert types.count("warehouse_rollback_proposed") == types.count("warehouse_rollback_approved") == 1


def test_dashboard_rejection_changes_nothing(lab, dashboard):
    browser, app, exact = dashboard
    rollback = browser.post("/api/rollback/request", json=app.state.undo_request).json()["proposal"]
    review = {k: rollback[k] for k in ("rollback_id", "action", "target")}
    assert browser.post("/api/rollback/review", json={**review, "choice": "reject"}).json()["status"] == "rejected"
    assert app.state.grants._grants == {}
    assert sent_controls(lab) == ["block_one_destination"] and lab.labs["gateway"].blocked
    assert "warehouse_rollback_rejected" in audit_types(lab)
    # The operator may ask again later.
    assert browser.post("/api/rollback/request", json=app.state.undo_request).status_code == 200


def test_dashboard_refuses_a_rollback_after_a_foreign_control(lab, dashboard):
    browser, app, exact = dashboard
    for action in ("unblock_one_destination", "block_one_destination"):  # the same control, outside Bounded Response
        lab.orders.operator("/control", {"run_id": lab.run, "action": action, "target": actions.DESTINATION})
    refused = browser.post("/api/rollback/request", json=app.state.undo_request)
    assert refused.status_code == 409 and "denied_foreign_control" in refused.json()["error"]
    assert sent_controls(lab) == ["block_one_destination"]


def test_nothing_else_starts_while_a_rollback_runs(lab, dashboard, monkeypatch):
    # A running rollback holds the lab: no new analysis, review, choice or execution may start.
    browser, app, exact = dashboard
    executor = warehouse_deps.WarehouseExecutor()
    original, release = executor.rollback, []
    async def paused(*args):
        while not release:
            await asyncio.sleep(0.01)
        return await original(*args)
    monkeypatch.setattr(executor, "rollback", paused)
    rollback = browser.post("/api/rollback/request", json=app.state.undo_request).json()["proposal"]
    review = {k: rollback[k] for k in ("rollback_id", "action", "target")}
    assert browser.post("/api/rollback/review", json={**review, "choice": "approve"}).status_code == 202
    assert browser.get("/api/rollback").json()["status"] == "running"
    assert browser.post("/api/analysis/start", json={"minutes": 5, "mode": "warehouse"}).status_code == 409
    assert browser.portal.call(app.state.investigation_only, 5).status_code == 409
    assert browser.portal.call(app.state.response_only).status_code == 409
    assert browser.post("/api/response/review", json={**exact, "choice": "approve"}).status_code == 409
    assert browser.post("/api/rollback/request", json=app.state.undo_request).status_code == 409
    release.append(True)
    browser.portal.call(lambda: app.state.rollback_task)
    assert browser.get("/api/rollback").json()["status"] == "restored"
    assert sent_controls(lab) == ["block_one_destination", "unblock_one_destination"]
