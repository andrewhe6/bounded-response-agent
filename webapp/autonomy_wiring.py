"""Bounded autonomy in the server (decision D11): the operator's switch, the gate and the policy grant.

Autonomy acts only inside an analysis, right after Response proposes. Analyses run while a
dashboard is open, so an operator is watching, unless the operator set `[watch] analyze_headless`
(N8), which lets them run, and autonomy act, with no one watching; Approval only prevents that. When
every check of `autonomy.gate`
passes, trusted code asks the grant authority for a policy grant with a human grant's bindings,
reserves the budget in the store's autonomy ledger, audits `autonomy_authorized` with the checks
and starts the Execution agent. The grant authority reads the switch once more immediately before the
control is dispatched. Any failed check leaves the proposal on the normal approval card, with the
reason. An undo or a repair always needs the operator's approval.

The mode (`POST /api/autonomy`: bounded autonomy, Approval only or Observe only, decision D17) is
audited and kept in the store; a fresh store starts with bounded autonomy on, and without a
working store it is Approval only. In Observe only the grant authority refuses every grant.

The mode in force is the operator's, capped by the system's standing (REAL-1, D78, product/consent.py): a system
whose data is synthetic allows every mode; a real system's allows Observe only until its observation period is
reviewed, then Approval only, then Bounded autonomy once an action kind is opted in. A system nobody recorded as
synthetic or real, and one whose consent record doesn't verify, observes only. A switch above the cap is refused with the reason.

Pending authority is revoked (N6) when the reviewed reference changes under it, or when the
operator switches to Observe only: held grants are cleared, the approval request expires, a waiting
proposal or undo no longer applies, and the dashboard, the log and the audit say why.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from product import autonomy, consent, gate, operators
from product import option_kinds
from product.approvals import approvals
from product.integration import served_system
from webapp import deps
from webapp.pause import PAUSE_REFUSAL
from webapp.state import Stage

NO_STORE = {"Cache-Control": "no-store"}
LEDGER_VIEW = timedelta(days=1)  # the ledger entries `GET /api/autonomy` lists
OBSERVE_REFUSAL = ("Observe only: no control, undo or repair runs. Switch to Approval only or Bounded autonomy to "
                   "approve.")
MODE_NOTES = {
    autonomy.ON: None,  # built from the eligible actions
    autonomy.OFF: "Bounded autonomy switched off: every control waits for your approval",
    autonomy.OBSERVE: ("Observe only: Bounded Response watches, analyzes and proposes; no control, undo or repair runs "
                       "until you switch back"),
}


class AutonomyWiring(Stage):
    """`/api/autonomy`, the overview's autonomy view, and the gate after each Response."""

    def init_autonomy(self) -> None:
        self.chosen_mode = autonomy.stored_mode(self.store)
        self.grants.autonomy_allowed = self.autonomy_on
        self.grants.writes_allowed = self.writes_allowed

    def standing(self) -> consent.Standing:
        """Synthetic or real, and how far Bounded Response may act on this system now (D78), read afresh each time."""
        return consent.of(self.connector)

    @property
    def autonomy_mode(self) -> str:
        """The mode in force: the operator's switch, capped by the system's standing (D78)."""
        return consent.clamp(self.chosen_mode, self.standing())

    @autonomy_mode.setter
    def autonomy_mode(self, mode: str) -> None:
        self.chosen_mode = mode

    def autonomy_on(self) -> bool:
        """The mode check as the grant authority reads it: on, with a store that keeps the ledger."""
        return self.autonomy_mode == autonomy.ON and self.store.available

    def writes_allowed(self) -> bool:
        """Whether any grant may be issued or consumed now (D17, N7)."""
        return self.write_refusal() is None

    def write_block(self) -> tuple[str, str] | None:
        """Why this instance may not write now, as (code, sentence), or None: Observe only, no store
        to record a write before it is sent, another instance holding the writer lease, or an
        operation from before a restart not reconciled yet."""
        if getattr(self, "paused", False):  # Q21a: paused in place, as Observe only refuses
            return "paused", PAUSE_REFUSAL
        standing = self.standing()
        if standing.ceiling == autonomy.OBSERVE:  # D78: a real system observing, or one nobody recorded
            return "standing", standing.reason or OBSERVE_REFUSAL
        if self.autonomy_mode == autonomy.OBSERVE:
            return "observe_only", OBSERVE_REFUSAL
        if not self.store.available:
            return "no_store", ("The store is unavailable, so no write can be recorded before it is sent: "
                                "Bounded Response observes only.")
        if not self.lease.hold():
            if self.lease.view()["other_agent"]:
                return "lease", ("Another instance on this computer writes to this system (it holds the system's lock): "
                                 "this one observes only.")
            until = self.lease.view()["other_expires_at"]
            return "lease", ("Another instance holds the writer lease"
                             + (f" (until {until} unless it renews it)" if until else "") + ": this one observes only.")
        if self.reconcile_pending:
            return "reconciling", ("An operation from before the restart is not reconciled yet: nothing new runs "
                                   "until it is.")
        return None

    def write_refusal(self) -> str | None:
        block = self.write_block()
        return block[1] if block else None

    def reviewed_references(self) -> Any:
        evidence = self.proposal_evidence
        return evidence.references if evidence is not None else self.connector.references()

    def autonomy_ledger(self, now: datetime, policy: Any) -> list[dict[str, Any]]:
        rules = autonomy.limits(policy) or {}
        span = max(rules.get("window_seconds") or 0, rules.get("cooldown_seconds") or 0, 1)
        return self.store.autonomy_since(now - timedelta(seconds=span))

    def autonomy_view(self) -> dict[str, Any]:
        """What the overview shows: the switch, what may run, the budget and the cooldown."""
        now = datetime.now(timezone.utc)
        policy = self.connector.pinned_policy(self.reviewed_references())
        due = autonomy.review_due(policy)
        block = self.write_block()
        standing = self.standing()
        return {"mode": self.autonomy_mode, "modes": list(autonomy.MODES), "on": self.autonomy_on(),
                "chosen_mode": self.chosen_mode,
                "standing": standing.view(now, served_system(self.connector).split("/")[-1]),
                "allowed_modes": [mode for mode in autonomy.MODES if standing.allows(mode)],
                "writes_allowed": block is None, "write_block": block[0] if block else None,
                "write_refusal": block[1] if block else None, "store_available": self.store.available,
                "eligible_actions": autonomy.eligible_actions(policy, self.connector.catalog), "policy_pinned": policy is not None,
                "review_due": due.isoformat() if due else None,
                **autonomy.usage(policy, self.autonomy_ledger(now, policy), now),
                "last_gate": self.response_state.get("autonomy")}

    async def autonomy_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        ledger = self.store.autonomy_since(datetime.now(timezone.utc) - LEDGER_VIEW)
        return JSONResponse({**self.autonomy_view(), "ledger": ledger[-100:]}, headers=NO_STORE)

    async def autonomy_toggle(self, request: Request) -> Any:
        """The operator's mode: `{"mode": "bounded_autonomy" | "approval_only" | "observe_only"}`, audited.

        A mode that lets Bounded Response do less takes effect at once, even if it can't be recorded: a
        policy grant already issued is then refused before its control is dispatched, and
        Observe only also revokes every pending approval and held grant. A mode that lets it do
        more takes effect only once its audit entry is written; bounded autonomy also needs a
        store that keeps the choice and the ledger.
        """
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await self.read_body(request, 128)
            if type(data) is not dict or set(data) != {"mode"} or data["mode"] not in autonomy.MODES:
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Supply exactly {\"mode\": \"bounded_autonomy\"|\"approval_only\"|"
                                          "\"observe_only\"}."}, status_code=400)
        mode, before = data["mode"], self.autonomy_mode
        standing = self.standing()
        if not standing.allows(mode):  # D78: never above what the system's standing allows
            return JSONResponse({"error": standing.reason or "This system's standing doesn't allow that mode."},
                                status_code=409)
        if mode == autonomy.ON and not self.store.available:
            return JSONResponse({"error": "The store is unavailable, so Bounded autonomy stays off."},
                                status_code=409)
        looser = autonomy.REACH[mode] > autonomy.REACH[before]
        if not looser:
            self.autonomy_mode = mode  # first: a switch to less never waits for a record
        recorded = True
        try:
            deps.RuntimeJournal().append("audit", {
                "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "event_type": "autonomy_mode_changed", "subject_id": "bounded_autonomy",
                "details": json.dumps({"from": before, "to": mode, "by": "operator",
                                       "source": self.source_of(request)}, separators=(",", ":"))})
        except (OSError, ValueError):
            recorded = False
        if looser:
            if not recorded or (mode == autonomy.ON and not self.store.set_setting(autonomy.SETTING, mode)):
                return JSONResponse({"error": f"The switch could not be recorded, so Bounded Response stays {before}."
                                     if before != autonomy.OFF else
                                     "The switch could not be recorded, so Bounded autonomy stays off."},
                                    status_code=503)
            if mode != autonomy.ON:
                self.store.set_setting(autonomy.SETTING, mode)
            self.autonomy_mode = mode
        else:
            self.store.set_setting(autonomy.SETTING, mode)
        if mode == autonomy.OBSERVE and before != autonomy.OBSERVE:
            self.revoke_authority("the operator switched Bounded Response to Observe only")
        if mode != before:
            self.watch.note("agent", (MODE_NOTES[mode] or "Bounded autonomy switched on: Bounded Response may apply "
                            f"{', '.join(self.autonomy_view()['eligible_actions']) or 'nothing'} by policy, "
                            "within its limits") + (f" (switched{self.where(request)})" if self.where(request) else ""))
        return JSONResponse({**self.autonomy_view(), "recorded": recorded}, headers=NO_STORE)

    # ----- revoking pending authority (N6) -----

    def reference_refusal(self, references: Any, bound_sha256: Any = None) -> str | None:
        """Why authority checked against these reviewed references no longer holds, or None."""
        try:
            catalog = references.catalog()
        except Exception:
            catalog = {}
        if catalog.get("status") != "ok":
            return "the reviewed reference can't be read"
        if self.connector.pinned_policy(references) is None:
            return "the reviewed policy is no longer the one this build pins"
        if bound_sha256 is not None and catalog.get("sha256") != bound_sha256:
            return "the reviewed reference changed"
        return None

    def pending_response(self) -> dict[str, Any] | None:
        """The control proposal that still holds authority: awaiting the operator, or approved with
        its grant held and not yet spent."""
        proposal = self.response_state.get("proposal")
        if proposal is None or proposal.get("approval_required") is not True:
            return None
        waiting = self.response_state["status"] == "completed" and self.response_state["operator_choice"] is None
        approved = (self.response_state["status"] == "reviewed" and self.response_state["operator_choice"] == "approve"
                    and self.executor_state["status"] == "ready")
        return proposal if waiting or approved else None

    def check_authority(self) -> None:
        """Revoke pending authority if the reviewed reference changed under it. Cheap when nothing
        is pending; called whenever the stages are read (each scan and each dashboard poll)."""
        proposal, undo = self.pending_response(), self.rollback_state.get("proposal")
        reason = None
        if proposal is not None:
            references = (self.proposal_evidence.references if self.proposal_evidence is not None
                          else self.connector.references())
            reason = self.reference_refusal(references, proposal.get("policy_sha256"))
        # Q12: a request waiting in the inbox loses its authority the same way.
        for entry in [] if reason is not None else self.inbox:
            if entry["evidence"] is not None:
                reason = self.reference_refusal(entry["evidence"].references, entry["proposal"].get("policy_sha256"))
                if reason is not None:
                    break
        if reason is None and undo is not None and self.rollback_state["status"] == "proposed":
            record = next((item for item in self.executions
                           if item["control_event_id"] == undo.get("control_event_id")), None)
            reason = self.reference_refusal((record or {}).get("references") or self.connector.references())
        if reason is not None:
            self.revoke_authority(reason)

    def revoke_authority(self, reason: str) -> list[str]:
        """Withdraw every pending authority, saying why: held grants are cleared, the approval
        request expires, and a waiting or approved proposal and a waiting undo or repair no longer
        apply. A control already dispatched is not stopped: it ends and is verified as usual.
        Returns what was withdrawn."""
        proposal, undo = self.pending_response(), self.rollback_state.get("proposal")
        withdrawn: list[str] = []
        if self.clear_inbox(reason):
            withdrawn.append("the waiting requests")
        if self.drop_answers():
            withdrawn.append("the answers that waited to run")
        if self.grant is not None:
            withdrawn.append("the held grant")
        self.grant = None
        self.grants.clear()
        if approvals.withdraw(reason):
            withdrawn.append("the approval request")
        if proposal is not None:
            withdrawn.append(proposal["proposal_id"])
            if (proposal.get("approval_required") and self.response_state.get("operator_choice") is None
                    and not self.paused):  # disabling records it itself
                self.note_request(proposal, "cleared", reason=reason[:200])
            self.response_state.update({
                "status": "stale_evidence", "proposal": None, "stale_reason": "authority_revoked",
                "stale_awaiting": False, "approval_request": approvals.status(proposal["proposal_id"]),
                "message": f"Withdrawn: {reason}. This proposal no longer applies; analyze again to propose "
                           "under the current reference."})
            if self.executor_state["status"] == "ready":
                self.executor_state.update({"status": "blocked", "message": f"The approval was withdrawn: {reason}.",
                                            "trace": [], "result": None})
        if undo is not None and self.rollback_state["status"] == "proposed":
            withdrawn.append(undo["rollback_id"])
            self.rollback_state.update({"status": "denied", "proposal": None,
                                        "message": f"Withdrawn: {reason}. Ask for the "
                                                   f"{'repair' if undo.get('kind') == 'repair' else 'undo'} again."})
        if not withdrawn:
            return withdrawn
        subject = (proposal["proposal_id"] if proposal is not None else
                   undo["rollback_id"] if undo is not None and undo["rollback_id"] in withdrawn else "pending_authority")
        audit_id: str | None = "AUD-" + secrets.token_hex(6).upper()
        try:
            deps.RuntimeJournal().append("audit", {
                "audit_id": audit_id, "created_at": datetime.now(timezone.utc).isoformat(),
                "event_type": "authority_revoked", "subject_id": subject,
                "details": json.dumps({"reason": reason, "withdrawn": withdrawn}, separators=(",", ":"))[:1000]})
        except (OSError, ValueError):
            audit_id = None  # the revocation stands: it only ever takes authority away
        self.watch.note("warn", f"pending authority withdrawn ({', '.join(withdrawn)}): {reason}")
        self.incident("revoked", f"pending authority withdrawn: {reason}",
                      refs={"audits": [audit_id]} if audit_id else None)
        return withdrawn

    # ----- the policy gate (Q11, D34) -----

    def applied_requests(self) -> list[dict[str, Any]]:
        """The action requests that took effect, for the gate's limit on repeats."""
        return [{"operation": item.get("operation"), "target": item.get("target"), "at": item.get("at")}
                for item in self.store.requests(("applied",), limit=200)]

    def note_request(self, proposal: dict[str, Any], state: str, **fields: Any) -> None:
        """Move a proposal's action request to its next state; an applied one keeps when it applied."""
        if not proposal or not proposal.get("action_id") or option_kinds.changes_nothing(proposal.get("action"), self.connector.catalog):
            return
        record = {**gate.request(proposal, served_system(self.connector)), "gate": proposal.get("gate"), **fields}
        if "source" in fields and operators.label() and "operator" not in fields:
            record["operator"] = fields["operator"] = operators.label()  # TRUST-1 (D77): who answered
        if state == "applied":
            record["at"] = datetime.now(timezone.utc).isoformat()
        if state == "expired":  # Z1d: listed until a person dismisses it, at most a day
            record["ended_at"] = datetime.now(timezone.utc).isoformat()
        self.store.save_request(record, state)
        if state in ("approval", "waiting"):  # FINAL-03: a person hears that it waits, once per request
            self.notify_request(proposal)
        if state not in ("applied", "failed"):  # an outcome is recorded as the Execution agent reported it
            self.history_request(proposal, state, fields)
        if state in ("rejected", "expired"):  # FIX-13 (D75): what joined it is analyzed again
            self.reraise_joined(proposal, state, fields.get("reason"))
        elif state == "approved":  # D75: the follow-up covers what goes on after its control
            self.joined.pop((proposal.get("action"), proposal.get("target")), None)

    def judge_now(self, proposal: dict[str, Any], evidence: Any = None) -> dict[str, Any]:
        """The Policy Gate's outcome for one proposal now, on its capture's references: nothing is saved."""
        evidence = evidence if evidence is not None else self.proposal_evidence
        policy = self.connector.pinned_policy(evidence.references) if evidence is not None else None
        return gate.judge(gate.request(proposal, served_system(self.connector)), catalog=self.connector.catalog,
                          policy=policy, history=self.applied_requests(), now=datetime.now(timezone.utc),
                          **gate.plan_context(proposal))

    def judge_request(self, proposal: dict[str, Any]) -> dict[str, Any]:
        """One proposal's action request, saved first and then judged (Q11): the Response agent's proposal,
        the option the operator chose and the fixed order's answer all come here (Z1a)."""
        if not proposal.get("action_id"):
            proposal["action_id"] = "OP-" + secrets.token_hex(6).upper()
        # D69: the incident it answers, which a request can't be answered for while it is being decided
        proposal.setdefault("incident_id", self.analysis_incident or self.incidents.current_id())
        self.record_decision(proposal)  # U1: every decision has a record before it is judged
        self.store.save_request(gate.request(proposal, served_system(self.connector)), "requested")
        proposal["gate"] = self.judge_now(proposal)
        self.note_request(proposal, proposal["gate"]["outcome"])
        return proposal["gate"]

    def judge_proposal(self) -> bool:
        """One policy gate for the Response proposal: its action request is saved first, then judged.
        A denied request or a recommendation goes no further (False): it is recorded, shown and
        never sent. An automatic one goes on to bounded autonomy's gate; anything else waits for an
        exact approval."""
        proposal = self.response_state.get("proposal")
        if self.response_state["status"] != "completed" or proposal is None or proposal.get("mode") != self.connector.id:
            return True
        self.save_recommendations(proposal)
        if option_kinds.changes_nothing(proposal["action"], self.connector.catalog):
            self.record_decision(proposal)
            return True
        self.join_plan(proposal)
        result = self.judge_request(proposal)
        if proposal.get("option") == "own":
            self.save_draft_option(proposal)
        if result["outcome"] in {"automatic", "approval"}:
            return True
        denied = result["outcome"] == "denied"
        words = (f"the policy gate denied {proposal['action']} -> {proposal['target']}: {result['reason']}" if denied
                 else f"{proposal['action']} is saved as a recommendation for review: {result['reason']}")
        self.response_state.update({"status": "denied" if denied else "recommended", "gate": result,
                                    "message": words[0].upper() + words[1:] + "."})
        self.watch.note("agent", words)
        self.incident("denied" if denied else "recommended", words, refs={"proposals": [proposal["proposal_id"]]})
        self.close_incident("denied" if denied else "recommended", words)
        return False

    # ----- the Response agent's own options and plans (Q13, D35) -----

    def save_recommendations(self, proposal: dict[str, Any]) -> None:
        """Each operation the Response agent recommends that no connector declares: saved for a person
        to review, through the gate (which calls it a recommendation), and never sent."""
        for item in proposal.get("recommendations") or []:
            request = {**gate.request(proposal, served_system(self.connector)),
                       "action_id": "OP-" + secrets.token_hex(6).upper(), "operation": item["operation"],
                       "target": item["target"], "parameters": {}, "duration_seconds": None, "why": item["why"]}
            result = gate.judge(request, catalog=self.connector.catalog, policy=None, now=datetime.now(timezone.utc))
            self.store.save_request({**request, "gate": result}, "recommendation")
            words = f"{item['operation']} -> {item['target'] or 'no target'} is saved as a recommendation for review"
            self.watch.note("agent", words)
            self.incident("recommended", words, refs={"proposals": [proposal["proposal_id"]]})

    def draft_options_path(self) -> Any:
        path = getattr(self.store, "path", None)
        return None if path in (None, ":memory:") else Path(path).parent / "options.draft.json"

    def save_draft_option(self, proposal: dict[str, Any]) -> None:
        """An option the Response agent made is saved as a draft (D35), approved or not: its steps'
        operations, timing and values, never its targets (each run's evidence names them). A person
        reviews and pins a draft to make it a listed option (`bounded-agent review`)."""
        path = self.draft_options_path()
        if path is None:
            return
        steps = [{key: step[key] for key in ("operation", "parameters", "duration_seconds", "when", "within_seconds")}
                 for step in proposal.get("steps") or []]
        name = "opt-" + hashlib.sha256(json.dumps(steps, sort_keys=True).encode()).hexdigest()[:10]
        now = datetime.now(timezone.utc).isoformat()
        try:
            drafts = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"options": []}
            options = [item for item in drafts.get("options") or [] if type(item) is dict]
        except (OSError, ValueError):
            options = []
        found = next((item for item in options if item.get("name") == name), None)
        if found is None:
            options.append({"name": name, "system": served_system(self.connector), "steps": steps,
                            "reason": str(proposal.get("reason") or "")[:300], "first_seen": now, "last_seen": now,
                            "times": 1})
        else:
            found.update(last_seen=now, times=int(found.get("times") or 0) + 1)
        try:
            path.write_text(json.dumps({"options": options[-20:]}, indent=2) + "\n", encoding="utf-8")
        except OSError:
            self.watch.note("warn", "the Response agent's option could not be saved as a draft")

    def plan_view(self) -> dict[str, Any] | None:
        self.expire_plan()
        plan = self.plan_progress
        if plan is None:
            return None
        step = plan["steps"][plan["next"] - 1]
        return {"plan_id": plan["plan_id"], "step": f"{plan['next']} of {len(plan['steps'])}",
                **{key: step[key] for key in ("operation", "target", "parameters", "duration_seconds", "when",
                                              "within_seconds")},
                "deadline": plan["deadline"]}

    def expire_plan(self) -> None:
        plan = self.plan_progress
        if plan is not None and plan["deadline"] and datetime.now(timezone.utc) >= datetime.fromisoformat(plan["deadline"]):
            self.plan_progress = None
            self.watch.note("agent", f"the activity didn't continue within the plan's time, so its step "
                                     f"{plan['next']} isn't proposed and the plan ends")

    def join_plan(self, proposal: dict[str, Any]) -> None:
        """A proposal that is the approved plan's next step (the same operation and target) carries the
        plan: its place in it, its steps for the gate, and, for an option the Response agent made, the
        approval it still needs."""
        self.expire_plan()
        plan = self.plan_progress
        if plan is None or proposal.get("option") == "own":
            return
        step = plan["steps"][plan["next"] - 1]
        if (proposal["action"], proposal["target"]) == (step["operation"], step["target"]):
            proposal.update(plan_id=plan["plan_id"], step=plan["next"], steps=plan["steps"], plan_own=plan["own"])

    def continue_own_plan(self, proposal: dict[str, Any]) -> None:
        """After a plan's step is verified: its next step waits for the next analysis, from fresh
        evidence. `after` asks for that analysis now; `if_continues` waits for new flagged activity
        within its time and then ends. Nothing is approved or run here."""
        steps, done = proposal.get("steps") or [], int(proposal.get("step") or 1)
        if done >= len(steps):
            if len(steps) > 1:
                self.watch.note("agent", f"the plan's last step ({proposal['action']}) is verified; the plan is done")
            self.plan_progress = None
            return
        following = steps[done]
        now = datetime.now(timezone.utc)
        self.plan_progress = {
            "plan_id": proposal.get("plan_id") or proposal["action_id"], "steps": steps, "next": done + 1,
            "own": proposal.get("option") == "own" or proposal.get("plan_own") is True,
            "deadline": (now + timedelta(seconds=following["within_seconds"])).isoformat()
            if following["when"] == "if_continues" else None}
        words = (f"step {done} of {len(steps)} is verified; step {done + 1} ({following['operation']} -> "
                 f"{following['target']}) is proposed "
                 + ("from fresh evidence now" if following["when"] == "after" else
                    f"only if the activity goes on within {following['within_seconds']} seconds"))
        self.watch.note("agent", words)
        self.incident("plan_continued", words, refs={"proposals": [proposal["proposal_id"]]})
        if following["when"] == "after":
            self.watch.continue_plan(proposal["proposal_id"], following["operation"])

    def rival_proposal(self, proposal: dict[str, Any]) -> dict[str, Any] | None:
        """SPEED-4: a proposal of another running analysis (the primary one, or one beside it) on the same target."""
        mine = self.slot()
        for slot in (self.primary, *self.side_running()):
            other = slot.response_state.get("proposal") if slot is not mine else None
            running = slot is self.primary and self.analysis_running() or slot is not self.primary
            if (other and running and other is not proposal and other.get("target") and other.get("target") == proposal.get("target")
                    and not option_kinds.changes_nothing(other.get("action"), self.connector.catalog)):
                return other
        return None

    async def try_autonomy(self, contain_rule: str | None = None) -> bool:
        """After Response: run the proposal under a policy grant if every gate check passes.

        Returns True when the Execution agent started. Otherwise the proposal waits for the operator, and
        the response state says why autonomy declined.
        """
        proposal = self.response_state.get("proposal")
        if (self.response_state["status"] != "completed" or proposal is None or proposal.get("mode") != self.connector.id
                or option_kinds.changes_nothing(proposal["action"], self.connector.catalog) or proposal.get("approval_required") is not True):
            return False
        async with self.review_lock:
            if self.response_state["proposal"] is not proposal or self.response_state["operator_choice"] is not None:
                return False
            now = datetime.now(timezone.utc)
            evidence, report = self.proposal_evidence, self.investigation_state.get("report") or {}
            policy = self.connector.pinned_policy(evidence.references) if evidence is not None else None
            current = await self.proposal_is_current()
            result = autonomy.gate(
                mode=self.autonomy_mode, store_available=self.store.available, policy=policy,
                policy_pinned=policy is not None, proposal=proposal, report=report, current=current,
                executing=self.executor_state["status"] == "running" or self.rollback_state["status"] == "running",
                ledger=self.autonomy_ledger(now, policy), now=now, catalog=self.connector.catalog,
                window_minutes=self.watch.settings.window_minutes, history=self.history_check(proposal, policy),
                contain_rule=contain_rule)
            refusal = self.write_refusal()
            if result["authorized"] and refusal is not None:
                result = {**result, "authorized": False, "reason": refusal}
            rival = self.rival_proposal(proposal)  # SPEED-4: two analyses, one target
            if result["authorized"] and rival is not None:
                result = {**result, "authorized": False, "reason": f"another analysis proposes {rival['action']} on the "
                                                                   f"same target, {proposal['target']}: it waits for you"}
            passed = sum(1 for item in result["checks"] if item["passed"])
            self.step("gate", f"automatic checks: {passed} of {len(result['checks'])} passed"
                      + ("" if result["authorized"] else f"; it waits for a person: {str(result['reason'])[:140]}"))
            if not result["authorized"]:
                self.decline_autonomy(proposal, result, policy)
                return False
            grant = await self.grants.issue(proposal, report, evidence, kind="policy")
            if grant is None or not await self.proposal_is_current():
                self.grants.clear()
                self.decline_autonomy(proposal, {**result, "authorized": False, "reason":
                                                 "the policy grant could not be issued: the proposal, the policy or "
                                                 "the evidence changed"}, policy)
                return False
            # The budget is reserved before anything runs; an unwritable ledger means no autonomy.
            if not self.store.record_autonomy(now, proposal["proposal_id"], proposal["action"], "authorized"):
                self.grants.clear()
                self.decline_autonomy(proposal, {**result, "authorized": False,
                                                 "reason": "the ledger of automatic actions could not be written"}, policy)
                return False
            audit_id = "AUD-" + secrets.token_hex(6).upper()
            try:
                deps.RuntimeJournal().append("audit", {
                    "audit_id": audit_id, "created_at": now.isoformat(),
                    "event_type": "autonomy_authorized", "subject_id": proposal["proposal_id"],
                    "details": json.dumps({
                        "action": proposal["action"], "target": proposal["target"], "run": proposal["run_id"],
                        "report": proposal["report_id"], "evidence": proposal["evidence_digest"],
                        "sequence": proposal["event_sequence"], "policy": self.connector.policy_id,
                        "version": proposal["policy_version"], "sha256": proposal["policy_sha256"],
                        "grant": "policy", "grant_expires_at": self.grants.expiry(grant),
                        "checks": [item["check"] for item in result["checks"] if item["passed"]]},
                        separators=(",", ":"))})
            except (OSError, ValueError):
                self.grants.clear()
                self.store.record_autonomy(now, proposal["proposal_id"], proposal["action"], "not_started")
                self.decline_autonomy(proposal, {**result, "authorized": False,
                                                 "reason": "the authorization could not be recorded"}, policy)
                return False
            self.grant = grant
            self.history_automatic(proposal, result)
            approvals.resolve(proposal["proposal_id"], "policy")
            self.response_state.update({
                "status": "reviewed", "operator_choice": "policy",
                "autonomy": {"authorized": True, "reason": None, "checks": result["checks"], "audit_id": audit_id},
                "message": (f"Authorized automatically by policy: {proposal['action']} passed all "
                            f"{len(result['checks'])} checks. The Execution agent applies and verifies it; its undo "
                            "still needs your approval.")})
            self.incident("authorized", f"automatic: authorized {proposal['action']} -> {proposal['target']} "
                                        f"by policy: all {len(result['checks'])} checks passed",
                          stage="authorized", refs={"proposals": [proposal["proposal_id"]], "audits": [audit_id]})
            self.start_execution(proposal, authorized_by="policy")
            self.watch.note("agent", f"automatic: authorized {proposal['action']} -> {proposal['target']} "
                                     "by policy; the Execution agent started")
            return True

    def decline_autonomy(self, proposal: dict[str, Any], result: dict[str, Any], policy: Any) -> None:
        """Leave the proposal for the operator, saying why autonomy declined it."""
        self.response_state["autonomy"] = {"authorized": False, "reason": result["reason"],
                                           "checks": result["checks"]}
        # It waits for a person whatever the gate judged (found live, revision 12: a request the gate
        # judged automatic stayed `automatic` in the store while it waited, and after it lapsed).
        self.note_request(proposal, "approval")
        self.history_automatic(proposal, result)
        # Worth a line only when autonomy could have acted: an eligible action with the switch on.
        if proposal["action"] in autonomy.eligible_actions(policy, self.connector.catalog) and self.autonomy_on():
            self.watch.note("wait", f"not automatic: {proposal['action']}: {result['reason']}; "
                                     "it waits for your approval")
            self.incident("autonomy_declined", f"not automatic: {proposal['action']}: {result['reason']}",
                          refs={"proposals": [proposal["proposal_id"]]})

    def note_autonomy_outcome(self, proposal: dict[str, Any]) -> None:
        """Record how an autonomous execution ended in the autonomy ledger."""
        if self.executor_state.get("authorized_by") == "policy":
            self.store.record_autonomy(datetime.now(timezone.utc), proposal["proposal_id"], proposal["action"],
                                       self.executor_state["status"])
