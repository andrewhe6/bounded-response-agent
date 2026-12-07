"""Incidents: one stretch of flagged activity, or one need to restore the system, with its timeline (M1d).

An incident opens when the watch flags activity, or when Bounded Response first proposes an undo or a
repair with nothing open; activity flagged while such a restore incident is open opens its own, and the
restore's stays open beside it (FIX-16). Every later step joins it: the Investigation report, the proposal, the
operator's choice or the policy's authorization, the execution and its verification, the undo or
repair. It closes when the episode ends:

- `monitoring`: Response chose continued monitoring.
- `contained`: the flagged attempts were stopped by a control Bounded Response had already verified.
- `restored`: the undo or the repair brought the system back.
- `undo_rejected`, `repair_rejected`: the operator kept the control, or the service down.
- `stood_down`: the operator rejected the control and Bounded Response's follow-up.
- `run_changed`: the system started a new run.

Each timeline entry may cite the records it came from (event, report, proposal and audit IDs).
The incident also keeps the time each pipeline stage was first reached, for the dashboard.
Nothing here decides or changes anything: it records what the other parts did.
"""

from __future__ import annotations

import builtins
import copy
import secrets
from collections import OrderedDict
from datetime import datetime, timezone
from contextvars import ContextVar
from typing import Any, Callable

from product import operators
from product import steps as agent_steps
from product import timing

STAGES = ("detected", "assessed", "proposed", "approved", "authorized", "executing", "verified",
          "rolled_back", "undo_proposed", "restored")
OUTCOMES = ("monitoring", "contained", "restored", "undo_rejected", "repair_rejected", "stood_down",
            "run_changed", "denied", "recommended", "watching")
REF_KINDS = ("events", "reports", "proposals", "audits", "rules", "anomalies", "techniques")
MAX_REFS = 40          # per kind, per incident
MAX_TEXT = 300
MEMORY_INCIDENTS = 50  # kept in memory when the store is unavailable
# SPEED-4: the incident an analysis beside the primary one belongs to, set for its task; None: the open incident.
ACTIVE: ContextVar[str | None] = ContextVar("active_incident", default=None)
MAX_STEPS = 160        # DASH-2: an incident's agent steps, the newest kept (the store keeps as many)
MAX_CHANGES = 12       # DASH-12: the changes an incident applied, the newest kept


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# Q25 (D41): which part of the loop each timeline entry comes from. Detection and the Execution agent are
# trusted code; the Mapper agent, Investigation and Response use a model, with read-only tools; the
# gate is trusted code too; a person approves, rejects or chooses.
ROLES = ("detection", "mapper", "investigation", "response", "gate", "executor", "person")
SOURCES = ("dashboard", "terminal", "hub")
ROLE_OF = {
    **dict.fromkeys(("flagged", "echo", "mission_unhealthy", "contained", "lapsed", "run_changed", "expired",
                     "closed", "joined"), "detection"),
    **dict.fromkeys(("analysis_started", "assessed", "investigation_stopped", "follow_up", "analysis_kept",
                     "not_analyzed"), "investigation"),
    **dict.fromkeys(("contain_first", "contain_declined"), "gate"),
    **dict.fromkeys(("proposed", "followup", "rethinking", "response_stopped", "recommended", "monitoring",
                     "plan_continued", "undo_proposed", "stood_down", "gathering", "watching_closer", "waiting",
                     "escalated"), "response"),
    **dict.fromkeys(("denied", "authorized", "autonomy_declined", "waiting", "revoked", "observed_only",
                     "already_in_effect"), "gate"),
    **dict.fromkeys(("executing", "verified", "rolled_back", "restored", "reconciled"), "executor"),
    **dict.fromkeys(("approved", "rejected", "acknowledged", "operator_chose", "undo_approved", "undo_rejected",
                     "repair_rejected", "escalation_cleared"), "person"),
}


def role_of(kind: str) -> str:
    """A timeline entry's role, from its kind: the loop's step that recorded it."""
    if kind in ROLE_OF:
        return ROLE_OF[kind]
    if kind.startswith(("execution_", "undo_", "repair_", "rollback_")):
        return "executor"
    if kind.startswith("map"):
        return "mapper"
    return "detection"


class IncidentLog:
    """The open incident and the recent ones; persisted through the store when it works."""

    def __init__(self, store: Any, clock: Callable[[], datetime] = now_utc) -> None:
        self.store, self.clock = store, clock
        self._memory: OrderedDict[str, tuple[dict[str, Any], list[dict[str, Any]]]] = OrderedDict()
        self._steps: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()  # DASH-2: without a store
        self.current: dict[str, Any] | None = None
        self.side: dict[str, dict[str, Any]] = {}  # SPEED-4: incidents analyzed beside the open one, by ID
        # FIX-9: told of each incident as it closes, after it is saved (the inbox expires its waiting requests).
        self.closing: list[Callable[[dict[str, Any]], object]] = []
        resumed = store.open_incident() if store is not None else None
        if resumed is not None:
            self.current = resumed
            self._remember(resumed, store.incident_events(resumed["incident_id"]))

    # ----- writing -----

    def open(self, *, kind: str, title: str, run_id: str | None = None) -> dict[str, Any]:
        """Open a new incident, closing any open one first as superseded by the new run or activity."""
        at = self.clock().isoformat()
        incident: dict[str, Any] = {"incident_id": "INC-" + secrets.token_hex(4).upper(), "kind": kind,
                    "title": title[:120], "run_id": run_id, "status": "open", "opened_at": at,
                    "closed_at": None, "outcome": None, "summary": title[:MAX_TEXT], "stages": {},
                    "refs": {name: [] for name in REF_KINDS}, "action": None, "event_count": 0, "timing": []}
        self.current = incident
        self._remember(incident, [])
        self._save(incident)
        return incident

    def open_side(self, *, kind: str, title: str, run_id: str | None = None) -> dict[str, Any]:
        """SPEED-4: an incident for separate activity analyzed beside the open one; the open one stays open."""
        at = self.clock().isoformat()
        incident: dict[str, Any] = {"incident_id": "INC-" + secrets.token_hex(4).upper(), "kind": kind,
                                    "title": title[:120], "run_id": run_id, "status": "open", "opened_at": at,
                                    "closed_at": None, "outcome": None, "summary": title[:MAX_TEXT], "stages": {},
                                    "refs": {name: [] for name in REF_KINDS}, "action": None, "event_count": 0,
                                    "timing": [], "beside": self.current_id()}
        self.side[incident["incident_id"]] = incident
        self._remember(incident, [])
        self._save(incident)
        return incident

    def _here(self) -> dict[str, Any] | None:
        """The incident this task records on: its own side incident (SPEED-4), else the open one."""
        active = ACTIVE.get()
        if active:  # never on the open one: a late record of a side incident that closed is dropped
            return self.side.get(active)
        return self.current

    def record(self, kind: str, text: str, *, stage: str | None = None, refs: dict[str, list[str]] | None = None,
               run_id: str | None = None, open_as: str | None = None, title: str | None = None,
               action: str | None = None, source: str | None = None) -> dict[str, Any] | None:
        """Add one timeline entry to the open incident and return it.

        With no incident open, `open_as` names the kind to open one as; without it nothing is
        recorded (a late report about an incident that already closed). A different `run_id`
        than the open incident's closes that one as `run_changed` first.
        """
        here = self._here()
        if here is not None and run_id and here.get("run_id") and here["run_id"] != run_id:
            self.close("run_changed", "the system started a new run")
        incident = self._here()
        if (incident is not None and incident is self.current and open_as == "activity" and not ACTIVE.get()
                and incident.get("kind") == "restore"):
            # FIX-16: flagged activity while an undo or a repair waits is an incident of its own; the restore's stays
            # open beside it, with its title, until its undo or repair is answered
            self.side[incident["incident_id"]] = incident
            self.current = incident = None
        if incident is None:
            if open_as is None or ACTIVE.get():  # a side task never opens an incident (SPEED-4)
                return None
            incident = self.open(kind=open_as, title=title or text, run_id=run_id)
        if run_id and not incident.get("run_id"):
            incident["run_id"] = run_id
        at = self.clock().isoformat()
        role = role_of(kind)
        entry: dict[str, Any] = {"at": at, "kind": kind, "text": text[:MAX_TEXT],
                                 "stage": stage if stage in STAGES else None,
                 "refs": self._clean(refs), "role": role,
                 # Q25: who answered, for a person's step (the dashboard, the terminal or the hub, Q20a)
                 **({"source": source if source in SOURCES else "dashboard"} if role == "person" else {}),
                 # TRUST-1 (D77): and, with operators listed, which one, with their role
                 **({"operator": operators.label()} if role == "person" and operators.label() else {})}
        if entry["stage"] and entry["stage"] not in incident["stages"]:
            incident["stages"][entry["stage"]] = at
        for name, values in entry["refs"].items():
            merged = incident["refs"].setdefault(name, [])
            merged.extend(value for value in values if value not in merged)
            del merged[:-MAX_REFS]
        if action:
            incident["action"] = action
        incident["summary"] = entry["text"]
        incident["event_count"] = incident.get("event_count", 0) + 1
        self._memory_events(incident["incident_id"]).append(entry)
        del self._memory_events(incident["incident_id"])[:-200]
        self._save(incident, entry)
        return entry

    def close(self, outcome: str, text: str, *, refs: dict[str, list[str]] | None = None) -> None:
        """Close the open incident (or this task's side incident, SPEED-4) with its outcome; nothing happens when none
        is open."""
        here = self._here()
        if here is None:
            return
        self.record("closed", text, refs=refs)
        if here is self.current:
            incident, self.current = self.current, None
        else:
            incident = self.side.pop(here["incident_id"])
        incident.update(status="closed", closed_at=self.clock().isoformat(),
                        outcome=outcome if outcome in OUTCOMES else "closed")
        self._save(incident)
        for listener in list(self.closing):
            try:
                listener(incident)
            except Exception:  # noqa: BLE001 - a listener never stops a close
                pass

    def changed(self, action: str) -> None:
        """DASH-12: a change the system took, applied and verified, or a repair that restored it, on this task's
        incident; the page marks one with no undo. It records only."""
        here = self._here()
        if here is None or type(action) is not str:
            return
        changes = here.setdefault("changes", [])
        changes.append(action[:60])
        del changes[:-MAX_CHANGES]
        self._save(here)

    def time(self, stage: str, began: Any, ended: Any = None, *, note: str = "",
             incident_id: str | None = None) -> dict[str, Any] | None:
        """SPEED-1: one stage's span on an incident (product/timing.py): the open one, or the one named, which may
        have closed since the stage began. Nothing is recorded for an unknown incident or stage."""
        item = timing.span(stage, began, ended, note)
        if item is None:
            return None
        here = self._here()
        incident = here if incident_id is None or (here or {}).get("incident_id") == incident_id             else self._known(incident_id)
        if incident is None:
            return None
        incident["timing"] = timing.add(list(incident.get("timing") or []), item)
        self._save(incident)
        return item

    def step(self, agent: str, text: str, *, incident_id: str | None = None) -> dict[str, Any] | None:
        """DASH-2 (D70): one agent step on the open incident, or the one named; nothing without an incident."""
        item = agent_steps.step(agent, text)
        target = incident_id or self.current_id()
        if item is None or target is None:
            return None
        kept = self._steps.setdefault(target, [])
        kept.append(item)
        del kept[:-MAX_STEPS]
        while len(self._steps) > MEMORY_INCIDENTS:
            self._steps.popitem(last=False)
        if self.store is not None:
            self.store.add_incident_step(target, item)
        return item

    def steps(self, incident_id: str | None, limit: int = MAX_STEPS) -> list[dict[str, Any]]:
        """An incident's steps, oldest first: from the store when it works, else from memory."""
        if not incident_id:
            return []
        if self.store is not None and self.store.available:
            return self.store.incident_steps(incident_id)[-limit:]
        return list(self._steps.get(incident_id, []))[-limit:]

    def timed(self, stage: str) -> bool:
        """Whether the open incident has a span of this stage already."""
        here = self._here()
        return here is not None and any(item.get("stage") == stage for item in here.get("timing") or [])

    def timing_of(self, incident_id: str | None) -> dict[str, Any] | None:
        """SPEED-1: an incident's stage times, summed (product/timing.py); None when it has none."""
        incident = (self.current if incident_id is None or (self.current or {}).get("incident_id") == incident_id
                    else self._known(incident_id))
        found = timing.summary((incident or {}).get("timing") or [])
        return found or None

    def view_current(self) -> dict[str, Any] | None:
        """The open incident as the overview shows it: its stages in order, and its stage times summed."""
        return self._ordered(copy.deepcopy(self.current)) if self.current is not None else None

    def latest_timing(self) -> dict[str, Any] | None:
        """SPEED-1: the newest incident's stage times, in words, for `status`, `follow` and the hub."""
        incident = self.current or next(iter(self.list(1)), None)
        spans = (incident or {}).get("timing") or []
        if incident is None or not spans:
            return None
        return {"incident_id": incident["incident_id"], "summary": timing.summary(spans), "lines": timing.lines(spans)}

    def current_id(self) -> str | None:
        here = self._here()
        return here["incident_id"] if here is not None else None

    def _known(self, incident_id: str) -> dict[str, Any] | None:
        if incident_id in self.side:
            return self.side[incident_id]
        cached = self._memory.get(incident_id)
        if cached is not None:
            return cached[0]
        if self.store is not None and self.store.available:
            return next((item for item in self.store.incidents(200) if item["incident_id"] == incident_id), None)
        return None

    def stage_reached(self, stage: str) -> bool:
        here = self._here()
        return here is not None and stage in here["stages"]

    # ----- reading -----

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        """The newest incidents first, without their timelines."""
        if self.store is not None and self.store.available:
            records = self.store.incidents(limit)
        else:
            records = [incident for incident, _ in reversed(self._memory.values())][:limit]
        return [self._ordered(record) for record in records]

    def get(self, incident_id: str) -> dict[str, Any] | None:
        """One incident with its timeline, oldest entry first; None if unknown."""
        if type(incident_id) is not str or len(incident_id) > 40:
            return None
        if self.store is not None and self.store.available:
            record = next((item for item in self.store.incidents(200) if item["incident_id"] == incident_id), None)
            if record is not None:
                return {**self._ordered(record), "timeline": self.store.incident_events(incident_id),
                        "steps": self.store.incident_steps(incident_id)}
        cached = self._memory.get(incident_id)
        if cached is None:
            return None
        return {**self._ordered(cached[0]), "timeline": list(cached[1]), "steps": self.steps(incident_id)}

    # ----- plumbing -----

    @staticmethod
    def _ordered(record: dict[str, Any]) -> dict[str, Any]:
        """A copy whose stages follow the pipeline's order (the store keeps JSON keys sorted)."""
        stages = record.get("stages") or {}
        return {**record, "stages": {stage: stages[stage] for stage in STAGES if stage in stages},
                "timing_summary": timing.summary(record.get("timing") or [])}

    @staticmethod
    def _clean(refs: dict[str, builtins.list[str]] | None) -> dict[str, builtins.list[str]]:
        cleaned: dict[str, builtins.list[str]] = {}
        for name, values in (refs or {}).items():
            if name in REF_KINDS:
                cleaned[name] = [str(value)[:60] for value in values if value][:MAX_REFS]
        return cleaned

    def _remember(self, incident: dict[str, Any], events: builtins.list[dict[str, Any]]) -> None:
        self._memory[incident["incident_id"]] = (incident, list(events))
        while len(self._memory) > MEMORY_INCIDENTS:
            self._memory.popitem(last=False)

    def _memory_events(self, incident_id: str) -> builtins.list[dict[str, Any]]:
        if incident_id not in self._memory and self.current is not None:
            self._remember(self.current, [])
        return self._memory[incident_id][1]

    def _save(self, incident: dict[str, Any], entry: dict[str, Any] | None = None) -> None:
        if self.store is None:
            return
        self.store.save_incident(incident)
        if entry is not None:
            self.store.add_incident_event(incident["incident_id"], entry)
