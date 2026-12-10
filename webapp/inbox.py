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

An answer given while another step runs is taken at once and runs as soon as that step ends (DASH-11,
webapp/answers.py); until then the watch starts no new analysis or follow-up, and the inbox says which requests are
answered (`answering`), so no page offers to answer them again. An approval that finds the system changed under its
request has that request read again, and it comes back under the same ID on newer evidence (`renewing`).
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from product import autonomy, countermeasures, gate, incidents
from product import option_kinds
from product import response as response_module
from product.approvals import approvals
from product.detection.rules import lookup
from product.timeutil import timestamp
from webapp import deps, permanence
from webapp.review import RENEWING, clean_reason
from webapp.state import SLOT, Stage

MAX_WAITING = 5
MAX_JOINED = 64  # FIX-13: the flags kept that joined one request
EXPIRED_FOR = timedelta(hours=24)  # Z1d: how long an undismissed expired request is listed
BY_A_PERSON = {"paused"}           # expired because a person disabled the instance: they know
SUMMARY_KEYS = ("action_id", "proposal_id", "action", "target", "parameters", "duration_seconds", "expires_at",
                "event_ids", "reason", "incident_id", "renewed")


class Inbox(Stage):
    def waiting_now(self) -> bool:
        """The slot holds a proposal that waits for the operator."""
        proposal = self.response_state.get("proposal")
        return bool(proposal and self.response_state["status"] == "completed" and proposal.get("approval_required")
                    and self.response_state.get("operator_choice") is None
                    and not option_kinds.changes_nothing(proposal.get("action"), self.connector.catalog))

    def park_waiting(self) -> None:
        """Move a proposal that waits for approval out of the slot and into the inbox, so Bounded Response
        goes on. In Observe only a proposal is kept for the record and nothing waits."""
        if not self.waiting_now() or self.autonomy_mode == autonomy.OBSERVE:
            return
        proposal = self.response_state["proposal"]
        slot = self.slot()
        entry = {"proposal": proposal, "report": self.investigation_state.get("report"),
                 "investigation": dict(self.investigation_state),
                 # FIX-14: its analysis's budget, which a re-think after its rejection spends
                 "budget": slot.budget if slot.side else self.app.state.analysis_budget,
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
        self.watch.note("wait", f"{proposal['action']} -> {proposal['target']} waits for your approval in the inbox; "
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
        """What a proposal answers: the rules and techniques of the flags its analysis covered, and the units it
        weighed (FIX-13, D75): its target and every target its comparison's options named."""
        proposal = self.response_state.get("proposal")
        if (self.response_state["status"] != "completed" or not proposal
                or option_kinds.changes_nothing(proposal["action"], self.connector.catalog) or not proposal.get("target")):
            return
        flags = list(self.watch.handed) or list(self.watch.analyzed)
        if (proposal["action"], proposal["target"]) not in self.covered:
            self.joined.pop((proposal["action"], proposal["target"]), None)  # a new request: nothing has joined it yet
        seen = self.covered.setdefault((proposal["action"], proposal["target"]),
                                       {"rules": set(), "techniques": set(), "units": set()})
        seen["rules"].update(str(item["rule"]) for item in flags if item.get("rule"))
        seen["techniques"].update(str(tag) for item in flags for tag in item.get("techniques") or ())
        seen.setdefault("units", set()).update(weighed(proposal))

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
            self.joined.pop(key, None)  # approved: the follow-up covers what goes on after its control (D75)
        joined = []
        for item in pending if self.covered else []:
            if item.get("reraised"):
                continue  # D75: re-raised after a rejection or an expiry, analyzed together, never joined again
            values = flag_values(item)
            for (action, target), seen in self.covered.items():
                # D64, FIX-13 (D75): on its target, or on a unit its analysis weighed
                if (values & ({target} | seen.get("units", set())) and item.get("rule") in seen["rules"]
                        and set(item.get("techniques") or ()) <= seen["techniques"]):
                    joined.append((item, f"{action} -> {target}, which waits for your approval"))
                    kept = self.joined.setdefault((action, target), [])
                    kept.append({key: item[key] for key in ("id", "event", "anomaly", "rule", "techniques", "at")
                                 if key in item})
                    del kept[:-MAX_JOINED]
                    break
        return joined

    # ----- FIX-13 (D75): what a joined flag owes the person -----

    def named_units(self, item: dict[str, Any]) -> list[str]:
        """The units a flag names: for each targeted action, the target its event names; else what it shares with
        the units its request weighed."""
        event, names = item.get("event") or {}, set()
        catalog = self.connector.catalog
        for name in getattr(catalog, "REGISTRY", None) or {}:
            path = (getattr(catalog.forward(name), "targeting", None) or {}).get("target_from")
            value = lookup(event, path) if path and event else None
            if type(value) is str and value:
                names.add(value)
        return sorted(names) or sorted(flag_values(item) & {unit for seen in self.covered.values()
                                                            for unit in seen.get("units", set())})

    def joined_view(self, proposal: dict[str, Any] | None) -> dict[str, Any] | None:
        """The flags that joined a waiting request, in words for every place that shows it."""
        items = self.joined.get(((proposal or {}).get("action"), (proposal or {}).get("target"))) or []
        if not items:
            return None
        units = sorted({unit for item in items for unit in self.named_units(item)})
        rules = sorted({str(item["rule"]) for item in items if item.get("rule")})
        shown = ", ".join(units[:8]) + (f" and {len(units) - 8} more" if len(units) > 8 else "")
        beside = sum(1 for item in items if item.get("beside"))  # analyzed beside the page's, to this same request
        how = ("they started no analysis" if not beside else
               "they were analyzed beside it and came to this same request" if beside == len(items) else
               f"{beside} of them were analyzed beside it and came to this same request; the rest started no analysis")
        return {"count": len(items), "units": units[:24], "rules": rules,
                "line": f"{len(items)} flagged event(s) joined it since, by {', '.join(rules) or 'the same rules'}"
                        + (f", on {shown}" if shown else "") + f": {how}. If you reject it, or it "
                        "expires, they are analyzed again together."}

    def reraise_joined(self, proposal: dict[str, Any], state: str, reason: str | None = None) -> None:
        """A request rejected or expired: the flags that joined it are analyzed again, together, never joined again;
        after a rejection, without the rejected option (D75). Nothing while the instance is disabled."""
        key = (proposal.get("action"), proposal.get("target"))
        items = self.joined.pop(key, None)
        if not items or getattr(self, "paused", False):
            return
        if state == "rejected":
            self.reraise_rejections.append({
                "action": proposal["action"], "target": proposal["target"],
                "parameters": dict(proposal.get("parameters") or {}),
                "duration_seconds": proposal.get("duration_seconds"),
                "disruption_rank": response_module.rank_of(proposal.get("observed_comparison") or {},
                                                           proposal["action"]),
                "reason": reason})
            del self.reraise_rejections[:-8]
        words = (f"the {len(items)} flagged event(s) that joined {proposal['action']} -> {proposal['target']} are "
                 f"analyzed again together: it was {'rejected' if state == 'rejected' else 'not answered in time'}")
        self.watch.reraise(items, words)
        self.incident("reraised", words, refs={"events": [item["id"] for item in items
                                                          if not str(item["id"]).startswith("ANOM-")][:12]})

    def take_reraise_rejections(self) -> list[dict[str, Any]]:
        """The options rejected for requests whose joined flags this analysis covers again, once (D75)."""
        if not self.reraise_rejections or not any(item.get("reraised") for item in self.watch.handed):
            return []
        taken, self.reraise_rejections = list(self.reraise_rejections), []
        return taken

    def already_held(self) -> bool:
        """A proposal whose control holds on its target now (applied since its capture: found live, a block
        approved while the next analysis ran was proposed again) asks nothing; the incident says so."""
        proposal = self.response_state.get("proposal")
        if (self.response_state["status"] != "completed" or not proposal
                or option_kinds.changes_nothing(proposal["action"], self.connector.catalog) or not proposal.get("target")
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
                or option_kinds.changes_nothing(proposal["action"], self.connector.catalog)):
            return
        same = next((entry for entry in self.inbox
                     if (entry["proposal"]["action"], entry["proposal"]["target"], entry["proposal"].get("parameters"))
                     == (proposal["action"], proposal["target"], proposal.get("parameters"))), None)
        if same is None or not same["proposal"].get("action_id"):
            self.take_renewal(proposal)  # DASH-11: a request read again after its approval keeps its ID
            return
        proposal["action_id"] = same["proposal"]["action_id"]
        self.inbox.remove(same)
        self.watch.note("agent", f"{proposal['action']} -> {proposal['target']} still waits as {proposal['action_id']}, "
                                 "now on newer evidence")

    def joins_the_page_request(self) -> bool:
        """An analysis beside the page's whose proposal is the action and target the page's own request already waits
        for asks nothing more (found live: the same activity, flagged by its counters and then by rules, made two
        requests to block one destination). Its flags join that request, as flags that need no analysis do (FIX-7), so
        they are analyzed again together if it is rejected or expires (D75); its incident says so, and closes. The
        inbox needs no such check: a request there keeps its ID (`keep_waiting_id`) or is replaced (`park_waiting`).
        True when it joined."""
        slot, proposal = self.slot(), self.response_state.get("proposal")
        if (not slot.side or self.response_state["status"] != "completed" or not proposal
                or option_kinds.changes_nothing(proposal["action"], self.connector.catalog) or not proposal.get("target")):
            return False
        token = SLOT.set(None)  # the page's own analysis
        try:
            waiting = self.response_state.get("proposal") if self.waiting_now() else None
        finally:
            SLOT.reset(token)
        key = (proposal["action"], proposal["target"])
        if waiting is None or (waiting["action"], waiting["target"]) != key:
            return False
        kept = self.joined.setdefault(key, [])
        kept.extend({**{name: item[name] for name in ("id", "event", "anomaly", "rule", "techniques", "at") if name in item},
                     "beside": True} for item in slot.flags)
        del kept[:-MAX_JOINED]
        seen = self.covered.setdefault(key, {"rules": set(), "techniques": set(), "units": set()})
        seen["rules"].update(str(item["rule"]) for item in slot.flags if item.get("rule"))
        seen["techniques"].update(str(tag) for item in slot.flags for tag in item.get("techniques") or ())
        words = (f"{proposal['action']} -> {proposal['target']} already waits for your approval as "
                 f"{waiting.get('action_id') or waiting['proposal_id']}: this analysis asks nothing more, and its "
                 f"{len(slot.flags)} flagged event(s) join that request")
        self.watch.note("agent", words)
        self.incident("joined", words, refs={"proposals": [proposal["proposal_id"]]})
        self.proposal_evidence = None
        self.clear_response(f"Joined the request that already waits: {proposal['action']} -> {proposal['target']}.")
        return True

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
                            "deciding": self.deciding_for(proposal),
                            "joined": self.joined_view(proposal),
                            "no_undo": permanence.no_undo(self.connector.catalog, proposal["action"])})
        decided = [{key: item.get(key) for key in ("action_id", "operation", "target", "state", "proposal_id")}
                   | {"reason": (item.get("gate") or {}).get("reason") or item.get("reason")}
                   for item in self.store.requests(("denied", "recommendation"), limit=10)]
        answering = self.answering_view()
        approving = next((item["id"] for item in answering if item["choice"] == "approve"), None)
        return {"waiting": waiting, "limit": MAX_WAITING, "decided": decided, "expired": self.expired_view(),
                "approving": approving, "answering": answering, "renewing": self.renewing_view(),
                "notes": list(self.answer_notes)}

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
        (FIX-9: the incident says so). It runs only with no other stage running (FIX-14: the answer waits for it,
        `answer_busy`), and its analysis's own budget and report decide, not whichever analysis ran last."""
        evidence = entry["evidence"]
        if evidence is None:
            return "its capture wasn't kept"
        refusal = self.rethink_refusal(entry.get("budget"), (entry.get("investigation") or {}).get("report"))
        if refusal is not None:
            return refusal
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
        self.app.state.analysis_budget = entry["budget"]  # FIX-14: the re-think spends its own analysis's budget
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
                    or set(data) - {"action_id", "choice", "reason", "acknowledged"} or type(data["action_id"]) is not str
                    or data["choice"] not in {"approve", "reject"} or ("reason" in data and data["choice"] != "reject")
                    or type(data.get("acknowledged", False)) is not bool):
                raise ValueError
            data["reason"] = clean_reason(data.get("reason"))
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Supply the waiting request's action_id and a choice."}, status_code=400)
        return await self.answer_inbox(data, self.source_of(request))

    async def answer_inbox(self, data: dict[str, Any], source: str) -> Any:
        """One answer to one waiting request, from a route or from the queue of answers (DASH-11)."""
        where = "" if source == "dashboard" else f" from the {source}"
        self.expire_inbox()
        entry = next((item for item in self.inbox if item["proposal"].get("action_id") == data["action_id"]), None)
        if entry is None:
            return JSONResponse({"error": "No waiting request has that ID: it was answered, replaced or expired."},
                                status_code=409)
        proposal = entry["proposal"]
        if data.get("proposal_id") not in (None, proposal["proposal_id"]):
            # queued for an earlier proposal of this request: the newer one waits for the person to see it
            return JSONResponse({"error": "The request changed before your answer could run: it waits for you again, "
                                          "on newer evidence.", "changed": True}, status_code=409)
        # SPEED-4: a request of an analysis beside the page's is answered on its own incident
        side = proposal.get("incident_id") in self.incidents.side
        token = incidents.ACTIVE.set(proposal["incident_id"]) if side else None
        try:
            return await self.answer_waiting(entry, proposal, data, data.get("reason"), source, where)
        finally:
            if token is not None:
                incidents.ACTIVE.reset(token)

    async def answer_waiting(self, entry: dict[str, Any], proposal: dict[str, Any], data: dict[str, Any],
                             reason: str | None, source: str, where: str) -> Any:
        deciding = self.refuse_deciding(proposal)  # D69: not while its incident is being decided
        if deciding is not None:
            return deciding
        if self.answer_busy("inbox", data["choice"]):  # DASH-11: taken now, run as soon as the step that runs ends
            return self.queue_answer("inbox", data["action_id"], data["choice"],
                                     {**data, "proposal_id": proposal["proposal_id"]}, source,
                                     f"{proposal['action']} -> {proposal['target']}")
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
        self.inbox.remove(entry)  # out of the inbox first: the card's proposal may be the same request
        if self.waiting_now():
            self.park_waiting()  # the card's waiting proposal joins the inbox (found live, Q16)
        return await self.approve_from_inbox(entry, proposal, entry["evidence"], source,
                                             acknowledged=data.get("acknowledged") is True)

    async def approve_from_inbox(self, entry: dict[str, Any], proposal: dict[str, Any], evidence: Any,
                                 source: str, *, acknowledged: bool = False) -> Any:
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
                                            "target": proposal["target"], "choice": "approve", "execute": True,
                                            "acknowledged": acknowledged}, source=source)
        if reply.status_code == 200:
            self.note_request(proposal, "approved", source=source)
        else:
            refused = json.loads(reply.body)
            self.note_request(proposal, "expired", reason=str(refused.get("error", ""))[:200],
                              dismissed_at=datetime.now(timezone.utc).isoformat())  # a person just saw it
            if self.response_state.get("proposal") is proposal and self.response_state["status"] in {"completed",
                                                                                                    "stale_evidence"}:
                self.clear_response("The request is read again on newer evidence." if refused.get("changed")
                                    else "The waiting request no longer applies.")
            if refused.get("changed"):  # DASH-11: the activity went on; read it again, and ask once more
                self.renew(proposal, "its evidence changed")
                return JSONResponse({"renewing": True, "id": proposal.get("action_id"), "message": RENEWING},
                                    status_code=202)
        return reply


def flag_values(item: dict[str, Any]) -> set[str]:
    """The values a flag's event or counter names: what its detail, its source and its labels hold."""
    event, anomaly = item.get("event") or {}, item.get("anomaly") or {}
    return {value for value in (*(event.get("detail") or {}).values(), event.get("source_asset"),
                                *(anomaly.get("labels") or {}).values()) if type(value) is str}


def weighed(proposal: dict[str, Any]) -> set[str]:
    """FIX-13 (D75): the units a proposal's analysis weighed: its target, and every target the evidence names that its
    comparison's targeted options list."""
    units = {proposal.get("target")}
    for item in (proposal.get("observed_comparison") or {}).get("candidates") or ():
        units.update(item.get("targets") or ())
    return {unit for unit in units if type(unit) is str and unit}
