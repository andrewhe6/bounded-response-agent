"""Action-bound operator authority and isolated synthetic controls."""
from __future__ import annotations

from collections import deque
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Callable, Literal, Mapping, TypedDict
from uuid import uuid4
import re
import time

from bounded_response.model_output import planning_decision_fields
from bounded_response.planning import ResponsePlanner, evidence_limitations, load_scenarios
from bounded_response.scenario_source import FileScenarioSource, ScenarioSource
from bounded_response.control_backend import ControlBackend, SyntheticControlBackend
from bounded_response.simulation import baseline, validate_state, observe, apply_step, provider_available, json_record
from bounded_response.workflow import check_planning_trace
from bounded_response.catalog import fault_allowed

APPROVAL_SECONDS = 300
MAX_RECORDS = 100
SAMPLE_INTERVAL = 2.0
SAMPLE_COUNT = 3
FAULTS = ("none", "delayed_mission_failure", "backup_failure", "rollback_failure")
_ID = re.compile(r"[a-f0-9]{32}\Z")


class ResponseResult(TypedDict):
    status: str
    simulation_only: Literal[True]
    action_id: str
    action_taken: bool
    approval: dict[str, Any] | None
    execution: dict[str, Any] | None
    state: dict[str, Any]
    limitations: list[str]


class ApprovalResult(TypedDict):
    status: str
    approval: dict[str, Any] | None
    simulation_only: Literal[True]
    action_taken: Literal[False]
    limitations: list[str]


class AuditResult(TypedDict):
    status: str
    simulation_only: Literal[True]
    approval_id: str
    records: list[dict[str, Any]]
    returned: int
    total_available: int
    truncated: bool
    history_truncated: bool
    next_sequence: int
    limitations: list[str]


@dataclass(frozen=True)
class Approval:
    approval_id: str
    job_id: str
    source_revision: str
    policy_id: str
    asset_id: str
    snapshot_version: int
    state_revision: int
    flow_id: str | None
    destination_ip: str | None
    before_flows: tuple[tuple[str, bool], ...]
    created_at: datetime
    expires_at: datetime
    scenario_id: str
    action: str
    scope: dict[str, Any]
    steps: tuple[str, ...]
    before_state: dict[str, Any]
    fault: str = "none"
    purpose: str = "containment"
    original_action_id: str | None = None
    status: str = "pending"
    approved_at: datetime | None = None
    limitation: str | None = None


class ResponseControls:
    """One local simulation. Only the guarded dashboard may register/decide proposals.

    Authority checks and mutations share a lock. MCP lookup IDs cannot assert
    approval, select targets, inject faults, or access external controls.
    """
    def __init__(self, source: Callable[[], Path] | ScenarioSource, *, clock: Callable[[], datetime] | None = None,
                 monotonic: Callable[[], float] | None = None, backend: ControlBackend | None = None) -> None:
        self.source = source
        self.backend = backend if backend is not None else SyntheticControlBackend()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.timer = monotonic or ((lambda: self.clock().timestamp()) if clock else time.monotonic)
        self.lock = RLock()
        self.revision = 0
        self.scenario = None
        self.source_revision = None
        self.control_state = None
        self.approvals: dict[str, Approval] = {}
        self.proposals: dict[str, Approval] = {}
        self.actions: dict[str, dict[str, Any]] = {}
        self.audit: deque[dict[str, Any]] = deque(maxlen=1000)
        self.sequence = 0

    @property
    def flows(self) -> dict[str, bool]:
        self._initialize()
        return self.control_state["flows"]

    @flows.setter
    def flows(self, value: dict[str, bool]) -> None:
        self._initialize()
        self.control_state["flows"] = value

    def _event(self, event: str, **details: Any) -> None:
        self.sequence += 1
        self.audit.append({"sequence": self.sequence, "event": event, "time": self.clock().isoformat(), **deepcopy(details)})

    def _evidence_source(self) -> ScenarioSource:
        return FileScenarioSource(self.source) if callable(self.source) else self.source

    def _source(self, scenario_id: str | None = None):
        policy, scenarios, revision = load_scenarios(self._evidence_source())
        selected = scenario_id or (self.scenario.scenario_id if self.scenario else "cooling-egress")
        scenario = next((row for row in scenarios if row.scenario_id == selected), None)
        if scenario is None or evidence_limitations(scenario, policy):
            raise ValueError("Sufficient scenario, identity and mission evidence is required.")
        if scenario.mission is None or scenario.finding is None or not policy.require_cooling_monitoring:
            raise ValueError("Execution requires explicit cooling constraints.")
        return policy, scenario, revision

    def _initialize(self) -> None:
        if self.scenario is None:
            _, self.scenario, self.source_revision = self._source()
            self.control_state = baseline(self.scenario)

    def modified(self) -> bool:
        return self.scenario is not None and self.control_state != baseline(self.scenario)

    def select_scenario(self, scenario_id: str) -> bool:
        """Trusted operator selection; never implicitly reset modified state."""
        with self.lock:
            if self.scenario and self.scenario.scenario_id != scenario_id and self.modified():
                return False
            _, scenarios, revision = load_scenarios(self._evidence_source())
            scenario = next((row for row in scenarios if row.scenario_id == scenario_id), None)
            if scenario is None:
                return False
            if self.scenario is None or self.scenario.scenario_id != scenario_id:
                self.scenario, self.source_revision = scenario, revision
                self.control_state = baseline(scenario)
            return True

    def snapshot(self, scenario: Any, revision: str):
        with self.lock:
            if self.scenario and self.scenario.scenario_id == scenario.scenario_id:
                if revision != self.source_revision:
                    raise ValueError("Source changed; Reset required")
                return self.revision, self._observed_controls()
            return self.revision, baseline(scenario)

    def planner(self) -> ResponsePlanner:
        return ResponsePlanner(self._evidence_source(), self.snapshot, clock=self.clock)

    def _observed_controls(self):
        state = validate_state(self.scenario, self.control_state)
        # Fixed action-bound faults are observations at elapsed time. Reads never
        # advance time or modify control state.
        for record in self.actions.values():
            if (record["scenario_id"] == self.scenario.scenario_id and record["status"] in {
                    "applied", "monitoring", "checkpoint_verified", "verified", "verification_failed", "rollback_failed"}
                    and record["state_revision_after"] == self.revision and record["fault"] != "none"
                    and self.timer() - record["checkpoint_started"] >= SAMPLE_INTERVAL):
                if record["fault"] in {"delayed_mission_failure", "rollback_failure"} or (
                        record["fault"] == "backup_failure" and state["active_provider"] != baseline(self.scenario)["active_provider"]):
                    state["provider_health"][state["active_provider"]] = False
        return state

    def _observe(self) -> dict[str, Any]:
        self._initialize()
        policy, _, revision = self._source()
        if revision != self.source_revision:
            raise ValueError("Source changed; Reset required")
        state = self._observed_controls()
        observed = observe(self.scenario, state, policy.max_evidence_age_minutes)
        if not state["provider_health"].get(state["active_provider"], False):
            observed["cooling_monitoring_available"] = False
        return {"simulation_only": True, "scenario_id": self.scenario.scenario_id, "asset_id": self.scenario.asset_id,
            "source_revision": self.source_revision, "revision": self.revision,
            "observed_at": self.clock().isoformat(), **observed}

    def state(self) -> dict[str, Any]:
        with self.lock:
            try:
                return {"status": "ready", **self._observe(), "modified": self.modified()}
            except (OSError, ValueError, UnicodeError, RecursionError):
                return {"status": "unavailable", "simulation_only": True, "revision": self.revision,
                    "scenario_id": self.scenario.scenario_id if self.scenario else None,
                    "modified": self.modified(), "cooling_monitoring_available": None, "threat_contained": None}

    def _binding_error(self, approval: Approval, *, recovery: bool = False, observe_only: bool = False) -> str | None:
        if not observe_only and self.clock() >= approval.expires_at:
            return "The five-minute approval has expired."
        try:
            policy, scenario, revision = self._source(approval.scenario_id)
            if revision != approval.source_revision or revision != self.source_revision:
                return "Policy or evidence changed; review a fresh proposal."
            if not self.scenario or scenario.scenario_id != self.scenario.scenario_id or policy.policy_id != approval.policy_id:
                return "The approval scope does not match the active simulation."
            if not recovery:
                if self.revision != approval.state_revision or self.control_state != approval.before_state:
                    return "Simulation state changed after the proposal."
                if approval.purpose == "undo":
                    original = self.actions.get(approval.original_action_id)
                    if not original or original["status"] != "verified" or self.control_state != original["expected_state"]:
                        return "The verified action is no longer eligible for undo."
                else:
                    simulation = self.planner().simulate_response(approval.scenario_id)
                    if simulation["status"] != "ok" or simulation["recommendation"] != approval.action:
                        return "The proposed action is no longer effective, permitted, and mission-safe."
                if self._observe()["cooling_monitoring_available"] is not True:
                    return "Required cooling monitoring is unavailable."
        except (OSError, ValueError, UnicodeError, RecursionError):
            return "Current policy or evidence is invalid or unavailable."
        return None

    def revoke_pending(self) -> None:
        with self.lock:
            for key, approval in list(self.approvals.items()):
                if approval.status in {"pending", "approved"}:
                    self.approvals[key] = replace(approval, status="revoked", limitation="A new run or reset invalidated the proposal.")
                    self._event("approval_revoked", approval_id=key)
            self.proposals.clear()

    def _store_proposal(self, approval: Approval) -> str | None:
        # Keep current execution/recovery/undo records. Retire only historical
        # authority when capacity is needed, so repeated Reset demos cannot
        # permanently exhaust a session. Old IDs then fail closed as unknown.
        protected = {key for key, record in self.actions.items()
            if record.get("state_revision_after") == self.revision}
        protected.update(item.original_action_id for item in self.approvals.values()
            if item.status in {"pending", "approved"} and item.original_action_id)
        def count() -> int:
            return len(set(self.approvals) | {item.approval_id for item in self.proposals.values()})

        for key, item in list(self.approvals.items()):
            if count() < MAX_RECORDS:
                break
            related = {key, *(row.approval_id for row in self.approvals.values() if row.original_action_id == key)}
            if (key in self.approvals and not related & protected
                    and all(self.approvals[row].status not in {"pending", "approved"} for row in related)):
                for retired in related:
                    self.approvals.pop(retired)
                    self.actions.pop(retired, None)
                    self._event("historical_authority_retired", approval_id=retired)
        if count() >= MAX_RECORDS:
            return None  # Never evict active authority or recovery evidence.
        proposal_id = uuid4().hex
        self.proposals[proposal_id] = approval
        return proposal_id

    def register_proposal(self, trace: Mapping[str, Any], job_id: str, fault: str = "none") -> str | None:
        """Trusted controller seam, deliberately absent from MCP and HTTP inputs."""
        with self.lock:
            if not isinstance(trace, Mapping) or not isinstance(job_id, str) or not re.fullmatch(r"[a-f0-9]{8}", job_id) or fault not in FAULTS:
                return None
            model = trace.get("model_response") or {}
            if (not isinstance(model, Mapping) or trace.get("execution_mode") != "live" or trace.get("status") != "completed"
                    or model.get("status") != "accepted" or model.get("proposal_verified") is not True):
                return None
            try:
                workflow = check_planning_trace(trace["tool_calls"])
                if workflow is None or not workflow.complete:
                    return None
                simulation = workflow.simulation
                if not fault_allowed(workflow.scenario_id, fault):
                    return None
                if simulation["status"] != "ok" or not simulation["human_approval_required"]:
                    return None
                expected = planning_decision_fields(simulation)
                proposal = model.get("proposal")
                if not isinstance(proposal, Mapping) or set(proposal) != set(expected) or any(
                        type(proposal[key]) is not type(value) or proposal[key] != value for key, value in expected.items()):
                    return None
                if not self.select_scenario(workflow.scenario_id) or simulation != self.planner().simulate_response(workflow.scenario_id):
                    return None
                policy, scenario, revision = self._source()
                candidate = next(row for row in simulation["candidates"] if row["action"] == simulation["recommendation"])
                now, scope = self.clock(), deepcopy(candidate["scope"])
                approval = Approval(uuid4().hex, job_id, revision, policy.policy_id, scenario.asset_id,
                    scenario.snapshot_version, self.revision,
                    scope["flow_ids"][0] if len(scope["flow_ids"]) == 1 else None, candidate["target_destination_ip"],
                    tuple(sorted(self.flows.items())), now, now + timedelta(seconds=APPROVAL_SECONDS),
                    scenario.scenario_id, candidate["action"], scope, tuple(candidate["steps"]), deepcopy(self.control_state), fault)
                if self._binding_error(approval):
                    return None
                self.revoke_pending()
                return self._store_proposal(approval)
            except (KeyError, TypeError, OSError, ValueError, UnicodeError, RecursionError):
                return None

    def request_approval(self, proposal_id: str) -> dict[str, Any]:
        with self.lock:
            proposal = self.proposals.get(proposal_id) if isinstance(proposal_id, str) and _ID.fullmatch(proposal_id) else None
            if proposal is None:
                return {"status": "denied", "approval": None, "simulation_only": True, "action_taken": False,
                    "limitations": ["A server-registered validated proposal and local operator are required."]}
            if proposal.approval_id not in self.approvals:
                if self._binding_error(proposal):
                    return {"status": "denied", "approval": None, "simulation_only": True, "action_taken": False,
                        "limitations": ["Proposal expired or its preconditions changed."]}
                self.approvals[proposal.approval_id] = proposal
                self._event("approval_requested", approval_id=proposal.approval_id, scope=self.view(proposal.approval_id))
            view = self.view(proposal.approval_id)
            return {"status": view["status"], "approval": view, "simulation_only": True, "action_taken": False, "limitations": []}

    def prepare(self, trace: Mapping[str, Any], job_id: str) -> dict[str, Any] | None:
        """Compatibility helper for trusted test controllers; not an approval grant."""
        proposal = self.register_proposal(trace, job_id)
        return self.request_approval(proposal)["approval"] if proposal else None

    def register_undo(self, action_id: str, job_id: str) -> str | None:
        with self.lock:
            record, original = self.actions.get(action_id), self.approvals.get(action_id)
            if (not record or not original or record["status"] != "verified" or not isinstance(job_id, str)
                    or not re.fullmatch(r"[a-f0-9]{8}", job_id) or self.revision != record["state_revision_after"]
                    or self.control_state != record["expected_state"]):
                return None
            now = self.clock()
            approval = replace(original, approval_id=uuid4().hex, job_id=job_id, created_at=now,
                expires_at=now + timedelta(seconds=APPROVAL_SECONDS), state_revision=self.revision,
                before_state=deepcopy(self.control_state), before_flows=tuple(sorted(self.flows.items())),
                purpose="undo", original_action_id=action_id, action="rollback_action", steps=("rollback_action",),
                status="pending", approved_at=None, limitation=None)
            if self._binding_error(approval):
                return None
            self.revoke_pending()
            return self._store_proposal(approval)

    def view(self, approval_id: str | None) -> dict[str, Any] | None:
        with self.lock:
            approval = self.approvals.get(approval_id) if isinstance(approval_id, str) else None
            if approval is None:
                return None
            if approval.status in {"pending", "approved"}:
                error = self._binding_error(approval)
                if error:
                    approval = replace(approval, status="expired" if self.clock() >= approval.expires_at else "invalidated", limitation=error)
                    self.approvals[approval_id] = approval
                    self._event("approval_invalidated", approval_id=approval_id, reason=error)
            result = json_record(approval)
            result.update(operator="local-dashboard-operator" if approval.approved_at or approval.status == "rejected" else None,
                before_flows=dict(approval.before_flows), rollback_authorized=approval.purpose == "containment",
                simulation_only=True, monitoring={"samples": SAMPLE_COUNT, "interval_seconds": SAMPLE_INTERVAL})
            if approval.purpose == "undo":
                result["restore_state"] = deepcopy(self.actions[approval.original_action_id]["before_state"])
                result["warning"] = "Undo restores the recorded pre-action state, including previously contained threat access."
            return result

    def decide(self, approval_id: str, job_id: str, decision: str) -> dict[str, Any]:
        """Privileged local-dashboard seam. This method is never an MCP tool."""
        with self.lock:
            view = self.view(approval_id)
            approval = self.approvals.get(approval_id)
            if not view or view["status"] != "pending" or approval.job_id != job_id or not isinstance(decision, str) or decision not in {"approve", "reject"}:
                return {"status": "denied", "simulation_only": True, "action_taken": False,
                    "limitations": ["A current pending review for this exact run is required."]}
            now = self.clock()
            self.approvals[approval_id] = replace(approval, status="approved" if decision == "approve" else "rejected",
                approved_at=now if decision == "approve" else None,
                expires_at=now + timedelta(seconds=APPROVAL_SECONDS) if decision == "approve" else approval.expires_at)
            self._event("operator_decision", approval_id=approval_id, decision=decision, operator="local-dashboard-operator")
            return {"status": self.approvals[approval_id].status, "simulation_only": True, "action_taken": False,
                "approval": self.view(approval_id), "limitations": []}

    def _result(self, status: str, action_id: str, *, limitation: str | None = None, action_taken: bool = False) -> dict[str, Any]:
        return {"status": status, "simulation_only": True, "action_id": action_id, "action_taken": action_taken,
            "approval": self.view(action_id), "execution": deepcopy(self.actions.get(action_id)),
            "state": self.state(), "limitations": [limitation] if limitation else []}

    def _apply(self, flow_id: str) -> None:
        self.backend.apply(self.control_state, {"flow_ids": [flow_id]}, "block_network_flow")

    def execute(self, approval_id: str, tool: str) -> dict[str, Any]:
        with self.lock:
            approval = self.approvals.get(approval_id) if isinstance(approval_id, str) and _ID.fullmatch(approval_id) else None
            if not approval or not approval.approved_at or approval.purpose != "containment":
                return self._result("denied", "", limitation="Explicit scoped operator approval is required.")
            record = self.actions.get(approval_id)
            if record and tool in [row["tool"] for row in record["steps"]]:
                return self._result("already_executed", approval_id, limitation="No mutation was repeated.")
            index = len(record["steps"]) if record else 0
            if index >= len(approval.steps) or tool != approval.steps[index] or (record and record["status"] != "checkpoint_verified"):
                return self._result("denied", approval_id, limitation="Only the next approved step after its verified checkpoint may execute.")
            if not record and approval.status != "approved":
                return self._result("denied", approval_id, limitation="Approval is not usable.")
            error = self._binding_error(approval, recovery=bool(record))
            if record and (self.revision != record["state_revision_after"] or self.control_state != record["expected_state"]):
                error = "Simulation changed after the verified checkpoint."
            if record and self._observe()["cooling_monitoring_available"] is not True:
                error = "Mission health failed before the next step."
            if error:
                self._event("preconditions_rejected", approval_id=approval_id, reason=error)
                return self._result("denied", approval_id, limitation=error)
            before = deepcopy(self.control_state)
            if record is None:
                self.approvals[approval_id] = replace(approval, status="consumed")
                record = {"action_id": approval_id, "action": approval.action, "asset_id": approval.asset_id,
                    "scenario_id": approval.scenario_id, "source_revision": approval.source_revision,
                    "flow_id": approval.flow_id, "destination_ip": approval.destination_ip, "scope": deepcopy(approval.scope),
                    "before_state": before, "before_flows": dict(self.flows), "state_revision_before": self.revision,
                    "preconditions": {"policy": True, "approval": True, "evidence": True, "scope": True, "state": True},
                    "steps": [], "verification": None, "rollback": None, "fault": approval.fault, "simulation_only": True}
                self.actions[approval_id] = record
            record["status"] = "executing"
            record["expected_state"] = apply_step(before, approval.scope, tool)
            self._event("execution_started", approval_id=approval_id, tool=tool, preconditions=record["preconditions"])
            try:
                if tool == "block_network_flow":
                    for flow in approval.scope["flow_ids"]:
                        self._apply(flow)
                else:
                    self.backend.apply(self.control_state, deepcopy(approval.scope), tool)
                record["status"] = "applied"
            except Exception as error:
                record.update(status="execution_failed", error_type=type(error).__name__)
            changed = self.control_state != before
            if changed:
                self.revision += 1
            record.update(state_revision_after=self.revision, action_taken=changed,
                owned_after_state=deepcopy(self.control_state), checkpoint_started=self.timer(), samples=[], verification=None)
            record["steps"].append({"tool": tool, "before_state": before, "status": record["status"], "state_revision_after": self.revision})
            self._event("execution_finished", action_id=approval_id, tool=tool, status=record["status"], state=self.state())
            return self._result(record["status"], approval_id, action_taken=changed)

    def block(self, approval_id: str) -> dict[str, Any]:
        return self.execute(approval_id, "block_network_flow")

    def _verify(self, record: Mapping[str, Any]) -> dict[str, Any]:
        observed = self._observe()
        return {"security_contained": observed["threat_contained"] is True,
            "cooling_preserved": observed["cooling_monitoring_available"] is True,
            "scope_preserved": self.control_state == record["expected_state"], "state": observed}

    def verify(self, action_id: str) -> dict[str, Any]:
        with self.lock:
            record = self.actions.get(action_id) if isinstance(action_id, str) else None
            if record is None:
                return self._result("not_found", "", limitation="No simulated action exists.")
            if record["status"] not in {"applied", "monitoring", "checkpoint_verified", "verified", "verification_failed"}:
                return self._result("not_verifiable", action_id, limitation="This attempt cannot be verified.")
            approval = self.approvals[action_id]
            # A completed observation window remains readable after its execution
            # authority expires. This does not authorize another sample or mutation,
            # and current source/state/health still have to match.
            error = self._binding_error(approval, recovery=True, observe_only=record["status"] == "verified")
            if self.revision != record["state_revision_after"]:
                error = "Simulation state changed after execution."
            try:
                if error:
                    raise ValueError(error)
                verification = self._verify(record)
                final = len(record["steps"]) == len(approval.steps)
                good = all(verification[key] is True for key in ("cooling_preserved", "scope_preserved")) and (not final or verification["security_contained"] is True)
                if not good:
                    record["status"] = "verification_failed"
                elif record["status"] != "verification_failed":
                    samples = record["samples"]
                    now = self.timer()
                    if not samples or len(samples) < SAMPLE_COUNT and now - samples[-1]["monotonic"] >= SAMPLE_INTERVAL:
                        samples.append({"monotonic": now, "index": len(samples), **deepcopy(verification)})
                    record["status"] = ("verified" if final else "checkpoint_verified") if len(samples) == SAMPLE_COUNT else "monitoring"
                record["verification"] = {"status": "failed" if record["status"] == "verification_failed" else "passed" if len(record["samples"]) == SAMPLE_COUNT else "monitoring",
                    "final_checkpoint": final, "sample_count": len(record["samples"]), **verification}
            except Exception as caught:
                record["verification"] = {"status": "unavailable", "error_type": type(caught).__name__}
                record["status"] = "verification_failed"
            record["steps"][-1]["status"] = record["status"]
            record["steps"][-1]["samples"] = deepcopy(record["samples"])
            self._event("verification", action_id=action_id, result=record["verification"])
            return self._result(record["status"], action_id, limitation=error)

    def _restore(self, before: dict[str, Any]) -> None:
        self.backend.restore(self.control_state, deepcopy(before))

    def rollback(self, action_id: str, approval_id: str | None = None) -> dict[str, Any]:
        with self.lock:
            record = self.actions.get(action_id) if isinstance(action_id, str) else None
            original = self.approvals.get(action_id) if isinstance(action_id, str) else None
            if not record or not original or not original.approved_at:
                return self._result("denied", "", limitation="An operator-approved simulated attempt is required.")
            if record["status"] in {"rolled_back", "undone"}:
                return self._result("already_rolled_back", action_id)
            manual = approval_id is not None
            authority = self.approvals.get(approval_id) if manual and isinstance(approval_id, str) else original
            if manual:
                if (not authority or authority.purpose != "undo" or authority.original_action_id != action_id
                        or authority.status != "approved" or not authority.approved_at or record["status"] != "verified"):
                    return self._result("denied", action_id, limitation="A fresh matching manual undo approval is required.")
            elif record["status"] not in {"applied", "monitoring", "checkpoint_verified", "execution_failed", "verification_failed"}:
                return self._result("denied", action_id, limitation="Failure rollback does not authorize undo of a verified response.")
            error = self._binding_error(authority, recovery=not manual)
            if self.revision != record["state_revision_after"] or self.control_state != record["owned_after_state"]:
                error = "Another simulation change prevents safe restoration."
            if error:
                self._event("rollback_denied", action_id=action_id, reason=error)
                return self._result("rollback_denied", action_id, limitation=error)
            if manual:
                self.approvals[approval_id] = replace(authority, status="consumed")
            before = deepcopy(self.control_state)
            record["status"] = "restoring"
            restored_steps = []
            try:
                if record["fault"] == "rollback_failure":
                    raise ValueError("Fixed synthetic rollback failure")
                for step in reversed(record["steps"]):
                    target = deepcopy(step["before_state"])
                    if self.control_state["active_provider"] != target["active_provider"]:
                        policy, scenario, _ = self._source()
                        if not provider_available(scenario, self.control_state, target["active_provider"], policy.max_evidence_age_minutes):
                            raise ValueError("Primary monitoring unavailable; provider restoration stopped")
                    self._restore(target)
                    if self.control_state != target or self._observe()["cooling_monitoring_available"] is not True:
                        raise ValueError("Intermediate restoration failed verification")
                    restored_steps.append(step["tool"])
                restored = self.control_state == record["before_state"] and self._observe()["cooling_monitoring_available"] is True
                record["status"] = ("undone" if manual else "rolled_back") if restored else "rollback_failed"
                record["rollback"] = {"restoration_verified": restored, "steps_restored": restored_steps, "manual": manual, "approval_id": approval_id}
            except Exception as caught:
                record["status"] = "rollback_failed"
                record["rollback"] = {"restoration_verified": False, "steps_restored": restored_steps, "manual": manual,
                    "approval_id": approval_id, "error_type": type(caught).__name__}
            if self.control_state != before:
                self.revision += 1
            record["rollback"]["state_revision_after"] = self.revision
            self._event("rollback", action_id=action_id, approval_id=approval_id or action_id, result=record["rollback"])
            return self._result(record["status"], action_id, action_taken=self.control_state != before)

    def reset(self) -> dict[str, Any]:
        with self.lock:
            selected = self.scenario.scenario_id if self.scenario else "cooling-egress"
            self.revoke_pending()
            self.revision += 1
            try:
                _, scenarios, revision = load_scenarios(self._evidence_source())
                scenario = next(row for row in scenarios if row.scenario_id == selected)
                self.scenario, self.source_revision, self.control_state = scenario, revision, baseline(scenario)
            except (OSError, ValueError, UnicodeError, RecursionError, StopIteration):
                # Keep the selected identity, but mark its source/state unavailable.
                # Never replace an unavailable selected scenario with another case.
                self.control_state = None
            state = self.state()
            self._event("simulation_reset", state=state)
            return state

    def evidence(self, approval_id: str) -> dict[str, Any]:
        with self.lock:
            approval = self.approvals.get(approval_id)
            action_id = approval.original_action_id if approval and approval.purpose == "undo" else approval_id
            return {"approval": self.view(approval_id), "execution": deepcopy(self.actions.get(action_id)),
                "audit": [deepcopy(row) for row in self.audit if row.get("approval_id") == approval_id or row.get("action_id") == action_id],
                "state": self.state(), "simulation_only": True}

    def audit_page(self, approval_id: str, after_sequence: int = 0, limit: int = 50) -> dict[str, Any]:
        with self.lock:
            empty = {"simulation_only": True, "approval_id": "", "records": [], "returned": 0,
                "total_available": 0, "truncated": False, "history_truncated": False, "next_sequence": 0}
            if (not isinstance(approval_id, str) or not _ID.fullmatch(approval_id) or type(after_sequence) is not int
                    or not 0 <= after_sequence <= 2**53 - 1 or type(limit) is not int or not 1 <= limit <= 100):
                return {**empty, "status": "invalid_argument", "limitations": ["Use bounded identifiers and pagination."]}
            if approval_id not in self.approvals:
                return {**empty, "status": "not_found", "approval_id": approval_id, "limitations": ["No approval record exists."]}
            from bounded_response.trace import sanitize_trace_value
            rows = [row for row in self.evidence(approval_id)["audit"] if row["sequence"] > after_sequence]
            page = rows[:limit]
            return sanitize_trace_value({"status": "ok", "simulation_only": True, "approval_id": approval_id, "records": page,
                "returned": len(page), "total_available": len(rows), "truncated": len(page) < len(rows),
                "history_truncated": bool(self.audit and self.audit[0]["sequence"] > 1),
                "next_sequence": page[-1]["sequence"] if page else after_sequence, "limitations": []})
