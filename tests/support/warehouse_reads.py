"""The warehouse lab's read answers, and a model for them."""

from copy import deepcopy
from datetime import datetime, timezone
from fakes import FakeModel, final_report

RUN = "a" * 24


class DockerReads:
    def __init__(self, kind="normal"):
        self.paths = []
        details = [("order_update", {"order_id": "order-01-0", "accepted": True})]
        if kind != "normal":
            details += [("process_start", {"process": "warehouse-helper", "approved_status": "unknown", "modeled": True}),
                        ("network_connection", {"process": "warehouse-helper", "destination": "archive.example.test", "connection": "completed"}),
                        ("destination_received", {"request_number": 1})]
        if kind == "benign":
            details += [("change_record", {"change_id": "CHG-WH-001", "status": "approved", "scope": "workstation-07",
                         "process": "warehouse-helper", "destination": "archive.example.test", "run_id": RUN,
                         "purpose": "one-time inventory reconciliation", "max_requests": 9})]
        # Each event comes from the service the lab contract names as its source.
        sources = {"order_update": "order-service", "process_start": "workstation-07", "network_connection": "gateway",
                   "destination_received": "external", "change_record": "change-register"}
        self.events = {"run_id": RUN, "latest_sequence": len(details), "dropped_events": 0,
                       "truncated": False, "retention_limit": 256, "events": [
            {"event_id": f"evt-{i:06d}", "run_id": RUN, "timestamp": datetime.now(timezone.utc).isoformat(),
             "source_asset": sources[event_type], "workstation_id": "workstation-07",
             "user_id": "warehouse-operator", "command": event_type, "event_type": event_type,
             "detail": detail, "outcome": "observed"} for i, (event_type, detail) in enumerate(details, 1)]}
        self.health = {"run_id": RUN, "healthy": True, "order_service": {"available": True, "processed_orders": 1},
                       "workstation": {"run_id": RUN, "source_asset": "workstation-07", "healthy": True,
                                       "connected": True, "completed_steps": 1},
                       "telemetry": {"healthy": True, "retained_events": len(details), "dropped_events": 0}}
        self.rules = {"run_id": RUN, "destination": "archive.example.test", "blocked": False}
        # The lab's default control state (contract 2.1 /controls); recorded W01-W09 predate it.
        self.controls = default_controls(RUN)
        self.ready = {"ready": True, "service": "orders", "run_id": RUN, "contract_version": "3.0.0",
                      "peers": dict.fromkeys(LAB_PEERS, RUN)}
        self.components = default_components(RUN)

    def __call__(self, path):
        self.paths.append(path)
        return deepcopy(self.events if path.startswith("/events") else self.health if path == "/health"
                        else self.controls if path == "/controls" else self.ready if path == "/ready"
                        else self.components if path == "/components" else self.rules)


# The lab's six peers (contract 3.0.0's /ready).
LAB_PEERS = ("workstation", "workstation-08", "gateway", "external", "inventory", "reporting")


def default_components(run_id):
    """Contract 3.0.0's GET /components after a new run, with the traffic on and no tick yet."""
    from integrations.warehouse.adapter import COMPONENTS

    return {"run_id": run_id, "traffic": {"enabled": True, "interval_seconds": 3, "ticks": 0},
            "components": {name: dict.fromkeys(keys, 0) for name, keys in COMPONENTS.items()}}


def default_controls(run_id):
    return {"run_id": run_id, "destination": {"name": "archive.example.test", "blocked": False},
            "flow": {"id": "workstation-07/warehouse-helper>archive.example.test", "restricted": False},
            "account": {"id": "svc-warehouse-helper", "enabled": True},
            "workstation": {"id": "workstation-07", "connected": True},
            "order_intake": {"active": "workstation-07"}}


def model_for(**changes):
    """A warehouse Investigation model: every reference record is preloaded, so it reports in one call."""
    return FakeModel(final_report(event_ids=["evt-000001"], reference_ids=["BASE-WH-ORDERS"], **changes))
