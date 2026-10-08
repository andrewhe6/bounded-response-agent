"""Local operator authority and isolated synthetic state; never real controls."""

from __future__ import annotations

from collections import deque
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Callable, Mapping
from uuid import uuid4
import re

from bounded_response.model_output import planning_decision_fields
from bounded_response.planning import ResponsePlanner, ResponsePolicy, Scenario, evidence_limitations, load_scenarios
from bounded_response.workflow import check_planning_trace


SCENARIO_ID = "cooling-egress"
ACTION = "block_external_destination"
APPROVAL_SECONDS = 300
MAX_RECORDS = 100
_ID = re.compile(r"[a-f0-9]{32}\Z")


@dataclass(frozen=True)
class Approval:
    approval_id: str
    job_id: str
    source_revision: str
    policy_id: str
    asset_id: str
    snapshot_version: int
    state_revision: int
    flow_id: str
    destination_ip: str
    before_flows: tuple[tuple[str, bool], ...]
    created_at: datetime
    expires_at: datetime
    status: str = "pending"
    approved_at: datetime | None = None
    limitation: str | None = None


class ResponseControls:
    """One process-local simulated workstation and an operator-only decision seam.

    Only the authenticated dashboard calls decide(). MCP can consume existing
    approvals, observe their effects, and perform the explicitly approved rollback.
    Every state mutation is atomic under the same lock. No command/network/control
    interface exists here. Approval and action identifiers are lookup IDs, not a
    model-supplied assertion of authority.
    """

    def __init__(self, source: Callable[[], Path], *, clock: Callable[[], datetime] | None = None) -> None:
        self.source = source
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.lock = RLock()
        self.revision = 0
        self.scenario: Scenario | None = None
        self.source_revision: str | None = None
        self.flows: dict[str, bool] = {}
        self.approvals: dict[str, Approval] = {}
        self.actions: dict[str, dict[str, Any]] = {}
        self.audit: deque[dict[str, Any]] = deque(maxlen=1000)

    def _event(self, event: str, **details: Any) -> None:
        self.audit.append({"event": event, "time": self.clock().isoformat(), **deepcopy(details)})

    def _source(self) -> tuple[ResponsePolicy, Scenario, str]:
        policy, scenarios, revision = load_scenarios(self.source())
        scenario = next((item for item in scenarios if item.scenario_id == SCENARIO_ID), None)
        if scenario is None or evidence_limitations(scenario, policy):
            raise ValueError("Sufficient Preserve Cooling evidence is required.")
        if scenario.finding is None or scenario.mission is None or not policy.require_cooling_monitoring:
            raise ValueError("This execution milestone requires explicit cooling constraints.")
        return policy, scenario, revision

    def _initialize(self) -> None:
        if self.scenario is None:
            _, self.scenario, self.source_revision = self._source()
            self.flows = {flow.flow_id: flow.active for flow in self.scenario.flows}

    def _observe(self) -> dict[str, Any]:
        self._initialize()
        assert self.scenario is not None and self.scenario.mission is not None and self.scenario.finding is not None
        if (set(self.flows) != {flow.flow_id for flow in self.scenario.flows}
                or any(type(value) is not bool for value in self.flows.values())):
            raise ValueError("Simulation flow state is incomplete or invalid.")
        mission, finding = self.scenario.mission, self.scenario.finding
        return {"simulation_only": True, "scenario_id": SCENARIO_ID, "asset_id": self.scenario.asset_id,
            "source_revision": self.source_revision, "revision": self.revision,
            "active_flow_ids": sorted(key for key, active in self.flows.items() if active),
            "blocked_flow_ids": sorted(key for key, active in self.flows.items() if not active),
            "cooling_monitoring_available": mission.cooling_monitoring_available and all(self.flows.get(key) is True for key in mission.depends_on_flow_ids),
            "threat_contained": not finding.active_threat or not any(self.flows.get(key) is True for key in finding.threat_flow_ids),
            "observed_at": self.clock().isoformat()}

    def state(self) -> dict[str, Any]:
        with self.lock:
            try:
                state = self._observe()
                _, _, current_revision = self._source()
                return {"status": "ready" if current_revision == self.source_revision else "stale", **state}
            except (OSError, ValueError, UnicodeError, RecursionError):
                return {"status": "unavailable", "simulation_only": True, "revision": self.revision,
                        "cooling_monitoring_available": None, "threat_contained": None}

    def _binding_error(self, approval: Approval, *, recovery: bool = False) -> str | None:
        if self.clock() >= approval.expires_at:
            return "The five-minute approval has expired."
        try:
            policy, scenario, revision = self._source()
            if revision != approval.source_revision or revision != self.source_revision:
                return "Policy or evidence changed; review a fresh proposal."
            if policy.policy_id != approval.policy_id or scenario.asset_id != approval.asset_id:
                return "The approval scope does not match current evidence."
            if not recovery:
                simulation = ResponsePlanner(self.source()).simulate_response(SCENARIO_ID)
                if (simulation["status"] != "ok" or simulation["recommendation"] != ACTION
                        or simulation["source_revision"] != approval.source_revision):
                    return "The proposed action is no longer effective, permitted, and mission-safe."
                if self.revision != approval.state_revision:
                    return "Simulation state changed after the proposal."
                if self.flows != dict(approval.before_flows):
                    return "Simulation flows changed after the proposal."
                if not self.flows.get(approval.flow_id):
                    return "The approved external flow is not active."
                if self._observe()["cooling_monitoring_available"] is not True:
                    return "Required cooling monitoring is unavailable."
        except (OSError, ValueError, UnicodeError, RecursionError):
            return "Current policy or evidence is invalid or unavailable."
        return None

    def revoke_pending(self) -> None:
        with self.lock:
            for key, approval in list(self.approvals.items()):
                if approval.status in {"pending", "approved"} and key not in self.actions:
                    self.approvals[key] = replace(approval, status="revoked", limitation="A new run or reset invalidated the proposal.")
                    self._event("approval_revoked", approval_id=key)

    def prepare(self, trace: Mapping[str, Any], job_id: str) -> dict[str, Any] | None:
        """Accept only the controller's fully checked live response, never HTTP/model approval arguments."""
        with self.lock:
            if not isinstance(trace, Mapping) or not isinstance(job_id, str) or not re.fullmatch(r"[a-f0-9]{8}", job_id):
                return None
            model = trace.get("model_response") or {}
            if (not isinstance(model, Mapping) or trace.get("execution_mode") != "live" or trace.get("status") != "completed"
                    or model.get("status") != "accepted" or model.get("proposal_verified") is not True):
                return None
            try:
                workflow = check_planning_trace(trace["tool_calls"])
                if workflow is None or not workflow.complete or workflow.scenario_id != SCENARIO_ID:
                    return None
                simulation = workflow.simulation
                if simulation is None or simulation["status"] != "ok" or simulation["recommendation"] != ACTION:
                    return None
                expected = planning_decision_fields(simulation)
                proposal = model.get("proposal")
                if not isinstance(proposal, Mapping) or set(proposal) != set(expected):
                    return None
                if any(type(proposal[key]) is not type(value) or proposal[key] != value for key, value in expected.items()):
                    return None
                self._initialize()
                policy, scenario, source_revision = self._source()
                if simulation != ResponsePlanner(self.source()).simulate_response(SCENARIO_ID):
                    return None
                assert scenario.finding is not None and scenario.mission is not None
                flow = scenario.finding.suspicious_external_flow_id
                if flow in scenario.mission.depends_on_flow_ids:
                    return None
                now = self.clock()
                approval = Approval(approval_id=uuid4().hex, job_id=job_id, source_revision=source_revision,
                    policy_id=policy.policy_id, asset_id=scenario.asset_id, snapshot_version=scenario.snapshot_version,
                    state_revision=self.revision, flow_id=flow, destination_ip=scenario.finding.suspicious_destination_ip,
                    before_flows=tuple(sorted(self.flows.items())), created_at=now,
                    expires_at=now + timedelta(seconds=APPROVAL_SECONDS))
                if self._binding_error(approval):
                    return None
            except (KeyError, TypeError, OSError, ValueError, UnicodeError, RecursionError):
                return None
            self.revoke_pending()
            if len(self.approvals) >= MAX_RECORDS:
                oldest = next(iter(self.approvals))
                self.approvals.pop(oldest)
                self.actions.pop(oldest, None)
            self.approvals[approval.approval_id] = approval
            self._event("approval_requested", approval_id=approval.approval_id, scope=self.view(approval.approval_id))
            return self.view(approval.approval_id)

    def view(self, approval_id: str | None) -> dict[str, Any] | None:
        with self.lock:
            approval = self.approvals.get(approval_id) if isinstance(approval_id, str) else None
            if approval is None:
                return None
            if approval.status in {"pending", "approved"} and approval_id not in self.actions:
                error = self._binding_error(approval)
                if error:
                    approval = replace(approval, status="expired" if self.clock() >= approval.expires_at else "invalidated", limitation=error)
                    self.approvals[approval.approval_id] = approval
                    self._event("approval_invalidated", approval_id=approval.approval_id, reason=error)
            return {"approval_id": approval.approval_id, "job_id": approval.job_id, "status": approval.status,
                "scenario_id": SCENARIO_ID, "action": ACTION, "asset_id": approval.asset_id,
                "flow_id": approval.flow_id, "destination_ip": approval.destination_ip,
                "before_flows": dict(approval.before_flows),
                "source_revision": approval.source_revision, "snapshot_version": approval.snapshot_version,
                "state_revision": approval.state_revision, "policy_id": approval.policy_id,
                "expires_at": approval.expires_at.isoformat(), "approved_at": approval.approved_at.isoformat() if approval.approved_at else None,
                "operator": "local-dashboard-operator" if approval.approved_at or approval.status == "rejected" else None,
                "rollback_authorized": True, "simulation_only": True, "limitation": approval.limitation}

    def decide(self, approval_id: str, job_id: str, decision: str) -> dict[str, Any]:
        """Privileged local-dashboard seam; deliberately not registered as an MCP tool."""
        with self.lock:
            approval = self.approvals.get(approval_id) if isinstance(approval_id, str) else None
            view = self.view(approval_id)
            if (approval is None or view is None or view["status"] != "pending"
                    or approval.job_id != job_id or not isinstance(decision, str) or decision not in {"approve", "reject"}):
                return {"status": "denied", "simulation_only": True, "action_taken": False,
                        "limitations": ["A current, unconsumed approval for this exact dashboard run is required."]}
            now = self.clock()
            updated = replace(approval, status="approved" if decision == "approve" else "rejected",
                approved_at=now if decision == "approve" else None,
                expires_at=now + timedelta(seconds=APPROVAL_SECONDS) if decision == "approve" else approval.expires_at)
            self.approvals[approval_id] = updated
            self._event("operator_decision", approval_id=approval_id, decision=decision, operator="local-dashboard-operator")
            return {"status": updated.status, "simulation_only": True, "action_taken": False,
                    "approval": self.view(approval_id), "limitations": []}

    def _result(self, status: str, action_id: str, *, limitation: str | None = None, action_taken: bool = False) -> dict[str, Any]:
        record = self.actions.get(action_id)
        return {"status": status, "simulation_only": True, "action_id": action_id, "action_taken": action_taken,
            "approval": self.view(action_id), "execution": deepcopy(record) if record else None,
            "state": self.state(), "limitations": [limitation] if limitation else []}

    def _apply(self, flow_id: str) -> None:
        self.flows[flow_id] = False

    def block(self, approval_id: str) -> dict[str, Any]:
        with self.lock:
            if not isinstance(approval_id, str) or not _ID.fullmatch(approval_id):
                return self._result("denied", "", limitation="Use a bounded approval identifier.")
            approval = self.approvals.get(approval_id)
            if approval_id in self.actions:
                return self._result("already_executed", approval_id, limitation="This approval is single-use; no action was repeated.")
            if approval is None or approval.status != "approved" or approval.approved_at is None:
                return self._result("denied", approval_id, limitation="Explicit operator approval is required.")
            error = self._binding_error(approval)
            if error:
                self.approvals[approval_id] = replace(approval, status="invalidated", limitation=error)
                self._event("preconditions_rejected", approval_id=approval_id, reason=error)
                return self._result("denied", approval_id, limitation=error)
            before = dict(self.flows)
            self.approvals[approval_id] = replace(approval, status="consumed")
            record = {"action_id": approval_id, "action": ACTION, "asset_id": approval.asset_id,
                "destination_ip": approval.destination_ip, "flow_id": approval.flow_id,
                "source_revision": approval.source_revision, "before_flows": before,
                "status": "executing", "state_revision_before": self.revision,
                "preconditions": {"policy": True, "approval": True, "evidence": True, "scope": True, "state": True},
                "verification": None, "rollback": None, "simulation_only": True}
            self.actions[approval_id] = record
            self._event("execution_started", approval_id=approval_id, actor="simulated-network-executor", preconditions=record["preconditions"])
            try:
                self._apply(approval.flow_id)
                record["status"] = "applied"
            except Exception as error:
                record["status"] = "execution_failed"
                record["error_type"] = type(error).__name__
            changed = self.flows != before
            if changed:
                self.revision += 1
            record["state_revision_after"] = self.revision
            record["action_taken"] = changed
            self._event("execution_finished", action_id=approval_id, status=record["status"], state=self.state())
            return self._result(record["status"], approval_id, action_taken=changed)

    def _verify(self, record: Mapping[str, Any]) -> dict[str, Any]:
        observed = self._observe()
        expected = dict(record["before_flows"])
        expected[record["flow_id"]] = False
        return {"security_contained": observed["threat_contained"] is True,
                "cooling_preserved": observed["cooling_monitoring_available"] is True,
                "scope_preserved": self.flows == expected, "state": observed}

    def verify(self, action_id: str) -> dict[str, Any]:
        with self.lock:
            record = self.actions.get(action_id) if isinstance(action_id, str) else None
            if record is None:
                return self._result("not_found", "", limitation="No simulated action with that identifier exists.")
            if record["status"] not in {"applied", "verified", "verification_failed"}:
                return self._result("not_verifiable", action_id, limitation="The action is not an applied containment change.")
            approval = self.approvals.get(action_id)
            error = self._binding_error(approval, recovery=True) if approval else "Approval record unavailable."
            if self.revision != record["state_revision_after"]:
                error = "Simulation state changed after execution."
            try:
                if error:
                    raise ValueError(error)
                verification = self._verify(record)
                good = all(verification[key] is True for key in ("security_contained", "cooling_preserved", "scope_preserved"))
                record["verification"] = {"status": "passed" if good else "failed", **verification}
                record["status"] = "verified" if good else "verification_failed"
            except Exception as caught:
                record["verification"] = {"status": "unavailable", "error_type": type(caught).__name__}
                record["status"] = "verification_failed"
            self._event("verification", action_id=action_id, actor="simulation-verifier", result=record["verification"])
            return self._result(record["status"], action_id, limitation=error)

    def _restore(self, before: Mapping[str, bool]) -> None:
        self.flows = dict(before)

    def rollback(self, action_id: str) -> dict[str, Any]:
        with self.lock:
            record = self.actions.get(action_id) if isinstance(action_id, str) else None
            approval = self.approvals.get(action_id) if isinstance(action_id, str) else None
            if record is None or approval is None or approval.approved_at is None:
                return self._result("denied", "", limitation="An operator-approved simulated attempt is required for rollback.")
            if record["status"] == "rolled_back":
                return self._result("already_rolled_back", action_id)
            if record["status"] not in {"applied", "execution_failed", "verification_failed"}:
                return self._result("denied", action_id, limitation="Rollback is limited to an unfinished or failed approved attempt.")
            error = self._binding_error(approval, recovery=True)
            if self.revision != record["state_revision_after"]:
                error = "Another simulation change prevents safe restoration."
            if error:
                self._event("rollback_denied", action_id=action_id, reason=error)
                return self._result("rollback_denied", action_id, limitation=error)
            before_rollback = dict(self.flows)
            try:
                self._restore(record["before_flows"])
                restored = self.flows == record["before_flows"] and self._observe()["cooling_monitoring_available"] is True
                record["rollback"] = {"restoration_verified": restored}
                record["status"] = "rolled_back" if restored else "rollback_failed"
            except Exception as caught:
                record["rollback"] = {"restoration_verified": False, "error_type": type(caught).__name__}
                record["status"] = "rollback_failed"
            if self.flows != before_rollback:
                self.revision += 1
            record["rollback"]["state_revision_after"] = self.revision
            self._event("rollback", action_id=action_id, actor="simulation-rollback", result=record["rollback"])
            return self._result(record["status"], action_id)

    def reset(self) -> dict[str, Any]:
        with self.lock:
            self.revoke_pending()
            self.revision += 1
            self.scenario = None
            self.source_revision = None
            self.flows = {}
            state = self.state()
            self._event("simulation_reset", state=state)
            return state

    def evidence(self, approval_id: str) -> dict[str, Any]:
        with self.lock:
            return {"approval": self.view(approval_id), "execution": deepcopy(self.actions.get(approval_id)),
                "audit": [deepcopy(item) for item in self.audit if item.get("approval_id", item.get("action_id")) == approval_id],
                "state": self.state(), "simulation_only": True}
