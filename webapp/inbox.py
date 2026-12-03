"""The inbox (revision 9, Q12, decision D36): requests wait in an inbox while Bounded Response goes on.

A proposal that waits for the operator's exact approval stays on the response card until new
activity needs an analysis. Then, instead of being replaced, it is parked here with everything its
approval needs (the proposal, Investigation's state and report, the capture it is bound to and its
approval request), the slot is cleared, and the analysis goes on; within the limits, bounded
autonomy answers the new activity as before.

- At most `MAX_WAITING` requests wait; a newer request for the same action and target replaces the
  older, and the oldest goes when the inbox is full. Each expires with its proposal.
- Approving one puts it back in the slot, runs the policy gate again (the policy, the target, the
  limits and the repeats so far), and goes through the same review as any proposal: the evidence
  must still be current, and the grant binds the exact request. Rejecting one drops it.
- Observe only and a change of the reviewed reference clear the inbox, as they clear held grants
  (D17); nothing in it can run after that.

Every move is saved on the request's record (`waiting`, `approved`, `rejected`, `expired`,
`cleared`). A request or an undo that expired unanswered is listed (Z1d) until a person dismisses it,
at most 24 hours; the list is in the store, so it survives a restart.

An approval given while another stage runs is answered `busy`, and the terminal, the hub and the dashboard send
it again (FIX-10). Until it goes, the watch starts no new analysis or follow-up (`approval_held`): found live with
the range, flags kept coming and each analysis began within a scan of the last one's end, so the approval found a
stage running at every try until its minute ran out. The hold lasts only while the approval is being sent again,
and never longer than that wait. That wait covers a whole analysis (one took nearly two minutes live), and the
inbox says which request is being approved, so no page offers to answer it again meanwhile.
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from time import monotonic
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from product import autonomy, countermeasures, gate, incidents
from product.approvals import approvals
from product.timeutil import timestamp
from webapp import deps
from webapp.review import clean_reason
from webapp.state import Stage

MAX_WAITING = 5
EXPIRED_FOR = timedelta(hours=24)  # Z1d: how long an undismissed expired request is listed
BY_A_PERSON = {"paused"}           # expired because a person disabled the instance: they know
SUMMARY_KEYS = ("action_id", "proposal_id", "action", "target", "parameters", "duration_seconds", "expires_at",
                "event_ids", "reason", "incident_id")
HOLD_GAP_SECONDS = 10   # the hold lapses this long after the approval's last try (the senders try every 2 s)
HOLD_MAX_SECONDS = 315  # and lasts at most this long in all: the senders give up after five minutes


class Inbox(Stage):
    def hold_for_approval(self, action_id: str) -> None:
        """An approval was answered `busy`: the watch starts nothing new while it is being sent again. Tries
        that keep coming don't stretch the hold past HOLD_MAX_SECONDS; a new one starts after a pause."""
        now, hold = monotonic(), self.approval_hold
        if hold is None or hold["action_id"] != action_id or now >= hold["last"] + HOLD_GAP_SECONDS:
            hold = self.approval_hold = {"action_id": action_id, "since": now}
        hold["last"] = now

    def approval_held(self) -> bool:
        """An approval waits for the running stage, and goes before the watch's next analysis or follow-up."""
        hold = self.approval_hold
        return hold is not None and monotonic() < min(hold["last"] + HOLD_GAP_SECONDS, hold["since"] + HOLD_MAX_SECONDS)

    def waiting_now(self) -> bool:
        """The slot holds a proposal that waits for the operator."""
        proposal = self.response_state.get("proposal")
        return bool(proposal and self.response_state["status"] == "completed" and proposal.get("approval_required")
                    and self.response_state.get("operator_choice") is None
                    and proposal.get("action") != self.connector.catalog.MONITORING)

    def park_waiting(self) -> None:
        """Move a proposal that waits for approval out of the slot and into the inbox, so Bounded Response
        goes on. In Observe only a proposal is kept for the record and nothing waits."""
        if not self.waiting_now() or self.autonomy_mode == autonomy.OBSERVE:
            return
        proposal = self.response_state["proposal"]
        entry = {"proposal": proposal, "report": self.investigation_state.get("report"),
                 "investigation": dict(self.investigation_state),
                 "evidence": self.proposal_evidence, "approval": approvals.take(),
                 "approval_request": self.response_state.get("approval_request"),
                 "autonomy": self.response_state.get("autonomy"),
                 "parked_at": datetime.now(timezone.utc).isoformat()}
        for old in [item for item in self.inbox if (item["proposal"]["action"], item["proposal"]["target"])
                    == (proposal["action"], proposal["target"])]:
            self.inbox.remove(old)
            self.note_request(old["proposal"], "cleared", reason="a newer request for the same action and target")
        self.inbox.append(entry)
        while len(self.inbox) > MAX_WAITING:
            old = self.inbox.pop(0)
            self.note_request(old["proposal"], "cleared", reason=f"the inbox holds {MAX_WAITING} requests")
        self.note_request(proposal, "waiting")
        self.proposal_evidence = None
        self.clear_response(f"{len(self.inbox)} request(s) wait for your approval in the inbox; Bounded Response goes on "
                            "watching and answering new activity.")
        self.watch.note("agent", f"{proposal['action']} -> {proposal['target']} waits for your approval in the inbox; "
                                 "Bounded Response goes on")
        self.incident("waiting", f"{proposal['action']} -> {proposal['target']} waits for your approval in the inbox",
                      refs={"proposals": [proposal["proposal_id"]]})

    def expire_after_restart(self) -> None:
        """The inbox is this server's memory: requests a stopped server left waiting can't be approved
        any more, and their records say so (found live, Q16), the card's (`approval`) as the inbox's."""
        for item in self.store.requests(("waiting", "approval"), limit=100):
            self.store.save_request({**item, "reason": "the instance restarted; a waiting request doesn't outlive it",
                                     "ended_at": datetime.now(timezone.utc).isoformat()}, "expired")

    def expire_inbox(self) -> None:
        now = datetime.now(timezone.utc)
        for entry in list(self.inbox):
            if now >= timestamp(entry["proposal"]["expires_at"]):
                self.inbox.remove(entry)
                self.note_request(entry["proposal"], "expired", reason="it waited past its proposal's lifetime")

    # ----- FIX-7: one analysis for one activity -----

    def remember_answered(self) -> None:
        """What a proposal answers: the rules and techniques of the flags its analysis covered."""
        proposal = self.response_state.get("proposal")
        if (self.response_state["status"] != "completed" or not proposal
                or proposal["action"] == self.connector.catalog.MONITORING or not proposal.get("target")):
            return
        flags = list(self.watch.handed) or list(self.watch.analyzed)
        seen = self.covered.setdefault((proposal["action"], proposal["target"]), {"rules": set(), "techniques": set()})
        seen["rules"].update(str(item["rule"]) for item in flags if item.get("rule"))
        seen["techniques"].update(str(tag) for item in flags for tag in item.get("techniques") or ())

    def holding(self, action: str, target: str) -> bool:
        """A control of `action` holds on `target` now, as the system's latest controls show: Bounded Response's
        own, or one applied outside it, lasting or temporary."""
        return any(item.get("reverses") == action and item.get("target") == target and item.get("kind") == "rollback"
                   for item in self.restore_candidates())

    def waits(self, action: str, target: str) -> bool:
        return (any((entry["proposal"]["action"], entry["proposal"]["target"]) == (action, target) for entry in self.inbox)
                or (self.waiting_now() and (self.response_state["proposal"]["action"],
                                            self.response_state["proposal"]["target"]) == (action, target)))

    def joins_answered(self, pending: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str]]:
        """The watch's flags that join a request that waits for a person: one whose event or counter names its
        target, by a rule and with techniques its analysis already covered, starts no analysis (Person A's choice;
        found live, the same activity re-proposed the same request again and again). Anything else (another rule,
        target or technique) is analyzed. Activity that goes on after a control is applied is still analyzed: a
        plan's next step and a follow-up's finding depend on it (D35, D41), and a control already in effect is never
        proposed again (`already_held`)."""
        for key in [key for key in self.covered if not self.waits(*key)]:
            del self.covered[key]  # answered, approved or over: what follows is new
        joined = []
        for item in pending if self.covered else []:
            event, anomaly = item.get("event") or {}, item.get("anomaly") or {}
            values = {value for value in (*(event.get("detail") or {}).values(), event.get("source_asset"),
                                          *(anomaly.get("labels") or {}).values()) if type(value) is str}
            for (action, target), seen in self.covered.items():
                if (target in values and item.get("rule") in seen["rules"]
                        and set(item.get("techniques") or ()) <= seen["techniques"]):
                    joined.append((item, f"{action} -> {target}, which waits for your approval"))
                    break
        return joined

    def already_held(self) -> bool:
        """A proposal whose control holds on its target now (applied since its capture: found live, a block
        approved while the next analysis ran was proposed again) asks nothing; the incident says so."""
        proposal = self.response_state.get("proposal")
        if (self.response_state["status"] != "completed" or not proposal
                or proposal["action"] == self.connector.catalog.MONITORING or not proposal.get("target")
                or not self.holding(proposal["action"], proposal["target"])):
            return False
        words = f"{proposal['action']} -> {proposal['target']} is already in effect, so nothing is asked"
        self.watch.note("agent", words)
        self.incident("already_in_effect", words, refs={"proposals": [proposal["proposal_id"]]})
        self.proposal_evidence = None
        self.clear_response(f"Already in effect: {proposal['action']} -> {proposal['target']}, so nothing is asked.")
        return True

    def keep_waiting_id(self) -> None:
        """A newer proposal of the same action, target and values as one that waits in the inbox takes its place
        under the same ID, so the ID a person was shown stays the one to answer (found live)."""
        proposal = self.response_state.get("proposal")
        if (self.response_state["status"] != "completed" or not proposal
                or proposal["action"] == self.connector.catalog.MONITORING):
            return
        same = next((entry for entry in self.inbox
                     if (entry["proposal"]["action"], entry["proposal"]["target"], entry["proposal"].get("parameters"))
                     == (proposal["action"], proposal["target"], proposal.get("parameters"))), None)
        if same is None or not same["proposal"].get("action_id"):
            return
        proposal["action_id"] = same["proposal"]["action_id"]
        self.inbox.remove(same)
        self.watch.note("agent", f"{proposal['action']} -> {proposal['target']} still waits as {proposal['action_id']}, "
                                 "now on newer evidence")

    def expire_with_incident(self, incident: dict[str, Any]) -> int:
        """FIX-9: when an incident closes, the requests it made that still wait expire with it, in the inbox and on
        the card: what they answered is over (contained, monitored, restored, a new run), so none can be approved
        after it. Returns how many expired."""
        made = set((incident.get("refs") or {}).get("proposals") or [])
        reason = f"its incident closed: {str(incident.get('summary') or incident.get('outcome') or 'it closed')[:160]}"
        expired = 0
        for entry in [item for item in self.inbox if item["proposal"].get("proposal_id") in made]:
            self.inbox.remove(entry)
            self.note_request(entry["proposal"], "expired", reason=reason)
            expired += 1
        if self.waiting_now() and self.response_state["proposal"].get("proposal_id") in made:
            self.note_request(self.response_state["proposal"], "expired", reason=reason)
            self.proposal_evidence = None
            self.clear_response(f"The waiting request expired: {reason}.")
            expired += 1
        if expired:
            self.watch.note("agent", f"{expired} waiting request(s) expired with their incident ({reason})")
        return expired

    def clear_inbox(self, reason: str) -> int:
        """Withdraw every waiting request (Observe only, or the reviewed reference changed)."""
        count = len(self.inbox)
        for entry in self.inbox:
            self.note_request(entry["proposal"], "cleared", reason=reason[:200])
        self.inbox.clear()
        return count

    def inbox_view(self) -> dict[str, Any]:
        self.expire_inbox()
        waiting = []
        for entry in self.inbox:
            proposal = entry["proposal"]
            waiting.append({**{key: proposal.get(key) for key in SUMMARY_KEYS if key in proposal},
                            "label": self.connector.catalog.label(proposal["action"]),
                            "why": gate.why_waiting(proposal, entry["autonomy"]),
                            "past": self.past_lines(proposal),
                            "techniques": countermeasures.lines(proposal),
                            "parked_at": entry["parked_at"],
                            "deciding": self.deciding_for(proposal)})
        decided = [{key: item.get(key) for key in ("action_id", "operation", "target", "state", "proposal_id")}
                   | {"reason": (item.get("gate") or {}).get("reason") or item.get("reason")}
                   for item in self.store.requests(("denied", "recommendation"), limit=10)]
        hold = self.approval_hold
        approving = hold["action_id"] if hold is not None and self.approval_held() else None
        return {"waiting": waiting, "limit": MAX_WAITING, "decided": decided, "expired": self.expired_view(),
                "approving": approving}

    def expired_view(self) -> list[dict[str, Any]]:
        """Z1d: what expired unanswered in the last day and nobody dismissed yet, newest first."""
        since, found = datetime.now(timezone.utc) - EXPIRED_FOR, []
        for item in self.store.requests(("expired",), limit=100):
            ended = item.get("ended_at")
            if (type(ended) is not str or item.get("dismissed_at") or item.get("reason") in BY_A_PERSON
                    or timestamp(ended) < since):
                continue
            found.append({"action_id": item.get("action_id"), "action": item.get("operation"),
                          "target": item.get("target"), "parameters": item.get("parameters") or {},
                          "duration_seconds": item.get("duration_seconds"), "ended_at": ended,
                          "reason": item.get("reason") or "it expired",
                          "label": self.connector.catalog.label(item.get("operation"))})
        return found

    async def inbox_dismiss(self, request: Request) -> Any:
        """Z1d: a person has seen an expired request (`{"action_id": ID}`, or `all`): it leaves the list.
        Nothing else changes; the dismissal is audited."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await self.read_body(request, 128)
            if type(data) is not dict or set(data) != {"action_id"} or type(data["action_id"]) is not str:
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Supply the expired request's action_id, or all."}, status_code=400)
        listed = {item["action_id"] for item in self.expired_view()}
        chosen = listed if data["action_id"] == "all" else listed & {data["action_id"]}
        if not chosen and data["action_id"] != "all":
            return JSONResponse({"error": "No expired request has that ID."}, status_code=409)
        now = datetime.now(timezone.utc).isoformat()
        try:
            for action_id in sorted(chosen):
                deps.RuntimeJournal().append("audit", {
                    "audit_id": "AUD-" + secrets.token_hex(6).upper(), "created_at": now,
                    "event_type": "expired_dismissed", "subject_id": action_id,
                    "details": json.dumps({"source": self.source_of(request)})})
        except (OSError, ValueError):
            return JSONResponse({"error": "The dismissal could not be recorded."}, status_code=503)
        for item in self.store.requests(("expired",), limit=100):
            if item.get("action_id") in chosen:
                self.store.save_request({**item, "dismissed_at": now}, "expired")
        return JSONResponse(self.inbox_view(), headers={"Cache-Control": "no-store"})

    async def inbox_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        return JSONResponse(self.inbox_view(), headers={"Cache-Control": "no-store"})

    async def rethink_from_inbox(self, entry: dict[str, Any], reason: str | None, source: str) -> bool | str:
        """Q26: a waiting request rejected while its evidence is current is answered as the card's
        would be, Response re-thinking (True). Otherwise it closes with no re-think, and the answer is why
        (FIX-9: the incident says so)."""
        evidence = entry["evidence"]
        if evidence is None:
            return "its capture wasn't kept"
        if not self.can_rethink():
            return "no model call is left for this analysis, or no model is set up"
        if (self.analysis_running() or self.executor_state["status"] in {"running", "ready"}
                or self.rollback_state["status"] == "running"):
            return "another stage was running"
        try:
            current = await evidence.is_current()
        except Exception:
            current = False
        if not current:
            return "the system changed since it was proposed"
        proposal = entry["proposal"]
        self.inbox.remove(entry)
        self.note_request(proposal, "rejected", source=source, reason=reason or "the operator rejected it")
        if self.waiting_now():
            self.park_waiting()
        self.response_state.update({"status": "reviewed", "proposal": proposal, "operator_choice": "reject",
                                    "approval_request": entry["approval_request"], "autonomy": entry["autonomy"]})
        self.investigation_state.update(entry["investigation"])
        self.proposal_evidence = self.analysis_evidence = evidence
        where = "" if source == "dashboard" else f" from the {source}"
        noted = f" (their reason, as they wrote it: \"{reason}\")" if reason else ""
        self.incident("rejected", f"the operator rejected the waiting {proposal['action']} -> {proposal['target']}"
                                  f"{where}{noted}", refs={"proposals": [proposal["proposal_id"]]}, source=source)
        async with self.review_lock:
            self.answer_rejection(proposal, reason)
        return True

    async def inbox_review(self, request: Request) -> Any:
        """The operator's answer to one waiting request: approve it (it runs the gate and the review
        again, then the Execution agent) or reject it (nothing changes)."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        body = await request.body()
        try:
            data = json.loads(body) if len(body) <= 2048 else None
            if (type(data) is not dict or not {"action_id", "choice"} <= set(data)
                    or set(data) - {"action_id", "choice", "reason"} or type(data["action_id"]) is not str
                    or data["choice"] not in {"approve", "reject"} or ("reason" in data and data["choice"] != "reject")):
                raise ValueError
            reason = clean_reason(data.get("reason"))
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Supply the waiting request's action_id and a choice."}, status_code=400)
        source = self.source_of(request)
        where = "" if source == "dashboard" else f" from the {source}"
        self.expire_inbox()
        entry = next((item for item in self.inbox if item["proposal"].get("action_id") == data["action_id"]), None)
        if entry is None:
            return JSONResponse({"error": "No waiting request has that ID: it was answered, replaced or expired."},
                                status_code=409)
        proposal = entry["proposal"]
        # SPEED-4: a request of an analysis beside the page's is answered on its own incident
        side = proposal.get("incident_id") in self.incidents.side
        token = incidents.ACTIVE.set(proposal["incident_id"]) if side else None
        try:
            return await self.answer_waiting(entry, proposal, data, reason, source, where)
        finally:
            if token is not None:
                incidents.ACTIVE.reset(token)

    async def answer_waiting(self, entry: dict[str, Any], proposal: dict[str, Any], data: dict[str, Any],
                             reason: str | None, source: str, where: str) -> Any:
        deciding = self.refuse_deciding(proposal)  # D69: not while its incident is being decided
        if deciding is not None:
            return deciding
        if data["choice"] == "reject":
            rethought = await self.rethink_from_inbox(entry, reason, source)
            if rethought is True:
                return JSONResponse(self.inbox_view(), headers={"Cache-Control": "no-store"})
            self.inbox.remove(entry)
            self.note_request(proposal, "rejected", source=source, reason=reason or "the operator rejected it")
            self.watch.note("agent", f"operator rejected the waiting {proposal['action']} -> {proposal['target']}{where}; "
                                     f"not re-thought: {rethought}")
            noted = f" (their reason, as they wrote it: \"{reason}\")" if reason else ""
            self.incident("rejected", f"the operator rejected the waiting {proposal['action']} -> {proposal['target']}"
                                      f"{where}{noted}; nothing is re-thought: {rethought}",
                          refs={"proposals": [proposal["proposal_id"]]}, source=source)
            return JSONResponse(self.inbox_view(), headers={"Cache-Control": "no-store"})
        if ((self.analysis_running() and not self.at_boundary) or self.executor_state["status"] in {"running", "ready"}
                or self.rollback_state["status"] == "running"):
            # FIX-10: `busy` lets the terminal, the hub and the dashboard wait for the stage and send it again;
            # meanwhile the watch starts nothing new, and a running analysis holds at its next boundary between
            # stages for it (SPEED-4).
            self.hold_for_approval(data["action_id"])
            return JSONResponse({"error": "Bounded Response is busy with another stage; approve it again in a moment.",
                                 "busy": True}, status_code=409)
        hold, self.approval_hold = self.approval_hold, None
        if hold is not None and hold["action_id"] == data["action_id"]:  # SPEED-1: the approval waited behind a stage
            waited = monotonic() - hold["since"]
            now = datetime.now(timezone.utc)
            self.time_stage("waited", now - timedelta(seconds=waited), now, f"approval of {proposal['action']}",
                            self.incidents.current_id())
        self.inbox.remove(entry)  # out of the inbox first: the card's proposal may be the same request
        if self.waiting_now():
            self.park_waiting()  # the card's waiting proposal joins the inbox (found live, Q16)
        return await self.approve_from_inbox(entry, proposal, entry["evidence"], source)

    async def approve_from_inbox(self, entry: dict[str, Any], proposal: dict[str, Any], evidence: Any,
                                 source: str) -> Any:
        result = self.judge_now(proposal, evidence)
        if result["outcome"] not in {"automatic", "approval"}:
            self.note_request({**proposal, "gate": result}, result["outcome"])
            return JSONResponse({"error": f"The policy gate refuses it now: {result['reason']}."}, status_code=409)
        # Back into the slot, as it was when it waited; the review checks the evidence and binds the grant.
        self.response_state.update({"status": "completed", "proposal": proposal, "operator_choice": None,
                                    "approval_request": entry["approval_request"], "autonomy": entry["autonomy"],
                                    "message": "Approved from the inbox: checking it again before the grant."})
        self.investigation_state.update(entry["investigation"])  # its report, as Investigation left it
        self.proposal_evidence = evidence
        approvals.restore(entry["approval"])
        reply = await self.review_decision({"proposal_id": proposal["proposal_id"], "action": proposal["action"],
                                            "target": proposal["target"], "choice": "approve", "execute": True},
                                           source=source)
        if reply.status_code == 200:
            self.note_request(proposal, "approved", source=source)
        else:
            self.note_request(proposal, "expired", reason=json.loads(reply.body).get("error", "")[:200],
                              dismissed_at=datetime.now(timezone.utc).isoformat())  # a person just saw it
            if self.response_state.get("proposal") is proposal and self.response_state["status"] == "completed":
                self.clear_response("The waiting request no longer applies.")
        return reply
