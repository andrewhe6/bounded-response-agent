"""One consistent capture of a contract system, and Investigation's and Response's read-only view of it (O5c).

A capture reads the whole run's events (every page), `/health`, `/controls` and `/metrics`,
checks each against the contract and the run, re-reads to prove nothing moved while it read, and
binds it all, with the manifest's and the reviewed reference's digests and the watch's frozen
anomalies, into one SHA-256 digest. Investigation and Response then read only that capture, through the
tools here (the role's usual tool names), and a tool answers `stale_evidence` once the system or the
reference has moved on. Nothing here can change the system.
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

from integrations.contract.client import ContractClient, ContractProblem
from integrations.contract.manifest import Manifest
from product.investigation import INVESTIGATION_TOOL_NAMES
from product.reference_store import ReferenceStore
from product.timeutil import in_window, timestamp

# An anomaly the watch's detector found (product/detection/anomaly.py), as a capture holds it.
ANOMALY_KEYS = {"anomaly_id", "rule", "kind", "run_id", "series", "labels", "observed_per_minute",
                "learned_per_minute", "limit", "interval_seconds", "summary"}
MAX_ANOMALIES = 20


def frozen_anomalies(anomalies: Any, run_id: str) -> list[dict[str, Any]]:
    """This run's alert anomalies of the right shape, newest 20, as plain data."""
    kept = []
    for item in anomalies or ():
        if (type(item) is dict and set(item) == ANOMALY_KEYS and item["run_id"] == run_id and item["kind"] == "alert"
                and type(item["anomaly_id"]) is str and re.fullmatch(r"ANOM-[A-F0-9]{12}", item["anomaly_id"])
                and type(item["summary"]) is str and len(item["summary"]) <= 240):
            kept.append(json.loads(json.dumps(item)))
    return kept[-MAX_ANOMALIES:]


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
    """The whole run is in the capture: nothing truncated or dropped, sequences gapless from 1, and
    the system's telemetry healthy and holding at least those events (health is read after the
    events, so a newer event may already count: Q12)."""
    telemetry = context["health"]["telemetry"]
    return not (captured["truncated"] or captured["dropped_events"] or events_result.get("dropped_events")
                or captured["first_retained"] != 1 or not telemetry["healthy"]
                or len(captured["events"]) != captured["latest_sequence"]
                or any(event["sequence"] != index for index, event in enumerate(captured["events"], 1))
                or telemetry["retained_events"] < len(captured["events"]) or telemetry["dropped_events"] != 0)


def same_health(first: Mapping[str, Any], second: Mapping[str, Any]) -> bool:
    """Two health answers agree on the system's state: in everything but the count of events it
    retains, which grows with every new event (Q12)."""
    def state(health: Mapping[str, Any]) -> dict[str, Any]:
        return {**health, "telemetry": {**health["telemetry"], "retained_events": None}}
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


def extends(earlier: Mapping[str, Any], later: Mapping[str, Any]) -> bool:
    """`later` is `earlier`'s run with nothing lost or changed: the same events first, and perhaps
    newer ones after (Q12: monitoring goes on, so new events don't make evidence stale). Controls
    and health are compared whole, elsewhere."""
    first, then = earlier["events"], later["events"]
    return (later["run_id"] == earlier["run_id"] and then[:len(first)] == first
            and later["first_retained"] == earlier["first_retained"]
            and later["dropped_events"] == earlier["dropped_events"])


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
        page = await asyncio.to_thread(self.client.events_after, 0, self.run_id)
        return {key: page[key] for key in ("run_id", "events", "latest_sequence", "first_retained", "dropped_events",
                                           "truncated")}

    async def capture(self, minutes: int, *, end: Any = None, anomalies: Any = None) -> "ContractEvidence":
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
        self.health = await asyncio.to_thread(self._read, "/health")
        self.controls = await asyncio.to_thread(self._read, "/controls")
        self.catalog = self.references.catalog()
        if self.catalog.get("status") != "ok":
            raise ValueError("The system's reviewed reference is unavailable.")
        if not await self.is_current():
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

    def digest(self) -> str:
        """Bind the events, the window, the state, the manifest and the reference together."""
        return hashlib.sha256(json.dumps({
            "mode": self.mode, "system": self.manifest.system, "manifest": self.manifest.digest,
            "events": self.data, "health": self.health, "controls": self.controls,
            "window_end": self.end.isoformat(), "minutes": self.minutes, "references": self.catalog["sha256"],
            "anomalies": self.anomalies}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    # ----- Investigation's view: the role's usual tools, over this capture -----

    async def list_tools(self) -> Any:
        return SimpleNamespace(tools=[SimpleNamespace(name=name, annotations=SimpleNamespace(read_only_hint=True))
                                      for name in INVESTIGATION_TOOL_NAMES])

    async def call_tool(self, name: str, args: dict[str, Any]) -> Any:
        if name not in INVESTIGATION_TOOL_NAMES:
            raise ValueError("Investigation tools only.")
        if name == "get_it_recent_events":
            minutes, limit = args["minutes"], args["limit"]
            if type(minutes) is not int or not 1 <= minutes <= 60 or type(limit) is not int or not 1 <= limit <= 100:
                raise ValueError("Invalid event window.")
            if not await self.is_current():
                result = {"status": "stale_evidence", "run_id": self.run_id}
            elif minutes > self.minutes:
                raise ValueError("A read can't widen the captured review window.")
            else:
                start = self.end - timedelta(minutes=minutes)
                matching = in_window(self.data["events"], start, self.end)
                limitations = [f"Events as {self.manifest.data['title']} reports them; no proof of intent."]
                if self.data["dropped_events"] or self.data["truncated"] or self.data["first_retained"] != 1:
                    limitations.append("Incomplete event history: dropped or unretained events may hide activity.")
                elif len(matching) > limit:
                    limitations.append(f"Only the newest {limit} of the window's {len(matching)} events are listed; "
                                       "the capture holds them all.")
                result = {"status": "ok", "mode": self.mode, "run_id": self.run_id, "window_minutes": minutes,
                          "window_start": start.isoformat(), "window_end": self.end.isoformat(),
                          "events": matching[-limit:], "returned": min(limit, len(matching)),
                          "total_matching": len(matching), "latest_sequence": self.data["latest_sequence"],
                          "dropped_events": self.data["dropped_events"],
                          "truncated": self.data["truncated"] or len(matching) > limit, "limitations": limitations}
        elif name == "get_it_environment":
            result = {"status": "ok", "mode": self.mode, "system": self.manifest.system, "run_id": self.run_id,
                      "captured_at": self.end.isoformat(), "mission": self.manifest.data["mission"],
                      "health": self.health, "controls": self.controls, "anomalies": self.anomalies,
                      "reference_sha256": self.catalog["sha256"],
                      "mission_dependencies": dependencies(self.references),
                      "limitations": ["Read-only evidence. Response only proposes; a control runs only after an "
                                      "operator approves the exact proposal, or bounded autonomy's deterministic "
                                      "checks pass for an eligible action, and the deterministic Executor "
                                      "rechecks it."]}
        elif name == "get_reference_catalog":
            result = self.references.catalog()
        else:
            collection = {"get_reference_asset": "assets", "get_reference_baseline": "baselines",
                          "get_behavior_guide": "behavior_guides"}[name]
            result = self.references.lookup(collection, next(iter(args.values())))
        return SimpleNamespace(is_error=False, structured_content=deepcopy(result))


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
            units = self.model.units(self.data["events"], self.profile.baseline(self.references), self.anomalies)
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
