"""C5e: activate_backup from approval to outcome on the vendored lab, offline."""

import pytest

from integrations.warehouse import control
from test_warehouse_executor import lab  # noqa: F401 - the vendored lab in process
from warehouse_e2e import arm_fault, assert_nothing_changes, execute, sent_controls

ACTION = "activate_backup"
ORDERS = control.probe_operation("orders")


def test_backup_is_verified_with_effect_and_mission_reported_separately(lab):
    result = execute(lab, ACTION)
    assert result["status"] == "verified", result
    assert result["control_took_effect"] is True and result["mission_requirements_met"] is True
    assert lab.transport.sent == [(ACTION, lab.run), (ORDERS, lab.run)]
    assert lab.labs["workstation"].backup is True and lab.orders.processed == 6 + 2
    last = [e for e in lab.orders.events if e["event_type"] == "network_connection"
            and e["detail"]["destination"] == "order-service"][-2:]
    assert {e["source_asset"] for e in last} == {"backup-station-01"}


def test_the_lab_fault_never_fires_on_activate_backup(lab):
    # Lab contract 2.1: an armed fault fires on the first forward control except activate_backup.
    arm_fault(lab)
    result = execute(lab, ACTION)
    assert result["status"] == "verified" and not lab.orders.fault


def test_an_order_service_failure_after_the_switch_rolls_back_without_claiming_the_mission(lab):
    # The lab's fault never fires here, so trusted test code fails the order service just before
    # the verification probe, as the fault would; the control itself still takes effect.
    def fail_orders(operation):
        if operation == ORDERS and lab.labs["workstation"].backup:
            lab.orders.fault = True
    lab.transport.before_write = fail_orders
    result = execute(lab, ACTION)
    assert result["status"] == "rolled_back" and result["reason"] == "mission_failed", result
    assert result["control_took_effect"] is True and result["mission_requirements_met"] is False
    assert result["rollback"] == "path_restored_mission_not_restored" and result["mission_restored"] is False
    assert sent_controls(lab) == [ACTION, "restore_primary"]
    assert lab.labs["workstation"].backup is False


def test_backup_already_active_is_refused_before_any_write(lab):
    lab.labs["workstation"].backup = True
    with pytest.raises(AssertionError, match="rejected"):
        execute(lab, ACTION)
    assert not lab.transport.sent


def test_stale_foreign_spent_or_other_grant_changes_nothing(lab):
    assert_nothing_changes(lab, ACTION)
