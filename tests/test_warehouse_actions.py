"""The warehouse action registry agrees with the reviewed policy and gates Decision and grants (C4a)."""

import ast
import asyncio
import json
from dataclasses import replace
from pathlib import Path

import pytest

import warehouse_actions as actions
from decision import DecisionRunner
from reference_store import ReferenceStore
from test_decision import FakeModel, final, settings
from test_warehouse import DockerReads
from test_warehouse_decision import capture, selection
from warehouse_grant import WarehouseGrantAuthority

REPO = Path(__file__).resolve().parents[1]
POLICY = ReferenceStore(REPO / "reference" / "warehouse_reference.json").lookup(
    "response_policies", "POL-WH-RESPONSE")["record"]


def test_every_policy_action_is_registered_and_the_policy_is_covered():
    assert set(POLICY["allowed_actions"]) <= set(actions.REGISTRY)
    assert set(POLICY["approval_required_for"]) == set(POLICY["allowed_actions"]) - {actions.MONITOR}
    assert actions.policy_covers(POLICY)


def test_six_alternatives_in_disruption_order_with_exact_targets():
    assert [(entry.name, entry.target) for entry in actions.FORWARD] == [
        ("continue_monitoring", ""),
        ("restrict_network_flow", "workstation-07/warehouse-helper>archive.example.test"),
        ("block_one_destination", "archive.example.test"),
        ("disable_account", "svc-warehouse-helper"),
        ("activate_backup", "order-intake"),
        ("isolate_workstation", "workstation-07")]
    assert [entry.rank for entry in actions.FORWARD] == list(range(6))
    assert len(actions.REGISTRY) == 11
    assert actions.PROBES == {"helper", "orders", "reconcile"}  # never bulk


def test_every_reversal_pairs_back():
    for entry in actions.FORWARD:
        if entry.name == actions.MONITOR:
            assert entry.control is None and entry.reversal is None and not entry.probes
            continue
        back = actions.REGISTRY[entry.reversal]
        assert back.reverses == entry.name and back.reversal is None and back.rank is None
        assert back.target == entry.target and back.control == back.name and entry.control == entry.name
        assert back.executable is entry.executable
        assert entry.probes and back.probes
    reversals = [entry for entry in actions.REGISTRY.values() if entry.reverses]
    assert len(reversals) == 5
    assert all(actions.REGISTRY[entry.reverses].reversal == entry.name for entry in reversals)
    assert all(actions.forward(entry.name) is None for entry in reversals)


def test_registry_is_plain_data_without_io():
    tree = ast.parse((REPO / "warehouse_actions.py").read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported == {"__future__", "dataclasses"}
    with pytest.raises(AttributeError):
        actions.REGISTRY["block_one_destination"].executable = False  # frozen


def test_policy_and_registry_disagreements_fail_closed():
    def changed(**fields):
        return {**POLICY, **fields}
    allowed, approval = POLICY["allowed_actions"], POLICY["approval_required_for"]
    assert not actions.policy_covers(changed(allowed_actions=[*allowed, "revoke_credentials"]))
    assert not actions.policy_covers(changed(allowed_actions=[a for a in allowed if a != actions.MONITOR]))
    assert not actions.policy_covers(changed(approval_required_for=[]))
    assert not actions.policy_covers(changed(approval_required_for=[*approval, actions.MONITOR]))
    assert not actions.policy_covers(changed(allowed_actions=allowed + allowed[:1]))
    assert not actions.policy_covers(changed(allowed_actions="block_one_destination"))
    assert not actions.policy_covers(None)
    # A reversal may be listed only with its action, and everything executable must be listed.
    assert not actions.policy_covers(changed(
        allowed_actions=[actions.MONITOR, "block_one_destination", "allow_network_flow"],
        approval_required_for=["block_one_destination", "allow_network_flow"]))
    assert not actions.policy_covers(changed(allowed_actions=[actions.MONITOR], approval_required_for=[]))


@pytest.mark.parametrize("name,target,expected", [
    ("block_one_destination", "archive.example.test", True),
    ("block_one_destination", "other.test", False),
    ("block_one_destination", "", False),
    ("continue_monitoring", "", False),
    ("unblock_one_destination", "archive.example.test", False),
    ("isolate_workstation", "workstation-07", False),
    ("restrict_network_flow", actions.FLOW, False),
    ("revoke_credentials", "svc-warehouse-helper", False),
    (None, "archive.example.test", False),
])
def test_only_an_executable_policy_action_with_its_exact_target_is_grantable(name, target, expected):
    assert actions.grantable(name, target, POLICY) is expected


def test_selection_reasons():
    assert actions.selectable("continue_monitoring", POLICY) is None
    assert actions.selectable("block_one_destination", POLICY) is None
    assert "not policy-allowed" in actions.selectable("isolate_workstation", POLICY)
    assert "not policy-allowed" in actions.selectable("unblock_one_destination", POLICY)
    wide = {**POLICY, "allowed_actions": [*POLICY["allowed_actions"], "disable_account"]}
    assert "approval requirement" in actions.selectable("disable_account", wide)
    wide["approval_required_for"] = [*POLICY["approval_required_for"], "disable_account"]
    assert "not executable" in actions.selectable("disable_account", wide)


def switched_off(monkeypatch, name):
    registry = dict(actions.REGISTRY)
    registry[name] = replace(registry[name], executable=False)
    monkeypatch.setattr(actions, "REGISTRY", registry)
    monkeypatch.setattr(actions, "FORWARD", tuple(e for e in registry.values() if e.reverses is None))


def test_decision_rejects_a_non_executable_action_without_a_retry(monkeypatch):
    switched_off(monkeypatch, "block_one_destination")
    async def check():
        report, client = await capture(DockerReads("suspicious"))
        model = FakeModel(final(selection("block_one_destination")), final(selection()))
        result = await DecisionRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "model_output_invalid" and result["proposal"] is None
        assert "not executable" in result["message"] and result["retryable"] is False
        assert len(model.requests) == 1
    asyncio.run(check())


def test_non_executable_action_gets_no_grant(monkeypatch):
    async def check():
        report, evidence = await capture(DockerReads("suspicious"))
        result = await DecisionRunner(FakeModel(final(selection("block_one_destination"))),
                                      evidence, settings()).run(report=report, evidence_digest=evidence.digest())
        proposal = result["proposal"]
        authority = WarehouseGrantAuthority()
        assert await authority.issue(proposal, report, evidence) is not None
        authority.clear()
        switched_off(monkeypatch, "block_one_destination")
        assert await authority.issue(proposal, report, evidence) is None
        assert authority._grants == {}
    asyncio.run(check())


def test_policy_outside_the_registry_stops_decision_before_the_model(tmp_path):
    async def check():
        data = json.loads((REPO / "reference" / "warehouse_reference.json").read_text(encoding="utf-8"))
        data["response_policies"][0]["allowed_actions"].append("revoke_credentials")
        data["response_policies"][0]["approval_required_for"].append("revoke_credentials")
        ref = tmp_path / "warehouse.json"
        ref.write_text(json.dumps(data), encoding="utf-8")
        report, client = await capture(DockerReads("suspicious"), ReferenceStore(ref))
        model = FakeModel()
        result = await DecisionRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "insufficient_evidence" and not model.requests
    asyncio.run(check())
