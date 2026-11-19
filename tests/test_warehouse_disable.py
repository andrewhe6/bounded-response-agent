"""C5d: disable_account from approval to outcome on the vendored lab, offline."""

import pytest

from integrations.warehouse import control
from test_warehouse_executor import lab  # noqa: F401 - the vendored lab in process
from warehouse_e2e import arm_fault, assert_nothing_changes, execute, sent_controls

ACTION = "disable_account"
HELPER = control.probe_operation("helper")
STATIONS = ("workstation", "workstation-08")


def set_account(lab, enabled):
    """Change the account outside any control: the coordinator holds it (lab contract 3.0.0) and
    both stations keep the copy it propagated."""
    lab.orders.account_enabled = enabled
    for station in STATIONS:
        lab.labs[station].account_enabled = enabled


def test_disable_is_verified_with_effect_and_mission_reported_separately(lab):
    result = execute(lab, ACTION)
    assert result["status"] == "verified", result
    assert result["control_took_effect"] is True and result["mission_requirements_met"] is True
    assert lab.transport.sent == [(ACTION, lab.run), (HELPER, lab.run)]
    assert lab.orders.account_enabled is False
    assert all(lab.labs[station].account_enabled is False for station in STATIONS)
    # The helper never started: no new archive request and no new receipt; orders continued.
    assert lab.labs["external"].received == 3 and lab.orders.processed == 6 + 2
    denial = [e for e in lab.orders.events if e["event_type"] == "control_denial"]
    assert [e["detail"] for e in denial] == [{"reason": "account disabled"}]


def test_armed_fault_rolls_back_and_never_claims_the_mission_restored(lab):
    arm_fault(lab)
    result = execute(lab, ACTION)
    assert result["status"] == "rolled_back" and result["reason"] == "mission_failed", result
    assert result["control_took_effect"] is True and result["mission_requirements_met"] is False
    assert result["rollback"] == "path_restored_mission_not_restored" and result["mission_restored"] is False
    assert sent_controls(lab) == [ACTION, "enable_account"]
    assert lab.orders.account_enabled is True and lab.orders.fault
    assert all(lab.labs[station].account_enabled is True for station in STATIONS)


def test_a_disable_the_lab_does_not_apply_is_never_reported_as_effective(lab):
    # The read-back after the control still shows the account enabled.
    def still_enabled(operation, reply):
        if operation == ACTION:
            set_account(lab, True)
        return reply
    lab.transport.after_write = still_enabled
    result = execute(lab, ACTION)
    assert result["status"] == "failed" and result["reason"] == "apply_failed", result
    assert result["control_took_effect"] is None and result["mission_requirements_met"] is None
    assert sent_controls(lab) == [ACTION]  # nothing to reverse; never resent


def test_disabled_account_is_not_disabled_twice(lab):
    set_account(lab, False)
    with pytest.raises(AssertionError, match="rejected"):
        execute(lab, ACTION)
    assert not lab.transport.sent


def test_stale_foreign_spent_or_other_grant_changes_nothing(lab):
    assert_nothing_changes(lab, ACTION)
