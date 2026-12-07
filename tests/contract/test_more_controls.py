"""More lab controls (OPT-2) and the labs' changes with no undo (OPT-7) in the shipped manifests: each new control
has its reviewed tier, exact target or target from the evidence, reversal (or the reason it has none) and policy; an
exact control the system holds for a set time and lifts itself names that time (decision D81); a targeted control
may say which flagged events name its target."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from integrations.contract import manifest as manifests
from integrations.contract.scan import compatible
from product.autonomy import AUTONOMY_KINDS
from product.reference_store import ReferenceStore

ROOT = Path(__file__).resolve().parents[2]
SYSTEMS = ("warehouse", "portal", "signin", "range")
# What each lab's MINOR release added (lab PR #18: warehouse 3.5.0, portal 1.3.0, sign-in 1.3.0, range 1.2.0).
NEW = {"warehouse": {"rate_limit_flow", "quarantine_export", "end_sessions", "wipe_staged_export"},
       "portal": {"rate_limit_partner_sync", "suspend_share_link", "purge_quarantined_file", "rotate_key"},
       "signin": {"purge_sessions"},
       "range": {"purge_quarantined_file", "rotate_key", "purge_sessions"}}


def shipped(system: str) -> dict:
    return json.loads((ROOT / "manifests" / system / "manifest.json").read_text(encoding="utf-8"))


def policy(system: str) -> dict:
    store = ReferenceStore(ROOT / "manifests" / system / "reference.json")
    policy_id = shipped(system)["reference"]["policy_id"]
    found = store.lookup("response_policies", policy_id)
    assert found["status"] == "ok", found
    return found["record"]


def named(data: dict, name: str) -> dict:
    return next(action for action in data["actions"] if action["name"] == name)


@pytest.mark.parametrize("system", SYSTEMS)
def test_every_new_control_is_in_the_manifest_and_its_policy_and_needs_a_person(system):
    data, record = shipped(system), policy(system)
    manifests.validate(data)
    offered = {action["name"] for action in data["actions"]}
    assert NEW[system] <= offered
    for name in NEW[system]:
        action = named(data, name)
        for item in (name, action["reversal"]):
            if item is not None:
                assert item in record["allowed_actions"] and item in record["approval_required_for"], item
        if "permanent_reason" in action:  # D74: never automatic, ranked last, after its reversible step
            assert action["autonomy"] is False and action["required_step"] in offered
            assert action["disruption"] > max(other["disruption"] for other in data["actions"] if other["reversal"])
            assert name not in record.get("autonomy", {}).get("eligible_actions", [])


@pytest.mark.parametrize("system", SYSTEMS)
def test_only_a_flow_restriction_and_a_rate_limit_run_automatically_and_the_policy_names_each(system):
    """D23, D33 and D81: the kinds the code allows, and each one the pinned policy names too."""
    data, record = shipped(system), policy(system)
    automatic = {action["name"] for action in data["actions"] if action["autonomy"]}
    assert all(named(data, name)["kind"] in AUTONOMY_KINDS for name in automatic)
    assert automatic == set(record["autonomy"]["eligible_actions"])


def test_the_flow_rate_limits_are_exact_and_the_portals_names_the_time_it_holds():
    """D81: a rate limit on one exact flow, for at most 300 seconds, lifted by the system itself."""
    warehouse, portal = named(shipped("warehouse"), "rate_limit_flow"), named(shipped("portal"), "rate_limit_partner_sync")
    for action in (warehouse, portal):
        assert action["kind"] == "rate_limit" and action["autonomy"] and "target_type" not in action
    assert "duration_seconds" not in warehouse  # the lab's gateway holds it 300 seconds; its request names no time
    assert portal["duration_seconds"] == 300
    limits = policy("portal")["limits"]["actions"]["rate_limit_partner_sync"]
    assert limits["automatic"]["max_duration_seconds"] == 300 == limits["hard"]["max_duration_seconds"]


@pytest.mark.parametrize("change", [
    lambda a: a.update(duration_seconds=0),
    lambda a: a.update(duration_seconds=86401),
    lambda a: a.update(duration_seconds="300"),
    lambda a: a.update(duration_seconds=True),
])
def test_a_timed_exact_control_names_one_time_within_a_day(change):
    data = shipped("portal")
    change(named(data, "rate_limit_partner_sync"))
    with pytest.raises(ValueError, match="duration_seconds"):
        manifests.validate(data)


@pytest.mark.parametrize("system, name", [("portal", "quarantine_document"),      # targeted: it names its longest
                                          ("portal", "rotate_key"),               # no undo
                                          ("warehouse", "restart_order_service")])  # a repair
def test_only_an_exact_reversible_control_names_a_time(system, name):
    data = shipped(system)
    named(data, name)["duration_seconds"] = 300
    with pytest.raises(ValueError):
        manifests.validate(data)


@pytest.mark.parametrize("when", [{}, {"bad path!": 1}, "read", {f"detail.f{n}": 1 for n in range(7)}])
def test_a_targeted_controls_target_when_is_a_match_of_event_paths(when):
    data = shipped("portal")
    named(data, "suspend_share_link")["target_when"] = when
    with pytest.raises(ValueError):
        manifests.validate(data)
    exact = shipped("portal")
    named(exact, "rotate_key")["target_when"] = {"event_type": "document_access"}  # an exact control takes none
    with pytest.raises(ValueError):
        manifests.validate(exact)


def test_a_timed_exact_control_is_compatible_only_with_a_system_that_holds_it_at_least_that_long():
    manifest = manifests.Manifest(shipped("portal"), ROOT / "manifests" / "portal", "d", "r", pinned=True)
    capabilities = {"actions": [], "probes": [{"name": name} for name in manifest.data["probes"]]}
    for action in manifest.actions:
        offer = {"name": action["name"], "kind": action["kind"], "target": action["target"],
                 "reversal": action["reversal"], "reverses": None}
        for key in ("target_type", "target_format", "parameters", "max_duration_seconds"):
            if key in action:
                offer[key] = copy.deepcopy(action[key])
        if action["name"] == "rate_limit_partner_sync":
            offer["max_duration_seconds"] = 300
        capabilities["actions"].append(offer)
        if action["reversal"]:
            capabilities["actions"].append({"name": action["reversal"], "kind": action["kind"], "target": action["target"],
                                            "reversal": None, "reverses": action["name"]})
    assert compatible(manifest, capabilities)
    limit = next(item for item in capabilities["actions"] if item["name"] == "rate_limit_partner_sync")
    limit["max_duration_seconds"] = 200
    assert not compatible(manifest, capabilities)
    del limit["max_duration_seconds"]
    assert not compatible(manifest, capabilities)
