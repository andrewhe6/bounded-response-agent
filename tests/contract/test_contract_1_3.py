"""Agent contract 1.3.0 (section T, T9; decision D52): four targeted, reversible kinds that always need approval.

`block_client`, `end_sessions`, `reset_credential` and `quarantine_file` are information like every kind: the
kit serves them, a manifest may list them, attach's draft words them, and each applies a D3FEND technique. None
may run automatically: the code's kinds for that stay `restrict_flow` and `rate_limit` (D23, D33).
"""

from __future__ import annotations

import copy
import json

import pytest

import contract_kit
from bounded_agent import draft
from contract_kit.system import KINDS, ContractSystem, Health, TargetedAction
from integrations.contract.manifest import FORWARD_KINDS, validate
from product import techniques
from product.autonomy import AUTONOMY_KINDS

NEW = ("block_client", "end_sessions", "reset_credential", "quarantine_file")


def test_the_kit_the_schema_and_the_manifest_format_take_the_new_kinds():
    assert contract_kit.CONTRACT_VERSION == "1.4.0"
    enum = json.dumps(contract_kit.schema("capabilities"))
    for kind in NEW:
        assert kind in KINDS and f'"{kind}"' in enum and kind in FORWARD_KINDS and kind not in AUTONOMY_KINDS
        assert techniques.knowledge().kind(kind)["d3fend"], kind
        assert kind in draft.WORDING and kind in draft.TARGETED_WORDING


def test_a_system_serves_one_and_its_capabilities_validate():
    held: set[str] = set()
    system = ContractSystem(system="demo", event_prefix="dem", deployment_id="dep-0001", business_unit="units",
                            control_token="demo-control-token-0123456789",
                            health=lambda: Health(True, {"web": True}, 0), event_types=["login"],
                            functions=[{"id": "work", "label": "Work"}], counters=[])
    system.add_action(TargetedAction(
        name="block_one_client", kind="block_client", target_type="client", target_format="ip_address",
        target_description="one client address", description="Refuse every request from one client.", disruption=2,
        switch=lambda on, target, values: held.add(target) if on else held.discard(target),
        state=lambda target: target in held, max_duration_seconds=3600, reversal="unblock_one_client"))
    system.new_run()
    status, answer = system.handle("GET", "/capabilities", {})
    assert status == 200 and contract_kit.check(answer, "capabilities")
    assert {item["kind"] for item in answer["actions"]} == {"block_client", "reversal"}


def manifest_with(kind: str, autonomy: bool) -> dict:
    from integrations.contract.manifest import load
    data = copy.deepcopy(load("signin").data)
    action = copy.deepcopy(next(item for item in data["actions"] if item["name"] == "disable_account"))
    action.update(name=f"try_{kind}", kind=kind, reversal=f"undo_{kind}", autonomy=autonomy)
    action.pop("d3fend", None)
    data["actions"].append(action)
    return json.loads(json.dumps(data))


@pytest.mark.parametrize("kind", NEW)
def test_a_manifest_lists_each_and_none_may_run_automatically(kind):
    validate(manifest_with(kind, autonomy=False))
    with pytest.raises(ValueError, match="may run automatically"):
        validate(manifest_with(kind, autonomy=True))


def test_a_system_ends_a_control_by_its_own_act_and_says_why():
    held: set[str] = set()
    system = ContractSystem(system="demo", event_prefix="dem", deployment_id="dep-0001", business_unit="units",
                            control_token="demo-control-token-0123456789",
                            health=lambda: Health(True, {"web": True}, 0), event_types=["login"],
                            functions=[{"id": "work", "label": "Work"}], counters=[])
    system.add_action(TargetedAction(
        name="reset_password", kind="reset_credential", target_type="account", target_format="identifier",
        target_description="one account", description="The account must set a new password.", disruption=3,
        switch=lambda on, target, values: held.add(target) if on else held.discard(target),
        state=lambda target: target in held, reversal="cancel_reset"))
    run_id = system.new_run()
    headers = {"Authorization": "Bearer demo-control-token-0123456789"}
    status, applied = system.handle("POST", "/controls/reset_password", headers, json.dumps(
        {"operation_id": "OP-0000000000A1", "target": "dana", "run_id": run_id}).encode())
    assert status == 200 and applied["status"] == "applied" and held == {"dana"}
    event = system.end("reset_password", "dana", "password_changed")
    assert held == set() and event["detail"] == {"action": "reset_password", "target": "dana",
                                                 "operation_id": "OP-0000000000A1", "in_effect": False,
                                                 "reason": "password_changed"}
    assert system.end("reset_password", "dana", "password_changed") is None  # not in effect any more
    for bad in (("reset_password", "dana", "expired"), ("reset_password", None, "x"), ("nothing", "dana", "x")):
        with pytest.raises(ValueError):
            system.end(*bad)
    targets = system.handle("GET", "/controls", {})[1]["controls"]["reset_password"]["targets"]
    assert targets[0]["in_effect"] is False and targets[0]["changed_event"] == event["event_id"]
