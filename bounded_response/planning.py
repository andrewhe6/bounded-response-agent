"""Deterministic, read-only response planning over synthetic historical snapshots."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from ipaddress import ip_address, ip_network
from pathlib import Path
from typing import Any, Literal, TypedDict, cast

from bounded_response.json_input import decode_json


Action = Literal[
    "continue_monitoring", "block_external_destination", "isolate_workstation"
]
PlanningStatus = Literal[
    "ok", "invalid_argument", "not_found", "unavailable",
    "insufficient_evidence", "no_safe_action",
]
ACTIONS: tuple[Action, ...] = (
    "continue_monitoring", "block_external_destination", "isolate_workstation"
)
MAX_SOURCE_BYTES = 1024 * 1024
MAX_SCENARIOS = 100
MAX_FLOWS = 100
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
_SYNTHETIC_NETWORKS = tuple(ip_network(value) for value in (
    "192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32"
))
_LIMITATIONS = (
    "Historical replay uses the declared reference time, not current system health.",
    "These are predictions from a simplified synthetic flow model, not observed containment or proof of compromise.",
    "No approval is granted and no control or source state is changed.",
)


@dataclass(frozen=True)
class ResponsePolicy:
    policy_id: str
    allowed_actions: tuple[Action, ...]
    require_cooling_monitoring: bool
    max_evidence_age_minutes: int


@dataclass(frozen=True)
class Flow:
    flow_id: str
    destination_ip: str
    kind: Literal["external", "lateral", "mission"]
    active: bool


@dataclass(frozen=True)
class Finding:
    finding_id: str
    event_ids: tuple[str, ...]
    observed_at: datetime
    active_threat: bool
    threat_flow_ids: tuple[str, ...]
    suspicious_external_flow_id: str
    suspicious_destination_ip: str


@dataclass(frozen=True)
class Mission:
    function_id: str
    observed_at: datetime
    cooling_monitoring_available: bool
    depends_on_flow_ids: tuple[str, ...]


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    asset_id: str
    snapshot_version: int
    reference_time: datetime
    observed_at: datetime
    flows: tuple[Flow, ...]
    finding: Finding | None
    mission: Mission | None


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


class PolicyView(TypedDict):
    policy_id: str
    allowed_actions: list[Action]
    approval_required_actions: list[Action]
    require_cooling_monitoring: bool
    max_evidence_age_minutes: int


class PolicyResult(PlanningResult):
    policy: PolicyView | None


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


class ImpactResult(PlanningResult):
    candidate: CandidateImpact | None


class SimulationResult(PlanningResult):
    candidates: list[CandidateImpact]


def _object(value: Any, fields: tuple[str, ...], name: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError(f"{name} must be an object containing exactly its documented fields")
    return value


def _identifier(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"{name} must be a 1-128 character identifier using letters, digits, dots, hyphens, or underscores")
    return value


def _boolean(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean")
    return value


def _integer(value: Any, name: str, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise ValueError(f"{name} must be an integer from 1 through {maximum}")
    return value


def _timestamp(value: Any, name: str) -> datetime:
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError(f"{name} must be a timezone-aware ISO 8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("missing UTC offset")
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError) as error:
        raise ValueError(f"{name} must be a timezone-aware ISO 8601 timestamp") from error


def _identifiers(value: Any, name: str, *, allow_empty: bool = False) -> tuple[str, ...]:
    if not isinstance(value, list) or len(value) > MAX_FLOWS or (not value and not allow_empty):
        raise ValueError(f"{name} must be a bounded list of identifiers")
    identifiers = tuple(_identifier(item, name) for item in value)
    if len(set(identifiers)) != len(identifiers):
        raise ValueError(f"{name} must not contain duplicate identifiers")
    return identifiers


def _synthetic_ip(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError("destination_ip must be a documentation-range IP address")
    try:
        address = ip_address(value)
    except ValueError as error:
        raise ValueError("destination_ip must be a documentation-range IP address") from error
    if not any(address.version == network.version and address in network for network in _SYNTHETIC_NETWORKS):
        raise ValueError("destination_ip must be a documentation-range IP address")
    return str(address)


def _parse_policy(value: Any) -> ResponsePolicy:
    data = _object(value, (
        "policy_id", "allowed_actions", "require_cooling_monitoring",
        "max_evidence_age_minutes", "human_approval_required_for_containment",
    ), "policy")
    allowed = _identifiers(data["allowed_actions"], "allowed_actions", allow_empty=True)
    if any(action not in ACTIONS for action in allowed):
        raise ValueError("allowed_actions contains an unsupported action")
    if data["human_approval_required_for_containment"] is not True:
        raise ValueError("human approval must be required for containment")
    return ResponsePolicy(
        _identifier(data["policy_id"], "policy_id"), cast(tuple[Action, ...], allowed),
        _boolean(data["require_cooling_monitoring"], "require_cooling_monitoring"),
        _integer(data["max_evidence_age_minutes"], "max_evidence_age_minutes", 7 * 24 * 60),
    )


def _parse_scenario(value: Any) -> Scenario:
    data = _object(value, (
        "scenario_id", "asset_id", "synthetic", "snapshot_version", "reference_time",
        "observed_at", "flows", "finding", "mission",
    ), "scenario")
    if data["synthetic"] is not True:
        raise ValueError("scenario.synthetic must be true")
    flow_data = data["flows"]
    if not isinstance(flow_data, list) or not 1 <= len(flow_data) <= MAX_FLOWS:
        raise ValueError(f"flows must contain 1-{MAX_FLOWS} records")
    flows: list[Flow] = []
    for item in flow_data:
        flow = _object(item, ("flow_id", "destination_ip", "kind", "active"), "flow")
        if flow["kind"] not in ("external", "lateral", "mission"):
            raise ValueError("flow.kind must be external, lateral, or mission")
        flows.append(Flow(
            _identifier(flow["flow_id"], "flow_id"), _synthetic_ip(flow["destination_ip"]),
            flow["kind"], _boolean(flow["active"], "flow.active"),
        ))
    flow_by_id = {flow.flow_id: flow for flow in flows}
    if len(flow_by_id) != len(flows):
        raise ValueError("flow identifiers must be unique")

    finding = None
    if data["finding"] is not None:
        item = _object(data["finding"], (
            "finding_id", "event_ids", "observed_at", "active_threat", "threat_flow_ids",
            "suspicious_external_flow_id", "suspicious_destination_ip",
        ), "finding")
        finding = Finding(
            _identifier(item["finding_id"], "finding_id"),
            _identifiers(item["event_ids"], "event_ids"),
            _timestamp(item["observed_at"], "finding.observed_at"),
            _boolean(item["active_threat"], "active_threat"),
            _identifiers(item["threat_flow_ids"], "threat_flow_ids", allow_empty=True),
            _identifier(item["suspicious_external_flow_id"], "suspicious_external_flow_id"),
            _synthetic_ip(item["suspicious_destination_ip"]),
        )
        external = flow_by_id.get(finding.suspicious_external_flow_id)
        if external is None or external.kind != "external" or external.destination_ip != finding.suspicious_destination_ip:
            raise ValueError("the declared suspicious destination must match the identified external flow")
        if any(flow_id not in flow_by_id for flow_id in finding.threat_flow_ids):
            raise ValueError("finding references an unknown flow")
        if finding.active_threat and not finding.threat_flow_ids:
            raise ValueError("an active threat must identify the flows requiring containment")
        if finding.active_threat and any(not flow_by_id[flow_id].active for flow_id in finding.threat_flow_ids):
            raise ValueError("an active threat finding must reference active flows")
        if not finding.active_threat and finding.threat_flow_ids:
            raise ValueError("an inactive threat must have no flows requiring containment")

    mission = None
    if data["mission"] is not None:
        item = _object(data["mission"], (
            "function_id", "observed_at", "cooling_monitoring_available", "depends_on_flow_ids",
        ), "mission")
        mission = Mission(
            _identifier(item["function_id"], "function_id"),
            _timestamp(item["observed_at"], "mission.observed_at"),
            _boolean(item["cooling_monitoring_available"], "cooling_monitoring_available"),
            _identifiers(item["depends_on_flow_ids"], "depends_on_flow_ids", allow_empty=True),
        )
        if any(flow_id not in flow_by_id for flow_id in mission.depends_on_flow_ids):
            raise ValueError("mission references an unknown flow")
        if mission.cooling_monitoring_available and any(not flow_by_id[flow_id].active for flow_id in mission.depends_on_flow_ids):
            raise ValueError("available cooling monitoring cannot depend on an inactive flow")

    return Scenario(
        _identifier(data["scenario_id"], "scenario_id"),
        _identifier(data["asset_id"], "asset_id"),
        _integer(data["snapshot_version"], "snapshot_version", 1_000_000),
        _timestamp(data["reference_time"], "reference_time"),
        _timestamp(data["observed_at"], "scenario.observed_at"), tuple(flows), finding, mission,
    )


def load_scenarios(path: str | Path) -> tuple[ResponsePolicy, tuple[Scenario, ...], str]:
    """Read a bounded, operator-selected source; never derive a path from a tool argument."""

    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_SOURCE_BYTES + 1)
    if len(raw) > MAX_SOURCE_BYTES:
        raise ValueError("scenario source exceeds the 1 MiB limit")
    data = _object(decode_json(raw.decode("utf-8")),
                   ("schema_version", "policy", "scenarios"), "source")
    _integer(data["schema_version"], "schema_version", 1)
    records = data["scenarios"]
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_SCENARIOS:
        raise ValueError(f"source must contain 1-{MAX_SCENARIOS} scenarios")
    policy = _parse_policy(data["policy"])
    scenarios = tuple(_parse_scenario(item) for item in records)
    if len({scenario.scenario_id for scenario in scenarios}) != len(scenarios):
        raise ValueError("scenario identifiers must be unique")
    return policy, scenarios, sha256(raw).hexdigest()


def evidence_limitations(scenario: Scenario, policy: ResponsePolicy) -> list[str]:
    """Check evidence against the explicit replay clock, without consulting wall time."""

    limitations: list[str] = []
    observations = [("flow snapshot", scenario.observed_at)]
    if scenario.finding is None:
        limitations.append("Threat evidence is unavailable.")
    else:
        observations.append(("threat evidence", scenario.finding.observed_at))
    if scenario.mission is None:
        limitations.append("Mission evidence is unavailable.")
    else:
        observations.append(("mission evidence", scenario.mission.observed_at))
    maximum_age = timedelta(minutes=policy.max_evidence_age_minutes)
    for name, observed_at in observations:
        age = scenario.reference_time - observed_at
        if age < timedelta(0):
            limitations.append(f"The {name} is future-dated relative to the replay reference time.")
        elif age > maximum_age:
            limitations.append(f"The {name} is stale relative to the replay reference time.")
    return limitations


def predict_impact(scenario: Scenario, policy: ResponsePolicy, action: Action) -> CandidateImpact:
    """Calculate one hypothetical flow change from immutable, sufficient evidence."""

    if action not in ACTIONS:
        raise ValueError("unsupported action")
    if evidence_limitations(scenario, policy):
        raise ValueError("sufficient mission and threat evidence is required")
    assert scenario.finding is not None and scenario.mission is not None
    finding, mission = scenario.finding, scenario.mission
    active = [flow.flow_id for flow in scenario.flows if flow.active]
    if action == "isolate_workstation":
        remaining: list[str] = []
    elif action == "block_external_destination":
        remaining = [flow_id for flow_id in active if flow_id != finding.suspicious_external_flow_id]
    else:
        remaining = list(active)
    removed = [flow_id for flow_id in active if flow_id not in remaining]
    cooling_available = mission.cooling_monitoring_available and all(
        flow_id in remaining for flow_id in mission.depends_on_flow_ids
    )
    effective = not finding.active_threat or not any(
        flow_id in remaining for flow_id in finding.threat_flow_ids
    )
    policy_eligible = action in policy.allowed_actions
    mission_safe = not policy.require_cooling_monitoring or cooling_available
    reasons: list[str] = []
    if not policy_eligible:
        reasons.append("The action is not permitted by the response policy.")
    if not mission_safe:
        reasons.append("The predicted action would leave required cooling monitoring unavailable.")
    if not effective:
        reasons.append("The action does not contain all flows identified by the synthetic threat finding.")
    return {
        "action": action,
        "target_destination_ip": finding.suspicious_destination_ip if action == "block_external_destination" else None,
        "policy_eligible": policy_eligible,
        "mission_safe": mission_safe,
        "effective": effective,
        "eligible": policy_eligible and mission_safe and effective,
        "human_approval_required": action != "continue_monitoring",
        "predicted_removed_flow_ids": removed,
        "predicted_remaining_flow_ids": remaining,
        "predicted_cooling_monitoring_available": cooling_available,
        "rejection_reasons": reasons,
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
        "historical_replay": True, "automatic_action_taken": False,
    }


class ResponsePlanner:
    """Load validated snapshots and present policy, impact, and comparison results."""

    def __init__(self, scenario_path: str | Path) -> None:
        self.scenario_path = Path(scenario_path)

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
        context, _, policy = self._load(scenario_id)
        view: PolicyView | None = None
        if policy is not None:
            view = {
                "policy_id": policy.policy_id, "allowed_actions": list(policy.allowed_actions),
                "approval_required_actions": [action for action in policy.allowed_actions if action != "continue_monitoring"],
                "require_cooling_monitoring": policy.require_cooling_monitoring,
                "max_evidence_age_minutes": policy.max_evidence_age_minutes,
            }
        return {**context, "policy": view}

    def analyze_mission_impact(self, scenario_id: str, action: Action) -> ImpactResult:
        context, scenario, policy = self._load(scenario_id)
        if action not in ACTIONS:
            context.update(status="invalid_argument", limitations=[*_LIMITATIONS, "action must be one of the three documented planning actions"])
            return {**context, "candidate": None}
        if scenario is None or policy is None:
            return {**context, "candidate": None}
        limitations = evidence_limitations(scenario, policy)
        if limitations:
            context.update(status="insufficient_evidence", limitations=[*_LIMITATIONS, *limitations])
            return {**context, "candidate": None}
        candidate = predict_impact(scenario, policy, action)
        context["human_approval_required"] = candidate["human_approval_required"]
        return {**context, "candidate": candidate}

    def simulate_response(self, scenario_id: str) -> SimulationResult:
        context, scenario, policy = self._load(scenario_id)
        if scenario is None or policy is None:
            return {**context, "candidates": []}
        limitations = evidence_limitations(scenario, policy)
        if limitations:
            context.update(status="insufficient_evidence", limitations=[*_LIMITATIONS, *limitations])
            return {**context, "candidates": []}
        candidates = [predict_impact(scenario, policy, action) for action in ACTIONS]
        selected = next((candidate for candidate in candidates if candidate["eligible"]), None)
        if selected is None:
            context.update(status="no_safe_action", limitations=[*_LIMITATIONS, "No permitted, effective candidate preserves the required mission function. Human review is required."])
        else:
            context["recommendation"] = selected["action"]
            context["human_approval_required"] = selected["human_approval_required"]
        return {**context, "candidates": candidates}
