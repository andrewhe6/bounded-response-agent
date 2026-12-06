"""A small synthetic connector for tests (decision D15): a kiosk whose sales feed can be paused.

It implements `product.integration.Connector` with nothing from the warehouse, so the tests that
run the core over it show the core needs nothing else. The kiosk has one event stream (logins and
uploads), one control (`pause_feed`, reversed by `resume_feed`) and a reviewed policy that lets
`pause_feed` run under bounded autonomy. Everything is in memory; nothing here touches a real
system. It doubles as the smallest example of a connector (docs/reference/connectors.md).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence

from product.detection.rules import RulePack
from product.flowgraph import Tally
from product.timeutil import timestamp

POLICY_ID, BASELINE_ID = "POL-KIOSK", "BASE-KIOSK"
FEED = "sales-feed"
MONITORING, PAUSE, RESUME = "continue_monitoring", "pause_feed", "resume_feed"
# The kiosk's detection rules, as data for the generic engine (decision D16).
KIOSK_RULES = [
    {"id": "K1", "kind": "alert", "title": "a login the baseline doesn't list", "match": {"event_type": "login"},
     "check": "user_unlisted", "summary": "a login by {detail.user}, who the baseline doesn't list"},
    {"id": "K2", "kind": "alert", "title": "an upload the baseline doesn't approve",
     "match": {"event_type": "upload", "outcome": "observed"}, "check": "upload_unapproved",
     "summary": "an upload to {detail.destination} the baseline doesn't approve"},
]


def user_unlisted(event: Mapping[str, Any], view: Any) -> str | None:
    return None if event["detail"].get("user") in (view or {}).get("approved_users", []) else "unlisted"


def upload_unapproved(event: Mapping[str, Any], view: Any) -> str | None:
    pair = [event["source_asset"], event["detail"].get("destination")]
    return None if pair in (view or {}).get("approved_uploads", []) else "unapproved"


@dataclass(frozen=True)
class Entry:
    name: str
    target: str
    reversal: str | None
    reverses: str | None
    rank: int
    executable: bool
    control: str | None


class KioskCatalog:
    """The kiosk's action registry: what exists, never who may run it (that is the policy's)."""

    MONITORING, REPAIR = MONITORING, None
    REGISTRY = {MONITORING: Entry(MONITORING, "", None, None, 0, True, None),
                PAUSE: Entry(PAUSE, FEED, RESUME, None, 1, True, "pause"),
                RESUME: Entry(RESUME, FEED, None, PAUSE, 1, True, "resume")}
    FORWARD = (REGISTRY[MONITORING], REGISTRY[PAUSE])
    AUTONOMY_ELIGIBLE = frozenset({PAUSE})

    @classmethod
    def forward(cls, name: Any) -> Entry | None:
        entry = cls.REGISTRY.get(name) if type(name) is str else None
        return entry if entry is not None and entry.reverses is None else None

    @classmethod
    def repair(cls, name: Any) -> None:
        return None

    @staticmethod
    def label(name: Any) -> str:
        return {PAUSE: "feed paused", RESUME: "feed resumed"}.get(name, str(name))

    @classmethod
    def policy_covers(cls, policy: Any) -> bool:
        return type(policy) is dict and set(cls.REGISTRY) <= set(policy.get("allowed_actions") or [])

    @classmethod
    def selectable(cls, name: Any, policy: Any) -> str | None:
        if cls.forward(name) is None or name not in (policy or {}).get("allowed_actions", []):
            return f"{name} is not an allowed kiosk action"
        return None

    @classmethod
    def grantable(cls, name: Any, target: Any, policy: Any) -> bool:
        entry = cls.forward(name)
        return (entry is not None and entry.control is not None and target == entry.target
                and name in (policy or {}).get("approval_required_for", []))


POLICY = {"id": POLICY_ID, "allowed_actions": [MONITORING, PAUSE, RESUME], "approval_required_for": [PAUSE, RESUME],
          "autonomy": {"eligible_actions": [PAUSE], "max_in_flight": 1, "max_per_window": 2,
                       "window_seconds": 600, "cooldown_seconds": 30, "review_due": "2099-01-01"}}
BASELINE = {"id": BASELINE_ID, "approved_users": ["clerk"], "approved_uploads": [["till-1", "reports.example.test"]]}


class KioskReferences:
    def __init__(self) -> None:
        self.sha256 = hashlib.sha256(json.dumps([POLICY, BASELINE], sort_keys=True).encode()).hexdigest()

    def catalog(self) -> dict[str, Any]:
        return {"status": "ok", "version": "1.0.0-test", "sha256": self.sha256,
                "ids": {"baselines": [BASELINE_ID], "response_policies": [POLICY_ID]}}

    def lookup(self, collection: str, identifier: str) -> dict[str, Any]:
        record = {("response_policies", POLICY_ID): POLICY, ("baselines", BASELINE_ID): BASELINE}.get(
            (collection, identifier))
        return ({"status": "ok", "record": record, "sha256": self.sha256} if record is not None
                else {"status": "not_found"})


class KioskSystem:
    """The synthetic kiosk itself: an event log, the feed's switch, and a read route table."""

    def __init__(self, run_id: str = "kiosk-run-1") -> None:
        self.run_id, self.events, self.paused, self.writes = run_id, [], False, []
        self.clock = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc)

    def emit(self, kind: str, source: str, outcome: str = "observed", **detail: Any) -> dict[str, Any]:
        self.clock += timedelta(seconds=1)
        event = {"event_id": f"ksk-{len(self.events) + 1:05d}", "timestamp": self.clock.isoformat(),
                 "event_type": kind, "source_asset": source, "outcome": outcome, "detail": detail}
        self.events.append(event)
        return event

    def read(self, path: str) -> dict[str, Any]:
        if path == "/events":
            return {"run_id": self.run_id, "events": list(self.events), "latest_sequence": len(self.events)}
        if path == "/controls":
            return {"run_id": self.run_id, "feed": {"id": FEED, "paused": self.paused}}
        raise ValueError("Unsupported kiosk read.")

    def control(self, action: str) -> dict[str, Any]:
        self.writes.append(action)
        self.paused = action == PAUSE
        return self.emit("control_changed", "kiosk", action=action, target=FEED)


class KioskProblem(ValueError):
    def __init__(self, kind: str = "unreachable") -> None:
        super().__init__("The kiosk isn't answering.")
        self.kind = kind


class KioskScanner:
    """The incremental reader: the events after the last scan, and the feed's state."""

    def __init__(self) -> None:
        self.run_id, self.sequence = None, 0

    def scan(self, reader: Any) -> dict[str, Any]:
        events, controls = reader("/events"), reader("/controls")
        changed = events["run_id"] != self.run_id
        start = 0 if changed else self.sequence
        new = [e for e in events["events"] if int(e["event_id"][4:]) > start]
        self.run_id, self.sequence = events["run_id"], events["latest_sequence"]
        changes = {}
        for event in events["events"]:
            if event["event_type"] == "control_changed":
                changes[PAUSE] = event["event_id"] if event["detail"]["action"] == PAUSE else None
        return {"run_id": events["run_id"], "run_changed": changed, "latest_sequence": events["latest_sequence"],
                "healthy": True, "business": None, "new": new, "gap": False, "events": events["events"],
                "controls": controls, "complete": True, "control_events": changes, "service_down_event": None,
                "components": None, "metrics": None}


class KioskEvidence:
    """One capture of the kiosk, bound by a digest."""

    mode = "kiosk"
    # What Investigation and Response need to know about the kiosk: here, only its event IDs (O3a).
    profile = SimpleNamespace(mode="kiosk", event_id_pattern=r"^ksk-[0-9]{5}$")

    def __init__(self, system: KioskSystem) -> None:
        self.system, self.references = system, KioskReferences()

    def capture(self, minutes: int, end: Any = None) -> "KioskEvidence":
        self.minutes, self.run_id = minutes, self.system.run_id
        self.data = self.system.read("/events")
        self.controls = self.system.read("/controls")
        self.end = timestamp(end) if end else self.system.clock
        return self

    def digest(self) -> str:
        return hashlib.sha256(json.dumps({"events": self.data, "controls": self.controls,
                                          "end": self.end.isoformat()}, sort_keys=True).encode()).hexdigest()

    async def is_current(self) -> bool:
        return self.system.read("/events") == self.data and self.system.read("/controls") == self.controls


class KioskChecks:
    """`GrantChecks` for the kiosk: the proposal's bindings, and a fresh read."""

    catalog = KioskCatalog

    def policy_record(self, evidence: Any) -> dict | None:
        found = evidence.references.lookup("response_policies", POLICY_ID)
        return found["record"] if found.get("status") == "ok" else None

    async def current(self, proposal: dict, report: dict, evidence: Any) -> bool:
        return (proposal.get("mode") == report.get("mode") == evidence.mode == "kiosk"
                and KioskCatalog.grantable(proposal.get("action"), proposal.get("target"), POLICY)
                and proposal["run_id"] == report["run_id"] == evidence.run_id
                and proposal["evidence_digest"] == report["evidence_digest"] == evidence.digest()
                and datetime.now(timezone.utc) < timestamp(proposal["expires_at"])
                and await evidence.is_current())

    def rollback_current(self, rollback: dict, references: Any) -> bool:
        return (rollback.get("mode") == "kiosk" and rollback.get("action") == RESUME
                and rollback.get("reverses") == PAUSE and rollback.get("target") == FEED
                and datetime.now(timezone.utc) < timestamp(rollback["expires_at"]))

    def repair_current(self, repair: dict, references: Any) -> bool:
        return False


class KioskExecutor:
    """Applies `pause_feed` after consuming its grant, then checks the feed is paused."""

    def __init__(self, system: KioskSystem, grants: Any, before_write: Any = None) -> None:
        self.system, self.grants, self.before_write = system, grants, before_write

    def recorded(self, action: str) -> bool:
        """The core's dispatch hook (N7), immediately before the write."""
        return self.before_write is None or self.before_write(action, len(self.system.events)) is True

    async def execute(self, grant_id: str, proposal: dict, report: dict, evidence: Any) -> dict:
        if not await self.grants.consume(grant_id, proposal, report, evidence):
            return {"status": "denied", "message": "No matching unspent grant.", "control_took_effect": None,
                    "mission_requirements_met": None}
        if not self.recorded(proposal["action"]):
            return {"status": "denied", "message": "The write could not be recorded.", "reason": "denied_not_recorded",
                    "control_took_effect": None, "mission_requirements_met": None}
        event = self.system.control(proposal["action"])
        took = self.system.read("/controls")["feed"]["paused"] is True
        return {"status": "verified" if took else "failed", "message": "The feed is paused." if took else "",
                "action": proposal["action"], "run_id": self.system.run_id, "proposal_id": proposal["proposal_id"],
                "control_event_id": event["event_id"], "control_took_effect": took, "mission_requirements_met": True}

    async def rollback(self, grant_id: str, rollback: dict) -> dict:
        if not await self.grants.consume_rollback(grant_id, rollback):
            return {"status": "denied", "message": "No matching unspent grant."}
        if not self.recorded(RESUME):
            return {"status": "denied", "message": "The write could not be recorded."}
        self.system.control(RESUME)
        return {"status": "restored", "message": "The feed runs again."}

    async def repair(self, grant_id: str, repair: dict) -> dict:
        return {"status": "denied", "message": "The kiosk has no repair."}

    async def check_rollback(self, rollback: dict) -> str | None:
        return None if self.system.paused else "the feed is not paused"

    async def check_repair(self, repair: dict) -> str | None:
        return "the kiosk has no repair"


class KioskWording:
    """The generic watch's sentences about the kiosk."""

    system = "kiosk"
    unhealthy = unhealthy_status = "The kiosk is unhealthy."
    mission_unhealthy, mission_healthy = "the kiosk reports it is unhealthy", "the kiosk is healthy again"
    tail_gap = "some kiosk events were missed"
    repair_running, repair_offer, repair_needed = "Repairing the kiosk", "repairing the kiosk", "the kiosk needs a repair"
    repair_goal, repair_what, repair_refused = "repair the kiosk", "the kiosk's repair", "the kiosk stays down"

    @staticmethod
    def health(scan: dict[str, Any]) -> str:
        return f"kiosk {'healthy' if scan['healthy'] else 'UNHEALTHY'}"

    @classmethod
    def status_line(cls, scan: dict[str, Any], labels: list[str]) -> str:
        return f"{cls.health(scan)} · controls: {', '.join(labels) or 'none'}"

    @staticmethod
    def mission_stopped(reverses: str) -> str:
        return f"sales stopped while {reverses} is in effect"


class KioskSetup:
    """The kiosk's setup hooks (O1c): its `[kiosk]` table may name the run, and it has no checks
    and no launcher (nothing here starts a real system)."""

    id = "kiosk"

    def settings(self, table: Mapping[str, Any], base: Any) -> dict[str, str]:
        if not set(table) <= {"run_id"}:
            raise ValueError("[kiosk] has unknown keys.")
        run_id = table.get("run_id", "kiosk-run-1")
        if type(run_id) is not str or not 1 <= len(run_id) <= 40:
            raise ValueError("[kiosk] run_id must be a short string.")
        return {"run_id": run_id}

    def checks(self, *, live: bool) -> list:
        return []

    def launcher(self) -> None:
        return None


def kiosk_settings() -> dict[str, str]:
    """The kiosk's settings from integrations.toml, as a connector reads its own table."""
    from product import integration_settings
    found = integration_settings.connector_table()
    return KioskSetup().settings(found.table if found.name == "kiosk" else {}, found.base)


class KioskConnector:
    """The kiosk, as the core sees it."""

    id, title = "kiosk", "Kiosk (test system)"
    interface = 2
    policy_id, baseline_id = POLICY_ID, BASELINE_ID
    catalog = KioskCatalog
    problem_kinds = frozenset({"unreachable"})
    transient_problems = frozenset({"unreachable"})
    repair_rules = frozenset()
    analyze_at_once = frozenset()
    synthetic_data = True  # a test system whose data is synthetic: a lab (D78)
    wording = KioskWording()

    def __init__(self, system: KioskSystem | None = None) -> None:
        self.system = system or KioskSystem(kiosk_settings()["run_id"])
        self.reviewed_map: dict[str, Any] | None = None  # a test pins one (S3)

    def pinned_map(self) -> dict[str, Any]:
        if self.reviewed_map is None:
            return {"status": "none", "map": None, "digest": None, "detail": "No reviewed kiosk map."}
        return {"status": "pinned", "map": self.reviewed_map, "digest": "kiosk-map", "detail": "pinned by the test"}

    def describe(self, scan: Mapping[str, Any] | None = None, problem: str | None = None) -> dict[str, Any]:
        return {"id": self.id, "title": self.title, "contract": "1.x", "source": "memory",
                "deployment": (scan or {}).get("run_id"), "compatible": True,
                "status": problem or ("connected" if scan else "waiting for the first scan"),
                "business": {"label": "Sales per minute", "unit": "sales"},
                "mission": "Sales reach the sales feed.",
                "labels": {"actions": {PAUSE: "Pause the sales feed", RESUME: "Resume the sales feed"},
                           "rules": {"K1": "Unlisted login", "K2": "Unapproved upload"}}}

    def system_key(self) -> str:
        return f"memory:{self.system.run_id}"

    def scanner(self) -> KioskScanner:
        return KioskScanner()

    def reader(self):
        return self.system.read

    def reviewed_baseline(self) -> dict[str, Any]:
        return BASELINE

    def baseline_view(self, baseline: Any) -> Any:
        return baseline or {}

    rules = RulePack(KIOSK_RULES, {"user_unlisted": user_unlisted, "upload_unapproved": upload_unapproved},
                     lambda event: {}, ())

    def classify(self, event: Mapping[str, Any], view: Any) -> tuple[str, str, str] | None:
        return self.rules.classify(event, view)

    def applied_controls(self, controls: Mapping[str, Any]) -> list[str]:
        return [PAUSE] if controls["feed"]["paused"] else []

    def own_controls(self, agent: Mapping[str, Any], scan: Mapping[str, Any],
                     names: Sequence[str] | None = None) -> dict[str, int]:
        return {name: int(record["control_event_id"][4:]) for name, record in agent.items()
                if name in self.applied_controls(scan["controls"]) and record["run_id"] == scan["run_id"]}

    def contained(self, flagged: list[dict[str, Any]], own: Mapping[str, int], view: Any) -> list[str] | None:
        if not own or not flagged or any(item["event"]["outcome"] != "denied" for item in flagged):
            return None
        return sorted(own)

    def read_problem(self, error: Exception) -> Exception:
        return error if isinstance(error, KioskProblem) else KioskProblem()

    def metric_scope(self) -> dict[str, Any]:
        return {}

    def metric_ignore(self) -> dict[str, tuple[str, ...]]:
        return {}

    def describe_series(self, name: str, labels: Mapping[str, str]) -> tuple[str, str]:
        return name, "counts"

    def metric_limits(self, baseline: Any) -> list[dict[str, Any]]:
        return []

    def flow_evidence(self, events: Sequence[Mapping[str, Any]], metrics: Any = None, runtime: Any = None
                      ) -> dict[str, Any]:
        """S1: a till's uploads and its sales to the feed, in the kiosk's own keys (a till and a
        destination, no host or process): the core's graph needs no other words."""
        tally = Tally()
        approved = {tuple(pair) for pair in BASELINE["approved_uploads"]}
        external = set()
        for event in events:
            if event["outcome"] != "observed":
                continue
            if event["event_type"] == "upload":
                pair = (event["source_asset"], event["detail"].get("destination"))
                external.add(pair[1])
                tally.add({"till": pair[0], "destination": pair[1]}, event_id=event["event_id"],
                          at=event["timestamp"], approved=pair in approved, suspicious=pair not in approved)
            elif event["event_type"] == "sale":
                tally.add({"till": event["source_asset"], "destination": FEED}, event_id=event["event_id"],
                          at=event["timestamp"], approved=True, suspicious=False)
        return {"fields": ["till", "destination"], "source": "till", "target": "destination",
                "flows": tally.flows(), "external": sorted(item for item in external if type(item) is str),
                "scopes": {PAUSE: [{"destination": FEED}]}}

    def business_count(self, scan: Mapping[str, Any]) -> int | None:
        return sum(1 for event in scan.get("events", []) if event["event_type"] == "sale")

    async def capture(self, minutes: int, *, end: Any = None, anomalies: Any = None) -> KioskEvidence:
        return KioskEvidence(self.system).capture(minutes, end)

    async def response_capture(self, minutes: int, *, end: Any, anomalies: Any = None) -> KioskEvidence:
        return KioskEvidence(self.system).capture(minutes, end)

    def references(self) -> KioskReferences:
        return KioskReferences()

    def evidence_client(self, session: Any, evidence: Any) -> Any:
        return evidence

    async def proposal_current(self, proposal: dict, report: dict, evidence: Any) -> bool:
        return await KioskChecks().current(proposal, report, evidence)

    def pinned_policy(self, references: Any) -> dict | None:
        return POLICY

    def proposal_effect(self, proposal: dict, evidence: Any) -> dict | None:
        if not proposal or proposal.get("action") != PAUSE:
            return None
        return {"action": PAUSE, "controls_before": evidence.controls,
                "controls_after": {**evidence.controls, "feed": {"id": FEED, "paused": True}}, "flows": [],
                "mission_requirement_met": True}

    def grant_checks(self) -> KioskChecks:
        return KioskChecks()

    def executor(self, grants: Any, journal: Any, before_write: Any = None) -> KioskExecutor:
        return KioskExecutor(self.system, grants, before_write)

    async def lookup(self, operation: Mapping[str, Any]) -> dict[str, Any]:
        """The kiosk's own control event after the dispatch, if any; read-only."""
        steps = operation.get("dispatches") or []
        if not steps or operation.get("run_id") != self.system.run_id:
            return {"verdict": "unknown", "detail": "another run", "control_event_id": None, "in_effect": None}
        found = [e for e in self.system.events if int(e["event_id"][4:]) > steps[0]["sequence"]
                 and e["event_type"] == "control_changed" and e["detail"].get("action") == steps[0]["action"]]
        if not found:
            return {"verdict": "not_applied", "detail": "no control event", "control_event_id": None,
                    "in_effect": self.system.paused if steps[0]["action"] == PAUSE else None}
        return {"verdict": "applied", "detail": "the feed's control event", "control_event_id": found[0]["event_id"],
                "in_effect": self.system.paused if steps[0]["action"] == PAUSE else None}

    def control_tool_call(self, action: str, grant_id: str, proposal_id: str, target: str) -> tuple[str, dict]:
        return "pause_feed", {"grant_id": grant_id, "proposal_id": proposal_id, "target": target}

    def register_tools(self, mcp: Any) -> None:
        return None

    def live_executions(self, scan: Mapping[str, Any], executions: list[dict[str, Any]]) -> list[dict]:
        return [record for record in executions
                if record["run_id"] == scan.get("run_id") and record["action"] in scan.get("applied", [])]

    def restore_candidates(self, scan: Mapping[str, Any], executions: list[dict[str, Any]]) -> list[dict]:
        if not executions:
            return []
        top = executions[-1]
        return [{"key": top["control_event_id"], "kind": "rollback", "origin": "agent", "action": RESUME,
                 "target": FEED, "reverses": PAUSE, "run_id": top["run_id"], "proposal_id": top["proposal_id"]}]

    def flagged_rows(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{"event_id": item["event"]["event_id"], "rule": item.get("rule"),
                 "host": item["event"]["source_asset"], "destination": item["event"]["detail"].get("destination")}
                for item in items if item.get("event")]

    def topology(self) -> dict[str, Any]:
        return {"title": "Kiosk map", "view_box": "0 0 400 120", "node_size": [152, 66],
                "nodes": {"kiosk": {"label": "Kiosk", "x": 20, "y": 20, "external": False},
                          "sales": {"label": "Sales feed", "x": 220, "y": 20, "external": True}},
                "edges": [{"id": "feed", "from": "kiosk", "to": "sales", "label": "sales", "sides": "rl"}],
                "legend": [{"key": "flow", "label": "Sales"}, {"key": "stopped", "label": "Paused"}]}

    def map_view(self, *, scan: Any, components: Any, flagged: list, proposal: Any, effect: Any,
                 business_per_minute: Any) -> dict[str, Any]:
        def view(paused: bool) -> dict[str, Any]:
            return {"nodes": {"kiosk": {"counts": [], "classes": [], "badges": []},
                              "sales": {"counts": [], "classes": ["external"], "badges": ["paused"] if paused else []}},
                    "edges": {"feed": {"classes": ["stopped" if paused else "active"],
                                       "label": "paused" if paused else "sales"}},
                    "summary": "The sales feed is paused." if paused else "The sales feed runs."}
        paused = bool(((scan or {}).get("controls") or {}).get("feed", {}).get("paused"))
        after = None
        if effect:
            after = view(True)
            after["edges"]["feed"]["classes"].append("preview")
        return {"now": view(paused), "after": after, "caption": "If you approve: pause the feed" if effect else None}
