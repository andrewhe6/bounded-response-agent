"""One consistent capture of a contract system, and Investigation's and Response's read-only view of it (O5c).

A capture reads the run's events that the system still holds (every page), `/health`, `/controls` and
`/metrics`, checks each against the contract and the run, re-reads to prove nothing moved while it
read, and binds it all, with the manifest's and the reviewed reference's digests and the watch's
frozen anomalies, into one SHA-256 digest. Investigation and Response then read only that capture,
through the tools here (the role's usual tool names), and a tool answers `stale_evidence` once the
system or the reference has moved on. Nothing here can change the system.

**A long run (D45).** A system holds only its newest events, so on a long run the oldest leave its log
while it is watched. That is no gap: a capture stays current while the events it holds, as far as the
system still has them, are unchanged and none is missing between them and the newest. What a capture
covers is judged on its window (`history`): the whole run, the whole window, or part of the window.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Mapping

from integrations.contract.client import ContractClient, ContractProblem, unrecorded
from integrations.contract.manifest import Manifest
from product import option_kinds
from product.carried import activity, frozen, own
from product.comparison import INCOMPLETE, PART_WINDOW, WHOLE_RUN, WHOLE_WINDOW
from product.investigation import INVESTIGATION_TOOL_NAMES
from product.reference_store import ReferenceStore
from product.techniques import clean as clean_tags
from product.timeutil import in_window, timestamp

# An anomaly the watch's detector found (product/detection/anomaly.py), as a capture holds it.
ANOMALY_KEYS = {"anomaly_id", "rule", "kind", "run_id", "series", "labels", "observed_per_minute",
                "learned_per_minute", "limit", "interval_seconds", "summary", "techniques"}
MAX_ANOMALIES = 20
EVENT_KEYS = ("run_id", "events", "latest_sequence", "first_retained", "dropped_events", "truncated")


def frozen_anomalies(anomalies: Any, run_id: str) -> list[dict[str, Any]]:
    """This run's alert anomalies of the right shape, newest 20, as plain data."""
    kept = []
    for item in anomalies or ():
        if (type(item) is dict and set(item) | {"techniques"} == ANOMALY_KEYS and item["run_id"] == run_id and item["kind"] == "alert"
                and type(item["anomaly_id"]) is str and re.fullmatch(r"ANOM-[A-F0-9]{12}", item["anomaly_id"])
                and type(item["summary"]) is str and len(item["summary"]) <= 240):
            kept.append(json.loads(json.dumps({**item, "techniques": clean_tags(item.get("techniques"))})))
    return kept[-MAX_ANOMALIES:]


# What a capture froze, besides its window's end and the digests of the manifest and the reference.
# FIX-15: what the model is told of Bounded Response's own events in a listing.
OWN_EVENTS = ("The events in made_by_bounded_response are Bounded Response's own controls and the Execution agent's "
              "probes: they are not activity, and no rule's flag on them is.")
CAPTURED = ("run_id", "data", "minutes", "anomalies", "carried", "health", "controls")
ANALYSIS_TOOLS = ("analyze_mission_impact", "simulate_response")


def state_of(controls: Any, health: Any) -> dict[str, Any] | None:
    """A capture's /controls and /health as the comparison engine's state (product/comparison.py)."""
    try:
        return {"controls": {name: entry["in_effect"] is True for name, entry in controls["controls"].items()},
                "services": {name: entry["available"] is True for name, entry in health["services"].items()},
                "healthy": health["healthy"] is True}
    except (KeyError, TypeError, AttributeError):
        return None


def dependencies(references: ReferenceStore) -> list[dict[str, Any]]:
    """The reviewed mission-dependency records, in catalog order; empty if unavailable."""
    catalog, records = references.catalog(), []
    for identifier in (catalog.get("ids") or {}).get("mission_dependencies", []):
        result = references.lookup("mission_dependencies", identifier)
        if result.get("status") == "ok":
            records.append(result["record"])
    return records


def steady(health: dict[str, Any]) -> dict[str, Any]:
    """A /health answer as evidence holds it: without the business count. That count moves with a
    living system's ordinary work, which never changes its events or controls, so a capture neither
    shows nor binds it, and ambient work can't make evidence stale. The dashboard reads it from the
    watch's scan instead."""
    return {**health, "business": {**health["business"], "count": None}}


def history_complete(captured: dict[str, Any], context: dict[str, Any], events_result: dict[str, Any]) -> bool:
    """The capture has no gap: every sequence from its first event to the newest, nothing truncated
    or unrecorded, and the system's telemetry healthy and holding those events. On a long run (D45)
    its first event isn't the run's first: `history` says what it covers. Health is read after the
    events, so newer events may already count, or have pushed the oldest out (Q12)."""
    events, telemetry = captured["events"], context["health"]["telemetry"]
    first = events[0]["sequence"] if events else 1
    return not (captured["truncated"] or unrecorded(captured) or not telemetry["healthy"]
                or first < captured["first_retained"] or len(events) != captured["latest_sequence"] - first + 1
                or any(event["sequence"] != index for index, event in enumerate(events, first))
                or telemetry["retained_events"] < len(events))


CHANGE_EVENT = re.compile(r"^[a-z][a-z0-9]{1,7}-[0-9]{6,12}$")


def controls_agree(captured: Mapping[str, Any], controls: Mapping[str, Any]) -> bool:
    """RUN-4: every change `/controls` names (a control's last change, or a target's) that falls among the events
    captured is a `control_changed` event there. One that left a long run's log (D45), or came after the capture's
    newest event, is no disagreement; any other is evidence that doesn't hold together, and no control runs on it."""
    events = captured["events"]
    if not events:
        return True
    first, held = events[0]["sequence"], {event["event_id"]: event for event in events}
    for entry in (controls.get("controls") or {}).values():
        if type(entry) is not dict:
            continue
        named = [entry.get("changed_event"), *(item.get("changed_event") for item in entry.get("targets") or []
                                               if type(item) is dict)]
        for changed in (item for item in named if type(item) is str and CHANGE_EVENT.fullmatch(item)):
            if not first <= int(changed.rsplit("-", 1)[1]) <= captured["latest_sequence"]:
                continue
            event = held.get(changed)
            if event is None or event["event_type"] != "control_changed":
                return False
    return True


def history(captured: Mapping[str, Any], start: datetime, end: datetime) -> str:
    """What a capture without a gap covers of its window (D45; product/comparison.py names the
    values): the whole run, the whole window (the run has older events), or part of the window (the
    system no longer holds its oldest events). An event dated after the capture's end leaves the
    window incomplete, because it can't be trusted to hold everything; so does one dated before the window but
    recorded after one that is in it."""
    events = captured["events"]
    if any(timestamp(event["timestamp"]) > end for event in events):
        return INCOMPLETE
    inside = in_window(events, start, end)
    if inside and len(inside) != captured["latest_sequence"] - inside[0]["sequence"] + 1:
        return INCOMPLETE
    if len(inside) == captured["latest_sequence"]:
        return WHOLE_RUN
    reaches = bool(events) and (events[0]["sequence"] == 1 or timestamp(events[0]["timestamp"]) <= start)
    return WHOLE_WINDOW if reaches else PART_WINDOW


def same_health(first: Mapping[str, Any], second: Mapping[str, Any]) -> bool:
    """Two health answers agree on the system's state: in everything but the counts of the events it
    retains and of those that left its log, which move with every new event (Q12, D45)."""
    def state(health: Mapping[str, Any]) -> dict[str, Any]:
        return {**health, "telemetry": {**health["telemetry"], "retained_events": None, "dropped_events": None}}
    return state(first) == state(second)


def focused(controls: Mapping[str, Any], target: str | None) -> Any:
    """The controls as they bear on one target (Q12): a targeted action keeps only that target's
    state, so a control applied meanwhile to another client or account leaves a request that waits
    for it current. Controls with an exact target are kept whole. With no target, all of it."""
    if target is None:
        return controls
    kept = {}
    for name, entry in (controls.get("controls") or {}).items():
        kept[name] = ({"target": entry["target"], "targets": [item for item in entry["targets"] if item["target"] == target]}
                      if "targets" in entry else entry)
    return {**controls, "controls": kept}


def consecutive(events: list[Mapping[str, Any]]) -> bool:
    """Each event's sequence follows the one before: none between them was lost or never recorded."""
    return all(event["sequence"] == index for index, event in enumerate(events, events[0]["sequence"] if events else 1))


def extends(earlier: Mapping[str, Any], later: Mapping[str, Any]) -> bool:
    """`later` is `earlier`'s run with nothing lost or changed: the same events, as far as the system
    still holds them, and perhaps newer ones after (Q12: monitoring goes on, so new events don't make
    evidence stale; D45: on a long run each new event pushes the oldest out of the log). A missing
    event between the two, or one that couldn't be recorded, is a loss. Controls and health are
    compared whole, elsewhere."""
    first, then, newest = earlier["events"], later["events"], earlier["latest_sequence"]
    begins = then[0]["sequence"] if then else later["first_retained"]
    held = first[0]["sequence"] if first else newest + 1
    return (later["run_id"] == earlier["run_id"] and later["latest_sequence"] >= newest
            and earlier["first_retained"] <= later["first_retained"] <= begins <= newest + 1
            and unrecorded(later) == unrecorded(earlier)
            and all(event["sequence"] == index for index, event in enumerate(then, begins))
            and [event for event in first if event["sequence"] >= begins]
            == [event for event in then if held <= event["sequence"] <= newest])


class ContractEvidence:
    """One capture of one contract system."""

    mode = "contract"

    def __init__(self, manifest: Manifest, client: ContractClient, references: ReferenceStore, profile: Any) -> None:
        self.manifest, self.client, self.references, self.profile = manifest, client, references, profile

    def _read(self, route: str) -> dict[str, Any]:
        answer = self.client.read(route)
        if answer["run_id"] != self.run_id:
            raise ContractProblem("between_runs", "The system started a new run while it was read.")
        return steady(answer) if route == "/health" else answer

    async def read_events(self) -> dict[str, Any]:
        page = await asyncio.to_thread(self.client.held_events, self.run_id)
        return {key: page[key] for key in EVENT_KEYS}

    runtime: Any = None  # OPT-5a: the container runtime, read once for an analysis that answers a gather (D21)

    async def capture(self, minutes: int, *, end: Any = None, anomalies: Any = None,
                      carried: Any = None, runtime: Any = None) -> "ContractEvidence":
        if type(minutes) is not int or not 1 <= minutes <= 60:
            raise ValueError("Investigation window must be 1-60 minutes.")
        ready = await asyncio.to_thread(self.client.read, "/ready")
        if ready["run_id"] is None:
            raise ContractProblem("no_run", "The system has no active run.")
        self.run_id = ready["run_id"]
        self.data = await self.read_events()
        self.end = timestamp(end) if end is not None else datetime.now(timezone.utc)
        if self.end > datetime.now(timezone.utc):
            raise ValueError("A capture's window cannot end in the future.")
        self.minutes = minutes
        self.anomalies = frozen_anomalies(anomalies, self.run_id)
        self.carried = frozen(carried, self.run_id)
        self.runtime = deepcopy(runtime) if type(runtime) is dict else None
        self.health = await asyncio.to_thread(self._read, "/health")
        self.controls = await asyncio.to_thread(self._read, "/controls")
        self.catalog = self.references.catalog()
        if self.catalog.get("status") != "ok":
            raise ValueError("The system's reviewed reference is unavailable.")
        if not await self.is_current():
            if unrecorded(self.data) or not consecutive(self.data["events"]):
                # Found with the attack range (section L): events the system never recorded read as a change.
                raise ValueError("The system could not record some of its events, so no capture of this run is "
                                 "complete; it is analyzed again once they have left the system's log or a new run "
                                 "starts.")
            raise ValueError("The system changed while it was captured; analyze again.")
        return self

    async def is_current(self, focus: str | None = None) -> bool:
        """The capture still describes the system (Q12): its events are still the first ones, and the
        health, the controls (as they bear on `focus`, a waiting request's target) and the reference
        are unchanged."""
        try:
            events = await self.read_events()
            health = await asyncio.to_thread(self._read, "/health")
            controls = await asyncio.to_thread(self._read, "/controls")
            after = await self.read_events()
        except ContractProblem:
            return False
        # Q12: new events after the capture don't make it stale (monitoring goes on while a request
        # waits); its own events, the health, the controls and the reference must be unchanged.
        return (extends(self.data, events) and extends(self.data, after) and same_health(health, self.health)
                and focused(controls, focus) == focused(self.controls, focus)
                and self.references.catalog().get("sha256") == self.catalog["sha256"])

    def history(self) -> str:
        """What this capture covers of its window (D45)."""
        return history(self.data, self.end - timedelta(minutes=self.minutes), self.end)

    def window_events(self) -> list[dict[str, Any]]:
        """The capture's events that are in its window: what is compared and cited."""
        return in_window(self.data["events"], self.end - timedelta(minutes=self.minutes), self.end)

    def digest(self) -> str:
        """Bind the events, the window, the state, the manifest and the reference together."""
        return hashlib.sha256(json.dumps({
            "mode": self.mode, "system": self.manifest.system, "manifest": self.manifest.digest,
            "events": self.data, "health": self.health, "controls": self.controls,
            "window_end": self.end.isoformat(), "minutes": self.minutes, "references": self.catalog["sha256"],
            "anomalies": self.anomalies, "carried": self.carried,
            **({"runtime": self.runtime} if self.runtime is not None else {})},
            sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def export(self) -> dict[str, Any]:
        """The capture as plain data, for the decision history (U1): what `digest` binds, and nothing else."""
        return deepcopy({"mode": self.mode, "system": self.manifest.system, "manifest": self.manifest.digest,
                         "references": self.catalog["sha256"], "window_end": self.end.isoformat(),
                         **{name: getattr(self, name) for name in CAPTURED},
                         **({"runtime": self.runtime} if self.runtime is not None else {})})

    # ----- Investigation's view: the role's usual tools, over this capture -----

    async def list_tools(self) -> Any:
        return SimpleNamespace(tools=[SimpleNamespace(name=name, annotations=SimpleNamespace(read_only_hint=True))
                                      for name in INVESTIGATION_TOOL_NAMES])

    async def call_tool(self, name: str, args: dict[str, Any]) -> Any:
        if name not in INVESTIGATION_TOOL_NAMES:
            raise ValueError("Investigation tools only.")
        if name == "get_it_recent_events":
            minutes, limit = args["minutes"], args["limit"]
            if (type(minutes) is not int or not 1 <= minutes <= 60 or type(limit) is not int
                    or not 1 <= limit <= option_kinds.READ_LIMIT.get()):  # deeper only after a gather (OPT-5a)
                raise ValueError("Invalid event window.")
            if not await self.is_current():
                result = {"status": "stale_evidence", "run_id": self.run_id}
            elif minutes > self.minutes:
                raise ValueError("A read can't widen the captured review window.")
            else:
                start = self.end - timedelta(minutes=minutes)
                matching = in_window(self.data["events"], start, self.end)
                limitations = [f"Events as {self.manifest.data['title']} reports them; no proof of intent."]
                held = self.history()
                if self.data["truncated"] or unrecorded(self.data) or held == INCOMPLETE:
                    limitations.append("Incomplete event history: missing events may hide activity.")
                elif held == PART_WINDOW:
                    limitations.append("The system no longer holds this window's oldest events: earlier activity in it "
                                       "can't be seen.")
                elif held == WHOLE_WINDOW:
                    limitations.append("The run has events older than this window; they aren't listed.")
                if len(matching) > limit:
                    limitations.append(f"Only the newest {limit} of the window's {len(matching)} events are listed; "
                                       "the capture holds them all.")
                mine = sorted(own(self.carried) & {event["event_id"] for event in matching[-limit:]})
                if mine:
                    limitations.append(OWN_EVENTS)
                result = {"status": "ok", "mode": self.mode, "run_id": self.run_id, "window_minutes": minutes,
                          "window_start": start.isoformat(), "window_end": self.end.isoformat(),
                          "events": matching[-limit:], "returned": min(limit, len(matching)),
                          "total_matching": len(matching), "latest_sequence": self.data["latest_sequence"],
                          "dropped_events": self.data["dropped_events"],
                          "truncated": self.data["truncated"] or len(matching) > limit, "limitations": limitations,
                          **({"made_by_bounded_response": mine} if mine else {})}
        elif name == "get_it_environment":
            result = {"status": "ok", "mode": self.mode, "system": self.manifest.system, "run_id": self.run_id,
                      "captured_at": self.end.isoformat(), "mission": self.manifest.data["mission"],
                      "health": self.health, "controls": self.controls, "anomalies": self.anomalies,
                      "history": self.history(), "carried": self.carried,
                      "reference_sha256": self.catalog["sha256"],
                      "mission_dependencies": dependencies(self.references),
                      **({"container_runtime": self.runtime} if self.runtime is not None else {}),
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


class Replayed(ContractEvidence):
    """A capture rebuilt from what `export` kept (U5), for a replay: it reads no system, and is current while
    the reviewed reference is the one it was taken with."""

    def restore(self, saved: Mapping[str, Any], digest: str | None) -> Any:
        self.catalog = self.references.catalog()
        if (saved.get("mode") != self.mode or saved.get("system") != self.manifest.system
                or saved.get("manifest") != self.manifest.digest or saved.get("references") != self.catalog.get("sha256")):
            raise ValueError("The kept capture is of another system, manifest or reference.")
        for name in CAPTURED:
            setattr(self, name, deepcopy(saved[name]))
        self.runtime = deepcopy(saved.get("runtime"))
        self.end = timestamp(saved["window_end"])
        if digest is not None and self.digest() != digest:
            raise ValueError("The kept capture doesn't match its digest.")
        return self

    async def is_current(self, focus: str | None = None) -> bool:
        return self.references.catalog().get("sha256") == self.catalog["sha256"]


class ContractResponseEvidence(ContractEvidence):
    """Response's view of a capture: Investigation's tools, the reviewed policy, and the impact analysis and
    simulation of every comparable action, from the system's reviewed model. Read-only."""

    @property
    def model(self) -> Any:
        return self.profile.model

    def analysis(self, name: str, action: str) -> dict[str, Any]:
        if name not in ANALYSIS_TOOLS or self.model is None:
            raise ValueError("Unknown analysis tool.")
        state = state_of(self.controls, self.health)
        if name == "simulate_response":
            units = self.model.units(activity(self.window_events(), self.carried), self.profile.baseline(self.references),
                                     self.anomalies)
            return self.model.simulate(action, state, units)
        return self.model.impact(action, state, dependencies(self.references),
                                 getattr(self.profile, "reviewed_map", None))

    async def list_tools(self) -> Any:
        names = (*INVESTIGATION_TOOL_NAMES, "get_response_policy", *(ANALYSIS_TOOLS if self.model is not None else ()))
        return SimpleNamespace(tools=[SimpleNamespace(name=name, annotations=SimpleNamespace(read_only_hint=True))
                                      for name in names])

    async def call_tool(self, name: str, args: dict[str, Any]) -> Any:
        if name == "get_response_policy":
            return SimpleNamespace(is_error=False, structured_content=self.references.lookup(
                "response_policies", args["policy_id"]))
        if name in ANALYSIS_TOOLS:
            if set(args) != {"action"}:
                raise ValueError("Analysis tools take exactly one action.")
            return SimpleNamespace(is_error=False, structured_content=self.analysis(name, args["action"]))
        return await super().call_tool(name, args)


class ReplayedEvidence(Replayed, ContractEvidence):
    """Investigation's view of a kept capture."""


class ReplayedResponseEvidence(Replayed, ContractResponseEvidence):
    """Response's view of a kept capture."""
