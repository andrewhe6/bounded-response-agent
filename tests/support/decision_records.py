"""Decision records as the decision history keeps them, for tests that need a past."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from product import decision_history

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
FLOW = {"host": "ws-1", "process": "helper", "account": "svc", "destination": "out.example.test"}


def option(action="restrict", target="ws-1/helper", **changes):
    return {"action": action, "target": target, "disruption_rank": 1, "preconditions_hold": True,
            "failed_preconditions": [], "executable": True, "would_stop_observed_activity": True, "leaves_open": [],
            "supporting_event_ids": ["evt-000001"], **changes}


def proposal(decision_id="DEC-000000000001", action="restrict", target="ws-1/helper", units=(FLOW,), options=None, **changes):
    return {"proposal_id": decision_id, "action": action, "target": target, "run_id": "run-1", "report_id": "RPT-1",
            "evidence_digest": "d" * 64, "policy_sha256": "p" * 64, "policy_version": "1", "reason": "It stops the flow.",
            "observed_comparison": {
                "suspicious_flows": [{**unit, "event_ids": ["evt-000001"]} for unit in units],
                "candidates": options if options is not None else [option("monitor", "", disruption_rank=0), option()]},
            **changes}


def record(decision_id="DEC-000000000001", *, ago=timedelta(hours=1), answer=None, outcome=None, caution=None,
           incident="INC-00000001", rules=("R2",), **changes):
    """One record as it would be kept: `answer` approved, automatic or rejected; `outcome` a status."""
    at = NOW - ago
    item = decision_history.record(proposal(decision_id, **changes), system="kiosk", incident_id=incident,
                                   report={"risk_level": "needs_review", "confidence": "high"},
                                   flags=[{"rule": rule, "count": 1} for rule in rules], now=at)
    if answer:
        item = decision_history.settle(item, {"state": answer, "answer": {"choice": answer, "by": "person", "reason": None}})
    if outcome:
        item = decision_history.settle(item, {"outcome": {"status": outcome, "at": at.isoformat(), "ends_at": None}})
    if caution:
        item = decision_history.settle(item, {"caution": {"kind": caution, "at": at.isoformat()}})
    return item
