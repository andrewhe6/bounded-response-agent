"""Read-only, per-run warehouse evidence. No control client or credentials."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.request import ProxyHandler, HTTPRedirectHandler, build_opener

from integrations.warehouse.settings import load_warehouse_settings
from product import option_kinds
from product.carried import NOTHING, frozen, own
from product.comparison import INCOMPLETE, PART_WINDOW, WHOLE_RUN, WHOLE_WINDOW
from product.investigation import INVESTIGATION_TOOL_NAMES
from product.techniques import clean as clean_tags
from integrations.warehouse.reference import WarehouseReferenceStore
from product.timeutil import in_window, timestamp


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


TAIL = "/events?limit=100&after=0"
PAGE = re.compile(r"/events\?limit=100&after=(0|[1-9][0-9]{0,6})&order=oldest")
RETENTION_LIMITS = (256, 1024)  # lab contract 2.1, and 2.2 on
MAX_PAGES = 11                  # 1,024 retained events, 100 a page


def events_path(after: int | None) -> str:
    """The newest-100 tail, or the oldest page after a sequence (lab contract 2.2)."""
    return TAIL if after is None else f"/events?limit=100&after={after}&order=oldest"


def read_run_events(fetch) -> dict:
    """The run's whole retained history, as one /events envelope.

    `fetch(None)` reads the newest-100 tail, and `fetch(after)` the oldest 100 events after a
    sequence. When the tail holds everything, as in most runs, that one read is the answer.
    Otherwise every page is read from the oldest event the lab still holds and joined, each checked to
    continue the last (D48: events that left its log are no gap). When the pages can't complete that
    (a page that doesn't follow, an event dropped meanwhile, a lab without paging), the answer is the
    tail itself, still marked truncated: every reader treats that as incomplete evidence. A run
    change while paging is an error.
    """
    tail = validate_events(fetch(None))
    if not tail["truncated"]:
        return tail
    events, after, dropped = [], 0, tail["dropped_events"]
    try:
        for _ in range(MAX_PAGES):
            page = validate_events(fetch(after))
            if page["run_id"] != tail["run_id"] or page["latest_sequence"] < tail["latest_sequence"]:
                raise LookupError
            start = max(after, dropped) + 1
            if [int(e["event_id"][4:]) for e in page["events"]] != list(
                    range(start, start + len(page["events"]))) or page["dropped_events"] != dropped:
                return tail
            events += page["events"]
            if not page["truncated"]:
                return {**page, "events": events}
            if not page["events"]:
                return tail
            after = int(page["events"][-1]["event_id"][4:])
    except LookupError:
        raise ValueError("Warehouse run changed while reading its events.") from None
    except (OSError, ValueError, KeyError, TypeError) as error:
        if str(error) == "run_changed":
            raise
    return tail


def gapless(data: dict) -> bool:
    """Whether these are every event the lab still holds, in order, up to the newest: what left its log
    is counted (`dropped_events`), and nothing else is missing (D48)."""
    first = data["dropped_events"] + 1
    return (not data["truncated"] and len(data["events"]) == data["latest_sequence"] - data["dropped_events"]
            and all(e["event_id"] == f"evt-{i:06d}" for i, e in enumerate(data["events"], first)))


def read_docker(path: str) -> dict:
    """Only fixed GET routes on the configured loopback read URL, with no proxies,
    redirects, or unbounded bodies."""
    if path not in {TAIL, "/health", "/rules", "/controls", "/components", "/metrics", "/ready"} and not PAGE.fullmatch(path):
        raise ValueError("Unsupported warehouse read.")
    try:
        base = load_warehouse_settings().read_url
    except ValueError as error:
        raise ValueError(f"Warehouse settings invalid: {error}") from None
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(base + path, timeout=2) as response:
            raw = response.read(64 * 1024 + 1)
        if len(raw) > 64 * 1024:
            raise ValueError
        result = json.loads(raw)
        if type(result) is not dict:
            raise ValueError
        return result
    except (OSError, ValueError, RecursionError) as error:
        raise ValueError(f"Warehouse read unavailable or malformed on {base}.") from error


def reject_private_metadata(value, depth=0):
    """Fail closed if a future read API accidentally adds operator-only metadata."""
    if depth > 12:
        raise ValueError("Warehouse evidence nesting exceeds its limit.")
    if type(value) is dict:
        for key, child in value.items():
            if (type(key) is not str or "scenario" in key.lower()
                    or key.lower() in {"expected_conclusion", "expected_outcome", "answer_key",
                                       "fault_active", "fault_armed", "fault_after_action", "armed"}):
                raise ValueError("Operator-only metadata is not warehouse evidence.")
            reject_private_metadata(child, depth + 1)
    elif type(value) is list:
        for child in value:
            reject_private_metadata(child, depth + 1)


def validate_events(data):
    reject_private_metadata(data)
    if type(data) is dict and "run_id" in data and data["run_id"] is None:
        raise ValueError("The lab has no active run, as after a restart. Run `demo.py reset`, a scenario, "
                         "or any `demo.py attack` (it starts a run itself).")
    if (set(data) != {"run_id", "events", "latest_sequence", "dropped_events", "truncated", "retention_limit"}
            or type(data["run_id"]) is not str or not re.fullmatch(r"[a-f0-9]{24}", data["run_id"])
            or type(data["events"]) is not list or len(data["events"]) > 100
            or type(data["truncated"]) is not bool):
        raise ValueError("Invalid warehouse event envelope; reset may be needed by the operator.")
    for key in ("latest_sequence", "dropped_events", "retention_limit"):
        if type(data[key]) is not int or data[key] < 0:
            raise ValueError("Invalid warehouse retention metadata.")
    if data["retention_limit"] not in RETENTION_LIMITS or data["dropped_events"] > data["latest_sequence"]:
        raise ValueError("Invalid warehouse retention counts.")
    previous = 0
    for event in data["events"]:
        fields = {"event_id", "run_id", "timestamp", "source_asset", "workstation_id", "user_id",
                  "command", "event_type", "detail", "outcome"}
        if (type(event) is not dict or set(event) != fields
                or any(type(event[k]) is not str or not 0 < len(event[k]) <= 200
                       for k in fields - {"detail"})
                or not re.fullmatch(r"evt-[0-9]{6,}", event["event_id"])
                or event["run_id"] != data["run_id"] or type(event["detail"]) is not dict
                or event["outcome"] not in {"observed", "denied", "failed"}):
            raise ValueError("Invalid warehouse event.")
        sequence = int(event["event_id"][4:])
        if not previous < sequence <= data["latest_sequence"]:
            raise ValueError("Invalid warehouse event sequence.")
        previous = sequence
        timestamp(event["timestamp"])
    return data


def validate_state(health, rules, run_id):
    if (set(health) != {"run_id", "healthy", "order_service", "workstation", "telemetry"}
            or set(rules) != {"run_id", "destination", "blocked"}
            or health["run_id"] != run_id or rules["run_id"] != run_id
            or type(health["healthy"]) is not bool or type(rules["blocked"]) is not bool
            or rules["destination"] != "archive.example.test"):
        raise ValueError("Warehouse run changed or state is malformed.")
    shapes = [(health["order_service"], {"available": bool, "processed_orders": int}),
              (health["telemetry"], {"healthy": bool, "retained_events": int, "dropped_events": int})]
    worker = health["workstation"]
    if (type(worker) is not dict or set(worker) != {"run_id", "source_asset", "healthy", "connected", "completed_steps"}
            or worker.get("run_id") != run_id
            or worker.get("source_asset") != "workstation-07"):
        raise ValueError("Warehouse workstation state unavailable or mismatched.")
    shapes.append((worker, {"healthy": bool, "connected": bool, "completed_steps": int}))
    for record, fields in shapes:
        expected = set(fields) | ({"run_id", "source_asset"} if record is worker else set())
        if type(record) is not dict or set(record) != expected or any(type(record.get(k)) is not t or
                (t is int and record[k] < 0) for k, t in fields.items()):
            raise ValueError("Malformed warehouse health.")


CONTROL_PARTS = {"destination": ({"name", "blocked"}, "name", "archive.example.test", "blocked"),
                 "flow": ({"id", "restricted"}, "id", "workstation-07/warehouse-helper>archive.example.test",
                          "restricted"),
                 "account": ({"id", "enabled"}, "id", "svc-warehouse-helper", "enabled"),
                 "workstation": ({"id", "connected"}, "id", "workstation-07", "connected")}


def validate_controls(controls, run_id):
    """Lab contract 2.1 GET /controls: the exact key set, on the bound run."""
    if (type(controls) is not dict
            or set(controls) != {"run_id", *CONTROL_PARTS, "order_intake"} or controls["run_id"] != run_id):
        raise ValueError("Warehouse control state is malformed or from another run.")
    for part, (keys, identity, expected, flag) in CONTROL_PARTS.items():
        item = controls[part]
        if (type(item) is not dict or set(item) != keys or item[identity] != expected
                or type(item[flag]) is not bool):
            raise ValueError("Warehouse control state is malformed.")
    intake = controls["order_intake"]
    if (type(intake) is not dict or set(intake) != {"active"}
            or intake["active"] not in ("workstation-07", "backup-station-01")):
        raise ValueError("Warehouse order-intake state is malformed.")
    return controls


# Lab contract 3.0 GET /components: each component and its counters, all ambient work.
COMPONENTS = {"workstation-07": ("orders", "reconciliations", "stopped"), "backup-station-01": ("orders",),
              "workstation-08": ("orders", "label_syncs", "label_syncs_denied"),
              "order-service": ("accepted", "failed"), "inventory": ("reservations", "reads"),
              "reporting": ("reports", "uploads", "uploads_denied"), "gateway": ("forwarded", "denied"),
              "archive.example.test": ("received",), "drop.example.test": ("received",)}


def validate_components(data, run_id=None):
    """Lab contract 3.0 GET /components: the exact key sets, counters as integers of 0 or more, and,
    when given, the bound run. A component this build doesn't know fails closed."""
    reject_private_metadata(data)
    if (type(data) is not dict or set(data) != {"run_id", "traffic", "components"}
            or type(data["run_id"]) is not str or not re.fullmatch(r"[a-f0-9]{24}", data["run_id"])
            or (run_id is not None and data["run_id"] != run_id)):
        raise ValueError("Warehouse business traffic is malformed or from another run.")
    traffic = data["traffic"]
    if (type(traffic) is not dict or set(traffic) != {"enabled", "interval_seconds", "ticks"}
            or type(traffic["enabled"]) is not bool or type(traffic["interval_seconds"]) is not int
            or not 1 <= traffic["interval_seconds"] <= 60 or type(traffic["ticks"]) is not int
            or traffic["ticks"] < 0):
        raise ValueError("Warehouse traffic state is malformed.")
    components = data["components"]
    if type(components) is not dict or set(components) != set(COMPONENTS):
        raise ValueError("Warehouse components are malformed or unknown to this build.")
    for name, keys in COMPONENTS.items():
        counters = components[name]
        if (type(counters) is not dict or set(counters) != set(keys)
                or any(type(value) is not int or value < 0 for value in counters.values())):
            raise ValueError("Warehouse component counters are malformed.")
    return data


# Lab contract 3.1 GET /metrics: each series' exact label keys, and the label values this build
# knows. A series name, a label or a value it doesn't know fails closed.
FLOW_LABELS = ("host", "process", "account", "destination", "outcome")
METRIC_LABELS = {"gateway_requests_total": FLOW_LABELS, "gateway_bytes_total": FLOW_LABELS,
                 "process_runs_total": ("host", "process", "account"),
                 "inventory_rows_read_total": ("host", "process", "account", "query"),
                 "orders_total": ("station", "outcome"), "control_denials_total": ("host", "reason")}
LABEL_VALUES = {
    "host": {"workstation-07", "backup-station-01", "workstation-08", "reporting"},
    "process": {"inventory-reconciler", "report-builder", "label-sync", "warehouse-helper", "archive-sync",
                "update-agent"},
    "account": {"svc-reconciler", "svc-reporting", "svc-warehouse-helper", "svc-archive-sync", "svc-update"},
    "destination": {"archive.example.test", "drop.example.test"},
    "query": {"stock_read", "bulk_export"},
    "station": {"workstation-07", "backup-station-01", "workstation-08"},
    "reason": {"workstation isolated", "account disabled"},
}
OUTCOMES = {"gateway_requests_total": {"observed", "denied", "failed"},
            "gateway_bytes_total": {"observed", "denied", "failed"}, "orders_total": {"accepted", "failed"}}
MAX_SERIES = 256


def validate_metrics(data, run_id=None):
    """Lab contract 3.1 GET /metrics: the exact key sets, known series, labels and values, counts as
    integers of 0 or more, no series twice, and, when given, the bound run."""
    reject_private_metadata(data)
    if (type(data) is not dict or set(data) != {"run_id", "series"}
            or type(data["run_id"]) is not str or not re.fullmatch(r"[a-f0-9]{24}", data["run_id"])
            or (run_id is not None and data["run_id"] != run_id)
            or type(data["series"]) is not list or len(data["series"]) > MAX_SERIES):
        raise ValueError("Warehouse metrics are malformed or from another run.")
    seen = set()
    for item in data["series"]:
        if type(item) is not dict or set(item) != {"name", "labels", "value"} or item["name"] not in METRIC_LABELS:
            raise ValueError("Warehouse metrics name a series this build doesn't know.")
        labels, name = item["labels"], item["name"]
        if (type(labels) is not dict or set(labels) != set(METRIC_LABELS[name])
                or any(type(value) is not str for value in labels.values())
                or any(labels[key] not in (OUTCOMES[name] if key == "outcome" else LABEL_VALUES[key])
                       for key in labels)
                or type(item["value"]) is not int or item["value"] < 0):
            raise ValueError("Warehouse metrics carry a label or a count this build doesn't accept.")
        key = (name, tuple(sorted(labels.items())))
        if key in seen:
            raise ValueError("Warehouse metrics repeat a series.")
        seen.add(key)
    return data


# An anomaly the watch's detector found (product/detection/anomaly.py), as a capture holds it.
ANOMALY_KEYS = {"anomaly_id", "rule", "kind", "run_id", "series", "labels", "observed_per_minute",
                "learned_per_minute", "limit", "interval_seconds", "summary", "techniques"}
MAX_ANOMALIES = 20


def frozen_anomalies(anomalies, run_id):
    """This run's alert anomalies of the right shape, newest 20, as plain data: what a capture keeps."""
    kept = []
    for item in anomalies or ():
        if (type(item) is dict and set(item) | {"techniques"} == ANOMALY_KEYS and item["run_id"] == run_id and item["kind"] == "alert"
                and type(item["anomaly_id"]) is str and re.fullmatch(r"ANOM-[A-F0-9]{12}", item["anomaly_id"])
                and type(item["summary"]) is str and len(item["summary"]) <= 240):
            kept.append(json.loads(json.dumps({**item, "techniques": clean_tags(item.get("techniques"))})))
    return kept[-MAX_ANOMALIES:]


class Replayed:
    """A capture rebuilt from what `export` kept (U5), for a replay: it reads no lab, and is current while the
    reviewed reference is the one it was taken with."""

    def restore(self, saved, digest):
        self.catalog = self.references.catalog()
        if saved.get("mode") != self.mode or saved.get("references") != self.catalog.get("sha256"):
            raise ValueError("The kept capture is of another system or reference.")
        for name in CAPTURED:
            setattr(self, name, deepcopy(saved[name]))
        self.end = timestamp(saved["window_end"])
        if digest is not None and self.digest() != digest:
            raise ValueError("The kept capture doesn't match its digest.")
        return self

    async def is_current(self):
        return self.references.catalog().get("sha256") == self.catalog["sha256"]


# What a capture froze, besides its window's end and the reference's digest.
CAPTURED = ("run_id", "data", "minutes", "anomalies", "carried", "health", "rules", "controls")


# FIX-15: what the model is told of Bounded Response's own events in a listing.
OWN_EVENTS = ("The events in made_by_bounded_response are Bounded Response's own controls and the Execution agent's "
              "probes: they are not activity, and no rule's flag on them is.")


class WarehouseEvidence:
    mode = "warehouse"

    @property
    def profile(self):
        """What Investigation and Response need to know about the warehouse (integrations/warehouse/profile.py)."""
        from integrations.warehouse.profile import PROFILE
        return PROFILE

    def __init__(self, reader=read_docker, references=None):
        self.reader = reader
        self.references = references or WarehouseReferenceStore()

    async def capture(self, minutes, *, end=None, anomalies=None, carried=None):
        """One consistent capture of the run. `anomalies` are the watch's alert anomalies (N5c) at the
        analysis's start, and `carried` what was carried over from earlier in the run (D48): frozen into
        the capture, bound by its digest, shown to Investigation and Response."""
        if type(minutes) is not int or not 1 <= minutes <= 60:
            raise ValueError("Investigation window must be 1-60 minutes.")
        # Sequence before and after the multi-endpoint read closes the capture race.
        self.data = await self.read_events()
        self.end = timestamp(end) if end is not None else datetime.now(timezone.utc)
        if self.end > datetime.now(timezone.utc):
            raise ValueError("Warehouse window cannot end in the future.")
        self.minutes = minutes
        self.run_id = self.data["run_id"]
        self.anomalies = frozen_anomalies(anomalies, self.run_id)
        self.carried = frozen(carried, self.run_id)
        self.health = await asyncio.to_thread(self.reader, "/health")
        self.rules = await asyncio.to_thread(self.reader, "/rules")
        validate_state(self.health, self.rules, self.run_id)
        self.controls = validate_controls(await asyncio.to_thread(self.reader, "/controls"), self.run_id)
        self.catalog = self.references.catalog()
        if self.catalog.get("status") != "ok":
            raise ValueError("Warehouse references unavailable.")
        if not await self.is_current():
            raise ValueError("Warehouse evidence changed while capturing; rerun Investigation.")
        return self

    async def read_events(self):
        return await asyncio.to_thread(read_run_events, lambda after: self.reader(events_path(after)))

    async def is_current(self):
        current = await self.read_events()
        health = await asyncio.to_thread(self.reader, "/health")
        rules = await asyncio.to_thread(self.reader, "/rules")
        validate_state(health, rules, self.run_id)
        controls = validate_controls(await asyncio.to_thread(self.reader, "/controls"), self.run_id)
        after = await self.read_events()
        return (current == self.data
                and after == current
                and health == self.health and rules == self.rules and controls == self.controls
                and self.references.catalog().get("sha256") == self.catalog["sha256"])

    def history(self):
        """What this capture covers of its window (D45): the whole run, the whole window, or part of it."""
        events, start = self.data["events"], self.end - timedelta(minutes=self.minutes)
        if not gapless(self.data) or any(timestamp(e["timestamp"]) > self.end for e in events):
            return INCOMPLETE
        inside = self.window_events()
        if inside and len(inside) != self.data["latest_sequence"] - int(inside[0]["event_id"][4:]) + 1:
            return INCOMPLETE  # one dated before the window, recorded after one that is in it
        if len(inside) == self.data["latest_sequence"]:
            return WHOLE_RUN
        reaches = bool(events) and (not self.data["dropped_events"] or timestamp(events[0]["timestamp"]) <= start)
        return WHOLE_WINDOW if reaches else PART_WINDOW

    def window_events(self):
        """The capture's events in its window: what is compared and cited."""
        return in_window(self.data["events"], self.end - timedelta(minutes=self.minutes), self.end)

    def digest(self):
        """Bind events, fixed window, state, control state and warehouse references together."""
        return hashlib.sha256(json.dumps({"mode": self.mode, "events": self.data,
            "health": self.health, "rules": self.rules, "controls": self.controls,
            "window_end": self.end.isoformat(),
            "minutes": self.minutes, "references": self.catalog["sha256"],
            "anomalies": getattr(self, "anomalies", []), "carried": getattr(self, "carried", NOTHING)},
            sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def export(self):
        """The capture as plain data, for the decision history (U1): what `digest` binds, and nothing else."""
        return deepcopy({"mode": self.mode, "references": self.catalog["sha256"], "window_end": self.end.isoformat(),
                         **{name: getattr(self, name) for name in CAPTURED}})

    async def list_tools(self):
        return SimpleNamespace(tools=[SimpleNamespace(name=name, annotations=SimpleNamespace(
            read_only_hint=True)) for name in INVESTIGATION_TOOL_NAMES])

    async def call_tool(self, name, args):
        if name not in INVESTIGATION_TOOL_NAMES:
            raise ValueError("Warehouse investigation tools only.")
        if name == "get_it_recent_events":
            minutes, limit = args["minutes"], args["limit"]
            if (type(minutes) is not int or not 1 <= minutes <= 60
                    or type(limit) is not int or not 1 <= limit <= option_kinds.READ_LIMIT.get()):  # OPT-5a
                raise ValueError("Invalid warehouse window.")
            if not await self.is_current():
                result = {"status": "stale_evidence", "run_id": self.run_id}
            elif minutes > self.minutes:
                raise ValueError("Warehouse reads cannot widen the captured review window.")
            else:
                start = self.end - timedelta(minutes=minutes)
                matching = in_window(self.data["events"], start, self.end)
                limitations = ["Modeled process telemetry; no kernel tracing or proof of intent.",
                               "Warehouse baseline is a configuration proposal for teammate review."]
                held = self.history()
                if held == INCOMPLETE:
                    limitations.append("Incomplete event history: dropped or truncated events may hide relevant activity.")
                elif held == PART_WINDOW:
                    limitations.append("The lab no longer holds this window's oldest events: earlier activity in it "
                                       "can't be seen.")
                elif held == WHOLE_WINDOW:
                    limitations.append("The run has events older than this window; they aren't listed.")
                if held != INCOMPLETE and len(matching) > limit:
                    # The capture holds every event; only this listing is cut to the newest ones.
                    limitations.append(f"Only the newest {limit} of the window's {len(matching)} events are listed; "
                                       "the capture holds them all.")
                mine = sorted(own(getattr(self, "carried", NOTHING)) & {e["event_id"] for e in matching[-limit:]})
                if mine:  # FIX-15
                    limitations.append(OWN_EVENTS)
                result = {"status": "ok", "mode": self.mode, "run_id": self.run_id,
                          "window_minutes": minutes, "window_start": start.isoformat(),
                          "window_end": self.end.isoformat(), "events": matching[-limit:],
                          "returned": min(limit, len(matching)), "total_matching": len(matching),
                          **{k: self.data[k] for k in ("latest_sequence", "dropped_events", "retention_limit")},
                          "truncated": self.data["truncated"] or len(matching) > limit,
                          "limitations": limitations, **({"made_by_bounded_response": mine} if mine else {})}
        elif name == "get_it_environment":
            result = {"status": "ok", "mode": self.mode, "run_id": self.run_id,
                      "captured_at": self.end.isoformat(), "health": self.health, "rules": self.rules,
                      "controls": self.controls, "anomalies": getattr(self, "anomalies", []),
                      "history": self.history(), "carried": getattr(self, "carried", NOTHING),
                      "limitations": ["Read-only evidence. The Response agent only proposes; a control runs only after an "
                                      "operator approves the exact proposal, or the automatic checks pass for an "
                                      "eligible action, and the Execution agent rechecks it."]}
        elif name == "get_reference_catalog":
            result = self.references.catalog()
        else:
            collection = {"get_reference_asset": "assets", "get_reference_baseline": "baselines",
                          "get_behavior_guide": "behavior_guides"}[name]
            result = self.references.lookup(collection, next(iter(args.values())))
        return SimpleNamespace(is_error=False, structured_content=deepcopy(result))
