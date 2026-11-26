"""The recorded warehouse events the detection rules are checked against."""

import json
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
CONTRACT = REPO / "integrations" / "warehouse" / "contract" / "examples"


def recorded_events() -> list[dict[str, Any]]:
    """Every event in the recorded evidence W01-W09 and in the vendored contract's examples."""
    found = []
    paths = sorted((REPO / "tests" / "warehouse_evidence" / "evidence").rglob("events.json")) + sorted(CONTRACT.glob("events-*.json"))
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
