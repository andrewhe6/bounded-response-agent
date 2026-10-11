"""Mandatory planning stages and checks, independent of model tool selection."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Mapping, Sequence

from pydantic import TypeAdapter, ValidationError

from bounded_response.planning import (ACTIONS, ContextResult, ImpactResult, PolicyResult, SimulationResult,
    ResponsePolicy, _parse_scenario, evidence_limitations, predict_impact)
from bounded_response.simulation import observe, validate_state


PLANNING_TOOLS = frozenset({"get_response_context", "get_response_policy", "analyze_mission_impact", "simulate_response"})
_SCENARIO_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
_ADAPTERS = {
    "get_response_context": TypeAdapter(ContextResult),
    "get_response_policy": TypeAdapter(PolicyResult),
    "analyze_mission_impact": TypeAdapter(ImpactResult),
    "simulate_response": TypeAdapter(SimulationResult),
}
_IDENTITY_FIELDS = ("scenario_id", "asset_id", "snapshot_version", "source_revision", "reference_time", "evidence", "state_revision")


def validate_scenario_id(scenario_id: Any) -> str:
    if not isinstance(scenario_id, str) or not _SCENARIO_ID.fullmatch(scenario_id):
        raise ValueError("scenario_id must be a bounded identifier, not a file path")
    return scenario_id


def planning_calls(scenario_id: str) -> tuple[tuple[str, dict[str, Any]], ...]:
    scenario_id = validate_scenario_id(scenario_id)
    return (
        ("get_response_context", {"scenario_id": scenario_id}),
        ("get_response_policy", {"scenario_id": scenario_id}),
        *(("analyze_mission_impact", {"scenario_id": scenario_id, "action": action}) for action in ACTIONS),
        ("simulate_response", {"scenario_id": scenario_id}),
    )


class PlanningWorkflow:
    """Accept one coherent context → policy → six impacts → simulation sequence.

    Schema validation uses the existing MCP output records. The additional checks
    bind all stages to one snapshot and verify selection and approval invariants.
    A failure discards the recommendation; no method executes a response action.
    """

    def __init__(self, scenario_id: str) -> None:
        self.scenario_id = validate_scenario_id(scenario_id)
        self.calls = planning_calls(scenario_id)
        self.results: list[dict[str, Any]] = []
        self.failure_status: str | None = None
        self.limitation: str | None = None

    @property
    def complete(self) -> bool:
        return self.failure_status is None and len(self.results) == len(self.calls)

    @property
    def simulation(self) -> dict[str, Any] | None:
        return self.results[-1] if self.complete else None

    def stop(self, status: str, limitation: str) -> None:
        self.failure_status = status
        self.limitation = limitation

    def accept(self, name: str, arguments: Mapping[str, Any], result: Any) -> bool:
        if self.failure_status is not None:
            return False
        if not isinstance(arguments, Mapping) or len(self.results) >= len(self.calls) or (name, dict(arguments)) != self.calls[len(self.results)]:
            self.stop("workflow_incomplete", "Planning stages must use the requested scenario and the required order.")
            return False
        if isinstance(result, dict) and isinstance(result.get("status"), str) and result["status"] in {"tool_error", "invalid_arguments", "unknown_tool", "tool_not_allowed"}:
            self.stop("tool_error", "A required planning tool failed; no verified recommendation is available.")
            return False
        try:
            if not isinstance(result, dict) or any(result.get(key) is not expected for key, expected in (
                ("simulation_only", True), ("historical_replay", True), ("automatic_action_taken", False),
            )):
                raise ValueError("Planning results must be read-only historical predictions.")
            data = _ADAPTERS[name].validate_python(result, strict=True, extra="forbid")
            # Flow effects are sets. Object-key order can change across JSON
            # serializers; ordered execution steps and target scopes remain exact.
            candidates = ([data["candidate"]] if name == "analyze_mission_impact" and data["candidate"] is not None
                else data["candidates"] if name == "simulate_response" else [])
            for candidate in candidates:
                for key in ("predicted_removed_flow_ids", "predicted_remaining_flow_ids"):
                    if len(candidate[key]) > 100:
                        raise ValueError("Predicted flow sets must be bounded.")
                    candidate[key] = sorted(candidate[key])
            if name in {"get_response_context", "get_response_policy"} and data["status"] != "ok":
                self.stop(data["status"], "Required context or policy is unavailable. " + " ".join(data["limitations"]))
                return False
            if (not isinstance(data["asset_id"], str) or not _SCENARIO_ID.fullmatch(data["asset_id"])
                    or not 1 <= data["snapshot_version"] <= 1_000_000
                    or not isinstance(data["source_revision"], str) or not re.fullmatch(r"[a-f0-9]{64}", data["source_revision"])
                    or data["state_revision"] < 0):
                raise ValueError("The snapshot identity is invalid.")
            if (len(data["limitations"]) > 100
                    or any(len(item) > 4096 for item in data["limitations"])):
                raise ValueError("Planning limitations must be bounded.")
            if data["scenario_id"] != self.scenario_id:
                raise ValueError("A tool returned evidence for a different scenario.")
            if self.results and any(data[key] != self.results[0][key] for key in _IDENTITY_FIELDS):
                self.stop("inconsistent_evidence", "The source revision, snapshot, or evidence changed between planning stages.")
                return False
            if name == "get_response_context":
                if data["status"] != "ok":
                    self.stop(data["status"], "Scenario context is unavailable. " + " ".join(data["limitations"]))
                    return False
                snapshot = data["snapshot"]
                if not isinstance(snapshot, dict) or data["recommendation"] is not None or data["human_approval_required"] is not True:
                    raise ValueError("Context cannot select a response or omit its snapshot.")
                self.scenario = _parse_scenario(snapshot, 2 if "capabilities" in snapshot else 1)
                self.state = validate_state(self.scenario, data["control_state"])
                if (self.scenario.scenario_id != self.scenario_id or self.scenario.asset_id != data["asset_id"]
                        or self.scenario.snapshot_version != data["snapshot_version"]
                        or self.scenario.reference_time != datetime.fromisoformat(data["reference_time"].replace("Z", "+00:00"))):
                    raise ValueError("Context snapshot identity does not match its envelope.")
                finding, mission = self.scenario.finding, self.scenario.mission
                if (data["evidence"]["finding_id"] != (finding.finding_id if finding else None)
                        or data["evidence"]["event_ids"] != (list(finding.event_ids) if finding else [])
                        or data["evidence"]["mission_function_id"] != (mission.function_id if mission else None)):
                    raise ValueError("Context evidence references contradict the declared snapshot.")
            elif name == "get_response_policy":
                if data["status"] != "ok":
                    self.stop(data["status"], "Policy or scenario evidence is unavailable. " + " ".join(data["limitations"]))
                    return False
                self._check_policy(data)
            elif name == "analyze_mission_impact":
                self._check_impact(data, arguments["action"])
            else:
                self._check_simulation(data)
        except ValidationError:
            self.stop("invalid_evidence", "A planning tool returned an invalid output record.")
            return False
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            self.stop("invalid_evidence", str(error))
            return False
        self.results.append(data)
        return True

    def _check_policy(self, data: dict[str, Any]) -> None:
        policy = data["policy"]
        if policy is None or data["recommendation"] is not None or data["human_approval_required"] is not True:
            raise ValueError("Policy lookup cannot provide a containment recommendation or grant approval.")
        if not isinstance(data["asset_id"], str) or not _SCENARIO_ID.fullmatch(data["asset_id"]) or not data["reference_time"] or not data["snapshot_version"] or not 1 <= data["snapshot_version"] <= 1_000_000:
            raise ValueError("The scenario snapshot identity is incomplete.")
        try:
            reference_time = data["reference_time"]
            if len(reference_time) > 64 or datetime.fromisoformat(reference_time.replace("Z", "+00:00")).tzinfo is None:
                raise ValueError("missing timezone")
        except ValueError:
            raise ValueError("The replay reference time is invalid.") from None
        if not isinstance(data["source_revision"], str) or not re.fullmatch(r"[a-f0-9]{64}", data["source_revision"]):
            raise ValueError("The scenario source revision is unavailable.")
        allowed = policy["allowed_actions"]
        if len(allowed) != len(set(allowed)) or policy["policy_id"] != data["evidence"]["policy_id"]:
            raise ValueError("The policy identity or action allowlist is inconsistent.")
        if policy["approval_required_actions"] != [action for action in allowed if action != "continue_monitoring"]:
            raise ValueError("Containment actions must require human approval.")
        if not 1 <= policy["max_evidence_age_minutes"] <= 10080:
            raise ValueError("The evidence freshness constraint is invalid.")
        references = data["evidence"]
        identifiers = [policy["policy_id"], *references["event_ids"], *(
            references[key] for key in ("finding_id", "mission_function_id") if references[key] is not None
        )]
        if len(references["event_ids"]) > 100 or len(set(references["event_ids"])) != len(references["event_ids"]) or any(not _SCENARIO_ID.fullmatch(value) for value in identifiers):
            raise ValueError("The evidence references are invalid.")
        self.policy = ResponsePolicy(policy["policy_id"], tuple(allowed), policy["require_cooling_monitoring"], policy["max_evidence_age_minutes"])
        observation = self.results[0]["observation"]
        if not evidence_limitations(self.scenario, self.policy):
            expected = observe(self.scenario, self.state, self.policy.max_evidence_age_minutes)
            if (not isinstance(observation, dict) or set(observation) != set(expected) | {"read_at", "simulation_only"}
                    or observation.get("simulation_only") is not True
                    or any(type(observation.get(key)) is not type(value) or observation.get(key) != value for key, value in expected.items())
                    or not isinstance(observation.get("read_at"), str)
                    or datetime.fromisoformat(observation["read_at"].replace("Z", "+00:00")).tzinfo is None):
                raise ValueError("Observed context contradicts its declared synthetic state.")
        elif observation is not None:
            raise ValueError("Missing evidence cannot establish a healthy observation.")

    def _check_impact(self, data: dict[str, Any], action: str) -> None:
        if data["recommendation"] is not None:
            raise ValueError("Only the final simulation may select a response.")
        if data["status"] == "insufficient_evidence":
            if data["candidate"] is not None or data["human_approval_required"] is not True:
                raise ValueError("Insufficient evidence cannot produce impact predictions.")
            if not evidence_limitations(self.scenario, self.policy):
                raise ValueError("Impact omitted predictions despite complete context evidence.")
            return
        if data["status"] != "ok" or data["candidate"] is None:
            raise ValueError("A required impact prediction is unavailable.")
        candidate = data["candidate"]
        policy = self.results[1]["policy"]
        evidence = data["evidence"]
        if not evidence["finding_id"] or not evidence["mission_function_id"] or not evidence["event_ids"]:
            raise ValueError("Impact predictions require mission and threat evidence references.")
        if candidate["action"] != action or candidate["policy_eligible"] != (action in policy["allowed_actions"]):
            raise ValueError("The impact action or policy eligibility is inconsistent.")
        mission_safe = not policy["require_cooling_monitoring"] or (candidate["predicted_cooling_monitoring_available"] and all(candidate["checkpoint_cooling_available"]))
        if candidate["mission_safe"] != mission_safe:
            raise ValueError("The impact result violates the mission constraint.")
        if candidate["eligible"] != (candidate["policy_eligible"] and candidate["mission_safe"] and candidate["effective"]):
            raise ValueError("The impact eligibility factors are inconsistent.")
        approval = action != "continue_monitoring"
        if candidate["human_approval_required"] != approval or data["human_approval_required"] != approval:
            raise ValueError("The impact result has inconsistent approval requirements.")
        removed, remaining = candidate["predicted_removed_flow_ids"], candidate["predicted_remaining_flow_ids"]
        if len(removed + remaining) > 100 or len(set(removed + remaining)) != len(removed + remaining) or any(not _SCENARIO_ID.fullmatch(value) for value in removed + remaining):
            raise ValueError("The predicted flow sets are invalid.")
        if (action == "continue_monitoring" and removed) or (action == "isolate_workstation" and remaining):
            raise ValueError("The predicted connectivity contradicts the requested action.")
        if action == "block_external_destination":
            if not candidate["target_destination_ip"] or len(removed) > 1:
                raise ValueError("External blocking must have one declared destination and a scoped effect.")
        elif candidate["target_destination_ip"] is not None:
            raise ValueError("Only external blocking may select a destination.")
        if candidate != predict_impact(self.scenario, self.policy, action, self.state):
            raise ValueError("Impact contradicts the declared context, scope, or deterministic action effects.")

    def _check_simulation(self, data: dict[str, Any]) -> None:
        impacts = self.results[2:]
        if all(impact["status"] == "insufficient_evidence" for impact in impacts):
            if data["status"] != "insufficient_evidence" or data["candidates"] or data["recommendation"] is not None or data["human_approval_required"] is not True:
                raise ValueError("Insufficient evidence cannot produce a response recommendation.")
            return
        if any(impact["status"] != "ok" for impact in impacts):
            raise ValueError("Planning stages disagree about evidence sufficiency.")
        candidates = [impact["candidate"] for impact in impacts]
        if data["candidates"] != candidates:
            raise ValueError("Simulation candidates disagree with the validated impact predictions.")
        flow_sets = [set(candidate["predicted_removed_flow_ids"] + candidate["predicted_remaining_flow_ids"]) for candidate in candidates]
        if any(flows != flow_sets[0] for flows in flow_sets[1:]):
            raise ValueError("Candidate predictions refer to different workstation connectivity.")
        selected = next((candidate for candidate in candidates if candidate["eligible"]), None)
        expected_action = selected["action"] if selected else None
        expected_status = "ok" if selected else "no_safe_action"
        expected_approval = selected["human_approval_required"] if selected else True
        if data["status"] != expected_status or data["recommendation"] != expected_action or data["human_approval_required"] != expected_approval:
            raise ValueError("The simulation did not select the least disruptive eligible response with required approval.")

    def trace_summary(self) -> dict[str, Any]:
        simulation = self.simulation
        return {
            "kind": "response_planning", "scenario_id": self.scenario_id,
            "complete": self.complete, "status": self.failure_status or (simulation["status"] if simulation else "workflow_incomplete"),
            "required_steps": len(self.calls), "completed_steps": len(self.results),
            "source_revision": self.results[0]["source_revision"] if self.results else None,
            "recommendation": simulation["recommendation"] if simulation else None,
            "human_approval_required": simulation["human_approval_required"] if simulation else True,
            "automatic_action_taken": False,
            "limitations": [self.limitation] if self.limitation else [],
        }


def check_planning_trace(tool_calls: Sequence[Mapping[str, Any]]) -> PlanningWorkflow | None:
    planning = [call for call in tool_calls if call["name"] in PLANNING_TOOLS]
    if not planning:
        return None
    scenario_id = planning[0]["arguments"].get("scenario_id")
    try:
        workflow = PlanningWorkflow(scenario_id)
    except ValueError:
        workflow = PlanningWorkflow("invalid-scenario")
        workflow.stop("invalid_evidence", "Planning requires one valid scenario identifier.")
        return workflow
    for call in planning:
        if not workflow.accept(call["name"], call["arguments"], call["result"]):
            break
    if not workflow.complete and workflow.failure_status is None:
        workflow.stop("workflow_incomplete", "The full planning chain was not completed. Use --scenario to run all required checks.")
    return workflow
