"""Bounded autonomy in the server (decision D11): the operator's switch, the gate and the policy grant.

Autonomy acts only inside an analysis, right after Decision proposes, and analyses run only while
the dashboard is open, so an operator is always watching. When every check of `autonomy.gate`
passes, trusted code asks the grant authority for a policy grant with a human grant's bindings,
reserves the budget in the store's autonomy ledger, audits `autonomy_authorized` with the checks
and starts the Executor. The grant authority reads the switch once more immediately before the
control is dispatched. Any failed check leaves the proposal on the normal approval card, with the
reason. An undo or a repair always needs the operator's approval.

The switch (`POST /api/autonomy`) is audited and kept in the agent store; a fresh store starts
with bounded autonomy on, and without a working store it is off.
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from product import autonomy
from integrations.warehouse import actions as warehouse_actions
from integrations.warehouse import grant as warehouse_grant
from integrations.warehouse import control_tools as warehouse_mcp_control
from product.reference_store import ReferenceStore
from webapp import deps

NO_STORE = {"Cache-Control": "no-store"}
LEDGER_VIEW = timedelta(days=1)  # the ledger entries `GET /api/autonomy` lists


class AutonomyWiring:
    """`/api/autonomy`, the overview's autonomy view, and the gate after each Decision."""

    def init_autonomy(self) -> None:
        self.autonomy_mode = autonomy.stored_mode(self.store)
        self.warehouse_grants.autonomy_allowed = self.autonomy_on

    def autonomy_on(self) -> bool:
        """The kill switch as the grant authority reads it: on, with a store that keeps the ledger."""
        return self.autonomy_mode == autonomy.ON and self.store.available

    def reviewed_references(self) -> Any:
        evidence = self.warehouse_proposal_evidence
        return evidence.references if evidence is not None else ReferenceStore()

    def autonomy_ledger(self, now: datetime, policy: Any) -> list[dict[str, Any]]:
        rules = autonomy.limits(policy) or {}
        span = max(rules.get("window_seconds") or 0, rules.get("cooldown_seconds") or 0, 1)
        return self.store.autonomy_since(now - timedelta(seconds=span))

    def autonomy_view(self) -> dict[str, Any]:
        """What the overview shows: the switch, what may run, the budget and the cooldown."""
        now = datetime.now(timezone.utc)
        policy = warehouse_grant.pinned_policy(self.reviewed_references())
        due = autonomy.review_due(policy)
        return {"mode": self.autonomy_mode, "on": self.autonomy_on(), "store_available": self.store.available,
                "eligible_actions": autonomy.eligible_actions(policy, warehouse_actions), "policy_pinned": policy is not None,
                "review_due": due.isoformat() if due else None,
                **autonomy.usage(policy, self.autonomy_ledger(now, policy), now),
                "last_gate": self.decision_state.get("autonomy")}

    async def autonomy_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        ledger = self.store.autonomy_since(datetime.now(timezone.utc) - LEDGER_VIEW)
        return JSONResponse({**self.autonomy_view(), "ledger": ledger[-100:]}, headers=NO_STORE)

    async def autonomy_toggle(self, request: Request) -> Any:
        """The operator's switch: `{"mode": "bounded_autonomy" | "approval_only"}`, audited.

        Switching off always takes effect at once, even if it can't be recorded, and a policy grant
        already issued is then refused before its control is dispatched. Switching on needs a
        store that keeps the choice and the ledger, and an audit entry.
        """
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await self.read_body(request, 128)
            if type(data) is not dict or set(data) != {"mode"} or data["mode"] not in autonomy.MODES:
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Supply exactly {\"mode\": \"bounded_autonomy\"|\"approval_only\"}."},
                                status_code=400)
        mode, before = data["mode"], self.autonomy_mode
        if mode == autonomy.ON and not self.store.available:
            return JSONResponse({"error": "The agent's store is unavailable, so bounded autonomy stays off."},
                                status_code=409)
        if mode == autonomy.OFF:
            self.autonomy_mode = mode  # first: the kill switch never waits for a record
        recorded = True
        try:
            deps.RuntimeJournal().append("audit", {
                "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "event_type": "autonomy_mode_changed", "subject_id": "bounded_autonomy",
                "details": json.dumps({"from": before, "to": mode, "by": "operator"}, separators=(",", ":"))})
        except (OSError, ValueError):
            recorded = False
        if mode == autonomy.ON:
            if not recorded or not self.store.set_setting(autonomy.SETTING, mode):
                return JSONResponse({"error": "The switch could not be recorded, so bounded autonomy stays off."},
                                    status_code=503)
            self.autonomy_mode = mode
        else:
            self.store.set_setting(autonomy.SETTING, mode)
        if mode != before:
            self.watch.note("agent", "bounded autonomy switched on: the agent may apply "
                            f"{', '.join(self.autonomy_view()['eligible_actions']) or 'nothing'} by policy, "
                            "within its limits" if mode == autonomy.ON else
                            "bounded autonomy switched off: every control waits for your approval")
        return JSONResponse({**self.autonomy_view(), "recorded": recorded}, headers=NO_STORE)

    async def try_autonomy(self) -> bool:
        """After Decision: run the proposal under a policy grant if every gate check passes.

        Returns True when the Executor started. Otherwise the proposal waits for the operator, and
        the decision state says why autonomy declined.
        """
        proposal = self.decision_state.get("proposal")
        if (self.decision_state["status"] != "completed" or proposal is None or proposal.get("mode") != "warehouse"
                or proposal["action"] == warehouse_actions.MONITOR or proposal.get("approval_required") is not True):
            return False
        async with self.review_lock:
            if self.decision_state.get("proposal") is not proposal or self.decision_state["operator_choice"] is not None:
                return False
            now = datetime.now(timezone.utc)
            evidence, report = self.warehouse_proposal_evidence, self.monitor_state.get("report") or {}
            policy = warehouse_grant.pinned_policy(evidence.references) if evidence is not None else None
            current = await self.proposal_is_current()
            result = autonomy.gate(
                mode=self.autonomy_mode, store_available=self.store.available, policy=policy,
                policy_pinned=policy is not None, proposal=proposal, report=report, current=current,
                executing=self.executor_state["status"] == "running" or self.rollback_state["status"] == "running",
                ledger=self.autonomy_ledger(now, policy), now=now, catalog=warehouse_actions)
            if not result["authorized"]:
                self.decline_autonomy(proposal, result, policy)
                return False
            grant = await self.warehouse_grants.issue(proposal, report, evidence, kind="policy")
            if grant is None or not await self.proposal_is_current():
                self.warehouse_grants.clear()
                self.decline_autonomy(proposal, {**result, "authorized": False, "reason":
                                                 "the policy grant could not be issued: the proposal, the policy or "
                                                 "the evidence changed"}, policy)
                return False
            # The budget is reserved before anything runs; an unwritable ledger means no autonomy.
            if not self.store.record_autonomy(now, proposal["proposal_id"], proposal["action"], "authorized"):
                self.warehouse_grants.clear()
                self.decline_autonomy(proposal, {**result, "authorized": False,
                                                 "reason": "the autonomy ledger could not be written"}, policy)
                return False
            audit_id = "AUD-" + secrets.token_hex(6).upper()
            try:
                deps.RuntimeJournal().append("audit", {
                    "audit_id": audit_id, "created_at": now.isoformat(),
                    "event_type": "autonomy_authorized", "subject_id": proposal["proposal_id"],
                    "details": json.dumps({
                        "action": proposal["action"], "target": proposal["target"], "run": proposal["run_id"],
                        "report": proposal["report_id"], "evidence": proposal["evidence_digest"],
                        "sequence": proposal["event_sequence"], "policy": warehouse_grant.POLICY_ID,
                        "version": proposal["policy_version"], "sha256": proposal["policy_sha256"],
                        "grant": "policy", "grant_expires_at": self.warehouse_grants.expiry(grant),
                        "checks": [item["check"] for item in result["checks"] if item["passed"]]},
                        separators=(",", ":"))})
            except (OSError, ValueError):
                self.warehouse_grants.clear()
                self.store.record_autonomy(now, proposal["proposal_id"], proposal["action"], "not_started")
                self.decline_autonomy(proposal, {**result, "authorized": False,
                                                 "reason": "the authorization could not be recorded"}, policy)
                return False
            self.warehouse_grant = grant
            warehouse_mcp_control.approvals.resolve(proposal["proposal_id"], "policy")
            self.decision_state.update({
                "status": "reviewed", "operator_choice": "policy",
                "autonomy": {"authorized": True, "reason": None, "checks": result["checks"], "audit_id": audit_id},
                "message": (f"Authorized by policy (bounded autonomy): {proposal['action']} passed all "
                            f"{len(result['checks'])} checks. The Executor applies and verifies it; its undo "
                            "still needs your approval.")})
            self.incident("authorized", f"bounded autonomy authorized {proposal['action']} -> {proposal['target']} "
                                        f"by policy: all {len(result['checks'])} checks passed",
                          stage="authorized", refs={"proposals": [proposal["proposal_id"]], "audits": [audit_id]})
            self.start_warehouse_execution(proposal, authorized_by="policy")
            self.watch.note("agent", f"bounded autonomy authorized {proposal['action']} -> {proposal['target']} "
                                     "by policy; Executor started")
            return True

    def decline_autonomy(self, proposal: dict[str, Any], result: dict[str, Any], policy: Any) -> None:
        """Leave the proposal for the operator, saying why autonomy declined it."""
        self.decision_state["autonomy"] = {"authorized": False, "reason": result["reason"],
                                           "checks": result["checks"]}
        # Worth a line only when autonomy could have acted: an eligible action with the switch on.
        if proposal["action"] in autonomy.eligible_actions(policy, warehouse_actions) and self.autonomy_on():
            self.watch.note("agent", f"bounded autonomy declined {proposal['action']}: {result['reason']}; "
                                     "it waits for your approval")
            self.incident("autonomy_declined", f"bounded autonomy declined {proposal['action']}: {result['reason']}",
                          refs={"proposals": [proposal["proposal_id"]]})

    def note_autonomy_outcome(self, proposal: dict[str, Any]) -> None:
        """Record how an autonomous execution ended in the autonomy ledger."""
        if self.executor_state.get("authorized_by") == "policy":
            self.store.record_autonomy(datetime.now(timezone.utc), proposal["proposal_id"], proposal["action"],
                                       self.executor_state["status"])
