"""Bounded autonomy by kind (O17, decision D23): the code allowlists kinds of action, not names.

An action may run under a policy grant only when its kind is one the code allows (restricting one
exact flow), its connector's registry names it (the warehouse's code; a contract system's pinned
manifest), and the pinned policy names it too. Nothing else changes in the gate.
"""

from __future__ import annotations

import json
import shutil

import pytest

from contract_fixture import MANIFESTS, connected
from integrations.contract.manifest import validate
from integrations.warehouse import actions
from product import autonomy


def policy_naming(*names):
    return {"allowed_actions": ["continue_monitoring"], "approval_required_for": [],
            "autonomy": {"eligible_actions": list(names), "max_in_flight": 1, "max_per_window": 2,
                         "window_seconds": 600, "cooldown_seconds": 30, "review_due": "2099-01-01"}}


def test_the_code_allows_two_kinds_and_the_warehouse_keeps_its_one_action():
    # D23, and D33 (revision 9): a rate limit on one target, within the policy's automatic limits.
    assert autonomy.AUTONOMY_KINDS == {"restrict_flow", "rate_limit"}
    assert actions.AUTONOMY_ELIGIBLE == {"restrict_network_flow"}
    assert {name for name, kind in actions.KINDS.items() if kind in autonomy.AUTONOMY_KINDS} == {"restrict_network_flow"}


def test_a_contract_action_needs_its_kind_its_manifest_and_its_policy(tmp_path):
    catalog = connected(tmp_path).connector.catalog
    assert catalog.AUTONOMY_ELIGIBLE == {"restrict_export_flow"}
    # The policy may name only what the registry allows: another kind is dropped.
    assert autonomy.eligible_actions(policy_naming("restrict_export_flow", "revoke_key"), catalog) == [
        "restrict_export_flow"]
    assert autonomy.eligible_actions(policy_naming("revoke_key"), catalog) == []
    assert "always needs your approval" in autonomy.policy_refusal("revoke_key", policy_naming("revoke_key"),
                                                                    __import__("datetime").date(2026, 11, 18), catalog)
    # A manifest that doesn't list the restriction for autonomy: the policy alone isn't enough.
    folder = tmp_path / "manifests"
    shutil.copytree(MANIFESTS, folder)
    path = folder / "notes" / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["actions"][0]["autonomy"] = False
    path.write_text(json.dumps(data), encoding="utf-8")
    unlisted = connected(tmp_path / "b", manifests=folder).connector.catalog
    assert unlisted.AUTONOMY_ELIGIBLE == frozenset()  # and it is unpinned besides
    assert autonomy.eligible_actions(policy_naming("restrict_export_flow"), unlisted) == []


@pytest.mark.parametrize("kind", ["revoke_credential", "block_destination", "degrade", "isolate_host", "failover"])
def test_a_manifest_may_not_claim_autonomy_for_another_kind(kind):
    data = json.loads((MANIFESTS / "notes" / "manifest.json").read_text(encoding="utf-8"))
    data["actions"][1].update(kind=kind, autonomy=True)
    with pytest.raises(ValueError, match="only the rate_limit and restrict_flow kinds"):
        validate(data)
