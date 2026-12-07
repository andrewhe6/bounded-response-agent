"""The watch's model-free scan of a contract system (O5c): what changed since the last scan.

Each scan reads `/ready` (the contract, the system and its run), the new events since the last
scan, `/controls`, `/health` and `/metrics`, each checked against its schema and the run, and
returns the scan the generic watch reads (product/watch.py). Once per run, deployment and contract
version it also checks that the system's `/capabilities` still offer every action of the pinned
manifest, with the same kind, target and reversal: a system that changed under its manifest is
incompatible until reviewed. Every answer of a scan must name the deployment and the run `/ready`
named, and a `/controls` that names a change the events don't show leaves the scan incomplete (RUN-4).
"""

from __future__ import annotations

import re
from typing import Any, Callable, Mapping, Sequence

from integrations.contract.client import ContractClient, ContractProblem, unrecorded
from integrations.contract.manifest import Manifest

MAX_EVENTS = 1024
EVENT_ID = re.compile(r"^[a-z][a-z0-9]{1,7}-[0-9]{6,12}$")
DOWN =frozenset({"unreachable", "unauthorized", "invalid", "incompatible", "no_run", "between_runs", "settings",
                  "retrying"})
TRANSIENT = frozenset({"unreachable", "between_runs", "invalid"})
FIXES = {
    "unreachable": "Start the system, and check read_url in the [contract] settings.",
    "unauthorized": "Check the read token file the [contract] settings name, and the system's read identity.",
    "invalid": "The system's answers break the agent contract: run `bounded-agent verify-system` against it.",
    "incompatible": "The system serves another contract MAJOR, another system, or actions its pinned manifest "
                    "doesn't describe: review its manifest.",
    "no_run": "The system has no active run yet.",
    "between_runs": "The system is between runs; the next scan reads the new one.",
    "settings": "Fix the [contract] table of integrations.toml (`bounded-agent check` says what is wrong).",
}


def problem(error: Exception) -> ContractProblem:
    """A failed scan, classified: a ContractProblem with a kind and a fix to show."""
    if isinstance(error, ContractProblem):
        found = error
    elif isinstance(error, (ValueError, KeyError, TypeError)):
        found = ContractProblem("invalid", "The system's answer was malformed.")
    else:
        found = ContractProblem("unreachable", "The system doesn't answer.")
    found.fix = FIXES.get(found.kind, "")
    return found


def _same_targeting(action: Mapping[str, Any], item: Mapping[str, Any]) -> bool:
    """A targeted action (Q11) is offered the same way: the same target type and format, parameters
    the manifest bounds within what the system takes, and a longest duration it allows; an action
    with an exact target is offered with no targeting."""
    if "target_type" not in action:  # OPT-2: an exact temporary one held within what the system allows
        longest, held = item.get("max_duration_seconds"), action.get("duration_seconds")
        return "target_type" not in item and (longest is None) == (held is None) and (
            held is None or (type(longest) is int and held <= longest))
    offered = item.get("parameters") or {}
    return (item.get("target_type") == action["target_type"] and item.get("target_format") == action["target_format"]
            and set(offered) == set(action["parameters"])
            and all(offered[name]["minimum"] <= bounds["minimum"] and bounds["maximum"] <= offered[name]["maximum"]
                    for name, bounds in action["parameters"].items())
            and (action.get("max_duration_seconds") is None) == ("max_duration_seconds" not in item)
            and (action.get("max_duration_seconds") is None
                 or action["max_duration_seconds"] <= item["max_duration_seconds"]))


def compatible(manifest: Manifest, capabilities: Mapping[str, Any]) -> bool:
    """Every manifest action is offered with the same kind, target and reversal; its reversals are
    offered too, and every probe the manifest names."""
    offered = {item["name"]: item for item in capabilities["actions"]}
    for action in manifest.actions:
        item = offered.get(action["name"])
        if (item is None or item["kind"] != action["kind"] or item["target"] != action["target"]
                or item["reversal"] != action["reversal"] or not _same_targeting(action, item)):
            return False
        if action["reversal"] is not None:
            back = offered.get(action["reversal"])
            if back is None or back["reverses"] != action["name"] or back["target"] != action["target"]:
                return False
    return set(manifest.data["probes"]) <= {item["name"] for item in capabilities["probes"]}


def waits_for_events(version: Any) -> bool:
    """SPEED-2: whether a system's contract version (1.4.0 or a later 1.x) lets a read of /events wait."""
    try:
        major, minor = (int(part) for part in str(version).split(".")[:2])
    except ValueError:
        return False
    return major == 1 and minor >= 4


class Scanner:
    """An incremental reader of one contract system."""

    def __init__(self, manifest: Manifest, runtime: Any = None) -> None:
        self.manifest, self.runtime = manifest, runtime
        self.forward = {action["name"]: action for action in manifest.actions}
        self.reversals = {action["reversal"]: action["name"] for action in manifest.actions if action["reversal"]}
        self.run_id: str | None = None
        self.deployment: str | None = None  # RUN-4: a new deployment is read as a new system, even on the same run
        self.sequence = 0
        self.events: list[dict[str, Any]] = []
        self.checked_run: tuple[str, str, str] | None = None
        self.waits = False  # SPEED-2: the system serves contract 1.4.0, whose /events may wait for new events

    def scan(self, reader: Callable[[str], dict[str, Any]] | ContractClient) -> dict[str, Any]:
        client = reader if isinstance(reader, ContractClient) else None
        read = client.read if client is not None else reader
        ready = read("/ready")
        if ready["system"] != self.manifest.system or not ready["contract_version"].startswith("1."):
            raise ContractProblem("incompatible", "The system isn't the one its manifest describes.")
        run, deployment = ready["run_id"], ready["deployment_id"]
        if run is None:
            raise ContractProblem("no_run", "The system has no active run.")
        self.waits = waits_for_events(ready["contract_version"])
        # RUN-4: the actions are checked again for each run, each deployment and each contract version the system
        # names, so a contract or a deployment that changes during a run is checked before anything is read of it.
        checked = (deployment, run, ready["contract_version"])
        if self.checked_run != checked:
            if not compatible(self.manifest, read("/capabilities")):
                raise ContractProblem("incompatible", "The system's actions differ from its pinned manifest.")
            self.checked_run = checked
        # a cursor resumed after a restart names its run, not its deployment: that one is learned here
        changed = run != self.run_id or (self.deployment is not None and deployment != self.deployment)
        after = 0 if changed else self.sequence
        page = (client.events_after(after, run) if client is not None
                else read(f"/events?after={after}&limit=100"))
        controls, health = read("/controls"), read("/health")
        try:
            metrics = read("/metrics")
        except ContractProblem:
            metrics = None   # counters are optional evidence: their absence only quiets the detector
        for answer in (page, controls, health, metrics):
            if answer is not None and answer["run_id"] != run:
                raise ContractProblem("between_runs", "The system started a new run while it was read.")
            if answer is not None and answer["deployment_id"] != deployment:
                raise ContractProblem("between_runs", "The system's answers name two deployments: it was deployed "
                                                      "again while it was read.")
        if changed:
            self.events = []
        new = [event for event in page["events"] if event["sequence"] > after]
        gap = page["first_retained"] > after + 1 and page["latest_sequence"] > after
        lost = max(0, page["first_retained"] - after - 1) if gap and not changed else 0
        self.events = (self.events + new)[-MAX_EVENTS:]
        self.run_id, self.sequence = run, max([after, *(event["sequence"] for event in new)])
        self.deployment = deployment
        telemetry = health["telemetry"]
        disagreements = self.disagreements(controls["controls"])
        # Events that only left a long run's log are no loss (D45); a gap since the last scan is one, and so is a
        # control /controls names that the events held don't show (RUN-4).
        complete = (not gap and not page["truncated"] and not unrecorded(page) and telemetry["healthy"]
                    and not disagreements)
        series = list(metrics["series"]) if metrics is not None else None
        runtime = self.runtime.read() if self.runtime is not None else None
        if runtime is not None:  # O10: the opted-in project's container counters, after the system's own
            series = ((series or []) + self.runtime.series(runtime))[:64]
        return {"run_id": run, "run_changed": changed, "latest_sequence": page["latest_sequence"],
                "healthy": health["healthy"], "business": health["business"]["count"], "new": new, "gap": gap,
                "lost": lost,
                "events": list(self.events), "controls": {"run_id": run, **controls["controls"]},
                "complete": complete, "control_events": self.control_events(controls["controls"]), "health": health,
                "disagreements": disagreements,
                "service_down_event": self.service_down(health), "components": None,
                "metrics": {"run_id": run, "series": series} if series is not None else None,
                "runtime": runtime}

    def wait(self, reader: Callable[[str], dict[str, Any]] | ContractClient, seconds: float) -> bool:
        """SPEED-2: wait up to `seconds` for an event after the last one scanned, on a system that serves contract
        1.4.0; True once it waited (an event came, or the time was up), False when it can't (the watch then sleeps).
        Nothing read here is kept: the scan that follows reads the events."""
        if not self.waits or not isinstance(reader, ContractClient) or self.run_id is None:
            return False
        reader.wait_for_events(self.sequence, seconds)
        return True

    def disagreements(self, controls: Mapping[str, Any]) -> list[str]:
        """RUN-4: the forward controls whose last change, as `/controls` names it, isn't a `control_changed` event
        among the events held. A change whose event left a long run's log (D45), or came after the events were read,
        is no disagreement."""
        first = self.events[0]["sequence"] if self.events else self.sequence + 1
        held = {event["event_id"]: event for event in self.events}
        found = []
        for name in self.forward:
            entry = controls.get(name) or {}
            named = [entry.get("changed_event"), *(item.get("changed_event") for item in entry.get("targets") or [])]
            for changed in (item for item in named if type(item) is str and EVENT_ID.fullmatch(item)):
                if not first <= sequence(changed) <= self.sequence:
                    continue  # it left the log, and /controls alone names it; or it came after the events were read
                event = held.get(changed)
                if event is None or event["event_type"] != "control_changed":
                    found.append(name)
                    break
        return found

    def control_events(self, controls: Mapping[str, Any]) -> dict[str, str | None]:
        """Each forward control's last change this run: the event that applied it, or None once a
        later event lifted it. A change whose event left a long run's log (D45) is the one `/controls`
        still names."""
        first = self.events[0]["sequence"] if self.events else self.sequence + 1
        changes: dict[str, str | None] = {}
        for name in self.forward:
            entry = controls.get(name) or {}
            changed = entry.get("changed_event")
            if entry.get("in_effect") is True and type(changed) is str and sequence(changed) < first:
                changes[name] = changed
        for event in self.events:
            if event["event_type"] != "control_changed":
                continue
            action = event["detail"].get("action")
            forward = self.reversals.get(action, action)
            if forward in self.forward:
                changes[forward] = event["event_id"] if event["detail"].get("in_effect") is True else None
        return changes

    def service_down(self, health: Mapping[str, Any]) -> str | None:
        """The event that reported a failed service a manifest repair restores, while it is down."""
        for action in self.manifest.actions:
            service = health["services"].get(action["target"])
            if action["kind"] != "repair" or service is None or service["available"]:
                continue
            failures = [event["event_id"] for event in self.events if event["event_type"] == "health_condition"
                        and event["detail"].get("service") == action["target"] and event["outcome"] == "failed"]
            if failures:
                return failures[-1]
        return None


def applied(manifest: Manifest, controls: Mapping[str, Any]) -> list[str]:
    """The manifest's forward controls /controls shows in effect, least disruptive first."""
    ordered = sorted(manifest.actions, key=lambda action: (action["disruption"], action["name"]))
    return [action["name"] for action in ordered
            if type(controls.get(action["name"])) is dict and controls[action["name"]].get("in_effect") is True]


def sequence(event_id: str) -> int:
    return int(event_id.rsplit("-", 1)[1])


def own(manifest: Manifest, agent: Mapping[str, Mapping[str, Any]], scan: Mapping[str, Any],
        names: Sequence[str] | None = None) -> dict[str, int]:
    """Bounded Response's verified controls still in effect, each with its own control event's sequence: in
    effect now, the event still the last change of that control, and no later change among the events
    held. On a long run the event may have left the log: `/controls` then names it (D45)."""
    events, active = scan["events"], {}
    reversals = {action["name"]: action["reversal"] for action in manifest.actions}
    for action, record in agent.items():
        if record.get("targets"):  # Z4: a targeted control is ours when every target it holds is
            held = [item for item in (scan["controls"].get(action) or {}).get("targets") or []
                    if item.get("in_effect") is True]
            if (action in reversals and (names is None or action in names) and record.get("run_id") == scan["run_id"]
                    and held and all(record["targets"].get(item.get("target")) == item.get("changed_event")
                                     for item in held)):
                active[action] = max(sequence(item["changed_event"]) for item in held)
            continue
        if (action not in reversals or (names is not None and action not in names)
                or record.get("run_id") != scan["run_id"] or action not in applied(manifest, scan["controls"])
                or scan["control_events"].get(action) != record.get("control_event_id")):
            continue
        entry = scan["controls"][action]
        named = {item.get("changed_event") for item in entry.get("targets") or [] if item.get("in_effect") is True
                 } or {entry.get("changed_event")}
        if named != {None} and record["control_event_id"] not in named:
            continue  # the system names another change of it since, which the scan didn't see
        mark = sequence(record["control_event_id"])
        if any(event["event_type"] == "control_changed" and sequence(event["event_id"]) > mark
               and event["detail"].get("action") in (action, reversals[action]) for event in events):
            continue
        active[action] = mark
    return active


class Wording:
    """The watch's sentences about a contract system, from its manifest."""

    def __init__(self, manifest: Manifest) -> None:
        title = manifest.data["title"]
        unit = manifest.data["business"]["unit"]
        repair = next((action for action in manifest.actions if action["kind"] == "repair"), None)
        self.system = title
        self.unhealthy = (f"{title} is unhealthy: its mission isn't met, and Bounded Response has nothing more it may "
                          "propose; recover it with the system's own tools")
        self.unhealthy_status = f"{title} is unhealthy: its mission isn't met."
        self.mission_unhealthy = f"{title} reports its mission unhealthy"
        self.mission_healthy = f"{title} reports its mission healthy again"
        self.tail_gap = f"some events left {title}'s retained log before this scan"
        what = repair["label"] if repair else "the repair"
        self.repair_running = f"{what}, and verifying it"
        self.repair_offer = what[0].lower() + what[1:]
        self.repair_needed = f"a service has failed: Bounded Response proposes {self.repair_offer}, for your approval"
        self.repair_goal = self.repair_offer
        self.repair_what = f"{self.repair_offer} of the failed service"
        self.repair_refused = "the failed service stays down"
        self._unit = unit

    def health(self, scan: Mapping[str, Any]) -> str:
        return f"{self.system} {'healthy' if scan['healthy'] else 'UNHEALTHY'}"

    def status_line(self, scan: Mapping[str, Any], labels: list[str]) -> str:
        count = scan.get("business")
        return (f"{self.health(scan)} · {count if count is not None else '?'} {self._unit} · "
                f"controls: {', '.join(labels) or 'none'}")

    def mission_stopped(self, reverses: str) -> str:
        return f"the mission stopped while {reverses} is in effect: Bounded Response proposes its undo, for your approval"
