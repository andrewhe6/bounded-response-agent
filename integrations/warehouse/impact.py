"""Mission impact and response simulation for the warehouse lab. Pure functions with no I/O.

They predict, from a control state and the lab contract (version 3), what one registered action
would change, what verification probes would then show, and which observed suspicious flows it
would stop. A prediction is analysis, never authority: Response may use it to compare alternatives,
and the Executor still verifies every control with fresh observations. Anything unknown or
incomplete gives a limitation, never a guess.

A flow is a host, a process, the account it runs as, and a destination. A suspicious flow is one a
completed gateway request used, that the reviewed baseline doesn't approve (M3c).
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from integrations.warehouse import actions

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
HELPER = "warehouse-helper"


class BaselineView:
    """The reviewed baseline's approved processes, flows and inventory reads, as lookups.

    Without a baseline (the reference is unavailable) nothing is approved: every process start,
    upload and inventory read is worth a review, so a missing baseline fails toward review.
    """

    def __init__(self, baseline: dict[str, Any] | None) -> None:
        baseline = baseline if type(baseline) is dict else {}
        self.processes = {(row["host"], row["process"]): row for row in baseline.get("processes") or []}
        self.flows = {(row["host"], row["process"], row["destination"])
                      for row in baseline.get("approved_flows") or []}
        reads = baseline.get("inventory_reads") or {}
        self.table, self.readers = reads.get("table"), set(reads.get("readers") or ())
        self.max_rows = reads.get("max_rows") or 0
        # The reviewed detection rules (reference 0.7.0); integrations/warehouse/rules.py runs them.
        self.rules = baseline.get("detection_rules") or None

    def account(self, host: Any, process: Any) -> str | None:
        """The account the baseline knows this process runs as, approved or not."""
        row = self.processes.get((host, process))
        return row["account"] if row else None

    def approved(self, host: Any, process: Any) -> bool:
        row = self.processes.get((host, process))
        return row is not None and row["approval"] == "approved"


def flow_label(flow: dict[str, Any]) -> str:
    """One flow in words: workstation-07/warehouse-helper as svc-warehouse-helper > drop.example.test."""
    return (f"{flow['host']}/{flow['process']} as {flow['account'] or 'an unknown account'} "
            f"> {flow['destination']}")


# The counter series an anomaly names a flow on (lab contract 3.1.0).
FLOW_SERIES = ("gateway_bytes_total", "gateway_requests_total")


def anomalous_flows(anomalies: Any) -> set[tuple[Any, Any, Any]]:
    """The flows, as (host, process, destination), that an alert anomaly on the gateway's counters
    names (N5c): an approved flow far above its learned rate, or over a reviewed limit."""
    flagged = set()
    for anomaly in anomalies or ():
        labels = anomaly.get("labels") if type(anomaly) is dict else None
        if (type(labels) is dict and anomaly.get("kind") == "alert" and anomaly.get("series") in FLOW_SERIES
                and labels.get("outcome") == "observed"):
            flagged.add((labels.get("host"), labels.get("process"), labels.get("destination")))
    return flagged


def suspicious_flows(events: list[dict[str, Any]], baseline: Any = None,
                     covered: Any = None, flagged: Any = None) -> list[dict[str, Any]]:
    """The run's suspicious flows, in order of first use: each completed gateway request on a flow
    the baseline doesn't approve, or on an approved flow an anomaly flagged (`flagged`, from
    `anomalous_flows`), unless `covered(event)` says an approved change covers it.

    A flow's account comes from the latest start of its process that names one (lab contract
    3.0.0), else from the baseline's processes, else it is unknown (None).
    """
    flagged = flagged or set()
    view = baseline if isinstance(baseline, BaselineView) else BaselineView(baseline)
    started: dict[tuple[Any, Any], str] = {}
    flows: dict[tuple[Any, ...], dict[str, Any]] = {}
    for event in events:
        detail = event["detail"]
        if event["event_type"] == "process_start" and type(detail.get("account")) is str:
            started[(event["source_asset"], detail.get("process"))] = detail["account"]
            continue
        if (event["event_type"] != "network_connection" or event["source_asset"] != "gateway"
                or event["outcome"] != "observed" or detail.get("connection") != "completed"):
            continue
        host, process, destination = event.get("workstation_id"), detail.get("process"), detail.get("destination")
        if (((host, process, destination) in view.flows and (host, process, destination) not in flagged)
                or (covered is not None and covered(event))):
            continue
        account = started.get((host, process)) or view.account(host, process)
        flow = flows.setdefault((host, process, account, destination), {
            "host": host, "process": process, "account": account, "destination": destination, "event_ids": []})
        flow["event_ids"].append(event["event_id"])
    return list(flows.values())


def open_under(flow: dict[str, Any], controls: dict[str, Any]) -> bool:
    """Whether a new request on this flow would still complete under these controls (lab contract
    3.0.0): an isolation stops everything on workstation-07, a disable everything running as
    svc-warehouse-helper, a block every archive request, and the restriction the helper's archive
    requests from workstation-07."""
    on_workstation = flow["host"] == WORKSTATION
    to_archive = flow["destination"] == actions.DESTINATION
    return not ((on_workstation and not controls["workstation"]["connected"])
                or (flow["account"] == actions.ACCOUNT and not controls["account"]["enabled"])
                or (to_archive and controls["destination"]["blocked"])
                or (on_workstation and flow["process"] == HELPER and to_archive and controls["flow"]["restricted"]))


# Every control open: the lab's state after a reset.
OPEN_CONTROLS = {"destination": {"name": actions.DESTINATION, "blocked": False},
                 "flow": {"id": actions.FLOW, "restricted": False},
                 "account": {"id": actions.ACCOUNT, "enabled": True},
                 "workstation": {"id": WORKSTATION, "connected": True},
                 "order_intake": {"active": WORKSTATION}}


def closes(action: Any, flow: dict[str, Any]) -> bool:
    """Whether this control by itself stops new requests on the flow, whatever else is in effect:
    the flow is within the control's scope."""
    if action not in EFFECTS:
        return False
    controls = deepcopy(OPEN_CONTROLS)
    part, field, value = EFFECTS[action]
    controls[part][field] = value
    return not open_under(flow, controls)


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


def simulate_response(action: Any, state: Any, target: Any = None, flows: Any = None) -> dict[str, Any]:
    """Predict the control state, probes and mission requirement after one registered action, and,
    given the run's suspicious flows (`suspicious_flows`), which of them it would stop.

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
    result = {"status": "ok", "action": action, "target": entry.target,
              "already_in_effect": (action != actions.INVESTIGATION and after == controls
                                    and (not entry.repair or available)),
              "controls_before": controls, "controls_after": after,
              "probes_before": before_probes, "probes_after": after_probes,
              "stops_helper_archive_requests": (before_probes["helper"]["requests"] == ["observed"]
                                                and after_probes["helper"]["requests"] != ["observed"]),
              "mission_requirement_met": mission_met(after, available_after),
              "limitations": limitations}
    if flows is not None:
        # M3c: each observed suspicious flow, open now and after the action. The action stops the
        # observed activity when some flow is open now and none would be open after it.
        outcomes = [{"flow": flow_label(flow), "event_ids": list(flow["event_ids"][:12]),
                     "open_before": open_under(flow, controls), "open_after": open_under(flow, after)}
                    for flow in flows]
        result["flows"] = outcomes
        result["stops_observed_flows"] = (any(item["open_before"] for item in outcomes)
                                          and not any(item["open_after"] for item in outcomes))
    return result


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
    """List each dependency record and the action's effect on it, with its disruption rank. The
    functions are the reference's: order intake on two lanes, archive reconciliation, reporting
    and label sync (reference 0.6.0)."""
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
