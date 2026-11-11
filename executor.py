"""Deterministic, approval-bound executor for isolated synthetic controls."""

from __future__ import annotations

import secrets
from copy import deepcopy
from datetime import datetime, timezone
from threading import RLock
from typing import Any

from decision import ACTIONS, POLICY_ID, snapshot_digest


class ExecutorAuthority:
    def __init__(self, environment: Any, references: Any, journal: Any) -> None:
        self.environment = environment
        self.references = references
        self.journal = journal
        self._lock = RLock()
        self._grants: dict[str, dict[str, Any]] = {}

    def clear(self) -> None:
        with self._lock:
            self._grants.clear()

    def issue(self, proposal: dict[str, Any]) -> str:
        """Called only after the dashboard records a matching human approval."""
        if proposal.get("mode", "reporting") != "reporting" or proposal.get("proposal_only"):
            raise ValueError("Warehouse proposals cannot receive execution grants.")
        with self._lock:
            grant_id = secrets.token_urlsafe(32)
            self._grants.clear()
            self._grants[grant_id] = deepcopy(proposal)
            return grant_id

    def execute(self, grant_id: str, proposal_id: str, action: str, target: str) -> dict[str, Any]:
        with self._lock:
            proposal = self._grants.pop(grant_id, None)
            if proposal is None or any((proposal["proposal_id"] != proposal_id,
                                        proposal["action"] != action, proposal["target"] != target)):
                return {"status": "denied", "message": "No matching unspent operator approval exists."}
            if proposal.get("mode", "reporting") != "reporting" or proposal.get("proposal_only"):
                return {"status": "denied", "message": "Warehouse execution is unavailable."}
            if action not in ACTIONS or datetime.now(timezone.utc) >= datetime.fromisoformat(proposal["expires_at"]):
                return {"status": "denied", "message": "The approved proposal is invalid or expired."}
            snapshot = self.environment.snapshot()
            catalog = self.references.catalog()
            policy_result = self.references.lookup("response_policies", POLICY_ID)
            if (snapshot["run_id"] != proposal["run_id"]
                    or snapshot_digest(snapshot) != proposal["evidence_digest"]
                    or catalog.get("status") != "ok"
                    or catalog.get("sha256") != proposal["policy_sha256"]
                    or policy_result.get("status") != "ok"
                    or policy_result.get("sha256") != catalog["sha256"]):
                return {"status": "denied", "message": "Replay, policy, or approval evidence changed."}
            policy = policy_result["record"]
            if (policy.get("id") != POLICY_ID or action not in policy.get("allowed_actions", [])
                    or (action != "continue_monitoring" and action not in policy.get("approval_required_for", []))):
                return {"status": "denied", "message": "Current policy does not authorize this action."}
            context = self.environment.context()
            expected_target = ("" if action == "continue_monitoring" else
                               context["other_destination"]["name"] if action == "block_one_destination" else
                               context["workstation"]["id"])
            if target != expected_target or not proposal.get("mission_impact"):
                return {"status": "denied", "message": "Target or mission-impact review is invalid."}
            if action == "block_one_destination" and not any(
                    event["event_type"] == "network_connection"
                    and event["outcome"] == "observed"
                    and event["detail"].get("connection") == "completed"
                    and event["detail"].get("destination") == target
                    for event in self.environment.recent_events(60, 100)["events"]):
                return {"status": "denied", "message": "No completed transfer supports this destination block."}
            if action == "isolate_workstation" and not snapshot["state"]["workstation_connected"]:
                return {"status": "denied", "message": "Workstation is already isolated."}
            if action == "block_one_destination" and target in snapshot["state"]["blocked_destinations"]:
                return {"status": "denied", "message": "Destination is already blocked."}
            before: dict[str, Any] | None = None
            after: dict[str, Any] | None = None
            try:
                self._audit("execution_started", proposal_id, action, target)
                before, after = self.environment.apply_control(action, target)
                observed = self.environment.snapshot()["state"]
                if observed != after or not self._verified(action, target, before, observed):
                    raise RuntimeError("Synthetic post-action verification failed.")
                self._audit("execution_verified", proposal_id, action, target)
                return {"status": "verified", "message": "Synthetic action completed and verified.",
                        "action": action, "target": target, "before": before, "after": observed,
                        "checks": ["One-use approval matched the proposal, action, and target.",
                                   "Replay evidence and policy source were current.",
                                   "Policy scope and synthetic action preconditions passed.",
                                   "Post-action state was verified and recorded in the audit log."],
                        "limitations": ["Only in-memory synthetic controls changed."]}
            except (OSError, ValueError, RuntimeError):
                rolled_back = before is not None and after is not None and self.environment.rollback_control(before, after)
                try:
                    self._audit("execution_rolled_back" if rolled_back else "execution_failed",
                                proposal_id, action, target)
                except (OSError, ValueError):
                    pass
                return {"status": "rolled_back" if rolled_back else "failed",
                        "message": "Execution or verification failed; synthetic state was restored." if rolled_back
                                   else "Execution or verification failed; inspect synthetic state.",
                        "action": action, "target": target,
                        "before": before, "after": self.environment.snapshot()["state"]}

    @staticmethod
    def _verified(action: str, target: str, before: dict[str, Any], after: dict[str, Any]) -> bool:
        if action == "continue_monitoring":
            return after == before
        if action == "block_one_destination":
            return (target not in before["blocked_destinations"]
                    and after["blocked_destinations"] == [*before["blocked_destinations"], target]
                    and all(after[key] == value for key, value in before.items() if key != "blocked_destinations"))
        return (action == "isolate_workstation" and before["workstation_connected"]
                and not after["workstation_connected"] and not after["reporting_app_available"]
                and all(after[key] == value for key, value in before.items()
                        if key not in {"workstation_connected", "reporting_app_available"}))

    def _audit(self, event_type: str, proposal_id: str, action: str, target: str) -> None:
        self.journal.append("audit", {"audit_id": "AUD-" + secrets.token_hex(6).upper(),
            "created_at": datetime.now(timezone.utc).isoformat(), "event_type": event_type,
            "subject_id": proposal_id, "details": f"{action} target={target or 'none'}"})
