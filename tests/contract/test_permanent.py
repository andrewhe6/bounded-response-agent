"""Changes with no undo (OPT-7, decision D74): a manifest's purge or rotation says why it can't be undone and names the
reversible step that must hold first; it is never automatic, never trusted code's pick nor contain first, never on a
real system, ranks above every reversible option, and approving it takes one more acknowledgement."""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timezone

import pytest

from contract_fixture import MANIFESTS
from integrations.contract import manifest as manifests
from integrations.contract.catalog import Catalog
from product import gate
from webapp import permanence

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
REASON = "The old secret is destroyed: whoever held a copy can't use it again."


def rotating() -> tuple[dict, dict]:
    """The notes fixture with one more action: a rotation of the ops key, once the key is revoked."""
    data = json.loads((MANIFESTS / "notes" / "manifest.json").read_text(encoding="utf-8"))
    reference = json.loads((MANIFESTS / "notes" / "reference.json").read_text(encoding="utf-8"))
    revoke = next(action for action in data["actions"] if action["name"] == "revoke_key")
    data["actions"].append({
        "name": "rotate_ops_key", "kind": "rotate_credential", "target": "key-ops", "reversal": None, "disruption": 6,
        "executable": True, "autonomy": False, "label": "Rotate key-ops", "reversal_label": None,
        "could_stop": "every use of key-ops's old secret, for good", "mission_disruption": "the ops runner gets a new key",
        "permanent_reason": REASON, "required_step": "revoke_key", "stops": copy.deepcopy(revoke["stops"]),
        "requires": {"when": {"control": "revoke_key"}, "name": "required_step_not_in_effect"}})
    policy = reference["response_policies"][0]
    policy["allowed_actions"].append("rotate_ops_key")
    policy["approval_required_for"].append("rotate_ops_key")
    return data, reference


def pinned(tmp_path, data, reference) -> manifests.Manifest:
    folder = tmp_path / "manifests" / "notes"
    folder.mkdir(parents=True)
    for name, value in (("manifest.json", data), ("reference.json", reference)):
        (folder / name).write_text(json.dumps(value), encoding="utf-8")
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()  # noqa: E731
    (tmp_path / "manifests" / "lock.json").write_text(json.dumps({"lock_version": 1, "systems": {"notes": {
        "manifest": digest(folder / "manifest.json"), "reference": digest(folder / "reference.json")}}}),
        encoding="utf-8")
    return manifests.load("notes", tmp_path / "manifests")


def test_a_permanent_action_loads_with_its_reason_and_its_step_and_ranks_last(tmp_path):
    data, reference = rotating()
    manifest = pinned(tmp_path, data, reference)
    assert manifest.pinned, manifest.problem
    catalog = Catalog(manifest)
    entry = catalog.forward("rotate_ops_key")
    assert entry is not None and entry.permanent == REASON and entry.required_step == "revoke_key"
    assert entry.reversal is None and catalog.FORWARD[-1].name == "rotate_ops_key"
    assert "rotate_ops_key" not in catalog.AUTONOMY_ELIGIBLE
    assert permanence.no_undo(catalog, "rotate_ops_key") == REASON
    assert permanence.no_undo(catalog, "revoke_key") is None and permanence.no_undo(catalog, "restart_exporter") is None
    assert "rotate_ops_key" in permanence.permanent_actions(catalog)
    assert catalog.policy_covers(reference["response_policies"][0])


def named(data):
    return next(action for action in data["actions"] if action["name"] == "rotate_ops_key")


@pytest.mark.parametrize("change", [
    lambda d: named(d).pop("permanent_reason"),                          # a rotation says why
    lambda d: named(d).update(permanent_reason="x" * 201),
    lambda d: named(d).update(kind="revoke_credential"),                  # only a purge or a rotation
    lambda d: named(d).update(reversal="unrotate", reversal_label="Unrotate"),
    lambda d: named(d).update(autonomy=True),
    lambda d: named(d).update(disruption=5),                              # above every reversible action
    lambda d: named(d).update(required_step="restart_exporter"),          # a repair isn't a reversible step
    lambda d: named(d).update(required_step="set_read_only"),             # another target
    lambda d: named(d).update(required_step="no_such_action"),
    lambda d: named(d).update(requires={"when": {"control": "set_read_only"}, "name": "x"}),  # its own step
    lambda d: named(d).update(requires={"when": {"control": "revoke_key"}, "name": "x", "enabled_by": "revoke_key"}),
    lambda d: next(a for a in d["actions"] if a["name"] == "revoke_key").update(required_step="revoke_key"),
])
def test_a_permanent_action_that_does_not_say_what_it_is_is_refused(change):
    data, _ = rotating()
    manifests.validate(copy.deepcopy(data))
    change(data)
    with pytest.raises(ValueError):
        manifests.validate(data)


def judged(catalog, policy, **options):
    return gate.judge({"operation": "rotate_ops_key", "target": "key-ops"}, catalog=catalog, policy=policy, now=NOW,
                      **options)


def test_the_gate_always_asks_a_person_and_refuses_trusted_code_and_a_real_system(tmp_path):
    data, reference = rotating()
    catalog = Catalog(pinned(tmp_path, data, reference))
    policy = reference["response_policies"][0]
    asked = judged(catalog, policy)
    assert asked["outcome"] == "approval" and "can't be undone" in asked["reason"]
    assert judged(catalog, policy, chosen_by="operator")["outcome"] == "approval"
    for options in ({"chosen_by": "trusted_code"}, {"chosen_by": "trusted_code", "contain_first": "R1"}):
        assert judged(catalog, {**policy, "contain_first_rules": ["R1"]}, **options)["outcome"] == "denied"
    real = {**policy, "consented_actions": ["revoke_key", "rotate_ops_key"]}
    assert judged(catalog, real)["outcome"] == "denied"
    assert "real system" in judged(catalog, real)["reason"]


def test_a_saved_option_never_has_a_change_with_no_undo_as_a_step(tmp_path):
    data, reference = rotating()
    manifest = pinned(tmp_path, data, reference)
    def option(operation):
        return {"system": "notes", "reviewed_on": "2026-12-06", "options": [{"name": "rotate", "reason": "x", "steps": [
            {"operation": operation, "parameters": {}, "duration_seconds": None, "when": "now", "within_seconds": None}]}]}
    assert manifests.validate_options(option("revoke_key"), manifest)
    with pytest.raises(ValueError):
        manifests.validate_options(option("rotate_ops_key"), manifest)
