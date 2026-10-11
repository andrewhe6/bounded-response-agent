"""Deterministic, read-only response planning over synthetic historical snapshots."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal, TypedDict

# Re-export the original public evidence types/loaders for existing callers.
from bounded_response.scenario_source import (
    ACTIONS, Action, MAX_SOURCE_BYTES, ResponsePolicy, Flow, Finding, Mission,
    Scenario, ScenarioSource, _identifier, _parse_scenario, load_scenarios,
    evidence_limitations,
)
from bounded_response.simulation import (
    SimulationState, STEPS, LEGACY_ACTIONS, apply_step, baseline, json_record,
    observe, provider_available, scope_for, validate_state,
)


PlanningStatus = Literal[
    "ok", "invalid_argument", "not_found", "unavailable",
    "insufficient_evidence", "no_safe_action",
]
_LIMITATIONS = (
    "Historical replay uses the declared reference time, not current system health.",
    "These are predictions from a simplified synthetic flow model, not observed containment or proof of compromise.",
    "No approval is granted and no control or source state is changed.",
)


class EvidenceReferences(TypedDict):
    policy_id: str | None
    finding_id: str | None
    event_ids: list[str]
    mission_function_id: str | None


class PlanningResult(TypedDict):
    status: PlanningStatus
    scenario_id: str
    asset_id: str | None
    snapshot_version: int | None
    source_revision: str | None
    reference_time: str | None
    evidence: EvidenceReferences
    limitations: list[str]
    recommendation: Action | None
    human_approval_required: bool
    simulation_only: Literal[True]
    historical_replay: Literal[True]
    automatic_action_taken: Literal[False]
    state_revision: int


class PolicyView(TypedDict):
    policy_id: str
    allowed_actions: list[Action]
    approval_required_actions: list[Action]
    require_cooling_monitoring: bool
    max_evidence_age_minutes: int


class PolicyResult(PlanningResult):
    policy: PolicyView | None


class ContextResult(PlanningResult):
    snapshot: dict[str, Any] | None
    control_state: SimulationState | None
    observation: dict[str, Any] | None


class CandidateImpact(TypedDict):
    action: Action
    target_destination_ip: str | None
    policy_eligible: bool
    mission_safe: bool
    effective: bool
    eligible: bool
    human_approval_required: bool
    predicted_removed_flow_ids: list[str]
    predicted_remaining_flow_ids: list[str]
    predicted_cooling_monitoring_available: bool
    rejection_reasons: list[str]
    applicable: bool
    scope: dict[str, Any]
    steps: list[str]
    predicted_state: SimulationState
    checkpoint_cooling_available: list[bool]


class ImpactResult(PlanningResult):
    candidate: CandidateImpact | None


class SimulationResult(PlanningResult):
    candidates: list[CandidateImpact]


def predict_impact(scenario: Scenario, policy: ResponsePolicy, action: Action,
                   state: SimulationState | None = None) -> CandidateImpact:
    """Calculate one hypothetical flow change from immutable, sufficient evidence."""

    if action not in ACTIONS:
        raise ValueError("unsupported action")
    if evidence_limitations(scenario, policy):
        raise ValueError("sufficient mission and threat evidence is required")
    assert scenario.finding is not None and scenario.mission is not None
    finding, cap = scenario.finding, scenario.capabilities
    before = validate_state(scenario, state if state is not None else baseline(scenario))
    scope = scope_for(scenario, action)
    applicable = (action in LEGACY_ACTIONS or bool(cap and (
        action == "restrict_selected_flows" and scope["flow_ids"]
        or action == "disable_account" and scope["account_id"]
        or action == "transition_to_backup_and_isolate" and scope["backup_provider_id"])))
    predicted = before
    checkpoints = []
    if action == "transition_to_backup_and_isolate" and applicable:
        applicable = provider_available(scenario, before, scope["backup_provider_id"], policy.max_evidence_age_minutes)
    if applicable:
        for step in STEPS[action]:
            predicted = apply_step(predicted, scope, step)
            checkpoints.append(observe(scenario, predicted, policy.max_evidence_age_minutes)["cooling_monitoring_available"])
    observed = observe(scenario, predicted, policy.max_evidence_age_minutes)
    active = sorted(key for key, value in before["flows"].items() if value)
    remaining = [key for key in active if predicted["flows"][key]]
    removed = [key for key in active if key not in remaining]
    cooling_available = observed["cooling_monitoring_available"]
    effective = applicable and observed["threat_contained"]
    policy_eligible = action in policy.allowed_actions and action in (cap.allowed_actions if cap else LEGACY_ACTIONS)
    mission_safe = not policy.require_cooling_monitoring or (cooling_available and all(checkpoints))
    reasons: list[str] = []
    if not applicable:
        reasons.append({
            "restrict_selected_flows": "No bounded selected-flow restriction set was declared.",
            "disable_account": "No suspected synthetic account and associated identity scope were declared.",
            "transition_to_backup_and_isolate": "A ready, healthy, fresh backup with available dependencies is required and unavailable.",
        }.get(action, "The required scoped capability is unavailable."))
    if not policy_eligible:
        reasons.append("The action is not permitted by the response policy.")
    if not mission_safe:
        reasons.append("The predicted action would leave required cooling monitoring unavailable.")
    if not effective:
        reasons.append("The action does not satisfy every declared threat-flow, identity/session, or isolation requirement.")
    return {
        "action": action,
        "target_destination_ip": finding.suspicious_destination_ip if action == "block_external_destination" else None,
        "policy_eligible": policy_eligible,
        "mission_safe": mission_safe,
        "effective": effective,
        "eligible": applicable and policy_eligible and mission_safe and effective,
        "human_approval_required": action != "continue_monitoring",
        "predicted_removed_flow_ids": removed,
        "predicted_remaining_flow_ids": remaining,
        "predicted_cooling_monitoring_available": cooling_available,
        "rejection_reasons": reasons,
        "applicable": applicable, "scope": scope, "steps": list(STEPS[action]),
        "predicted_state": predicted, "checkpoint_cooling_available": checkpoints,
    }


def _context(scenario_id: str, scenario: Scenario | None = None,
             policy: ResponsePolicy | None = None, revision: str | None = None) -> PlanningResult:
    finding = scenario.finding if scenario else None
    mission = scenario.mission if scenario else None
    return {
        "status": "ok", "scenario_id": scenario_id,
        "asset_id": scenario.asset_id if scenario else None,
        "snapshot_version": scenario.snapshot_version if scenario else None,
        "source_revision": revision,
        "reference_time": scenario.reference_time.isoformat().replace("+00:00", "Z") if scenario else None,
        "evidence": {
            "policy_id": policy.policy_id if policy else None,
            "finding_id": finding.finding_id if finding else None,
            "event_ids": list(finding.event_ids) if finding else [],
            "mission_function_id": mission.function_id if mission else None,
        },
        "limitations": list(_LIMITATIONS), "recommendation": None,
        "human_approval_required": True, "simulation_only": True,
        "historical_replay": True, "automatic_action_taken": False, "state_revision": 0,
    }


class ResponsePlanner:
    """Load validated snapshots and present policy, impact, and comparison results."""

    def __init__(self, scenario_path: str | Path | ScenarioSource, snapshot: Callable | None = None,
                 *, clock: Callable[[], datetime] | None = None) -> None:
        self.scenario_path = Path(scenario_path) if isinstance(scenario_path, (str, Path)) else scenario_path
        self.snapshot = snapshot
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _state(self, context: PlanningResult, scenario: Scenario) -> SimulationState:
        revision, state = self.snapshot(scenario, context["source_revision"]) if self.snapshot else (0, baseline(scenario))
        context["state_revision"] = revision
        return validate_state(scenario, state)

    def get_response_context(self, scenario_id: str) -> ContextResult:
        context, scenario, policy = self._load(scenario_id)
        snapshot, state, observation = None, None, None
        if scenario:
            try:
                state = self._state(context, scenario)
                snapshot = scenario_document(scenario)
                missing = evidence_limitations(scenario, policy)
                context["limitations"].extend(missing)
                if not missing:
                    observation = {**observe(scenario, state, policy.max_evidence_age_minutes),
                        "read_at": self.clock().isoformat(), "simulation_only": True}
            except ValueError:
                context.update(status="unavailable", limitations=[*_LIMITATIONS, "Current simulation state is invalid or changed; Reset is required."])
        return {**context, "snapshot": snapshot, "control_state": state, "observation": observation}

    def _load(self, scenario_id: str) -> tuple[PlanningResult, Scenario | None, ResponsePolicy | None]:
        context = _context(scenario_id if isinstance(scenario_id, str) and len(scenario_id) <= 128 else "")
        try:
            _identifier(scenario_id, "scenario_id")
        except ValueError as error:
            context.update(status="invalid_argument", limitations=[*_LIMITATIONS, str(error)])
            return context, None, None
        try:
            policy, scenarios, revision = load_scenarios(self.scenario_path)
        except OSError as error:
            context.update(status="unavailable", limitations=[*_LIMITATIONS, f"Scenario source could not be read: {type(error).__name__}."])
            return context, None, None
        except (ValueError, UnicodeError, RecursionError) as error:
            detail = str(error) if isinstance(error, ValueError) and not isinstance(error, UnicodeError) else type(error).__name__
            context.update(status="insufficient_evidence", limitations=[*_LIMITATIONS, f"Invalid scenario source: {detail}."])
            return context, None, None
        scenario = next((item for item in scenarios if item.scenario_id == scenario_id), None)
        if scenario is None:
            context.update(status="not_found", limitations=[*_LIMITATIONS, "No matching synthetic scenario was found."])
            return context, None, None
        return _context(scenario_id, scenario, policy, revision), scenario, policy

    def get_response_policy(self, scenario_id: str) -> PolicyResult:
        context, scenario, policy = self._load(scenario_id)
        view: PolicyView | None = None
        if policy is not None:
            supported = scenario.capabilities.allowed_actions if scenario.capabilities else LEGACY_ACTIONS if scenario.schema_version == 1 else ()
            view = {
                "policy_id": policy.policy_id, "allowed_actions": [action for action in policy.allowed_actions if action in supported],
                "approval_required_actions": [action for action in policy.allowed_actions if action != "continue_monitoring" and action in supported],
                "require_cooling_monitoring": policy.require_cooling_monitoring,
                "max_evidence_age_minutes": policy.max_evidence_age_minutes,
            }
            try:
                self._state(context, scenario)
            except ValueError:
                context.update(status="unavailable", limitations=[*_LIMITATIONS, "Current simulation state is invalid or changed."])
        return {**context, "policy": view}

    def analyze_mission_impact(self, scenario_id: str, action: Action) -> ImpactResult:
        context, scenario, policy = self._load(scenario_id)
        if action not in ACTIONS:
            context.update(status="invalid_argument", limitations=[*_LIMITATIONS, "action must be one of the six documented planning actions"])
            return {**context, "candidate": None}
        if scenario is None or policy is None:
            return {**context, "candidate": None}
        limitations = evidence_limitations(scenario, policy)
        try:
            state = self._state(context, scenario)
        except ValueError:
            limitations.append("Current simulation state is invalid or changed.")
        if limitations:
            context.update(status="insufficient_evidence", limitations=[*_LIMITATIONS, *limitations])
            return {**context, "candidate": None}
        candidate = predict_impact(scenario, policy, action, state)
        context["human_approval_required"] = candidate["human_approval_required"]
        return {**context, "candidate": candidate}

    def simulate_response(self, scenario_id: str) -> SimulationResult:
        context, scenario, policy = self._load(scenario_id)
        if scenario is None or policy is None:
            return {**context, "candidates": []}
        limitations = evidence_limitations(scenario, policy)
        try:
            state = self._state(context, scenario)
        except ValueError:
            limitations.append("Current simulation state is invalid or changed.")
        if limitations:
            context.update(status="insufficient_evidence", limitations=[*_LIMITATIONS, *limitations])
            return {**context, "candidates": []}
        candidates = [predict_impact(scenario, policy, action, state) for action in ACTIONS]
        selected = next((candidate for candidate in candidates if candidate["eligible"]), None)
        if selected is None:
            context.update(status="no_safe_action", limitations=[*_LIMITATIONS, "No permitted, effective candidate preserves the required mission function. Human review is required."])
        else:
            context["recommendation"] = selected["action"]
            context["human_approval_required"] = selected["human_approval_required"]
        return {**context, "candidates": candidates}


def scenario_document(scenario: Scenario) -> dict[str, Any]:
    result = json_record(scenario)
    result.pop("schema_version")
    if scenario.schema_version == 1:
        result.pop("capabilities")
    result["synthetic"] = True
    return result
