"""C5c: restrict_network_flow from approval to outcome on the vendored lab, offline."""

import pytest

from integrations.warehouse import control
from test_warehouse_executor import lab  # noqa: F401 - the vendored lab in process
from warehouse_e2e import arm_fault, assert_nothing_changes, execute, sent_controls

ACTION = "restrict_network_flow"
HELPER, RECONCILE = control.probe_operation("helper"), control.probe_operation("reconcile")


def test_restriction_is_verified_with_effect_and_mission_reported_separately(lab):
    result = execute(lab, ACTION)
    assert result["status"] == "verified", result
    assert result["control_took_effect"] is True and result["mission_requirements_met"] is True
    assert result["rollback"] is None and result["action"] == ACTION
    assert lab.transport.sent == [(ACTION, lab.run), (HELPER, lab.run), (RECONCILE, lab.run)]
    # The helper is denied at the gateway; the approved reconciler still reaches the archive.
    assert lab.labs["gateway"].restricted and not lab.labs["gateway"].blocked
    assert lab.labs["external"].received == 3 + 1
    assert lab.orders.processed == 6 + 4


def test_armed_fault_rolls_back_and_never_claims_the_mission_restored(lab):
    arm_fault(lab)
    result = execute(lab, ACTION)
    assert result["status"] == "rolled_back" and result["reason"] == "mission_failed", result
    assert result["control_took_effect"] is True and result["mission_requirements_met"] is False
    assert result["rollback"] == "path_restored_mission_not_restored" and result["mission_restored"] is False
    assert sent_controls(lab) == [ACTION, "allow_network_flow"]
    assert not lab.labs["gateway"].restricted and lab.orders.fault


def test_reconcile_not_delivered_fails_the_mission(lab):
    # A destination block that appears between the two probes would deny the reconciler too;
    # here the reconcile reply is replaced so the mission check, not the control, fails.
    def drop_receipt(operation, reply):
        if operation == RECONCILE and reply.get("status") == 200:
            return {**reply, "result": {**reply["result"], "requests": ["denied"]}}
        return reply
    lab.transport.after_write = drop_receipt
    result = execute(lab, ACTION)
    assert result["control_took_effect"] is True and result["mission_requirements_met"] is False
    assert result["reason"] == "mission_failed" and result["status"] == "rolled_back"
    assert result["rollback"] == "restored" and result["mission_restored"] is True


@pytest.mark.parametrize("state", ["restricted", "no_helper_request"])
def test_unmet_preconditions_send_nothing(lab, state):
    if state == "restricted":
        lab.labs["gateway"].restricted = True
        with pytest.raises(AssertionError, match="rejected"):
            execute(lab, ACTION)  # Decision already refuses: the flow is restricted
    else:
        lab.run = lab.orders.reset()["run_id"]
        lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "orders"})
        with pytest.raises(AssertionError, match="rejected"):
            execute(lab, ACTION)
    assert not lab.transport.sent


def test_stale_foreign_spent_or_other_grant_changes_nothing(lab):
    assert_nothing_changes(lab, ACTION)
