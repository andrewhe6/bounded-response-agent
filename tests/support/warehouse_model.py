"""The warehouse lab's comparison as reviewed data (O7), for the declarative engine's equivalence tests.

`ACTIONS` and `COMPARISON` describe, with no code, what integrations/warehouse/impact.py and
integrations/warehouse/response.py compute: the flows (units) a completed gateway upload makes,
what each control stops, the mission and the business functions, rule C12 and the two-step plan,
and the approved change that covers a burst. `generic_comparison` runs them through
product/comparison.py on a warehouse capture, translating the lab's /controls and /health into the
engine's state the way the lab's agent-contract adapter does. O16b's manifest carries the same.
"""

from __future__ import annotations

from typing import Any, Mapping

from integrations.warehouse import actions
from integrations.warehouse.response import DESCRIPTIONS, POLICY_ID
from product.comparison import Model

WORKSTATION, BACKUP, HELPER = "workstation-07", "backup-station-01", "warehouse-helper"
ARCHIVE, ACCOUNT = actions.DESTINATION, actions.ACCOUNT
ON_WORKSTATION = {"match": {"source_asset": WORKSTATION}}


def _action(name: str, kind: str, **effect: Any) -> dict[str, Any]:
    entry = actions.REGISTRY[name]
    could_stop, disruption = DESCRIPTIONS[name]
    return {"name": name, "kind": kind, "target": entry.target, "disruption": entry.rank,
            "executable": entry.executable, "could_stop": could_stop, "mission_disruption": disruption, **effect}


ACTIONS = [
    _action("restrict_network_flow", "restrict_flow", stops=[{"host": WORKSTATION, "process": HELPER,
                                                              "destination": ARCHIVE}], target_observed="units"),
    _action("block_one_destination", "block_destination", stops=[{"destination": ARCHIVE}], target_observed="units"),
    _action("disable_account", "disable_account", stops=[{"account": ACCOUNT}], target_observed="units"),
    _action("activate_backup", "failover", stops=[], needs_suspicious=False, target_observed=ON_WORKSTATION),
    _action("isolate_workstation", "isolate_host", stops=[{"host": WORKSTATION}], target_observed=ON_WORKSTATION,
            requires={"when": {"control": "activate_backup"}, "name": "order_intake_on_backup (rule C12)",
                      "enabled_by": "activate_backup"}),
]

LANE_A_SUBMITS = {"all": [{"service": "order-service"},
                          {"any": [{"control": "activate_backup"}, {"not": {"control": "isolate_workstation"}}]}]}
COMPARISON = {
    "units": {
        "fields": ["host", "process", "account", "destination"],
        "from": {"match": {"event_type": "network_connection", "source_asset": "gateway", "outcome": "observed",
                           "detail.connection": "completed"},
                 "fields": {"host": "workstation_id", "process": "detail.process", "destination": "detail.destination"}},
        "enrich": {"account": {
            "events": {"match": {"event_type": "process_start"}, "key": {"host": "source_asset", "process": "detail.process"},
                       "value": "detail.account"},
            "baseline": {"table": "processes", "key": {"host": "host", "process": "process"}, "value": "account"}}},
        "approved": {"table": "approved_flows", "fields": ["host", "process", "destination"]},
        "anomalies": {"series": ["gateway_bytes_total", "gateway_requests_total"], "labels": {"outcome": "observed"},
                      "fields": ["host", "process", "destination"]},
        "label": "{host}/{process} as {account} > {destination}", "unknown": "an unknown account"},
    "mission": LANE_A_SUBMITS,
    "supported": {"all": [{"healthy": True}, {"service": "order-service"}, {"service": "workstation"}]},
    "functions": {
        "order-intake": {"works": LANE_A_SUBMITS, "moved": {
            "before": {"all": [{"not": {"control": "activate_backup"}}, {"not": {"control": "isolate_workstation"}}]},
            "after": {"all": [{"control": "activate_backup"}, {"service": "order-service"}]}, "effect": "moved_to_backup"}},
        "archive-reconciliation": {"works": {"all": [{"not": {"control": "isolate_workstation"}},
                                                     {"not": {"control": "block_one_destination"}}]}},
        "reporting": {"works": {"not": {"control": "block_one_destination"}}},
        "label-sync": {"works": {"not": {"control": "disable_account"}}}},
    "requests": {"event_type": "network_connection", "source_asset": "gateway",
                 "detail.destination": [ARCHIVE, "drop.example.test"]},
    "completed": {"outcome": "observed", "detail.connection": "completed"},
    "receipts": {"event_type": "destination_received", "source_asset": "external", "outcome": "observed"},
    "changes": {
        "match": {"event_type": "change_record"},
        "approved": {"all": [{"equals": {"path": "detail.status", "value": "approved"}},
                             {"equals": {"path": "outcome", "value": "observed"}}]},
        "run_path": "detail.run_id",
        "fixed": {"asset": {"path": "detail.scope", "value": WORKSTATION},
                  "process": {"path": "detail.process", "value": HELPER},
                  "destination": {"path": "detail.destination", "value": ARCHIVE},
                  "purpose": {"path": "detail.purpose", "value": "one-time inventory reconciliation"}},
        "scope": {"workstation_id": "detail.scope", "detail.process": "detail.process",
                  "detail.destination": "detail.destination", "run_id": "detail.run_id"},
        "bound": {"path": "detail.max_requests", "max": 36, "of": ["requests", "receipts"]},
        "limitation": "Recorded purpose is not independently verified; approval authenticity and payload remain unknown."},
    "names": {"suspicious": "suspicious_transfer_observed", "covered": "no_covering_change"},
    # The warehouse comparison's own (integrations/warehouse/response.py), the window's added by the engine.
    "uncertainties": ["The warehouse baseline remains provisional pending operator/team review.",
                      "Modeled processes and completed requests do not establish intent, payload safety or a clean host.",
                      "Change purpose and approval authenticity are recorded claims, not independently verified.",
                      "Predicted control effects come from the lab contract; the Execution agent verifies them with fresh probes."],
}
MODEL = Model(COMPARISON, ACTIONS, monitoring=actions.MONITORING, policy_id=POLICY_ID)


def state(context: Mapping[str, Any]) -> dict[str, Any] | None:
    """The lab's /controls and /health as the engine's state, as the adapter reports them."""
    try:
        controls, health = context["controls"], context["health"]
        return {"controls": {"restrict_network_flow": controls["flow"]["restricted"] is True,
                             "block_one_destination": controls["destination"]["blocked"] is True,
                             "disable_account": controls["account"]["enabled"] is False,
                             "activate_backup": controls["order_intake"]["active"] == BACKUP,
                             "isolate_workstation": controls["workstation"]["connected"] is False},
                "services": {"order-service": health["order_service"]["available"] is True,
                             "workstation": health["workstation"]["connected"] is True
                             and health["workstation"]["healthy"] is True},
                "healthy": health["healthy"] is True}
    except (KeyError, TypeError):
        return None


def generic_comparison(events: list, baseline: Mapping[str, Any], context: Mapping[str, Any]) -> dict[str, Any]:
    # OPT-1: the kinds, scopes and core options a connector adds to the engine's comparison, as the contract connector does
    from integrations.warehouse import actions as warehouse_actions
    from product import option_kinds
    return option_kinds.annotate(MODEL.compare(events, baseline, {
        "state": state(context), "run_id": context["run_id"], "latest_sequence": context["latest_sequence"],
        "dependencies": context.get("mission_dependencies") or [], "anomalies": context.get("anomalies"),
        "controls": context.get("controls"), "own": (context.get("carried") or {}).get("own")}),  # FIX-15
        warehouse_actions, warehouse_actions.SCOPES)


CANDIDATE_FIELDS = ("action", "target", "disruption_rank", "exact_target_observed", "supporting_event_ids",
                    "stops_flows", "leaves_open", "would_stop_observed_activity", "enables", "mission_requirement_met",
                    "affected_functions", "preconditions_hold", "failed_preconditions", "executable", "could_stop",
                    "mission_disruption")
TOP_FIELDS = ("completed_request_ids", "suspicious_flows", "suspicious_request_ids", "denied_or_failed_request_ids",
              "receipt_ids", "request_count", "full_run_in_window", "uncertainties")


def decisive(checked: Mapping[str, Any]) -> dict[str, Any]:
    """What the core and the model decide from: every candidate's checked fields, the flows, the
    requests and the change records' checks."""
    # OPT-1: the core's own options are the same in every comparison, so an engine's own isn't compared
    from product import option_kinds
    return {"candidates": [{key: item[key] for key in CANDIDATE_FIELDS} for item in checked["candidates"]
                           if not option_kinds.core(item["action"])],
            **{key: checked[key] for key in TOP_FIELDS},
            "changes": [(item["event_id"], item["checks"], item["scope_supported"]) for item in checked["change_records"]],
            "mission_supported": checked["mission"]["mission_supported"]}
