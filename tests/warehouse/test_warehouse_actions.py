"""The warehouse action registry agrees with the reviewed policy and gates Response and grants (C4a)."""

import ast
import asyncio
import json
from dataclasses import replace
from pathlib import Path

import pytest

from integrations.contract import containers
from integrations.warehouse import actions
from product import option_kinds
from product.response import ResponseRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from fakes import FakeModel, final, settings
from warehouse_reads import DockerReads
from warehouse_selection import capture, selection
from warehouse_grants import WarehouseGrantAuthority

REPO = Path(__file__).resolve().parents[2]
POLICY = ReferenceStore(REPO / "reference" / "warehouse_reference.json").lookup(
    "response_policies", "POL-WH-RESPONSE")["record"]


def test_every_policy_action_is_registered_and_the_policy_is_covered():
    # OPT-5: the core's own options are allowed beside the registry's, and never need approval.
    # OPT-3: so are the adapter's container-level controls, which always need approval and this connector lacks.
    # OPT-2: and so are the controls the lab serves only through the adapter, which its manifest offers.
    assert set(POLICY["allowed_actions"]) <= (set(actions.REGISTRY) | set(option_kinds.CORE) | actions.CONTAINER_NAMES
                                              | actions.CONTRACT_ONLY)
    assert set(POLICY["approval_required_for"]) == (set(POLICY["allowed_actions"]) - {actions.MONITORING}
                                                    - set(option_kinds.CORE))
    assert actions.CONTAINER_NAMES == containers.NAMES
    manifest = json.loads((REPO / "manifests" / "warehouse" / "manifest.json").read_text(encoding="utf-8"))
    offered = {name for action in manifest["actions"] for name in (action["name"], action["reversal"]) if name}
    assert actions.CONTRACT_ONLY == offered - set(actions.REGISTRY) and actions.CONTRACT_ONLY <= set(POLICY["allowed_actions"])
    assert actions.policy_covers(POLICY)


def test_reviewed_policy_lists_the_six_actions_five_reversals_and_the_repair():
    # C4b: every alternative, every reversal and the repair are in the policy, and all but monitoring
    # need approval.
    containers_last = sorted(actions.CONTAINER_NAMES, key=POLICY["allowed_actions"].index)
    contract_only = sorted(actions.CONTRACT_ONLY, key=POLICY["allowed_actions"].index)
    assert POLICY["allowed_actions"] == ([entry.name for entry in actions.REGISTRY.values()] + list(option_kinds.CORE)
                                         + contract_only + containers_last)
    assert POLICY["approval_required_for"] == ([name for name in actions.REGISTRY if name != actions.MONITORING]
                                               + contract_only + containers_last)
    text = json.dumps(POLICY).lower()
    assert "unavailable" not in text and "no warehouse execution authority" not in text
    for entry in actions.FORWARD[1:]:
        assert f"{entry.name} {entry.target}" in POLICY["constraints"][1]


def test_pinned_policy_digest_and_version_are_recomputed_from_the_file():
    from integrations.warehouse import grant as warehouse_grant
    data = json.loads((REPO / "reference" / "warehouse_reference.json").read_text(encoding="utf-8"))
    record = next(item for item in data["response_policies"] if item["id"] == "POL-WH-RESPONSE")
    assert warehouse_grant._digest(record) == warehouse_grant.REVIEWED_POLICY_SHA256
    assert data["version"] == warehouse_grant.REVIEWED_REFERENCE_VERSION
    changed = {**record, "constraints": record["constraints"][:-1]}
    assert warehouse_grant._digest(changed) != warehouse_grant.REVIEWED_POLICY_SHA256


# The smallest policy the registry accepts: monitoring and every executable action, nothing else.
_EXECUTABLE = [entry.name for entry in actions.FORWARD if entry.executable] + [actions.REPAIR]
NARROW = {"allowed_actions": _EXECUTABLE, "approval_required_for": _EXECUTABLE[1:]}
# A hand-made policy for selection reasons, independent of what this build executes.
SMALL = {"allowed_actions": ["continue_monitoring", "block_one_destination"],
         "approval_required_for": ["block_one_destination"]}


def test_six_alternatives_in_disruption_order_with_exact_targets():
    assert [(entry.name, entry.target) for entry in actions.FORWARD] == [
        ("continue_monitoring", ""),
        ("restrict_network_flow", "workstation-07/warehouse-helper>archive.example.test"),
        ("block_one_destination", "archive.example.test"),
        ("disable_account", "svc-warehouse-helper"),
        ("activate_backup", "order-intake"),
        ("isolate_workstation", "workstation-07")]
    assert [entry.rank for entry in actions.FORWARD] == list(range(6))
    assert len(actions.REGISTRY) == 12
    assert actions.PROBES == {"helper", "orders", "reconcile"}  # never bulk


def test_every_reversal_pairs_back():
    for entry in actions.FORWARD:
        if entry.name == actions.MONITORING:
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


def test_the_repair_is_no_alternative_and_has_no_reversal():
    entry = actions.REGISTRY[actions.REPAIR]
    assert entry.repair and entry.executable and entry.target == "order-service"
    assert entry.control == entry.name and entry.reversal is None and entry.reverses is None
    assert entry.rank is None and entry.probes == ("orders",)
    assert entry not in actions.FORWARD and actions.forward(actions.REPAIR) is None
    assert actions.repair(actions.REPAIR) is entry and actions.repair("block_one_destination") is None
    # Response can neither select nor get a grant for it; only trusted code proposes it.
    assert "not policy-allowed" in actions.selectable(actions.REPAIR, POLICY)
    assert not actions.grantable(actions.REPAIR, "order-service", POLICY)
    # A policy that leaves it out doesn't cover this build, which can execute it.
    without = [name for name in POLICY["allowed_actions"] if name != actions.REPAIR]
    assert not actions.policy_covers({"allowed_actions": without, "approval_required_for": without[1:]})


def test_registry_is_plain_data_without_io():
    tree = ast.parse((REPO / "integrations" / "warehouse" / "actions.py").read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    # The kinds bounded autonomy allows (decision D23) are the core's constant, a pure import.
    assert imported == {"__future__", "dataclasses", "product", "product.autonomy"}  # OPT-1: product.option_kinds
    with pytest.raises(AttributeError):
        actions.REGISTRY["block_one_destination"].executable = False  # frozen


def test_policy_and_registry_disagreements_fail_closed():
    def changed(**fields):
        return {**NARROW, **fields}
    assert actions.policy_covers(NARROW)
    allowed, approval = NARROW["allowed_actions"], NARROW["approval_required_for"]
    assert not actions.policy_covers(changed(allowed_actions=[*allowed, "revoke_credentials"]))
    assert not actions.policy_covers(changed(allowed_actions=[a for a in allowed if a != actions.MONITORING]))
    assert not actions.policy_covers(changed(approval_required_for=[]))
    assert not actions.policy_covers(changed(approval_required_for=[*approval, actions.MONITORING]))
    assert not actions.policy_covers(changed(allowed_actions=allowed + allowed[:1]))
    assert not actions.policy_covers(changed(allowed_actions="block_one_destination"))
    assert not actions.policy_covers(None)
    # A reversal may be listed only with its action, and everything executable must be listed.
    without_block = [name for name in allowed if name != "block_one_destination"] + ["unblock_one_destination"]
    assert not actions.policy_covers(changed(allowed_actions=without_block, approval_required_for=without_block[1:]))
    assert not actions.policy_covers(changed(allowed_actions=[actions.MONITORING], approval_required_for=[]))
    # The reviewed policy minus one action leaves that action's reversal without it.
    full = [name for name in POLICY["allowed_actions"] if name != "disable_account"]
    assert not actions.policy_covers({"allowed_actions": full, "approval_required_for": full[1:]})


@pytest.mark.parametrize("name,target,expected", [
    ("block_one_destination", "archive.example.test", True),
    ("block_one_destination", "other.test", False),
    ("block_one_destination", "", False),
    ("continue_monitoring", "", False),
    ("unblock_one_destination", "archive.example.test", False),
    ("isolate_workstation", "workstation-07", actions.REGISTRY["isolate_workstation"].executable),
    ("restrict_network_flow", actions.FLOW, actions.REGISTRY["restrict_network_flow"].executable),
    ("restrict_network_flow", actions.DESTINATION, False),
    ("revoke_credentials", "svc-warehouse-helper", False),
    (None, "archive.example.test", False),
])
def test_only_an_executable_policy_action_with_its_exact_target_is_grantable(name, target, expected):
    assert actions.grantable(name, target, POLICY) is expected


def test_selection_reasons(monkeypatch):
    assert actions.selectable("continue_monitoring", POLICY) is None
    assert actions.selectable("block_one_destination", POLICY) is None
    # A reversal is never selectable, even though the policy lists it.
    assert "not policy-allowed" in actions.selectable("unblock_one_destination", POLICY)
    assert "not policy-allowed" in actions.selectable("revoke_credentials", POLICY)
    assert "not policy-allowed" in actions.selectable("isolate_workstation", SMALL)
    wide = {**SMALL, "allowed_actions": [*SMALL["allowed_actions"], "disable_account"]}
    assert "approval requirement" in actions.selectable("disable_account", wide)
    # Policy-allowed and approval-required, but this build cannot execute it (yet).
    for entry in actions.FORWARD:
        assert (actions.selectable(entry.name, POLICY) is None) is entry.executable
    switched_off(monkeypatch, "restrict_network_flow")
    assert "not executable" in actions.selectable("restrict_network_flow", POLICY)


def switched_off(monkeypatch, name):
    registry = dict(actions.REGISTRY)
    registry[name] = replace(registry[name], executable=False)
    monkeypatch.setattr(actions, "REGISTRY", registry)
    monkeypatch.setattr(actions, "FORWARD", tuple(e for e in registry.values()
                                                  if e.reverses is None and not e.repair))


def test_response_rejects_a_non_executable_action_without_a_retry(monkeypatch):
    switched_off(monkeypatch, "block_one_destination")
    async def check():
        report, client = await capture(DockerReads("suspicious"))
        model = FakeModel(final(selection("block_one_destination")), final(selection()))
        result = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "model_output_invalid" and result["proposal"] is None
        assert "not executable" in result["message"] and result["retryable"] is False
        assert len(model.requests) == 1
    asyncio.run(check())


def test_non_executable_action_gets_no_grant(monkeypatch):
    async def check():
        report, evidence = await capture(DockerReads("suspicious"))
        result = await ResponseRunner(FakeModel(final(selection("block_one_destination"))),
                                      evidence, settings()).run(report=report, evidence_digest=evidence.digest())
        proposal = result["proposal"]
        authority = WarehouseGrantAuthority()
        assert await authority.issue(proposal, report, evidence) is not None
        authority.clear()
        switched_off(monkeypatch, "block_one_destination")
        assert await authority.issue(proposal, report, evidence) is None
        assert authority._grants == {}
    asyncio.run(check())


def test_policy_outside_the_registry_stops_response_before_the_model(tmp_path):
    async def check():
        data = json.loads((REPO / "reference" / "warehouse_reference.json").read_text(encoding="utf-8"))
        data["response_policies"][0]["allowed_actions"].append("revoke_credentials")
        data["response_policies"][0]["approval_required_for"].append("revoke_credentials")
        ref = tmp_path / "warehouse.json"
        ref.write_text(json.dumps(data), encoding="utf-8")
        report, client = await capture(DockerReads("suspicious"), ReferenceStore(ref))
        model = FakeModel()
        result = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "insufficient_evidence" and not model.requests
    asyncio.run(check())
