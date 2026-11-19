"""Detection rules as reviewed data (N5b, decision D16).

The rules moved from Python into the reviewed baseline's `detection_rules`, evaluated by
product/detection/rules.py. `legacy_classify` below is the MVP's Python classifier, kept here as the
oracle: every recorded and contract event gets the same rule, kind and summary from the data.
"""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from fake_connector import KioskConnector, KioskSystem
from integrations.warehouse import actions, rules
from integrations.warehouse.impact import BaselineView
from integrations.warehouse.watch import RULES, classify, reviewed_baseline
from product.detection.rules import RulePack
from product.detection.rules import text as _text
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore

REPO = Path(__file__).resolve().parents[1]
CONTRACT = REPO / "integrations" / "warehouse" / "contract" / "examples"


def legacy_classify(event: dict[str, Any], baseline: BaselineView | dict[str, Any] | None = None
                    ) -> tuple[str, str, str] | None:
    """The MVP's classifier (M3b), unchanged: the oracle for the data rules."""
    view = baseline if isinstance(baseline, BaselineView) else BaselineView(baseline)
    kind, detail, source = event["event_type"], event["detail"], event["source_asset"]
    if kind == "process_start":
        process, account = detail.get("process"), detail.get("account")
        why = ("its approval is unknown" if detail.get("approved_status") == "unknown" else
               "the baseline doesn't list it" if not view.approved(source, process) else
               "the baseline doesn't expect that account"
               if account is not None and account != view.account(source, process) else None)
        if why is None:
            return None
        named = f" as {_text(account)}" if account is not None else ""
        return "R1", "alert", f"new process {_text(process)} started on {_text(source)}{named}; {why}"
    if kind == "network_connection" and source == "gateway":
        process, destination = detail.get("process"), detail.get("destination")
        outcome = {"observed": "went through", "denied": "was denied at the gateway"}.get(event["outcome"], "failed")
        if (event.get("workstation_id"), process, destination) not in view.flows:
            return "R2", "alert", (f"{_text(process)}'s upload to {_text(destination)} {outcome}; the baseline "
                                   "doesn't approve that path")
        if event["outcome"] != "observed":
            return "R4", "alert", f"approved upload by {_text(process)} to {_text(destination)} {outcome}"
        return None
    if kind == "db_query":
        rows = detail.get("rows")
        if (detail.get("process") in view.readers and detail.get("table") == view.table
                and detail.get("query") != "bulk_export" and type(rows) is int and rows <= view.max_rows):
            return None
        return "R3", "alert", (f"{_text(detail.get('process'))} as {_text(detail.get('account'))} read "
                               f"{_text(rows)} rows of {_text(detail.get('table'))} ({_text(detail.get('query'))}); "
                               "the baseline doesn't allow that read")
    if kind == "control_denial":
        return "R4", "alert", f"{_text(source)} refused an activity: {_text(detail.get('reason'))}"
    if kind == "control_changed":
        return "R5", "alert", (f"a control changed outside the agent: {actions.label(detail.get('action'))} "
                               f"({_text(detail.get('target'), 80)})")
    if kind == "health_condition" and detail.get("available") is False:
        return "R6", "alert", "the order service reports it is unavailable"
    if kind == "change_record" and detail.get("status") == "approved":
        return "I1", "info", (f"approved change {_text(detail.get('change_id'))} recorded for "
                              f"{_text(detail.get('process'))}: {_text(detail.get('purpose'), 80)}")
    return None


def recorded_events() -> list[dict[str, Any]]:
    """Every event in the recorded evidence W01-W09 and in the vendored contract's examples."""
    found = []
    paths = sorted((REPO / "warehouse" / "evidence").rglob("events.json")) + sorted(CONTRACT.glob("events-*.json"))
    for path in paths:
        found += json.loads(path.read_text(encoding="utf-8"))["events"]
    return found


def edge_events() -> list[dict[str, Any]]:
    """Events the recordings may not hold: each branch of each rule, and near misses."""
    base = {"event_id": "evt-000001", "timestamp": "2026-11-18T12:00:00+00:00", "workstation_id": "workstation-07",
            "source_asset": "workstation-07", "outcome": "observed"}

    def make(kind, detail, **fields):
        return {**base, "event_type": kind, "detail": detail, **fields}

    long = "x" * 120
    gateway = {"source_asset": "gateway"}
    reconcile = {"process": "inventory-reconciler", "destination": "archive.example.test"}
    return [
        make("process_start", {"process": "inventory-reconciler", "approved_status": "approved",
                               "account": "svc-reconciler"}),
        make("process_start", {"process": "inventory-reconciler", "approved_status": "approved",
                               "account": "svc-other"}),
        make("process_start", {"process": "inventory-reconciler", "approved_status": "approved"}),
        make("process_start", {"process": "mystery", "approved_status": "approved", "account": None}),
        make("process_start", {"process": long, "approved_status": "unknown", "account": long}),
        make("network_connection", reconcile, outcome="failed", **gateway),
        make("network_connection", reconcile, outcome="denied", **gateway),
        make("network_connection", reconcile, **gateway),
        make("network_connection", {"process": "warehouse-helper", "destination": "drop.example.test"},
             outcome="weird", **gateway),
        make("network_connection", {"process": "fulfillment-client", "destination": "order-service"}),
        make("db_query", {"process": "report-builder", "account": "svc-reporting", "table": "stock", "rows": 100,
                          "query": "stock_summary"}, source_asset="inventory"),
        make("db_query", {"process": "report-builder", "table": "stock", "rows": "100", "query": "x"},
             source_asset="inventory"),
        make("control_denial", {"reason": "account disabled"}, outcome="denied"),
        make("control_changed", {"action": "restrict_network_flow", "target": long}),
        make("control_changed", {"action": "mystery"}),
        make("health_condition", {"available": False}, source_asset="order-service"),
        make("health_condition", {"available": 0}, source_asset="order-service"),
        make("health_condition", {"available": True}, source_asset="order-service"),
        make("change_record", {"status": "approved", "change_id": "CHG-1", "process": "warehouse-helper",
                               "purpose": long}),
        make("change_record", {"status": "proposed"}),
        make("order_update", {"accepted": True}, source_asset="order-service"),
    ]


@pytest.mark.parametrize("baseline", ["reviewed", None], ids=["reviewed_baseline", "no_baseline"])
def test_the_data_rules_flag_exactly_as_the_python_rules_did(baseline):
    view = BaselineView(reviewed_baseline() if baseline else None)
    events = recorded_events() + edge_events()
    assert len(events) > 300
    flagged = 0
    for event in events:
        expected = legacy_classify(event, view)
        assert classify(event, view) == expected, event
        flagged += expected is not None
    assert flagged > 50


def test_the_reviewed_baseline_holds_the_default_pack():
    record = reviewed_baseline()
    assert record["detection_rules"] == rules.DEFAULT_RULES
    assert set(RULES) == {"R1", "R2", "R3", "R4", "R5", "R6", "I1"}
    assert ReferenceStore().catalog()["version"] == "0.7.0-reviewed"


def test_the_pack_that_runs_is_the_reviewed_data():
    """Change the reviewed pack and detection changes: the rules are data, not code."""
    record = deepcopy(reviewed_baseline())
    changed = {"event_id": "evt-000009", "event_type": "control_changed", "source_asset": "gateway",
               "outcome": "observed", "detail": {"action": "block_one_destination", "target": "archive.example.test"}}
    assert classify(changed, BaselineView(record))[0] == "R5"
    record["detection_rules"] = [rule for rule in record["detection_rules"] if rule["id"] != "R5"]
    assert classify(changed, BaselineView(record)) is None
    record["detection_rules"].append({"id": "R7", "kind": "info", "title": "a control change, noted",
                                      "match": {"event_type": "control_changed"},
                                      "summary": "noted {action_label} on {detail.target}"})
    assert classify(changed, BaselineView(record)) == (
        "R7", "info", f"noted {actions.label('block_one_destination')} on archive.example.test")


def test_a_pack_that_does_not_validate_falls_back_to_the_default():
    record = deepcopy(reviewed_baseline())
    record["detection_rules"][0]["check"] = "is_malicious"  # no such check: never silent, the default runs
    denial = {"event_id": "evt-000001", "event_type": "control_denial", "source_asset": "workstation-07",
              "outcome": "denied", "detail": {"reason": "account disabled"}}
    assert classify(denial, BaselineView(record))[0] == "R4"


def pack_with(**changes):
    rule = {"id": "R9", "kind": "alert", "title": "t", "match": {"event_type": "x"}, "summary": "s"}
    rule.update(changes)
    return [{key: value for key, value in rule.items() if value is not None}]


@pytest.mark.parametrize("rule_pack", [
    pack_with(check="is_malicious"),
    pack_with(id="rule-9"),
    pack_with(kind="critical"),
    pack_with(summary="why: {reason}"),
    pack_with(summary="open { brace"),
    pack_with(match={"detail.process": "x"}),
    pack_with(match={"event_type": ["a"] * 9}),
    pack_with(match={"event_type": "x", "Bad.Path": "y"}),
    pack_with(match={"event_type": {"nested": True}}),
    pack_with(title=None),
    pack_with(extra="field"),
    [],
], ids=["unknown_check", "bad_id", "bad_kind", "reason_without_check", "brace", "no_event_type", "too_many_values",
        "bad_path", "nested_value", "missing_title", "extra_field", "empty"])
def test_a_malformed_pack_is_refused(rule_pack):
    with pytest.raises(ValueError):
        rules.pack(rule_pack)


def test_the_engine_runs_another_connectors_pack():
    """The kiosk's rules are data too, over the kiosk's own checks: nothing warehouse-specific."""
    connector = KioskConnector(KioskSystem())
    assert isinstance(connector.rules, RulePack) and set(connector.rules.titles) == {"K1", "K2"}
    connector.system.emit("login", "till-1", user="stranger")
    scan = connector.scanner().scan(connector.reader())
    view = connector.baseline_view(connector.reviewed_baseline())
    assert connector.classify(scan["new"][0], view) == (
        "K1", "alert", "a login by stranger, who the baseline doesn't list")
