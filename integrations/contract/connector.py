"""The contract connector (decisions D19, D20; O5): one connector for every system that serves the
agent contract, configured by that system's reviewed, pinned manifest.

It reads the system only through the agent contract (`client.py`), checks every answer against
the contract's schemas and the run, and describes the system to the core from its manifest: its
actions and their exact targets, its wording, its map, its labels. Settings name the system and
where it listens (`[contract]`, settings.py). A manifest that isn't pinned observes only: no grant,
human or policy, is ever issued for it.

It reads, scans, captures and analyzes a contract system, compares its controls from the
manifest's model (O7), and executes one approved control, undo or repair, verified, with at most one
rollback (O8, executor.py).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Sequence

from contract_kit.system import REQUIRED_STEP
from integrations.contract import containers as container_controls
from integrations.contract import flows as flow_evidence
from integrations.contract import scan as scanning
from integrations.contract.catalog import Catalog
from integrations.contract.client import ContractClient, Transport, http_transport
from integrations.contract.detection import Detection, describe_series
from integrations.contract.evidence import (ANALYSIS_TOOLS, ContractEvidence, ContractResponseEvidence,
                                            ReplayedEvidence, ReplayedResponseEvidence, controls_agree, history_complete,
                                            state_of)
from integrations.contract.manifest import MONITORING, Manifest, load, load_map, load_options
from integrations.contract.runtime import RuntimeReader
from integrations.contract.settings import ContractSettings, load_contract_settings
from integrations.contract.executor import ContractExecutor, ContractGrantChecks, derived
from integrations.contract.tools import ContractMcpClient, captures, register_control_tools, register_tools
from product import consent, option_kinds, techniques
from product.carried import activity
from product.comparison import ANSWERED, HISTORY_LIMITS, INCOMPLETE, Model, history_of
from product.comparison import matches as scanning_matches
from product.detection.rules import lookup
from product.reference_store import ReferenceStore

ROUTINE_REASON = ("The Investigation agent found routine activity and asked for no Response review, and trusted code's checks "
                  "found no eligible control that would stop observed activity, so the Response agent's model was not "
                  "called. Trusted code proposes continued monitoring, the least disruptive option; you may still "
                  "choose another eligible one. The Investigation agent's assessment: ")


class _Available(dict):
    """Every service available: what a scan, which doesn't keep them, assumes of the services an undo's
    mission check asks about. The Execution agent checks again with the system's own (`/health`)."""
    def get(self, key: Any, default: Any = None) -> bool:
        return True


def _records(manifest: Manifest):
    """The reference's own records, as the manifest needs them: its policy and its baseline."""
    def check(data: dict[str, Any]) -> None:
        reference = manifest.data["reference"]
        if not any(record["id"] == reference["policy_id"] for record in data["response_policies"]):
            raise ValueError("The reference lacks the manifest's policy.")
        if not any(record["id"] == reference["baseline_id"] for record in data["baselines"]):
            raise ValueError("The reference lacks the manifest's baseline.")
    return check


class ContractConnector:
    """A system that serves the agent contract, as the core sees it."""

    id = "contract"
    interface = 2
    problem_kinds = scanning.DOWN
    transient_problems = scanning.TRANSIENT
    repair_rules: frozenset[str] = frozenset()
    analyze_at_once: frozenset[str] = frozenset()

    def __init__(self, settings: ContractSettings | None = None, *, transport: Transport = http_transport,
                 manifests: Path | None = None) -> None:
        self.settings = settings or load_contract_settings()
        # The reviewed manifests this build ships, or an attached system's own (Q2, D27); only a
        # test names another folder.
        self.manifest = load(self.settings.system, manifests, local=self.settings.manifest == "local")
        # S3: the reviewed map beside it, which counts only when its lock pins it; S5: then the
        # comparison weighs each option against it.
        self.map = load_map(self.manifest, manifests)
        self.reviewed_map = self.map["map"] if self.map["status"] == "pinned" else None
        self.client = ContractClient(self.settings, transport)
        # O10 (decision D21): the opted-in project's Docker runtime, read-only, when the settings name it.
        self.runtime = RuntimeReader(self.settings.docker_project) if self.settings.docker_project else None
        self.catalog = Catalog(self.manifest)
        # OPT-3 (D80): the one opted-in service's container-level controls, through this computer's docker CLI only
        spec = self.manifest.data.get("container_controls")
        self.containers = container_controls.Containers(spec) if spec else None
        # OPT-4: the scope of each action that declares one, and the narrower action it widens
        self.scopes = {action["name"]: {"scope": action["scope"], "same_as": action.get("same_as")}
                       for action in self.manifest.actions if action.get("scope")}
        self.title = self.manifest.data["title"]
        self.system = self.manifest.system
        self.policy_id = self.manifest.data["reference"]["policy_id"]
        self.baseline_id = self.manifest.data["reference"]["baseline_id"]
        self.wording = scanning.Wording(self.manifest)
        # The rules a repair proposal answers at once, never an analysis (a failed service).
        self.repair_rules = frozenset(self.manifest.data.get("repair_rules", []))
        self.analyze_at_once = frozenset(self.manifest.data.get("analyze_at_once", []))
        self.detection = Detection(self.manifest.data, self.catalog.label)
        self._references = ReferenceStore(self.manifest.reference_path, _records(self.manifest))
        # The comparison model (O7): without one, monitoring is the only option.
        spec = self.manifest.data.get("comparison")
        # A targeted action's option comes from the evidence (`targeted_candidates`), not the model.
        self.model = Model(spec, [action for action in self.manifest.actions if "target_type" not in action],
                           monitoring=MONITORING, policy_id=self.policy_id) if spec else None
        self.targeted = [action for action in self.manifest.actions if "target_type" in action]
        # Q13d: options the Response agent made that a person reviewed and pinned beside the manifest.
        self.saved_options = load_options(self.manifest)["options"]
        effects = [action for action in self.manifest.actions if action["kind"] != "repair"]
        second = [action for action in effects if (action.get("requires") or {}).get("enabled_by")]
        self.profile = SimpleNamespace(
            mode=self.id, event_id_pattern=self.manifest.data["event_id_pattern"],
            investigation_instructions=self.manifest.data["instructions"]["investigation"],
            response_instructions=self.manifest.data["instructions"]["response"], routine_reason=ROUTINE_REASON,
            actions=(tuple(entry.name for entry in self.catalog.FORWARD) if self.model
                     else (MONITORING, *(action["name"] for action in self.targeted),
                           *(entry.name for entry in self.catalog.FORWARD if entry.container is not None))),
            monitoring_action=MONITORING, plan_next_options=tuple(action["name"] for action in second),
            plan_next_rule=("plan_next is only for " + ", ".join(
                f"{action['requires']['enabled_by']} when it enables {action['name']}" for action in second)
                + "." if second else "plan_next is null."),
            policy_id=self.policy_id, baseline_id=self.baseline_id,
            analysis_tools=ANALYSIS_TOOLS if self.model else (),
            needs_suspicious_transfer=tuple(entry["name"] for entry in (self.model.actions[1:] if self.model else ())
                                            if entry["needs_suspicious"]),
            catalog=self.catalog, comparison=self.comparison, model=self.model, baseline=self._baseline,
            reviewed_map=self.reviewed_map, saved_options=self.saved_options,
            history_complete=history_complete, refuse_action=self.refuse_action,
            techniques_seen=self.techniques_seen, applies=self.applies,
            routine_mission_impact=lambda comparison: (
                "No control changes; the mission is " + ("supported" if comparison["mission"]["mission_supported"]
                                                         else "not supported")
                + " now, and monitoring neither helps nor harms it."))

    # ----- identity

    def describe(self, scan: Mapping[str, Any] | None = None, problem: str | None = None) -> dict[str, Any]:
        spec = self.manifest.data.get("container_controls")
        labels = {"actions": {name: entry for name, entry in (
            *((action["name"], action["label"]) for action in self.manifest.actions),
            *((action["reversal"], action["reversal_label"]) for action in self.manifest.actions if action["reversal"]),
            *((item["name"], item["label"]) for item in (container_controls.actions(spec) if spec else ())),
            *((item["reversal"], item["reversal_label"]) for item in (container_controls.actions(spec) if spec else ())
              if item["reversal"]))},
                  "rules": dict(self.manifest.data["labels"].get("rules", {})),
                  "preconditions": dict(self.manifest.data["labels"].get("preconditions", {})),
                  "functions": {item["id"]: item["label"] for item in self.manifest.data["functions"]}}
        status = problem or ("connected" if scan else "waiting for the first scan")
        if not self.manifest.pinned and not problem:
            status += " (manifest not pinned: observing only)"
        return {"id": self.id, "title": self.title, "system": self.system, "contract": "1.x",
                "source": self.settings.read_url, "deployment": (scan or {}).get("run_id"),
                "compatible": problem not in {"incompatible", "settings"}, "status": status,
                "pinned": self.manifest.pinned, "business": dict(self.manifest.data["business"]),
                # Q4b: which lock pins the manifest (the committed one, or a person's local review).
                "lock": self.manifest.lock_name if self.manifest.pinned else None,
                # USE-2: why it may not act, for the list of what keeps it from acting
                "pin_problem": None if self.manifest.pinned else self.manifest.problem,
                "shipped": self.settings.manifest != "local", "actions": len(self.manifest.actions),
                "control_token": self.settings.control_via == "exec" or self.settings.control_token_file is not None,
                "runtime": None if self.runtime is None else {
                    "project": self.runtime.project, "status": self.runtime.problem or "read, read-only"},
                "mission": self.manifest.data["mission"], "labels": labels}

    def system_key(self) -> str:
        return f"{self.system}@{self.settings.read_url}"

    # ----- the watch's scan

    def scanner(self) -> scanning.Scanner:
        return scanning.Scanner(self.manifest, self.runtime)

    def policy_draft_path(self) -> Any:
        """DASH-8: where the policy editor's draft goes, beside the pinned reference of a locally reviewed manifest;
        None for a manifest this build ships, which changes only by a reviewed pull request."""
        return self.manifest.folder / "policy.draft.json" if self.manifest.lock_name != "manifests/lock.json" else None

    def system_check(self) -> list[Any]:
        """D71 (DASH-6a): the system check of the running system, read-only (conformance.py), for the dashboard."""
        from integrations.contract import conformance
        return conformance.verify(self.settings, self.client, self.manifest)

    def reader(self) -> ContractClient:
        return self.client

    def references(self) -> ReferenceStore:
        return self._references

    def reviewed_baseline(self) -> dict[str, Any] | None:
        result = self._references.lookup("baselines", self.baseline_id)
        return result["record"] if result.get("status") == "ok" else None

    def baseline_view(self, baseline: Any) -> Any:
        return baseline

    def classify(self, event: Mapping[str, Any], view: Any) -> tuple[str, str, str] | None:
        """The reviewed baseline's rule pack (or the manifest's default) over the manifest's checks."""
        return self.detection.classify(event, view)

    def technique_tags(self, baseline: Any) -> dict[str, dict[str, Any]]:
        """Section T (D50): the techniques the reviewed rules, counted series and limits list."""
        return self.detection.techniques(baseline)

    def applies(self, action: str) -> dict[str, Any]:
        """T4 (D50): the D3FEND techniques an action applies: the manifest's list, else its kind's."""
        entry = next((item for item in self.manifest.actions if item["name"] == action), None)
        vetted = techniques.knowledge()
        kind = (vetted.kind(entry["kind"]) if vetted and entry else None) or {"d3fend": [], "partial": None}
        return {"d3fend": list(entry["d3fend"]) if entry and "d3fend" in entry else kind["d3fend"],
                "partial": kind["partial"]}

    def techniques_seen(self, events: Sequence[Mapping[str, Any]], baseline: Any,
                        anomalies: Any = ()) -> list[dict[str, Any]]:
        """T3: what a capture's flagged events and anomalies are consistent with, from the reviewed lists."""
        matches = [(event["event_id"], match[0]) for event in events
                   for match in [self.detection.classify(event, baseline)] if match and match[1] == "alert"]
        return techniques.observed(matches, anomalies or (), self.technique_tags(baseline))

    def applied_controls(self, controls: Mapping[str, Any]) -> list[str]:
        return scanning.applied(self.manifest, controls)

    def own_controls(self, agent: Mapping[str, Any], scan: Mapping[str, Any],
                     names: Sequence[str] | None = None) -> dict[str, int]:
        return scanning.own(self.manifest, agent, scan, names)

    def contained(self, flagged: list[dict[str, Any]], own: Mapping[str, int], view: Any) -> list[str] | None:
        """Bounded Response's own controls that stopped every flagged attempt (an echo): each flag
        a denied or failed attempt whose unit an own control, applied before it, stops, or a companion
        of such an attempt in the same batch (the manifest's `units.companions`: its process starting,
        say), after that control. Anything else (a completed attempt, a control changed outside Bounded
        Response, an unhealthy mission) is analyzed."""
        if not flagged or not own or self.model is None or any(item.get("event") is None for item in flagged):
            return None
        used, stopped, companions = set(), [], []
        for item in flagged:
            event = item["event"]
            companion = next((paths for match, paths in self.model.companions if scanning_matches(event, match)), None)
            if companion is not None:
                companions.append((event, {name: lookup(event, path) for name, path in companion.items()}))
                continue
            if event.get("outcome") not in {"denied", "failed"}:
                return None
            values = {}
            for match, paths in self.model.sources:
                if all(path == "outcome" or scanning_matches(event, {path: expected})
                       for path, expected in match.items()):
                    values = {name: path["value"] if type(path) is dict else lookup(event, path)
                              for name, path in paths.items()}
                    break
            stoppers = [name for name, mark in own.items() if self.model.by_name.get(name)
                        and self.model.stops(name, values) and event.get("sequence", 0) > mark]
            if not values or not stoppers:
                return None
            used.update(stoppers)
            stopped.append((values, min(own[name] for name in stoppers)))
        for event, carried in companions:
            if not any(all(values.get(name) == value for name, value in carried.items())
                       and event.get("sequence", 0) > mark for values, mark in stopped):
                return None
        return sorted(used) or None

    def read_problem(self, error: Exception) -> Exception:
        return scanning.problem(error)

    def business_count(self, scan: Mapping[str, Any]) -> int | None:
        count = scan.get("business")
        return count if type(count) is int else None

    def metric_scope(self) -> dict[str, Any]:
        return dict(self.detection.scope)

    def metric_ignore(self) -> dict[str, tuple[str, ...]]:
        return dict(self.detection.ignore)

    def describe_series(self, name: str, labels: Mapping[str, str]) -> tuple[str, str]:
        return describe_series(self.detection.describe, name, labels)

    def metric_limits(self, baseline: Any) -> list[dict[str, Any]]:
        value = baseline.get("metric_limits") if type(baseline) is dict else None
        return list(value) if type(value) is list else []

    # ----- the flow graph (S1)

    def flow_evidence(self, events: Sequence[Mapping[str, Any]], metrics: Mapping[str, Any] | None = None,
                      runtime: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """The manifest's units as flows, its counters and the opted-in project's networks (flows.py)."""
        return flow_evidence.evidence(self.model, self._baseline(self._references), self._references, events,
                                      metrics, runtime)

    def pinned_map(self) -> dict[str, Any]:
        """The reviewed map beside the manifest, as loaded at the start (S3)."""
        return dict(self.map)

    # ----- evidence and analysis

    def _evidence(self) -> ContractEvidence:
        return ContractEvidence(self.manifest, self.client, self._references, self.profile)

    async def capture(self, minutes: int, *, end: Any = None, anomalies: Any = None,
                      carried: Any = None) -> ContractEvidence:
        runtime = None
        if self.runtime is not None and option_kinds.RUNTIME_READ.get():  # OPT-5a: a gather, where D21 opted in
            runtime = await asyncio.to_thread(self.runtime.read)
            runtime = runtime if runtime is not None else {"unavailable": self.runtime.problem or "not read"}
        return await self._evidence().capture(minutes, end=end, anomalies=anomalies, carried=carried, runtime=runtime)

    def carry(self, notes: Any, scan: Mapping[str, Any]) -> dict[str, Any] | None:
        """Z5c: what the watch keeps of a run whose manifest describes approved changes (comparison.py)."""
        return self.model.carry(notes, scan) if self.model is not None else None

    async def response_capture(self, minutes: int, *, end: Any, anomalies: Any = None,
                               base: Any = None, carried: Any = None) -> ContractEvidence:
        """Response's view of the capture Investigation read (`base`), while it is still current: the
        same frozen events, state and digest, so new events that arrived in between (a living system's
        ambient work, an attack that goes on) don't make the analysis stale (found live, Q16). Without
        one, a fresh capture."""
        evidence = ContractResponseEvidence(self.manifest, self.client, self._references, self.profile)
        if (isinstance(base, ContractEvidence) and getattr(base, "run_id", None) and base.minutes == minutes
                and base.end.isoformat() == str(end) and await base.is_current()):
            for name in ("run_id", "data", "end", "minutes", "anomalies", "carried", "health", "controls", "catalog",
                         "runtime"):
                setattr(evidence, name, getattr(base, name))
            return evidence
        return await evidence.capture(minutes, end=end, anomalies=anomalies, carried=carried)

    def replay(self, saved: Mapping[str, Any], digest: str | None = None, *, response: bool = False) -> ContractEvidence:
        """A kept capture as evidence (U5): ValueError when it isn't of this manifest and reference, or doesn't
        match its digest. It reads nothing."""
        kind = ReplayedResponseEvidence if response else ReplayedEvidence
        try:
            return kind(self.manifest, self.client, self._references, self.profile).restore(saved, digest)
        except (KeyError, TypeError, AttributeError):
            raise ValueError("The kept capture is malformed.") from None

    def evidence_client(self, session: Any, evidence: Any) -> ContractMcpClient:
        return ContractMcpClient(session, captures.register(evidence))

    def _baseline(self, references: Any) -> dict[str, Any] | None:
        """The reviewed baseline record in these references, or None."""
        result = references.lookup("baselines", self.baseline_id)
        return result["record"] if result.get("status") == "ok" else None

    def comparison(self, events: list[dict[str, Any]], baseline: Mapping[str, Any], context: Mapping[str, Any],
                   analyses: Any = None) -> dict[str, Any]:
        """The comparison of every option, from the manifest's model (O7). Response's
        analyses came from the same model through the read tools, so the engine recomputes them."""
        held = history_of(events, context)
        targeted, answered = self.targeted_candidates(events, baseline, context)
        if self.model is None:
            health = context["health"]
            # The same shape the model gives, with nothing grouped into units: Response can still
            # record continued monitoring (found live, Q7: a draft has no comparison, and Response
            # stopped as unavailable on the missing request lists).
            return option_kinds.annotate({"baseline_id": baseline["id"], "policy_id": self.policy_id, "provisional": True,
                    "mission": {"mission_supported": health["healthy"]}, "controls": context["controls"],
                    "completed_request_ids": [], "suspicious_flows": [], "suspicious_request_ids": [],
                    "denied_or_failed_request_ids": [], "receipt_ids": [], "request_count": 0,
                    "full_run_in_window": len(events) == context["latest_sequence"], "history": held,
                    "changes_visible": True, "change_records": [], "answered": answered,
                    "candidates": [{"action": MONITORING, "target": "", "disruption_rank": 0,
                                    "exact_target_observed": None, "supporting_event_ids": [], "stops_flows": [],
                                    "leaves_open": [], "would_stop_observed_activity": False, "enables": None,
                                    "mission_requirement_met": health["healthy"], "affected_functions": [],
                                    "preconditions_hold": True, "failed_preconditions": [], "executable": True,
                                    "could_stop": "No behavior is stopped.",
                                    "mission_disruption": "No additional disruption.", "limitations": []},
                                   *targeted, *self.container_candidates(health)],
                    "uncertainties": ["The manifest has no comparison model: only monitoring and the actions "
                                      "the evidence names a target for are compared.",
                                      *([ANSWERED] if answered else []),
                                      *HISTORY_LIMITS.get(held, ())]}, self.catalog, self.scopes)
        carried = context.get("carried") or {}
        checked = self.model.compare(events, baseline, {
            "answered": carried.get("answered"), "earlier": carried.get("run"), "own": carried.get("own"),
            "state": state_of(context.get("controls"), context.get("health")), "run_id": context["run_id"],
            "latest_sequence": context["latest_sequence"], "history": held,
            "dependencies": context.get("mission_dependencies") or [],
            "anomalies": context.get("anomalies"), "controls": context.get("controls"), "map": self.reviewed_map})
        checked["candidates"] = [*checked["candidates"], *targeted,
                                 *self.container_candidates(context.get("health") or {})]
        checked["answered"] = [*checked["answered"], *answered]
        if answered and ANSWERED not in checked["uncertainties"]:
            checked["uncertainties"] = [*checked["uncertainties"], ANSWERED]
        # OPT-1: each option's kind and scope, and the core's own options (product/option_kinds.py)
        return option_kinds.annotate({"baseline_id": baseline["id"], **checked}, self.catalog, self.scopes)

    def targeted_candidates(self, events: list[dict[str, Any]], baseline: Mapping[str, Any],
                            context: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """One option for each targeted action (Q11): aimed at the target the flagged events name most
        (at the action's `target_from`), with its usual parameters and duration, the other targets the
        evidence names beside it, and the events that name the target as its support. With no target
        in the evidence, the option is listed but not eligible. With them, the activity already answered
        (Z5f) and so left out: flagged events that name a target which a verified control stopped after the
        last of them, and whose follow-up found it contained."""
        flagged = []
        for event in activity(events, context.get("carried")):  # FIX-15: never Bounded Response's own
            match = self.detection.classify(event, baseline)
            if match is not None and match[1] == "alert":
                flagged.append(event)
        answered = []
        for record in (context.get("carried") or {}).get("answered") or ():
            action = next((item for item in self.targeted if item["name"] == record["action"]), None)
            aimed = [] if action is None else [event for event in flagged
                                               if lookup(event, action["target_from"]) == record["target"]]
            if action is not None and aimed and all(event["sequence"] < record["sequence"] for event in aimed):
                answered.append({"action": record["action"], "target": record["target"],
                                 "unit": f"{action['target_type']} {record['target']}",
                                 "control_event_id": record["control_event_id"],
                                 "event_ids": [event["event_id"] for event in aimed][:12]})
                gone = {event["event_id"] for event in aimed}
                flagged = [event for event in flagged if event["event_id"] not in gone]
        healthy = (context.get("health") or {}).get("healthy") is True
        held = (context.get("controls") or {}).get("controls", context.get("controls") or {})
        out = []
        for action in self.targeted:
            path, name = action["target_from"], action["name"]
            state = held.get(name) if type(held) is dict else None
            # A target the control already holds can't take it again (found live, Q16): the option
            # aims at the next one the evidence names.
            holding = {item.get("target") for item in (state or {}).get("targets") or [] if item.get("in_effect") is True}
            # OPT-7 (D74): a change with no undo aims only at a target its reversible step already holds
            step = action.get("required_step")
            ready = None if step is None else {
                item.get("target") for item in ((held.get(step) if type(held) is dict else None) or {}).get("targets")
                or [] if item.get("in_effect") is True}
            counts: dict[str, int] = {}
            covered = waiting = False
            when = action.get("target_when")  # OPT-2: only these flagged events name its target
            for event in flagged:
                if when is not None and not scanning_matches(event, when):
                    continue
                value = lookup(event, path)
                if type(value) is str and self.catalog.target_ok(name, value):
                    if value in holding:
                        covered = True
                        continue
                    if ready is not None and value not in ready:
                        waiting = True
                        continue
                    counts[value] = counts.get(value, 0) + 1
            target = max(sorted(counts), key=lambda item: counts[item]) if counts else ""
            support = [event["event_id"] for event in events if target and lookup(event, path) == target][-12:]
            failed = ([] if target else [f"{REQUIRED_STEP}: {step} first"] if waiting
                      else ["it is already in effect on every target the evidence names"] if covered
                      else ["the evidence names no target"])
            if history_of(events, context) == INCOMPLETE:
                failed.append("complete_run_history")
            out.append({"action": name, "target": target, "disruption_rank": action["disruption"],
                        "exact_target_observed": bool(target), "supporting_event_ids": support,
                        "stops_flows": [], "leaves_open": sorted(set(counts) - {target}),
                        "would_stop_observed_activity": bool(target) and len(counts) == 1, "enables": None,
                        "mission_requirement_met": healthy, "affected_functions": [],
                        "preconditions_hold": not failed, "failed_preconditions": failed,
                        "executable": action["executable"], "could_stop": action["could_stop"],
                        "mission_disruption": action["mission_disruption"], "limitations": [],
                        "targets": sorted(counts), "target_type": action["target_type"],
                        "parameters": {key: bounds["default"] for key, bounds in action["parameters"].items()},
                        "duration_seconds": action.get("default_duration_seconds")})
        return out, answered

    def container_candidates(self, health: Mapping[str, Any]) -> list[dict[str, Any]]:
        """OPT-3 (D80): the opted-in service's container-level controls, last, as options a person may choose or the
        Response agent may name; from the pinned manifest alone, so the comparison computed again before a grant is
        the same. What they would stop isn't known from the evidence, so none counts as stopping it."""
        spec = self.manifest.data.get("container_controls")
        if not spec:
            return []
        out = []
        for entry in self.catalog.FORWARD:
            if entry.container is None:
                continue
            failed = [] if entry.executable else ["container-level controls need a pinned manifest of a synthetic system"]
            out.append({"action": entry.name, "target": entry.target, "disruption_rank": entry.rank,
                        "exact_target_observed": None, "supporting_event_ids": [], "stops_flows": [], "leaves_open": [],
                        "would_stop_observed_activity": False, "enables": None,
                        "mission_requirement_met": (health or {}).get("healthy") is True, "affected_functions": [],
                        "preconditions_hold": not failed, "failed_preconditions": failed,
                        "executable": entry.executable, "could_stop": spec["could_stop"],
                        "mission_disruption": spec["mission_disruption"],
                        "limitations": [f"A container-level control on {spec['service']}: the evidence doesn't say which "
                                        "flagged activity runs in it, so it is a person's choice."]})
        return out

    def refuse_action(self, action: str, comparison: Mapping[str, Any]) -> str | None:
        """An action whose own requirement fails now (a two-step plan's second step) is refused."""
        entry = self.model.by_name.get(action) if self.model else None
        requires = entry and entry["requires"]
        candidate = next((item for item in comparison["candidates"] if item["action"] == action), None)
        if requires and candidate and requires["name"] in candidate["failed_preconditions"]:
            return f"{self.catalog.label(action)[0].upper()}{self.catalog.label(action)[1:]} is refused now: " \
                   f"{requires['name']}."
        return None

    async def proposal_current(self, proposal: dict, report: dict, evidence: Any) -> bool:
        """The proposal's bindings to its capture, the capture's completeness, the reviewed policy,
        and a fresh read of the system that still equals the capture."""
        try:
            if evidence is None or evidence.mode != self.id or evidence.manifest.digest != self.manifest.digest:
                return False
            captured, health = evidence.data, evidence.health
            catalog = evidence.references.catalog()
            policy = evidence.references.lookup("response_policies", self.policy_id)
            entry = self.catalog.forward(proposal["action"])
            return (proposal.get("proposal_only") is True and entry is not None
                    and self.catalog.target_ok(proposal["action"], proposal["target"])
                    and bool(proposal["mission_impact"]) and report["report_id"] == proposal["report_id"]
                    and report["run_id"] == proposal["run_id"] == evidence.run_id
                    and report["evidence_digest"] == proposal["evidence_digest"] == evidence.digest()
                    and report["event_sequence"] == proposal["event_sequence"] == str(captured["latest_sequence"])
                    and report["window_end"] == proposal["window_end"] == evidence.end.isoformat()
                    and report["window_start"] == proposal["window_start"]
                    and report["window_minutes"] == evidence.minutes
                    and history_complete(captured, {"health": health}, {})
                    and controls_agree(captured, evidence.controls)  # RUN-4
                    and catalog.get("status") == policy.get("status") == "ok"
                    and report["reference_sha256"] == proposal["policy_sha256"] == catalog["sha256"]
                    == policy["sha256"] and proposal["policy_version"] == catalog["version"]
                    and policy["record"]["id"] == self.policy_id
                    and proposal["action"] in policy["record"]["allowed_actions"]
                    and await evidence.is_current(self.focus(proposal)))
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            return False

    def focus(self, proposal: Mapping[str, Any]) -> str | None:
        """A targeted proposal's target: the controls that bear on it are those on that target (Q12)."""
        entry = self.catalog.forward(proposal.get("action"))
        return proposal.get("target") if entry is not None and entry.targeted else None

    @property
    def synthetic_data(self) -> bool:
        """Whether the manifest says the system's data is synthetic (REAL-1a, D78)."""
        return self.manifest.synthetic

    def standing(self) -> consent.Standing:
        """Synthetic or real, and how far Bounded Response may act on the system now (REAL-1, D78)."""
        return consent.read(self.system, lab_manifest=self.manifest.synthetic)

    def pinned_policy(self, references: Any) -> dict | None:
        """The reviewed policy, only while the manifest is pinned and the reference read is the
        pinned one, byte for byte; for a system that isn't a lab, as its standing lets it be used (D78)."""
        if not self.manifest.pinned:
            return None
        catalog = references.catalog()
        result = references.lookup("response_policies", self.policy_id)
        if (catalog.get("status") != "ok" or catalog.get("sha256") != self.manifest.reference_digest
                or result.get("status") != "ok"):
            return None
        return consent.stricter(result["record"], self.standing(), controls=[name for name in self.catalog.REGISTRY if name != MONITORING],
                                kind_of=lambda name: getattr(self.catalog.forward(name), "kind", None))

    def proposal_effect(self, proposal: dict, evidence: Any) -> dict | None:
        """What approving the proposal would change, from the same model Response compared. It
        changes nothing."""
        if not proposal or evidence is None or proposal.get("mode") != self.id or self.model is None:
            return None
        try:
            units = self.model.units(activity(evidence.window_events(), evidence.carried), self.reviewed_baseline(),
                                     evidence.anomalies)
            predicted = self.model.simulate(proposal["action"], state_of(evidence.controls, evidence.health), units)
            if predicted.get("status") != "ok":
                return None
            return {"action": proposal["action"], "controls_before": predicted["state_before"]["controls"],
                    "controls_after": predicted["state_after"]["controls"], "flows": predicted.get("flows", []),
                    "mission_requirement_met": predicted["mission_requirement_met"]}
        except (KeyError, TypeError, ValueError, AttributeError):
            return None

    # ----- authority and execution

    def grant_checks(self) -> ContractGrantChecks:
        return ContractGrantChecks(self)

    def executor(self, grants: Any, journal: Any, before_write: Any = None) -> ContractExecutor:
        return ContractExecutor(self, grants, journal, before_write)

    async def lookup(self, operation: Mapping[str, Any]) -> dict[str, Any]:
        """What became of an unsettled operation, from `/operations/{id}` (read-only); a container-level control's,
        from its readback (D80), never sent again."""
        entry = self.catalog.REGISTRY.get(str(operation.get("action")))
        if entry is not None and entry.container is not None:
            return await self.container_lookup(entry)
        found = await asyncio.to_thread(self.client.read, f"/operations/{operation['operation_id']}")
        if found["state"] == "pending":
            return {"verdict": "unknown", "detail": "the system has the operation but no outcome yet",
                    "control_event_id": None, "in_effect": None}
        if found["state"] in {"not_found", "refused"}:
            return {"verdict": "not_applied", "detail": f"the system reports it {found['state'].replace('_', ' ')}",
                    "control_event_id": None, "in_effect": None}
        reversed_since = found["in_effect"] is False and self.catalog.forward(found["action"]) is not None
        if len(operation.get("dispatches") or []) > 1:  # its rollback was dispatched too
            back = await asyncio.to_thread(self.client.read, f"/operations/{derived(operation['operation_id'], 'rollback')}")
            reversed_since = reversed_since or back["state"] == "applied"
        return {"verdict": "reversed" if reversed_since else "applied", "detail": "the system recorded it",
                "control_event_id": found["control_event_id"], "in_effect": found["in_effect"]}

    async def container_lookup(self, entry: Any) -> dict[str, Any]:
        state = await asyncio.to_thread(self.containers.read) if self.containers is not None else None
        forward = entry.reverses or entry.name
        held = container_controls.in_effect(forward, state)
        if held is None:
            return {"verdict": "unknown", "detail": "the container's readback can't tell (a restart, or no readback)",
                    "control_event_id": None, "in_effect": None}
        applied = held is (entry.reverses is None)
        return {"verdict": "applied" if applied else "not_applied",
                "detail": "the container's readback shows it " + ("done" if applied else "not done"),
                "control_event_id": None, "in_effect": held}

    def control_tool_call(self, action: str, grant_id: str, proposal_id: str, target: str) -> tuple[str, dict]:
        return "apply_control", {"grant_id": grant_id, "proposal_id": proposal_id, "action": action, "target": target}

    def register_tools(self, mcp: Any) -> None:
        register_tools(mcp, self)
        register_control_tools(mcp, self)

    def live_executions(self, scan: Mapping[str, Any], executions: list[dict[str, Any]]) -> list[dict]:
        """Bounded Response's own controls still in effect: each record whose control, on its own target
        for a targeted one, the latest scan shows in effect and last changed by the record's event."""
        run, held = scan.get("run_id"), scan.get("controls") or {}

        def lives(record: Mapping[str, Any]) -> bool:
            entry = self.catalog.REGISTRY.get(record["action"])
            if entry is not None and entry.container is not None:  # OPT-3: its readback, or unknown: it holds
                return container_controls.in_effect(record["action"], scan.get("containers")) is not False
            if scan["sequence"] < scanning.sequence(record["control_event_id"]):
                return True  # the scan hasn't seen it yet
            state = held.get(record["action"])
            if type(state) is not dict:
                return record["action"] in (scan.get("applied") or [])
            if "targets" in state:
                state = next((item for item in state["targets"] if item.get("target") == record["target"]), {})
            return (state.get("in_effect") is True
                    and state.get("changed_event") in (None, record["control_event_id"]))
        return [record for record in executions if not scan or (record["run_id"] == run and lives(record))]

    def needed_by(self, name: Any, state: Mapping[str, Any], changed: Mapping[str, Any]) -> list[str]:
        """Z4a: what stands in the way of undoing this control now: a control in effect whose own
        requirement it meets (`requires`), a later one in effect that stops everything it stops (so its
        undo could not be verified), or the `mission`. `changed` names each control's last event."""
        model = self.model
        mine = model.by_name.get(name) if model else None
        if model is None or mine is None or mine["repair"] is not None:
            return []
        controls = state.get("controls") or {}
        after, found = {**state, "controls": {**controls, name: False}}, []

        def event(other: str) -> int:
            value = changed.get(other)
            return scanning.sequence(value) if type(value) is str else 0
        for other in model.actions[1:]:
            if other["name"] == name or controls.get(other["name"]) is not True:
                continue
            requires = other["requires"]
            covers = bool(mine["stops"]) and all(any(all(stop.get(key) == value for key, value in wide.items())
                                                     for wide in other["stops"]) for stop in mine["stops"])
            if (requires and requires["check"](state) and not requires["check"](after)) or (
                    covers and event(other["name"]) > event(name)):
                found.append(other["name"])
        if model.mission(state) and not model.mission(after):
            found.append("mission")
        return found

    def restore_candidates(self, scan: Mapping[str, Any], executions: list[dict[str, Any]]) -> list[dict]:
        """What would bring the system back, most urgent first: the repair of a failed service, then the
        undo of each lasting control, Bounded Response's own newest first, then those applied outside it,
        target by target (Z4). A temporary control ends by itself, so it comes last and is offered only
        when a person asks (`auto` is false). `needed_by` names what stands in the way of an undo now."""
        run = scan.get("run_id")
        found: list[dict[str, Any]] = []
        temporary: list[dict[str, Any]] = []
        held = {name: entry for name, entry in (scan.get("controls") or {}).items() if type(entry) is dict}
        state = {"controls": {name: entry.get("in_effect") is True for name, entry in held.items()},
                 "services": _Available(), "healthy": scan.get("healthy") is True}
        changed = {name: entry.get("changed_event") for name, entry in held.items()}

        def offer(entry: Any, item: dict[str, Any]) -> None:
            target: dict[str, Any] = next((each for each in held.get(entry.name, {}).get("targets") or []
                                           if each.get("target") == item["target"]), {}) if entry.targeted else (
                held.get(entry.name) or {})  # OPT-2: an exact temporary control's end is its own entry's
            (temporary if entry.temporary else found).append({
                **item, "auto": not entry.temporary, "ends_at": target.get("expires_at") if entry.temporary else None,
                "needed_by": [] if entry.targeted else self.needed_by(entry.name, state, changed)})
        if scan.get("service_down_event") and self.catalog.REPAIR:
            entry = self.catalog.REGISTRY[self.catalog.REPAIR]
            found.append({"key": scan["service_down_event"], "kind": "repair", "origin": "agent", "action": entry.name,
                          "target": entry.target, "reverses": None, "run_id": run, "proposal_id": None})
        if scan.get("service_down_event") and self.catalog.CONTAINER_REPAIR:  # OPT-3: after the system's own repair
            entry = self.catalog.REGISTRY[self.catalog.CONTAINER_REPAIR]
            found.append({"key": f"{scan['service_down_event']}+container", "kind": "repair", "origin": "agent",
                          "action": entry.name, "target": entry.target, "reverses": None, "run_id": run,
                          "proposal_id": None})
        for record in reversed(executions):
            forward = self.catalog.forward(record["action"])
            if forward is not None and record["reversal"]:
                offer(forward, {"key": record["control_event_id"], "kind": "rollback", "origin": "agent",
                              "action": record["reversal"], "target": record["target"], "reverses": record["action"],
                              "run_id": record["run_id"], "proposal_id": record["proposal_id"]})
        mine = {(record["action"], record["target"]) for record in executions}
        for entry in self.catalog.FORWARD:
            if not entry.reversal:
                continue
            # A targeted control's `/controls` lists each target it holds, with that target's own event; one
            # with an exact target names its last event in the scan.
            outside = ([(item.get("target"), item.get("changed_event"))
                        for item in held.get(entry.name, {}).get("targets") or [] if item.get("in_effect") is True]
                       if entry.targeted else [(entry.target, (scan.get("outside_events") or {}).get(entry.name))])
            for target, event_id in outside:
                if type(event_id) is str and (entry.name, target) not in mine:
                    offer(entry, {"key": event_id, "kind": "rollback", "origin": "outside", "action": entry.reversal,
                                  "target": target, "reverses": entry.name, "run_id": run, "proposal_id": None})
        return [*found, *temporary]

    # ----- presentation

    def flagged_rows(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows = []
        for item in items:
            event = item.get("event") or {}
            detail = event.get("detail") or {}
            rows.append({"event_id": event.get("event_id"), "rule": item.get("rule"),
                         "host": detail.get("host") or event.get("source_asset"),
                         "destination": detail.get("destination")})
        return rows

    def topology(self) -> dict[str, Any]:
        drawn = self.manifest.data.get("map")
        if drawn:
            return dict(drawn)
        return {"title": self.title, "view_box": "0 0 240 120", "node_size": [180, 66],
                "nodes": {"system": {"label": self.title, "x": 30, "y": 27, "external": False}},
                "edges": [], "legend": []}

    def map_view(self, *, scan: Mapping[str, Any] | None, components: Any, flagged: list[dict[str, Any]],
                 proposal: Mapping[str, Any] | None, effect: Mapping[str, Any] | None,
                 business_per_minute: Any) -> dict[str, Any]:
        drawn = self.topology()
        hosts = {row.get("host") for row in self.flagged_rows(flagged)}
        nodes = {name: {"counts": [], "classes": ["flagged"] if name in hosts or node["label"] in hosts else [],
                        "badges": []} for name, node in drawn["nodes"].items()}
        applied = self.applied_controls((scan or {}).get("controls") or {})
        summary = (f"{self.title}: {'healthy' if (scan or {}).get('healthy') else 'unhealthy' if scan else 'not read yet'}"
                   f"; controls in effect: {', '.join(self.catalog.label(name) for name in applied) or 'none'}.")
        return {"now": {"nodes": nodes, "edges": {edge["id"]: {"classes": ["active"], "label": edge["label"]}
                                                  for edge in drawn["edges"]}, "summary": summary},
                "after": None, "caption": f"{self.title}, as its manifest draws it."}
