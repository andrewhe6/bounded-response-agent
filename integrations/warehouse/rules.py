"""The warehouse's detection rules (decision D16): its named checks, its computed fields, and its
default rule pack, which the reviewed baseline (`detection_rules`) repeats.

The rules are data, evaluated by product/detection/rules.py. Three of them ask the reviewed
baseline through a check: whether a process runs as the baseline expects (R1), whether an upload's
flow is approved (R2), and whether an inventory read is within the baseline's readers and bound
(R3). The others need no baseline. Without a baseline (the reference is unavailable) nothing counts
as approved and the default pack runs, so detection fails toward review.
"""

from __future__ import annotations

import json
from typing import Any, Mapping

from integrations.warehouse import actions
from integrations.warehouse.impact import BaselineView
from product.detection.rules import RulePack, text

DEFAULT_RULES = [
    {"id": "R1", "kind": "alert",
     "title": "a process outside the baseline, with unknown approval, or as an unexpected account",
     "match": {"event_type": "process_start"}, "check": "process_unexpected",
     "summary": "new process {detail.process} started on {source_asset}{as_account}; {reason}",
     "techniques": ["T1036.005", "T1078"]},
    {"id": "R2", "kind": "alert", "title": "an upload on a flow the baseline doesn't approve",
     "match": {"event_type": "network_connection", "source_asset": "gateway"}, "check": "flow_unapproved",
     "summary": "{detail.process}'s upload to {detail.destination} {outcome_text}; the baseline doesn't approve "
                "that path",
     "techniques": ["T1041", "T1048", "T1567"]},
    {"id": "R4", "kind": "alert", "title": "a control refused or denied activity",
     "match": {"event_type": "network_connection", "source_asset": "gateway", "outcome": ["denied", "failed"]},
     "summary": "approved upload by {detail.process} to {detail.destination} {outcome_text}",
     "techniques": []},
    {"id": "R3", "kind": "alert", "title": "an inventory read beyond the baseline's readers or bound",
     "match": {"event_type": "db_query"}, "check": "read_unallowed",
     "summary": "{detail.process} as {detail.account} read {detail.rows} rows of {detail.table} ({detail.query}); "
                "the baseline doesn't allow that read",
     "techniques": ["T1005", "T1119", "T1213"]},
    {"id": "R4", "kind": "alert", "title": "a control refused or denied activity",
     "match": {"event_type": "control_denial"},
     "summary": "{source_asset} refused an activity: {detail.reason}",
     "techniques": []},
    {"id": "R5", "kind": "alert", "title": "a control changed outside Bounded Response",
     "match": {"event_type": "control_changed"},
     # OPT-2 (lab 3.5.0): the gateway lifts a flow rate limit by itself at its end; that lift is no one else's change
     "except": [{"event_type": "control_changed", "source_asset": "gateway", "detail.action": "lift_flow_rate_limit"}],
     "summary": "a control changed outside Bounded Response: {action_label} ({detail.target|80})",
     "techniques": ["T1685"]},
    {"id": "R6", "kind": "alert", "title": "the order service unavailable",
     "match": {"event_type": "health_condition", "detail.available": False},
     "summary": "the order service reports it is unavailable",
     "techniques": []},
    {"id": "I1", "kind": "info", "title": "an approved change recorded",
     "match": {"event_type": "change_record", "detail.status": "approved"},
     "summary": "approved change {detail.change_id} recorded for {detail.process}: {detail.purpose|80}",
     "techniques": []},
]


def process_unexpected(event: Mapping[str, Any], view: BaselineView) -> str | None:
    """Why a process start is outside the baseline, or None when the baseline expects it."""
    detail, source = event["detail"], event["source_asset"]
    process, account = detail.get("process"), detail.get("account")
    if detail.get("approved_status") == "unknown":
        return "its approval is unknown"
    if not view.approved(source, process):
        return "the baseline doesn't list it"
    if account is not None and account != view.account(source, process):
        return "the baseline doesn't expect that account"
    return None


def flow_unapproved(event: Mapping[str, Any], view: BaselineView) -> str | None:
    detail = event["detail"]
    if (event.get("workstation_id"), detail.get("process"), detail.get("destination")) in view.flows:
        return None
    return "the baseline doesn't approve that path"


def read_unallowed(event: Mapping[str, Any], view: BaselineView) -> str | None:
    detail, rows = event["detail"], event["detail"].get("rows")
    if (detail.get("process") in view.readers and detail.get("table") == view.table
            and detail.get("query") != "bulk_export" and type(rows) is int and rows <= view.max_rows):
        return None
    return "the baseline doesn't allow that read"


CHECKS = {"process_unexpected": process_unexpected, "flow_unapproved": flow_unapproved,
          "read_unallowed": read_unallowed}
FIELD_NAMES = ("as_account", "outcome_text", "action_label")
OUTCOME_TEXT: dict[Any, str] = {"observed": "went through", "denied": "was denied at the gateway"}


def fields(event: Mapping[str, Any]) -> dict[str, str]:
    """The computed summary fields: the account a process runs as, an upload's outcome in words, and
    a control's label."""
    detail = event.get("detail") or {}
    account = detail.get("account")
    return {"as_account": f" as {text(account)}" if account is not None else "",
            "outcome_text": OUTCOME_TEXT.get(event.get("outcome"), "failed"),
            "action_label": actions.label(detail.get("action"))}


def pack(rules: Any) -> RulePack:
    """A rule pack over the warehouse's checks and fields."""
    return RulePack(rules, CHECKS, fields, FIELD_NAMES)


DEFAULT_PACK = pack(DEFAULT_RULES)
_compiled: dict[str, RulePack] = {}


def pack_for(view: BaselineView) -> RulePack:
    """The reviewed baseline's rule pack, compiled once per content, or the default without one. A
    pack that doesn't validate falls back to the default too: detection never goes silent."""
    rules = view.rules
    if not rules:
        return DEFAULT_PACK
    try:
        key = json.dumps(rules, sort_keys=True)
    except (TypeError, ValueError):
        return DEFAULT_PACK
    compiled = _compiled.get(key)
    if compiled is None:
        try:
            compiled = pack(rules)
        except ValueError:
            compiled = DEFAULT_PACK
        _compiled.clear()
        _compiled[key] = compiled
    return compiled
