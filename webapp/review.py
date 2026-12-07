"""The operator's review of a proposal: approve, reject, or choose another checked alternative.

Approval issues the one-use grant. A rejection makes Response re-think (Q26, D41): when a model
is set up and the analysis's budget allows, Response runs once more on the same capture while it is
current (else after a fresh Investigation), with the incident's rejected options (and the operator's
reasons, as data) in its input; trusted code refuses a pick that repeats a rejected option, one more
disruptive than the least disruptive one rejected (FIX-5, D65), or one as disruptive that doesn't say why,
and the new proposal passes the policy gate like any other. At
most two re-thinks per incident: after a third rejection Bounded Response stops proposing. Without a model, with its
analysis's budget or today's spent (FINAL-02), or when the re-think fails, trusted code answers in a fixed order
instead: the next less disruptive eligible response, then the same once more, then Bounded Response stops proposing.
"""

from __future__ import annotations

import json
import secrets
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

import asyncio

from product import decision_history
from product import option_kinds
from product import response as response_module
from product.approvals import approvals
from product.comparison import less_disruptive_eligible
from product.response import options_by_code, questions_by_code, rationale_by_code, written
from webapp import deps, permanence
from webapp.state import Stage

# What belongs to the replaced proposal alone: its request, the gate's answer to it, its plan and who chose it.
OWN_FIELDS = ("selected_by", "replaces_selected_by", "after_rejection", "agent_note", "rejected_actions",
              "action_id", "gate", "plan_id", "step", "plan_own", "option_name", "rethink", "fixed_order")
ALLOWED = {"automatic", "approval"}  # the gate's outcomes that let a request wait for a person
MAX_REASON = 300  # a rejection's reason (Q26a): the operator's note, data, never an instruction
MAX_RETHINKS = 2  # Q26c: re-thought proposals per incident; after a third rejection Bounded Response stops proposing


# DASH-11: what a person is told when their approval couldn't be confirmed against the system as it is now.
RENEWING = ("Your approval couldn't be confirmed against the system as it is now, so Bounded Response reads it again: "
            "the same request comes back here on the latest evidence for you to approve once more.")


def clean_reason(value: Any) -> str | None:
    """A rejection's reason as it is kept: control characters removed, at most 300 characters;
    None for none. ValueError for a value that isn't text."""
    if value is None:
        return None
    if type(value) is not str:
        raise ValueError("A reason is text.")
    text = " ".join("".join(character if character.isprintable() else " " for character in value).split())
    return text[:MAX_REASON] or None


class Review(Stage):
    """`/api/response/review` and `/api/response/choose`."""

    async def response_review(self, request: Request) -> Any:
        async with self.review_lock:
            return await self.record_response_review(request)

    def alternative_proposal(self, proposal: dict[str, Any], candidate: dict[str, Any], reason: str,
                             **fields: Any) -> dict[str, Any]:
        """A proposal for another option of the same comparison; trusted code, no model.

        It keeps the replaced proposal's report, evidence digest, policy, comparison and expiry, so
        the grant authority checks it exactly as it checks a model's proposal.
        """
        comparison = proposal["observed_comparison"]
        affected = "; ".join(f"{item['function']}: {item['effect']}" for item in candidate["affected_functions"])
        kept = {key: value for key, value in proposal.items() if key not in OWN_FIELDS}
        support = (candidate["supporting_event_ids"] or proposal["event_ids"])[:12]
        # SKILL-3 (D66): its rationale, the other options and its open questions come from the comparison, never
        # from the replaced proposal, and the text fields are written from them.
        return written({**kept, "proposal_id": "DEC-" + secrets.token_hex(6).upper(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "action_id": "OP-" + secrets.token_hex(6).upper(),  # its own request: its own operation ID
                "action": candidate["action"], "target": candidate["target"],
                # The option's usual values (a targeted option's); one with an exact target takes none.
                "parameters": dict(candidate.get("parameters") or {}),
                "duration_seconds": candidate.get("duration_seconds"), "option": "listed", "steps": [],
                "recommendations": [], "why_more_disruptive": None,
                "rationale": rationale_by_code(candidate, reason, events=candidate["supporting_event_ids"][-6:]),
                "mission_impact": f"{candidate['mission_disruption']} Affected functions: {affected or 'none'}."[:1000],
                "other_options": options_by_code(comparison, candidate["action"],
                                                 [item["action"] for item in comparison["candidates"]
                                                  if not option_kinds.core(item["action"])]),
                "open_questions": questions_by_code(comparison, "No model weighed this option: trusted code built "
                                                                "it from the comparison."),
                "event_ids": support,
                "preconditions": ["The fresh system state still equals the approved capture.",
                                  f"{candidate['action']} is not already in effect.",
                                  "The Execution agent rechecks the policy, the grant and this action's own "
                                  "preconditions before any write."],
                "approval_required": True,
                # The two-step plan comes from the comparison, never from the replaced proposal.
                "plan_next": candidate.get("enables"),
                "replaces_proposal_id": proposal["proposal_id"],
                "less_disruptive_eligible": less_disruptive_eligible(
                    comparison, candidate["action"]),
                **fields})

    def after_rejection(self, proposal: dict[str, Any]) -> dict[str, Any] | None:
        """What Bounded Response proposes when the operator rejects a control, or None to stop proposing.

        First the next less disruptive option that trusted code's checks find eligible and
        able to stop the observed activity, skipping what this operator already rejected. When
        there is none, Bounded Response's own recommendation once more; rejecting that ends it. An action
        the operator chose themselves is never suggested back to them. No model is called.
        """
        if (proposal.get("mode") != self.connector.id or option_kinds.changes_nothing(proposal["action"], self.connector.catalog)
                or proposal.get("after_rejection") == "resuggested" or self.proposal_evidence is None):
            return None
        comparison = proposal["observed_comparison"]
        rejected = [*proposal.get("rejected_actions", []), proposal["action"]]
        policy = self.proposal_evidence.references.lookup("response_policies", self.connector.policy_id)
        if policy.get("status") != "ok":
            return None
        lesser = set(less_disruptive_eligible(comparison, proposal["action"])) - set(rejected)
        eligible = [item for item in comparison["candidates"] if item["action"] in lesser
                    and self.connector.catalog.selectable(item["action"], policy["record"]) is None]
        # U3: an option that was rejected or failed before for the same unit comes after the others.
        for candidate in sorted(eligible, key=lambda item: (decision_history.cautioned(
                proposal.get("precedents"), item["action"], item["target"]) is not None, -item["disruption_rank"])):
            followup = self.alternative_proposal(
                proposal, candidate,
                f"The operator rejected {proposal['action']} ({proposal['proposal_id']}). {candidate['action']} is "
                "the next less disruptive response that trusted code's checks find eligible and able to stop "
                f"the observed activity. {candidate['could_stop']}",
                selected_by="application", after_rejection="less_disruptive", rejected_actions=rejected,
                agent_note=f"You rejected {proposal['action']}. This is the next less disruptive response that "
                           "would still stop the observed activity.")
            if self.judge_request(followup)["outcome"] in ALLOWED:
                return followup
        if proposal.get("selected_by") == "operator":
            return None
        kept = {key: value for key, value in proposal.items() if key not in ("action_id", "gate", "fixed_order")}
        again = {**kept, "proposal_id": "DEC-" + secrets.token_hex(6).upper(),
                "action_id": "OP-" + secrets.token_hex(6).upper(), "selected_by": "application",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "replaces_proposal_id": proposal["proposal_id"],
                "after_rejection": "resuggested", "rejected_actions": rejected,
                "agent_note": f"You rejected {proposal['action']}. The checks find no less disruptive response "
                              "that would stop the observed activity, so Bounded Response suggests it once more. "
                              "Rejecting it again ends this response; monitoring continues."}
        return again if self.judge_request(again)["outcome"] in ALLOWED else None

    async def response_choose(self, request: Request) -> Any:
        """C6c: the operator picks another checked option; trusted code builds its proposal.

        The new proposal keeps the model proposal's evidence, digest, policy, comparison and
        expiry. Only a policy-allowed, executable, approval-required option whose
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
            proposal = self.response_state["proposal"]
            if (self.response_state["status"] != "completed" or proposal is None or proposal.get("mode") != self.connector.id
                    or self.response_state["operator_choice"] is not None or self.executor_state["status"] == "running"
                    or self.rollback_state["status"] == "running"
                    or data["proposal_id"] != proposal["proposal_id"]):
                return JSONResponse({"error": f"No pending {self.connector.id} proposal to choose from."}, status_code=409)
            deciding = self.refuse_deciding(proposal)
            if deciding is not None:
                return deciding
            comparison = proposal["observed_comparison"]
            candidate = next((item for item in comparison["candidates"] if item["action"] == data["action"]), None)
            if option_kinds.core(data["action"]):  # OPT-5 (D82): a choice that changes nothing runs at once
                return self.choose_observe(request, proposal, candidate, data)
            policy: Any = self.proposal_evidence.references.lookup("response_policies", self.connector.policy_id) \
                if self.proposal_evidence is not None else {}
            # A targeted option may be aimed at any target the evidence names for it.
            named = (candidate or {}).get("targets") or [(candidate or {}).get("target")]
            if (candidate is None or option_kinds.changes_nothing(data["action"], self.connector.catalog)
                    or (data["action"], data["target"]) == (proposal["action"], proposal["target"])
                    or data["target"] not in named or not candidate["preconditions_hold"]
                    or not candidate["executable"] or policy.get("status") != "ok"
                    or self.connector.catalog.selectable(data["action"], policy["record"]) is not None):
                return JSONResponse({"error": "That option is not eligible now."}, status_code=409)
            if not await self.proposal_is_current():
                return JSONResponse({"error": "Proposal expired or evidence changed."}, status_code=409)
            support = [event_id for event_id in candidate["supporting_event_ids"]] if (
                data["target"] == candidate["target"]) else []
            chosen = self.alternative_proposal(
                proposal, {**candidate, "target": data["target"], "supporting_event_ids": support},
                f"Operator selected {data['action']} from the comparison trusted code checked, "
                f"instead of the proposed {proposal['action']} ({proposal['proposal_id']}). "
                f"{candidate['could_stop']}",
                selected_by="operator",
                # What the operator chose instead of: a model's proposal, or trusted code's
                # monitoring when Investigation found routine activity.
                replaces_selected_by=proposal.get("selected_by") or "model",
                **({"rejected_actions": proposal["rejected_actions"]} if proposal.get("rejected_actions") else {}))
            # The gate judges the chosen request as it judges a model's (found in section Z: it wasn't).
            judged = self.judge_request(chosen)
            if judged["outcome"] not in ALLOWED:
                return JSONResponse({"error": f"The policy gate refuses it: {judged['reason']}."}, status_code=409)
            try:
                deps.RuntimeJournal().append("audit", {
                    "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "event_type": f"{self.connector.id}_operator_selected", "subject_id": chosen["proposal_id"],
                    "details": json.dumps({"selected_by": "operator", "action": chosen["action"],
                                           "target": chosen["target"], "replaced_proposal": proposal["proposal_id"],
                                           "replaced_action": proposal["action"],
                                           "replaced_selected_by": chosen["replaces_selected_by"],
                                           "source": self.source_of(request),
                                           "run": chosen["run_id"], "evidence": chosen["evidence_digest"]},
                                          separators=(",", ":"))})
            except (OSError, ValueError):
                return JSONResponse({"error": "Operator selection could not be recorded."}, status_code=503)
            self.note_request(proposal, "cleared", reason="the operator chose another option")
            approvals.offer(chosen, deps.RuntimeJournal())
            self.response_state.update({"proposal": chosen, "approval_request": None, "autonomy": None,
                                        "message": f"Operator selected {chosen['action']}. Approve it to execute, "
                                              "or reject it."})
            where = self.where(request)
            self.watch.note("agent", f"operator chose {chosen['action']} instead of {proposal['action']}{where}: "
                                     "awaiting your approval")
            self.incident("operator_chose", f"the operator chose {chosen['action']} instead of {proposal['action']}{where}",
                          stage="proposed", refs={"proposals": [chosen["proposal_id"]]}, action=chosen["action"],
                          source=self.source_of(request))
            return JSONResponse(deepcopy(self.response_state), headers={"Cache-Control": "no-store"})

    async def record_response_review(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 2048:
                return JSONResponse({"error": "Request too large."}, status_code=413)
            body.extend(chunk)
        try:
            data = json.loads(body)
            if (type(data) is not dict or not {"proposal_id", "action", "target", "choice"} <= set(data)
                    or set(data) - {"proposal_id", "action", "target", "choice", "execute", "reason", "acknowledged"}
                    or data["choice"] not in {"approve", "reject"}
                    or type(data.get("execute", False)) is not bool
                    or type(data.get("acknowledged", False)) is not bool
                    or ("reason" in data and data["choice"] != "reject")
                    or any(type(data[key]) is not str for key in ("proposal_id", "action", "target", "choice"))):
                raise ValueError("Supply the displayed proposal, action, target, and choice.")
            data["reason"] = clean_reason(data.get("reason"))
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Invalid operator decision."}, status_code=400)
        return await self.answer_card(data, self.source_of(request))

    async def answer_card(self, data: dict[str, Any], source: str) -> Any:
        """The operator's answer to the proposal on the card, from a route or from the queue of answers (DASH-11): taken
        now while a control runs, and run as soon as it ends; an approval that finds the system changed under it has
        its request read again, to come back on newer evidence."""
        proposal = self.response_state.get("proposal")
        pending = (self.response_state["status"] == "completed" and self.response_state["operator_choice"] is None
                   and proposal is not None and proposal.get("proposal_id") == data["proposal_id"])
        if pending and self.answer_busy("card") and proposal is not None:
            return self.queue_answer("card", proposal.get("action_id") or proposal["proposal_id"], data["choice"], data,
                                     source, f"{proposal['action']} -> {proposal['target']}")
        reply = await self.review_decision(data, source=source)
        if (reply.status_code == 409 and data["choice"] == "approve" and json.loads(reply.body).get("changed")
                and proposal is not None and proposal.get("approval_required")):
            self.renew(proposal, "its evidence changed")
            return JSONResponse({"renewing": True, "id": proposal.get("action_id"), "message": RENEWING},
                                status_code=202)
        return reply

    async def review_decision(self, data: dict[str, Any], *, source: str = "dashboard") -> Any:
        """The operator's checked decision on the proposal in the slot (also reached from the inbox, Q12),
        from the dashboard, the terminal or the hub (Q20a): the same checks, and the source recorded."""
        proposal = self.response_state["proposal"]
        if (self.response_state["status"] != "completed" or proposal is None
                or self.response_state["operator_choice"] is not None):
            return JSONResponse({"error": "No pending Response proposal exists."}, status_code=409)
        deciding = self.refuse_deciding(proposal)
        if deciding is not None:
            return deciding
        if any(data[key] != proposal[key] for key in ("proposal_id", "action", "target")):
            return JSONResponse({"error": "Operator decision does not match this proposal."}, status_code=409)
        if not await self.proposal_is_current():
            if self.response_state["proposal"] is proposal:
                self.response_state.update({"status": "stale_evidence", "stale_reason": self.stale_reason(proposal),
                                            "message": "Proposal expired or evidence changed."})
            return JSONResponse({"error": "Proposal expired or evidence changed.", "changed": True}, status_code=409)
        choice = data["choice"]
        # OPT-7 (D74): a change with no undo is approved only with the person's acknowledgement, wherever they answer
        if choice == "approve" and permanence.no_undo(self.connector.catalog, proposal["action"])                 and data.get("acknowledged") is not True:
            return JSONResponse({"error": permanence.ACKNOWLEDGE, "acknowledge": True}, status_code=409)
        # Only a registered control gets a grant; monitoring is acknowledged without one.
        control_approval = choice == "approve" and not option_kinds.changes_nothing(proposal["action"], self.connector.catalog)
        refusal = self.write_refusal() if control_approval else None
        if refusal is not None:
            return JSONResponse({"error": refusal}, status_code=409)
        if control_approval:  # the gate runs again before an approved request does (D36), on the card too
            judged = self.judge_now(proposal)
            if judged["outcome"] not in ALLOWED:
                self.note_request({**proposal, "gate": judged}, judged["outcome"])
                approvals.withdraw(judged["reason"])
                self.response_state.update({"status": "denied", "gate": judged,
                                            "message": f"The policy gate refuses it now: {judged['reason']}."})
                return JSONResponse({"error": f"The policy gate refuses it now: {judged['reason']}."},
                                    status_code=409)
        if control_approval:
            self.grant = await self.grants.issue(proposal, self.investigation_state["report"],
                                                            self.proposal_evidence)
            if self.grant is None or not await self.proposal_is_current():
                self.grant = None
                self.grants.clear()
                return JSONResponse({"error": "Reviewed policy, proposal, or evidence changed.", "changed": True},
                                    status_code=409)
        event_type = f"{self.connector.id}_" + ("response_rejected" if choice == "reject" else
                                     "response_approved" if proposal["approval_required"] else "response_acknowledged")
        details = json.dumps({"choice": choice,
            "run": proposal["run_id"], "report": proposal["report_id"],
            "action": proposal["action"], "target": proposal["target"],
            "evidence": proposal["evidence_digest"], "sequence": proposal["event_sequence"],
            "policy": self.connector.policy_id, "version": proposal["policy_version"],
            "sha256": proposal["policy_sha256"], "policy_reviewed": True,
            "grant_issued": control_approval,
            "grant_expires_at": self.grants.expiry(self.grant) if control_approval and self.grant else None,
            "source": source, **({"reason": data["reason"]} if data.get("reason") else {}),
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
            if control_approval:
                self.grant = None
                self.grants.clear()
            return JSONResponse({"error": "Operator decision could not be recorded."}, status_code=503)
        approvals.resolve(proposal["proposal_id"], choice)
        refs = {"proposals": [proposal["proposal_id"]], "audits": [audit_id]}
        where = "" if source == "dashboard" else f" from the {source}"
        self.note_request(proposal, "approved" if choice == "approve" else "rejected", source=source,
                          **({"reason": data["reason"]} if data.get("reason") else {}))
        if control_approval:
            self.incident("approved", f"the operator approved {proposal['action']} -> {proposal['target']}{where}; "
                                      "a one-use grant is held by the server", stage="approved", refs=refs,
                          source=source)
        elif choice == "approve":
            self.incident("acknowledged", f"the operator acknowledged continued monitoring{where}", refs=refs,
                          source=source)
        else:
            reason = f" (their reason, as they wrote it: \"{data['reason']}\")" if data.get("reason") else ""
            self.incident("rejected", f"the operator rejected {proposal['action']}{where}{reason}", refs=refs,
                          source=source)
        if self.response_state.get("approval_request"):
            self.response_state["approval_request"] = approvals.status(proposal["proposal_id"])
        self.response_state.update({"status": "reviewed", "operator_choice": choice,
                                    "message": (f"Exact {self.connector.id} {proposal['action']} approved; a one-use grant is "
                                                "held by the server. Run the Execution agent to apply and verify it."
                                                if control_approval else
                                                f"{self.connector.id.capitalize()} review recorded. No control grant issued.")})
        self.executor_state.update({"status": "ready" if control_approval else "blocked",
                                    "message": f"Approved exact {proposal['action']} is ready for the Execution agent."
                                    if control_approval else f"No {self.connector.id} control grant issued.",
                                    "trace": [], "result": None})
        if control_approval and data.get("execute", False):
            self.start_execution(proposal)
            self.response_state["message"] = (
                f"Exact {self.connector.id} {proposal['action']} approved and the Execution agent started. "
                "See Outcome for its checks and result.")
            self.watch.note("agent", f"operator approved {proposal['action']}; the Execution agent started")
        elif choice == "reject":
            self.answer_rejection(proposal, data.get("reason"))
        return JSONResponse(deepcopy(self.response_state), headers={"Cache-Control": "no-store"})

    # ----- re-thinking after a rejection (Q26) -----

    def incident_rejections(self) -> dict[str, Any]:
        """The open incident's rejected options, oldest first, and how many re-thinks it has had."""
        incident = (self.incidents.current or {}).get("incident_id") or "none"
        store = self.__dict__.setdefault("rejected_options", {})
        if list(store) != [incident]:
            store.clear()
        return store.setdefault(incident, {"rejections": [], "rethinks": 0})

    def can_rethink(self) -> bool:
        """A model is set up, the analysis's budget has a call left, today's isn't spent, and Investigation's report
        is held."""
        return self.rethink_refusal(self.app.state.analysis_budget, self.investigation_state.get("report")) is None

    def rethink_refusal(self, budget: Any, report: dict[str, Any] | None) -> str | None:
        """Why an analysis with this budget and report can't re-think, in words; None when it can (FIX-14: each
        reason said as it is, not one line for all)."""
        if getattr(self, "paused", False):
            return "the instance is disabled"
        if not deps.model_configured():
            return "no model is set up"
        if report is None:
            return "its analysis's report wasn't kept"
        if budget is None or budget.calls >= budget.call_limit:
            return "its analysis has no model call left"
        if self.watch.day_budget.spent():  # FINAL-02 (D85): no model call until the day's budget frees
            return self.watch.day_budget.words()
        return None

    def answer_rejection(self, proposal: dict[str, Any], reason: str | None = None) -> None:
        """Answer a rejected proposal, under review_lock: re-think, stop proposing, or the fixed order."""
        if option_kinds.changes_nothing(proposal["action"], self.connector.catalog):
            return  # nothing was proposed to change, so there is nothing to step down from
        held = self.incident_rejections()
        rejections = held["rejections"]
        rejections.append({"action": proposal["action"], "target": proposal["target"],
                           "parameters": dict(proposal.get("parameters") or {}),
                           "duration_seconds": proposal.get("duration_seconds"),
                           "disruption_rank": response_module.rank_of(proposal.get("observed_comparison") or {},
                                                                      proposal["action"]),
                           "reason": reason})
        if held["rethinks"] >= MAX_RETHINKS:
            self.response_state["message"] = (f"Rejected. You rejected {len(rejections)} proposals in this incident, "
                                              f"{MAX_RETHINKS} of them re-thought, so Bounded Response stops proposing; it goes "
                                              "on watching and proposes again only if new activity needs it.")
            self.watch.note("agent", f"operator rejected {proposal['action']}; after {len(rejections)} rejections "
                                     "Bounded Response stops proposing and keeps watching")
            self.close_incident("rejected", f"the operator rejected {len(rejections)} proposals; Bounded Response stops "
                                            "proposing and keeps watching")
            return
        if self.can_rethink():
            held["rethinks"] += 1
            self.start_rethink(proposal, [dict(item) for item in rejections], held["rethinks"])
            return
        self.fixed_followup(proposal)

    def start_rethink(self, proposal: dict[str, Any], rejections: list[dict[str, Any]], number: int) -> None:
        self.response_state["message"] = "Rejected. The Response agent re-thinks, without the options you rejected."
        self.watch.note("agent", f"operator rejected {proposal['action']}; the Response agent re-thinks "
                                 f"({number} of {MAX_RETHINKS} re-thinks in this incident)")
        self.incident("rethinking", f"the Response agent re-thinks after the rejection of {proposal['action']} "
                                    f"(re-think {number} of {MAX_RETHINKS})")
        task = asyncio.create_task(self.decided_rethink(proposal, rejections, number))
        self.app.state.analysis_task = task  # the watch starts no other analysis meanwhile
        self.watch.manual_seen = True  # Bounded Response's own analysis, not a manual one (found live)

    async def decided_rethink(self, proposal: dict[str, Any], rejections: list[dict[str, Any]], number: int) -> None:
        with self.deciding_incident(proposal.get("incident_id") or self.incidents.current_id(), "the Response agent's re-think"):
            await self.run_rethink(proposal, rejections, number)

    async def run_rethink(self, proposal: dict[str, Any], rejections: list[dict[str, Any]], number: int) -> None:
        """Response again, on the same capture while it is current, else after a fresh Investigation;
        then the gate, as for any proposal. A failure or a refused pick falls back to the fixed order."""
        token = response_module.REJECTIONS.set(rejections)
        fresh = False
        budget = self.app.state.analysis_budget
        before = budget.calls if budget is not None else 0
        try:
            reply = await self.begin_response()
            if reply.status_code == 202:
                await self.app.state.response_task
            elif reply.status_code == 409 and self.response_state.get("status") == "stale_evidence":
                # The capture moved on: a fresh Investigation, then Response with the same rejections.
                self.record_calls(budget, before)
                fresh = True
                settings = deps.load_settings()
                started = await self.launch_investigation(self.investigation_state["report"]["window_minutes"],
                                                          settings, auto=True)
                budget, before = self.app.state.analysis_budget, 0
                if started.status_code == 202 and self.app.state.analysis_task is not None:
                    await self.app.state.analysis_task
                    if self.response_state.get("status") == "completed" and self.response_state.get("proposal"):
                        return  # the fresh analysis judged its proposal and asked for approval, or applied it
        except Exception:
            self.response_state.update({"status": "unavailable", "proposal": None})
        finally:
            response_module.REJECTIONS.reset(token)
            self.record_calls(budget, before)
        if (fresh and self.response_state.get("status") != "completed") or (
                fresh and self.response_state.get("proposal") is None):
            # The evidence moved on, so the rejected proposal's fixed-order answer would be stale too.
            why = self.response_state.get("message") or "The Response agent couldn't re-think."
            self.watch.note("agent", f"the re-think's fresh analysis gave no proposal ({why[:160]}); Bounded Response stops "
                                     "proposing and keeps watching")
            self.response_state["message"] = ("Rejected. The Response agent's second look found nothing to propose, so Bounded Response "
                                              "stops proposing and keeps watching.")
            self.close_incident("stood_down", "the re-think found nothing to propose; Bounded Response keeps watching")
            return
        if self.response_state.get("status") != "completed" or self.response_state.get("proposal") is None:
            why = self.response_state.get("message") or "The Response agent couldn't re-think."
            self.watch.note("agent", f"the re-think gave no proposal ({why[:160]}); the fixed order answers")
            self.response_state.update({"status": "reviewed", "operator_choice": "reject", "proposal": proposal})
            async with self.review_lock:
                self.fixed_followup(proposal)
            return
        self.response_state["proposal"]["rethink"] = number
        self.note_response_outcome()
        if not self.judge_proposal():
            return
        if await self.try_autonomy():
            return
        await self.request_approval()

    def record_calls(self, budget: Any, before: int) -> None:
        """A re-think's model calls, in the ledger like any analysis's (found live, revision 12)."""
        if budget is not None and budget.calls > before:
            self.watch.ledger.record(self.watch.clock(), budget.calls - before)

    def fixed_followup(self, proposal: dict[str, Any]) -> None:
        """The fixed answer to a rejection, with no model call: the next less disruptive eligible
        response, the same once more, or no more proposals."""
        followup = self.after_rejection(proposal)
        audit_id = "AUD-" + secrets.token_hex(6).upper()
        if followup is not None:
            again = followup["after_rejection"] == "resuggested"
            try:
                deps.RuntimeJournal().append("audit", {
                    "audit_id": audit_id,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "event_type": f"{self.connector.id}_followup_proposed", "subject_id": followup["proposal_id"],
                    "details": json.dumps({"after_rejection": followup["after_rejection"],
                                           "action": followup["action"], "target": followup["target"],
                                           "rejected_proposal": proposal["proposal_id"],
                                           "rejected_action": proposal["action"],
                                           "run": followup["run_id"], "evidence": followup["evidence_digest"],
                                           "model_called": False}, separators=(",", ":"))})
            except (OSError, ValueError):
                self.note_request(followup, "cleared", reason="it could not be recorded")
                followup = None  # unrecorded, so not offered: the rejection stands as final
        if followup is None:
            self.response_state["message"] = ("Rejected. No control changed. Bounded Response stops proposing and keeps "
                                              "monitoring; it proposes again only if new suspicious activity appears.")
            self.watch.note("agent", f"operator rejected {proposal['action']}; Bounded Response stops proposing and "
                                     "keeps monitoring")
            self.close_incident("stood_down", "Bounded Response stops proposing and keeps watching")
            return
        approvals.offer(followup, deps.RuntimeJournal())
        self.response_state.update({"status": "completed", "operator_choice": None, "proposal": followup,
                                    "approval_request": None, "message": followup["agent_note"]})
        self.executor_state.update({"status": "idle", "message": "Approve a Response proposal first.",
                                    "trace": [], "result": None})
        self.watch.note("agent", f"operator rejected {proposal['action']}; " + (
            f"nothing less disruptive would stop the activity, so Bounded Response suggests {followup['action']} "
            "once more: awaiting your approval" if again else
            f"Bounded Response proposes the less disruptive {followup['action']}: awaiting your approval"))
        self.incident("followup", followup["agent_note"], stage="proposed", action=followup["action"],
                      refs={"proposals": [followup["proposal_id"]], "audits": [audit_id]})
