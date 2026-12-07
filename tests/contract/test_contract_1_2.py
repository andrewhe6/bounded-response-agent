"""Agent contract 1.2.0 (Q17a, decision D44): declared protected targets.

A MINOR, additive release: a targeted action in `/capabilities` may list `protected_targets`, the
targets the system always refuses. A 1.1.0 answer stays valid; the kit refuses a protected target
before the system's own `eligible` check sees it, and serves the list; the contract connector reads
a 1.2.0 system as it reads 1.0.0 and 1.1.0 ones; and the system check (`verify-system`) fails a
protected target out of its format, or one the system holds.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

import contract_kit
from contract_kit.system import ContractSystem, Health, TargetedAction
from integrations.contract.conformance import verify
from signin_system import SignInSystem
from contract_client import client_for
from notes_system import READ_TOKEN as NOTES_READ_TOKEN
from contract_signin import CONTROL, READ
from notes_system import CONTROL_TOKEN, READ_TOKEN

DOCS = Path(__file__).resolve().parents[2] / "docs" / "contracts" / "agent-contract-v1"


def example(name: str) -> dict:
    return json.loads((DOCS / "examples" / name).read_text(encoding="utf-8"))


def test_a_1_1_answer_stays_valid_and_the_1_2_example_validates():
    assert contract_kit.CONTRACT_VERSION == "1.5.0"  # 1.3.0 (T9) adds kinds only, 1.4.0 (SPEED-2) a waiting read
    assert contract_kit.check(example("capabilities.targeted.json"), "capabilities")  # 1.1.0, unchanged
    assert contract_kit.check(example("capabilities.json"), "capabilities")           # 1.0.0, unchanged
    protected = example("capabilities.protected.json")
    contract_kit.check(protected, "capabilities")
    listed = {item["name"]: item.get("protected_targets") for item in protected["actions"]}
    assert listed == {"rate_limit_logins": ["127.0.0.1", "::1"], "disable_account": ["admin"],
                      "lift_login_limit": None, "enable_account": None}


@pytest.mark.parametrize("bad", [["198.51.100.7"] * 21, [7], [""], ["has space"], "127.0.0.1"])
def test_the_schema_refuses_a_protected_list_out_of_shape(bad):
    answer = copy.deepcopy(example("capabilities.protected.json"))
    answer["actions"][0]["protected_targets"] = bad
    with pytest.raises(ValueError):
        contract_kit.check(answer, "capabilities")


class Guarded:
    """A system on the kit whose rate limit protects one test address and records what `eligible` saw."""

    def __init__(self) -> None:
        self.seen: list[str] = []
        self.limited: set[str] = set()
        self.contract = ContractSystem("guarded", "grd", "dep-guarded-1", "requests",
                                       lambda: Health(True, "It serves.", {"web": True}, 0),
                                       control_token=CONTROL_TOKEN, read_token=READ_TOKEN, event_types=["login"])

        def eligible(target: str) -> bool:
            self.seen.append(target)
            return True
        self.contract.add_action(TargetedAction(
            "rate_limit_logins", "rate_limit", "client", "ip_address", "one client address", "Limit one client.", 1,
            lambda on, target, parameters: self.limited.add(target) if on else self.limited.discard(target),
            lambda target: target in self.limited, eligible=eligible, max_duration_seconds=300,
            protected_targets=("198.51.100.9", "::1"), reversal="lift_login_limit"))
        self.contract.new_run()

    def control(self, action: str, target: str, operation: str, **extra) -> tuple[int, dict]:
        body = {"operation_id": operation, "target": target, "run_id": self.contract.run_id, **extra}
        return self.contract.handle("POST", f"/controls/{action}", CONTROL, json.dumps(body).encode())


def test_a_protected_target_is_refused_before_the_system_sees_it():
    g = Guarded()
    status, answer = g.control("rate_limit_logins", "198.51.100.9", "OP-0000000000B1", duration_seconds=60)
    assert (status, answer["error"]) == (422, "invalid_target")
    assert g.seen == [] and g.limited == set()              # refused before `eligible`, nothing changed
    status, answer = g.control("rate_limit_logins", "198.51.100.7", "OP-0000000000B2", duration_seconds=60)
    assert status == 200 and answer["status"] == "applied" and g.seen == ["198.51.100.7"]
    # Lifting needs only a well-formed target, as before: a protected target can still be released.
    status, answer = g.control("lift_login_limit", "198.51.100.7", "OP-0000000000B3")
    assert status == 200 and answer["in_effect"] is False
    actions = {item["name"]: item for item in g.contract.handle("GET", "/capabilities", READ)[1]["actions"]}
    assert actions["rate_limit_logins"]["protected_targets"] == ["198.51.100.9", "::1"]
    assert "protected_targets" not in actions["lift_login_limit"]  # a reversal declares none


@pytest.mark.parametrize("targets", [("not-an-address",), ("198.51.100.9", "198.51.100.9"),
                                     tuple(f"198.51.100.{n}" for n in range(21)), ["198.51.100.9"]])
def test_the_kit_refuses_a_protected_target_out_of_its_format(targets):
    contract = ContractSystem("guarded", "grd", "dep-guarded-1", "requests",
                              lambda: Health(True, "It serves.", {}, 0), control_token=CONTROL_TOKEN)
    with pytest.raises(ValueError, match="protects at most"):
        contract.add_action(TargetedAction(
            "rate_limit_logins", "rate_limit", "client", "ip_address", "one client address", "Limit one client.", 1,
            lambda on, target, parameters: None, lambda target: False, protected_targets=targets))


def test_the_connector_reads_the_1_2_sign_in_app_and_the_check_passes_its_protected_targets(tmp_path):
    s = SignInSystem(read_token=NOTES_READ_TOKEN)
    s.sign_in("dana", "wrong-password", "198.51.100.7")
    settings, client = client_for(tmp_path, s.contract.handle)
    assert client.read("/ready")["contract_version"] == "1.5.0"
    offered = {item["name"]: item.get("protected_targets") for item in client.read("/capabilities")["actions"]}
    assert offered["rate_limit_logins"] == ["127.0.0.1", "::1"] and offered["disable_account"] == ["admin"]
    checks = {check.name: check for check in verify(settings, client)}
    assert checks["Protected targets"].status == "OK" and "8 declared by 6 action(s)" in checks["Protected targets"].detail
    assert not [name for name, check in checks.items() if check.status == "FAIL"]


def test_the_check_fails_a_protected_target_out_of_its_format_or_one_the_system_holds(tmp_path):
    s = SignInSystem(read_token=NOTES_READ_TOKEN)

    def out_of_format(method, target, headers, body):
        status, answer = s.contract.handle(method, target, headers, body)
        if target == "/capabilities":
            answer["actions"][0]["protected_targets"] = ["health-checker"]  # not an address
        return status, answer
    settings, client = client_for(tmp_path, out_of_format)
    check = {check.name: check for check in verify(settings, client)}["Protected targets"]
    assert check.status == "FAIL" and "rate_limit_logins protects a target out of its format" in check.detail

    s.contract.handle("POST", "/controls/rate_limit_logins", {"Authorization": "Bearer signin-control-token-9876543210"},
                      json.dumps({"operation_id": "OP-0000000000C1", "target": "198.51.100.7",
                                  "run_id": s.contract.run_id, "parameters": {"per_minute": 3},
                                  "duration_seconds": 60}).encode())

    def holds_one(method, target, headers, body):
        status, answer = s.contract.handle(method, target, headers, body)
        if target == "/capabilities":
            answer["actions"][0]["protected_targets"] = ["198.51.100.7"]  # a target it holds now
        return status, answer
    settings, client = client_for(tmp_path, holds_one)
    check = {check.name: check for check in verify(settings, client)}["Protected targets"]
    assert check.status == "FAIL" and "holds a target it declares protected" in check.detail
