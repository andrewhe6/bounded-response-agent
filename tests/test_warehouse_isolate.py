"""C5f: isolate_workstation after order intake moved to the backup, on the vendored lab, offline."""

import pytest

from integrations.warehouse import actions
from integrations.warehouse import control
from integrations.warehouse import executor as execution
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from test_warehouse_executor import lab  # noqa: F401 - the vendored lab in process
from warehouse_e2e import arm_fault, assert_nothing_changes, execute, fresh_run, sent_controls
from integrations.warehouse.response import reviewed_baseline

ACTION = "isolate_workstation"
HELPER = control.probe_operation("helper")


def on_backup(lab):
    """Trusted setup: order intake already moved to the backup (as an approved C5e would)."""
    lab.orders.operator("/control", {"run_id": lab.run, "action": "activate_backup",
                                     "target": actions.REGISTRY["activate_backup"].target})


def test_isolation_after_the_backup_is_verified_and_orders_continue(lab):
    on_backup(lab)
    result = execute(lab, ACTION)
    assert result["status"] == "verified", result
    assert result["control_took_effect"] is True and result["mission_requirements_met"] is True
    assert lab.transport.sent == [(ACTION, lab.run), (HELPER, lab.run)]
    assert lab.labs["workstation"].connected is False and lab.orders.processed == 6 + 2
    last = [e for e in lab.orders.events if e["event_type"] == "network_connection"
            and e["detail"]["destination"] == "order-service"][-2:]
    assert {e["source_asset"] for e in last} == {"backup-station-01"}
    assert lab.labs["external"].received == 3


def test_armed_fault_rolls_back_and_never_claims_the_mission_restored(lab):
    on_backup(lab)
    arm_fault(lab)
    result = execute(lab, ACTION)
    assert result["status"] == "rolled_back" and result["reason"] == "mission_failed", result
    assert result["control_took_effect"] is True and result["mission_requirements_met"] is False
    assert result["rollback"] == "path_restored_mission_not_restored" and result["mission_restored"] is False
    assert sent_controls(lab) == [ACTION, "reconnect_workstation"]
    assert lab.labs["workstation"].connected is True and lab.orders.fault


def test_isolation_while_intake_is_on_the_workstation_is_refused_everywhere(lab):
    # Response refuses it (rule C12) ...
    with pytest.raises(AssertionError, match="rule C12"):
        execute(lab, ACTION)
    assert not lab.transport.sent
    # ... and so does the Executor's own precondition, on any snapshot with intake on workstation-07.
    snapshot = {"data": {"events": [{"event_id": "evt-000001", "source_asset": "gateway",
                                     "workstation_id": "workstation-07", "event_type": "network_connection",
                                     "outcome": "observed", "detail": {
                                         "process": "warehouse-helper", "destination": actions.DESTINATION,
                                         "connection": "completed"}}]},
                "controls": {"order_intake": {"active": "workstation-07"}}}
    baseline = reviewed_baseline(ReferenceStore())
    assert execution.CHECKS[ACTION].precondition(snapshot, baseline) is False
    snapshot["controls"]["order_intake"]["active"] = "backup-station-01"
    assert execution.CHECKS[ACTION].precondition(snapshot, baseline) is True
    assert execution.CHECKS[ACTION].precondition(snapshot, None) is False  # no baseline, no evidence


def test_stale_foreign_spent_or_other_grant_changes_nothing(lab):
    fresh_run(lab, on_backup)
    assert_nothing_changes(lab, ACTION, setup=on_backup)
