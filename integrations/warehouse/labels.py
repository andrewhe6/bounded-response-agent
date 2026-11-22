"""What the dashboard calls the warehouse lab's actions, checks, rules and functions (O3b).

The page names no system of its own: the connector's `describe()` hands it these plain-language
labels, the business count's name and the mission in one sentence. Display text only: nothing here
decides anything.
"""

from __future__ import annotations

from typing import Any

ACTIONS = {
    "restrict_network_flow": "Restrict the helper's archive flow",
    "block_one_destination": "Block archive.example.test",
    "disable_account": "Disable svc-warehouse-helper",
    "activate_backup": "Move order intake to the backup station",
    "isolate_workstation": "Isolate workstation-07",
    "allow_network_flow": "Lift the flow restriction",
    "unblock_one_destination": "Unblock archive.example.test",
    "enable_account": "Re-enable svc-warehouse-helper",
    "restore_primary": "Move order intake back to workstation-07",
    "reconnect_workstation": "Reconnect workstation-07",
    "restart_order_service": "Restart the order service",
}

PRECONDITIONS = {
    "suspicious_transfer_observed": "no open suspicious transfer it would stop",
    "no_covering_change": "an approved change covers the uploads",
    "order_intake_on_backup (rule C12)": "order intake is not on the backup (rule C12)",
}

RULES = {
    "R1": "Unknown process",
    "R2": "Upload outside the baseline",
    "R3": "Inventory read beyond the baseline",
    "R4": "Control denial",
    "R5": "Control changed outside Bounded Response",
    "R6": "Order service unavailable",
    "I1": "Approved change recorded",
}

FUNCTIONS = {
    "order-intake": "Order intake",
    "archive-reconciliation": "Archive reconciliation",
    "reporting": "Reporting",
    "label-sync": "Label sync",
}

BUSINESS = {"label": "Orders per minute", "unit": "orders"}
MISSION = "Order intake: orders reach the order service and are accepted."


def labels() -> dict[str, Any]:
    return {"actions": dict(ACTIONS), "preconditions": dict(PRECONDITIONS), "rules": dict(RULES),
            "functions": dict(FUNCTIONS)}
