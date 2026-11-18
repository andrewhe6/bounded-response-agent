"""The operator's review of a proposal: approve, reject, or choose another checked alternative.

Approval issues the one-use grant; a rejected containment is answered by trusted code with the
next less disruptive eligible response, then once more, then the agent stands down. No model is
called here.
"""

from __future__ import annotations

import json
import secrets
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from integrations.warehouse import actions as warehouse_actions
from integrations.warehouse import decision as warehouse_decision
from integrations.warehouse import control_tools as warehouse_mcp_control
from webapp import deps

FOLLOW_UP_FIELDS = ("selected_by", "replaces_selected_by", "after_rejection", "agent_note", "rejected_actions")


class Review:
    """`/api/decision/review` and `/api/decision/choose`."""

    async def decision_review(self, request: Request) -> Any:
        async with self.review_lock:
            return await self.record_decision_review(request)

    def alternative_proposal(self, proposal: dict[str, Any], candidate: dict[str, Any], reason: str,
                             **fields: Any) -> dict[str, Any]:
        """A proposal for another candidate of the same checked comparison; trusted code, no model.

        It keeps the replaced proposal's report, evidence digest, policy, comparison and expiry, so
        the grant authority checks it exactly as it checks a model's proposal.
        """
        comparison = proposal["observed_comparison"]
        others = [item for item in comparison["candidates"] if item["action"] != candidate["action"]]
        affected = "; ".join(f"{item['function']}: {item['effect']}" for item in candidate["affected_functions"])
        kept = {key: value for key, value in proposal.items() if key not in FOLLOW_UP_FIELDS}
        return {**kept, "proposal_id": "DEC-" + secrets.token_hex(6).upper(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "action": candidate["action"], "target": candidate["target"],
                "reason": reason[:2000],
                "mission_impact": f"{candidate['mission_disruption']} Affected functions: {affected or 'none'}."[:1000],
                "alternatives": [{"action": item["action"], "tradeoff": item["mission_disruption"][:300]}
                                 for item in others],
                "event_ids": (candidate["supporting_event_ids"] or proposal["event_ids"])[:12],
                "preconditions": ["The fresh lab state still equals the approved capture.",
                                  f"{candidate['action']} is not already in effect.",
                                  "The Executor rechecks the policy, the grant and this action's own "
                                  "preconditions before any write."],
                "approval_required": True,
                # The two-step plan comes from the checked comparison, never from the replaced proposal.
                "plan_next": candidate.get("enables"),
                "replaces_proposal_id": proposal["proposal_id"],
                "less_disruptive_eligible": warehouse_decision.less_disruptive_eligible(
                    comparison, candidate["action"]),
                **fields}

    def after_rejection(self, proposal: dict[str, Any]) -> dict[str, Any] | None:
        """What the agent proposes when the operator rejects a containment, or None to stand down.

        First the next less disruptive candidate that the application's checks find eligible and
        able to stop the observed activity, skipping what this operator already rejected. When
        there is none, the agent's own recommendation once more; rejecting that ends it. An action
        the operator chose themselves is never suggested back to them. No model is called.
        """
        if (proposal.get("mode") != "warehouse" or proposal["action"] == warehouse_actions.MONITOR
                or proposal.get("after_rejection") == "resuggested" or self.warehouse_proposal_evidence is None):
            return None
        comparison = proposal["observed_comparison"]
        rejected = [*proposal.get("rejected_actions", []), proposal["action"]]
        policy = self.warehouse_proposal_evidence.references.lookup("response_policies", "POL-WH-RESPONSE")
        if policy.get("status") != "ok":
            return None
        lesser = set(warehouse_decision.less_disruptive_eligible(comparison, proposal["action"])) - set(rejected)
        eligible = [item for item in comparison["candidates"] if item["action"] in lesser
                    and warehouse_actions.selectable(item["action"], policy["record"]) is None]
        if eligible:
            candidate = max(eligible, key=lambda item: item["disruption_rank"])
            return self.alternative_proposal(
                proposal, candidate,
                f"The operator rejected {proposal['action']} ({proposal['proposal_id']}). {candidate['action']} is "
                "the next less disruptive response that the application's checks find eligible and able to stop "
                f"the observed activity. {candidate['could_stop']}",
                selected_by="application", after_rejection="less_disruptive", rejected_actions=rejected,
                agent_note=f"You rejected {proposal['action']}. This is the next less disruptive response that "
                           "would still stop the observed activity.")
        if proposal.get("selected_by") == "operator":
            return None
        return {**proposal, "proposal_id": "DEC-" + secrets.token_hex(6).upper(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "replaces_proposal_id": proposal["proposal_id"],
                "after_rejection": "resuggested", "rejected_actions": rejected,
                "agent_note": f"You rejected {proposal['action']}. The checks find no less disruptive response "
                              "that would stop the observed activity, so the agent suggests it once more. "
                              "Rejecting it again ends this response; monitoring continues."}

    async def decision_choose(self, request: Request) -> Any:
        """C6c: the operator picks another checked candidate; trusted code builds its proposal.

        The new proposal keeps the model proposal's evidence, digest, policy, comparison and
        expiry. Only a policy-allowed, executable, approval-required candidate whose
        preconditions hold now can be chosen, and it still needs the normal exact approval.
        """
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        async with self.review_lock:
            try:
                data = await self.read_body(request)
                if (type(data) is not dict or set(data) != {"proposal_id", "action", "target"}
                        or any(type(value) is not str for value in data.values())):
                    raise ValueError
            except (ValueError, TypeError, UnicodeError):
                return JSONResponse({"error": "Invalid operator selection."}, status_code=400)
            proposal = self.decision_state["proposal"]
            if (self.decision_state["status"] != "completed" or proposal is None or proposal.get("mode") != "warehouse"
                    or self.decision_state["operator_choice"] is not None or self.executor_state["status"] == "running"
                    or self.rollback_state["status"] == "running"
                    or data["proposal_id"] != proposal["proposal_id"]):
                return JSONResponse({"error": "No pending warehouse proposal to choose from."}, status_code=409)
            comparison = proposal["observed_comparison"]
            candidate = next((item for item in comparison["candidates"] if item["action"] == data["action"]), None)
            policy = self.warehouse_proposal_evidence.references.lookup("response_policies", "POL-WH-RESPONSE") \
                if self.warehouse_proposal_evidence is not None else {}
            if (candidate is None or data["action"] in {proposal["action"], warehouse_actions.MONITOR}
                    or data["target"] != candidate["target"] or not candidate["preconditions_hold"]
                    or not candidate["executable"] or policy.get("status") != "ok"
                    or warehouse_actions.selectable(data["action"], policy["record"]) is not None):
                return JSONResponse({"error": "That alternative is not eligible now."}, status_code=409)
            if not await self.proposal_is_current():
                return JSONResponse({"error": "Proposal expired or evidence changed."}, status_code=409)
            chosen = self.alternative_proposal(
                proposal, candidate,
                f"Operator selected {data['action']} from the application-checked comparison "
                f"instead of the proposed {proposal['action']} ({proposal['proposal_id']}). "
                f"{candidate['could_stop']}",
                selected_by="operator",
                # What the operator chose instead of: a model's proposal, or the application's
                # monitoring when Monitor found routine activity.
                replaces_selected_by=proposal.get("selected_by") or "model",
                **({"rejected_actions": proposal["rejected_actions"]} if proposal.get("rejected_actions") else {}))
            try:
                deps.RuntimeJournal().append("audit", {
                    "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "event_type": "warehouse_operator_selected", "subject_id": chosen["proposal_id"],
                    "details": json.dumps({"selected_by": "operator", "action": chosen["action"],
                                           "target": chosen["target"], "replaced_proposal": proposal["proposal_id"],
                                           "replaced_action": proposal["action"],
                                           "replaced_selected_by": chosen["replaces_selected_by"],
                                           "run": chosen["run_id"], "evidence": chosen["evidence_digest"]},
                                          separators=(",", ":"))})
            except (OSError, ValueError):
                return JSONResponse({"error": "Operator selection could not be recorded."}, status_code=503)
            warehouse_mcp_control.approvals.offer(chosen, deps.RuntimeJournal())
            self.decision_state.update({"proposal": chosen, "approval_request": None,
                                        "message": f"Operator selected {chosen['action']}. Approve it to execute, "
                                              "or reject it."})
            self.watch.note("agent", f"operator chose {chosen['action']} instead of {proposal['action']}: "
                                     "awaiting your approval")
            self.incident("operator_chose", f"the operator chose {chosen['action']} instead of {proposal['action']}",
                          stage="proposed", refs={"proposals": [chosen["proposal_id"]]}, action=chosen["action"])
            return JSONResponse(deepcopy(self.decision_state), headers={"Cache-Control": "no-store"})

    async def record_decision_review(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        if self.executor_state["status"] == "running" or self.rollback_state["status"] == "running":
            return JSONResponse({"error": "Wait for Executor to finish."}, status_code=409)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 512:
                return JSONResponse({"error": "Request too large."}, status_code=413)
            body.extend(chunk)
        try:
            data = json.loads(body)
            if (type(data) is not dict or set(data) not in (
                    {"proposal_id", "action", "target", "choice"},
                    {"proposal_id", "action", "target", "choice", "execute"})
                    or data["choice"] not in {"approve", "reject"}
                    or type(data.get("execute", False)) is not bool
                    or any(type(data[key]) is not str for key in ("proposal_id", "action", "target", "choice"))):
                raise ValueError("Supply the displayed proposal, action, target, and choice.")
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Invalid operator decision."}, status_code=400)
        proposal = self.decision_state["proposal"]
        if (self.decision_state["status"] != "completed" or proposal is None
                or self.decision_state["operator_choice"] is not None):
            return JSONResponse({"error": "No pending Decision proposal exists."}, status_code=409)
        if any(data[key] != proposal[key] for key in ("proposal_id", "action", "target")):
            return JSONResponse({"error": "Operator decision does not match this proposal."}, status_code=409)
        if not await self.proposal_is_current():
            if self.decision_state["proposal"] is proposal:
                self.decision_state.update({"status": "stale_evidence", "stale_reason": self.stale_reason(proposal),
                                            "message": "Proposal expired or evidence changed."})
            return JSONResponse({"error": "Proposal expired or evidence changed."}, status_code=409)
        choice = data["choice"]
        # Only a registered control gets a grant; monitoring is acknowledged without one.
        warehouse_approval = choice == "approve" and proposal["action"] != warehouse_actions.MONITOR
        if warehouse_approval:
            self.warehouse_grant = await self.warehouse_grants.issue(proposal, self.monitor_state["report"],
                                                            self.warehouse_proposal_evidence)
            if self.warehouse_grant is None or not await self.proposal_is_current():
                self.warehouse_grant = None
                self.warehouse_grants.clear()
                return JSONResponse({"error": "Reviewed policy, proposal, or evidence changed."}, status_code=409)
        event_type = "warehouse_" + ("decision_rejected" if choice == "reject" else
                                     "decision_approved" if proposal["approval_required"] else "decision_acknowledged")
        details = json.dumps({"choice": choice,
            "run": proposal["run_id"], "report": proposal["report_id"],
            "action": proposal["action"], "target": proposal["target"],
            "evidence": proposal["evidence_digest"], "sequence": proposal["event_sequence"],
            "policy": "POL-WH-RESPONSE", "version": proposal["policy_version"],
            "sha256": proposal["policy_sha256"], "policy_reviewed": True,
            "grant_issued": warehouse_approval,
            "grant_expires_at": self.warehouse_grants.expiry(self.warehouse_grant) if warehouse_approval else None,
            **({"selected_by": "operator"} if proposal.get("selected_by") == "operator" else {})},
            separators=(",", ":"))
        audit_id = "AUD-" + secrets.token_hex(6).upper()
        try:
            deps.RuntimeJournal().append("audit", {
                "audit_id": audit_id,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "event_type": event_type, "subject_id": proposal["proposal_id"],
                "details": details})
        except (OSError, ValueError):
            if warehouse_approval:
                self.warehouse_grant = None
                self.warehouse_grants.clear()
            return JSONResponse({"error": "Operator decision could not be recorded."}, status_code=503)
        warehouse_mcp_control.approvals.resolve(proposal["proposal_id"], choice)
        refs = {"proposals": [proposal["proposal_id"]], "audits": [audit_id]}
        if warehouse_approval:
            self.incident("approved", f"the operator approved {proposal['action']} -> {proposal['target']}; "
                                      "a one-use grant is held by the server", stage="approved", refs=refs)
        elif choice == "approve":
            self.incident("acknowledged", "the operator acknowledged continued monitoring", refs=refs)
        else:
            self.incident("rejected", f"the operator rejected {proposal['action']}", refs=refs)
        if self.decision_state.get("approval_request"):
            self.decision_state["approval_request"] = warehouse_mcp_control.approvals.status(proposal["proposal_id"])
        self.decision_state.update({"status": "reviewed", "operator_choice": choice,
                                    "message": (f"Exact warehouse {proposal['action']} approved; a one-use grant is "
                                                "held by the server. Run Executor to apply and verify it."
                                                if warehouse_approval else
                                                "Warehouse review recorded. No control grant issued.")})
        self.executor_state.update({"status": "ready" if warehouse_approval else "blocked",
                                    "message": f"Approved exact {proposal['action']} is ready for Executor."
                                    if warehouse_approval else "No warehouse control grant issued.",
                                    "trace": [], "result": None})
        if warehouse_approval and data.get("execute", False):
            self.start_warehouse_execution(proposal)
            self.decision_state["message"] = (
                f"Exact warehouse {proposal['action']} approved and Executor started. "
                "See Outcome for its checks and result.")
            self.watch.note("agent", f"operator approved {proposal['action']}; Executor started")
        elif choice == "reject":
            self.answer_rejection(proposal)
        return JSONResponse(deepcopy(self.decision_state), headers={"Cache-Control": "no-store"})

    def answer_rejection(self, proposal: dict[str, Any]) -> None:
        """Offer the agent's follow-up to a rejected warehouse proposal, under review_lock."""
        if proposal["action"] == warehouse_actions.MONITOR:
            return  # nothing was proposed to change, so there is nothing to step down from
        followup = self.after_rejection(proposal)
        audit_id = "AUD-" + secrets.token_hex(6).upper()
        if followup is not None:
            again = followup["after_rejection"] == "resuggested"
            try:
                deps.RuntimeJournal().append("audit", {
                    "audit_id": audit_id,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "event_type": "warehouse_followup_proposed", "subject_id": followup["proposal_id"],
                    "details": json.dumps({"after_rejection": followup["after_rejection"],
                                           "action": followup["action"], "target": followup["target"],
                                           "rejected_proposal": proposal["proposal_id"],
                                           "rejected_action": proposal["action"],
                                           "run": followup["run_id"], "evidence": followup["evidence_digest"],
                                           "model_called": False}, separators=(",", ":"))})
            except (OSError, ValueError):
                followup = None  # unrecorded, so not offered: the rejection stands as final
        if followup is None:
            self.decision_state["message"] = ("Rejected. No control changed. The agent stands down and keeps "
                                              "monitoring; it proposes again only if new suspicious activity appears.")
            self.watch.note("agent", f"operator rejected {proposal['action']}; the agent stands down and "
                                     "keeps monitoring")
            self.close_incident("stood_down", "the agent stands down and keeps monitoring")
            return
        warehouse_mcp_control.approvals.offer(followup, deps.RuntimeJournal())
        self.decision_state.update({"status": "completed", "operator_choice": None, "proposal": followup,
                                    "approval_request": None, "message": followup["agent_note"]})
        self.executor_state.update({"status": "idle", "message": "Approve a Decision proposal first.",
                                    "trace": [], "result": None})
        self.watch.note("agent", f"operator rejected {proposal['action']}; " + (
            f"nothing less disruptive would stop the activity, so the agent suggests {followup['action']} "
            "once more: awaiting your approval" if again else
            f"the agent proposes the less disruptive {followup['action']}: awaiting your approval"))
        self.incident("followup", followup["agent_note"], stage="proposed", action=followup["action"],
                      refs={"proposals": [followup["proposal_id"]], "audits": [audit_id]})
