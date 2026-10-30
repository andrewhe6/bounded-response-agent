"""Fixed educational cases and fault choices; never model-supplied instructions."""
MVP_CASES = {
    "mvp-monitor": {"title": "Observe: No Active Threat", "flow": "Compare six alternatives; monitoring is sufficient and changes no controls."},
    "mvp-egress": {"title": "Contain: External Destination", "flow": "Approve one external block, observe cooling and containment, then optionally request undo."},
    "mvp-flows": {"title": "Contain: Selected Network Flows", "flow": "Approve two declared threat-flow restrictions while retaining cooling telemetry."},
    "mvp-identity": {"title": "Contain: Compromised Identity", "flow": "Approve disabling one synthetic account and its sessions; preserve the monitoring identity."},
    "mvp-isolate": {"title": "Contain: Endpoint Isolation", "flow": "Approve isolation while an independent console preserves cooling monitoring."},
    "mvp-backup": {"title": "Preserve Cooling: Backup Then Isolate", "flow": "One approval: move monitoring to backup, verify three samples, isolate, then verify containment."},
    "mvp-conflict": {"title": "Refuse: Isolation Without Backup", "flow": "Required isolation would interrupt cooling and no backup exists; report no safe action."},
    "mvp-unknown": {"title": "Stop: Missing Identity and Provider Evidence", "flow": "Report insufficient evidence and skip the LLM request."},
}
FAULT_DETAILS = {
    "none": "Normal operation",
    "delayed_mission_failure": "Injected delayed mission failure → automatic rollback",
    "backup_failure": "Injected backup failure → isolation prevented",
    "rollback_failure": "Injected mission and rollback failure → recovery review",
}

RESPONSE_CASES = ("cooling-egress", "mvp-egress", "mvp-flows", "mvp-identity", "mvp-isolate", "mvp-backup")
FAULT_CASES = {"delayed_mission_failure": RESPONSE_CASES, "rollback_failure": RESPONSE_CASES,
    "backup_failure": ("mvp-backup",)}

DEFAULT_LIVE_SCENARIO = "mvp-egress"
CASE_DETAILS = {
    **MVP_CASES,
    "dependent": {"title":"Suspicious Command Review", "flow":"Retrieve evt-002, assess command patterns, then recommend human review."},
    "alternate": {"title":"Event List and Inspection", "flow":"List two recent events, inspect evt-003, then report the returned evidence."},
    "unknown": {"title":"Missing Event Handling", "flow":"Look up an unknown event, report not_found, and explain the evidence limitation."},
    "activity": {"title":"User and IP Activity Correlation", "flow":"Query seven days of user and source-IP activity, then report counts and time windows."},
    "mission-aware": {"title":"External Threat: Preserve Cooling", "flow":"Read context and policy, compare six alternatives under the original capability restrictions, then recommend scoped blocking."},
    "mission-conflict": {"title":"Lateral Threat: Cooling Conflict", "flow":"Compare six alternatives under the original restrictions; no_safe_action because isolation interrupts cooling."},
    "mission-unknown": {"title":"Missing Cooling Dependency Evidence", "flow":"Read policy, compare impacts, then report insufficient evidence. Live mode skips the LLM."},
}


def fault_allowed(scenario_id: str | None, fault: str) -> bool:
    return fault == "none" or scenario_id in FAULT_CASES.get(fault, ())
