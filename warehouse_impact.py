"""Mission impact and response simulation for the warehouse lab. Pure functions with no I/O.

They predict, from a control state and the lab contract (version 2.1), what one registered action
would change and what verification probes would then show. A prediction is analysis, never
authority: Decision may use it to compare alternatives, and the Executor still verifies every
control with fresh observations. Anything unknown or incomplete gives a limitation, never a guess.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import warehouse_actions as actions

WORKSTATION, BACKUP = "workstation-07", "backup-station-01"
PROBES = ("helper", "reconcile", "orders")
CONTROL_PARTS = {"destination": {"name": actions.DESTINATION, "key": "blocked"},
                 "flow": {"id": actions.FLOW, "key": "restricted"},
                 "account": {"id": actions.ACCOUNT, "key": "enabled"},
                 "workstation": {"id": WORKSTATION, "key": "connected"}}
# What each control sets: (part, field, value).
EFFECTS = {
    "block_one_destination": ("destination", "blocked", True),
    "unblock_one_destination": ("destination", "blocked", False),
    "restrict_network_flow": ("flow", "restricted", True),
    "allow_network_flow": ("flow", "restricted", False),
    "disable_account": ("account", "enabled", False),
    "enable_account": ("account", "enabled", True),
    "isolate_workstation": ("workstation", "connected", False),
    "reconnect_workstation": ("workstation", "connected", True),
    "activate_backup": ("order_intake", "active", BACKUP),
    "restore_primary": ("order_intake", "active", WORKSTATION),
}
EFFECT_KINDS = ("none", "interrupted", "moved_to_backup")


def _limitation(action: Any, target: Any, reason: str) -> dict[str, Any]:
    return {"status": "limitation", "action": action if type(action) is str else None,
            "target": target if type(target) is str else None, "limitations": [reason]}


def _controls(state: Any) -> dict[str, Any] | None:
    """The control state, if it is complete and well formed; otherwise None."""
    if type(state) is not dict or set(state) != {"controls", "order_service_available"}:
        return None
    controls = state["controls"]
    if type(controls) is not dict or not set(CONTROL_PARTS) | {"order_intake"} <= set(controls):
        return None
    for part, rule in CONTROL_PARTS.items():
        item = controls[part]
        identity = "name" if part == "destination" else "id"
        if (type(item) is not dict or set(item) != {identity, rule["key"]}
                or item[identity] != rule.get("name", rule.get("id")) or type(item[rule["key"]]) is not bool):
            return None
    intake = controls["order_intake"]
    if type(intake) is not dict or set(intake) != {"active"} or intake["active"] not in (WORKSTATION, BACKUP):
        return None
    if type(state["order_service_available"]) is not bool:
        return None
    return {part: dict(controls[part]) for part in (*CONTROL_PARTS, "order_intake")}


def probe(activity: str, controls: dict[str, Any], available: bool) -> dict[str, Any]:
    """What one lab step would show under these controls (lab contract 2.1, step table)."""
    station = BACKUP if controls["order_intake"]["active"] == BACKUP else WORKSTATION
    connected = controls["workstation"]["connected"]
    if station == WORKSTATION and not connected:
        return {"orders_accepted": 0, "order_station": None, "requests": [], "receipts": 0,
                "denial": "workstation isolated"}
    result = {"orders_accepted": 2 if available else 0, "order_station": station,
              "requests": [], "receipts": 0, "denial": None}
    if activity == "orders":
        return result
    if not connected:
        return {**result, "denial": "workstation isolated"}
    if activity == "helper" and not controls["account"]["enabled"]:
        return {**result, "denial": "account disabled"}
    denied = controls["destination"]["blocked"] or (activity == "helper" and controls["flow"]["restricted"])
    return {**result, "requests": ["denied" if denied else "observed"], "receipts": 0 if denied else 1}


def mission_met(controls: dict[str, Any], available: bool) -> bool:
    """Order intake can submit and the order service accepts: the mission requirement."""
    return available and (controls["order_intake"]["active"] == BACKUP or controls["workstation"]["connected"])


def simulate_response(action: Any, state: Any, target: Any = None) -> dict[str, Any]:
    """Predict the control state, probes and mission requirement after one registered action.

    `state` is {"controls": a /controls view, "order_service_available": bool}. It changes nothing.
    """
    entry = actions.REGISTRY.get(action) if type(action) is str else None
    if entry is None:
        return _limitation(action, target, "Unknown action: no prediction is made.")
    if target is not None and target != entry.target:
        return _limitation(action, target, "The target is not this action's exact target.")
    controls = _controls(state)
    if controls is None:
        return _limitation(action, entry.target, "The control state is incomplete or malformed.")
    available = state["order_service_available"]
    # A repair restarts a failed order service and changes no control (lab contract 2.2).
    available_after = True if entry.repair else available
    after = deepcopy(controls)
    if action in EFFECTS:
        part, field, value = EFFECTS[action]
        after[part][field] = value
    before_probes = {name: probe(name, controls, available) for name in PROBES}
    after_probes = {name: probe(name, after, available_after) for name in PROBES}
    limitations = ["A prediction from the lab contract, not an observation; the Executor verifies with fresh probes."]
    if not available and not entry.repair:
        limitations.append(f"The order service is unavailable before the action; no containment restores it, "
                           f"only {actions.REPAIR}.")
    return {"status": "ok", "action": action, "target": entry.target,
            "already_in_effect": (action != actions.MONITOR and after == controls
                                  and (not entry.repair or available)),
            "controls_before": controls, "controls_after": after,
            "probes_before": before_probes, "probes_after": after_probes,
            "stops_helper_archive_requests": (before_probes["helper"]["requests"] == ["observed"]
                                              and after_probes["helper"]["requests"] != ["observed"]),
            "mission_requirement_met": mission_met(after, available_after),
            "limitations": limitations}


def _effect(record: dict[str, Any], prediction: dict[str, Any]) -> str | None:
    before, after = prediction["probes_before"], prediction["probes_after"]
    if record["function"] == "order-intake":
        if before["orders"]["orders_accepted"] == 2 and after["orders"]["orders_accepted"] < 2:
            return "interrupted"
        if (before["orders"]["order_station"] == WORKSTATION and after["orders"]["order_station"] == BACKUP
                and after["orders"]["orders_accepted"] == 2):
            return "moved_to_backup"
        return "none"
    if record["function"] == "archive-reconciliation":
        delivered = lambda result: result["requests"] == ["observed"]  # noqa: E731
        return "interrupted" if delivered(before["reconcile"]) and not delivered(after["reconcile"]) else "none"
    controls_before, controls_after = prediction["controls_before"], prediction["controls_after"]
    if record["function"] == "reporting":
        # Report uploads reach the archive through the gateway; only the destination block denies
        # them (lab contract 3.0.0).
        blocked = lambda controls: controls["destination"]["blocked"]  # noqa: E731
        return "interrupted" if not blocked(controls_before) and blocked(controls_after) else "none"
    if record["function"] == "label-sync":
        # The label sync on workstation-08 runs as svc-warehouse-helper (lab contract 3.0.0).
        enabled = lambda controls: controls["account"]["enabled"]  # noqa: E731
        return "interrupted" if enabled(controls_before) and not enabled(controls_after) else "none"
    return None


def analyze_mission_impact(action: Any, state: Any, dependencies: Any, target: Any = None) -> dict[str, Any]:
    """List each dependency record and the action's effect on it, with its disruption rank."""
    prediction = simulate_response(action, state, target)
    if prediction["status"] != "ok":
        return prediction
    if (type(dependencies) is not list or not dependencies
            or any(type(record) is not dict or not {"id", "function", "criticality"} <= set(record)
                   for record in dependencies)):
        return _limitation(action, prediction["target"], "The mission dependency records are missing or malformed.")
    entry = actions.REGISTRY[action]
    affected, limitations = [], list(prediction["limitations"])
    for record in dependencies:
        effect = _effect(record, prediction)
        if effect is None:
            limitations.append(f"No impact model for function {str(record['function'])[:60]}; effect unknown.")
        affected.append({"id": record["id"], "function": record["function"],
                         "criticality": record["criticality"], "effect": effect})
    return {"status": "ok", "action": action, "target": prediction["target"],
            "disruption_rank": entry.rank, "reverses": entry.reverses, "dependencies": affected,
            "mission_requirement_met": prediction["mission_requirement_met"],
            "limitations": limitations}
