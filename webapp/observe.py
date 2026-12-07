"""The choices that change nothing (OPT-5, decision D82), as the server carries them out.

The Response agent's pick, or the operator's choice, of gather evidence, watch closer, wait or escalate runs at
once, with no grant and no request: none changes anything in the system. The watch keeps what is in force
(product/watch_observe.py); this module starts each one within the pinned policy's `observe_limits`, records it on
the incident and in the audit journal, widens the next analysis after gathering, and lets a person end a watch
closer or a wait, or clear an escalation, from the page, the terminal or the hub (`POST /api/observe`).
"""

from __future__ import annotations

import json
import secrets
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from product import option_kinds, watch_observe
from webapp import deps
from webapp.state import Stage

ENDS = {"end_closer": "watching closer", "end_wait": "the wait", "clear_escalation": "the escalation"}
MAX_BODY = 512


class Observe(Stage):
    """A Dashboard mixin: the observe options and escalation, started, widened and ended."""

    def observe_policy(self) -> Any:
        evidence = getattr(self, "proposal_evidence", None)
        if evidence is None:
            return None
        try:
            found = evidence.references.lookup("response_policies", self.connector.policy_id)
        except Exception:
            return None
        return found.get("record") if type(found) is dict and found.get("status") == "ok" else None

    def observe_unavailable(self) -> dict[str, str]:
        """The core options that can't be picked now, with why: the model is told, and its pick is refused."""
        found: dict[str, str] = {}
        state = self.watch.observing
        if self.incidents.current_id() in (state.get("gathered") or []):
            found[option_kinds.GATHER] = "evidence was gathered once in this incident"
        if state.get("closer") is not None:
            found[option_kinds.CLOSER] = "the watch is already watching closer"
        if state.get("wait") is not None:
            found[option_kinds.WAIT] = "a wait is already in force"
        return found

    def observe_flags(self) -> list[dict[str, Any]]:
        return list(self.watch.handed) or list(self.watch.analyzed)

    def take_observe(self, proposal: dict[str, Any], chosen_by: str = "the Response agent") -> bool:
        """Start the core option a proposal names, at once, within the policy's limits. False when it isn't one."""
        action = proposal.get("action")
        if type(action) is not str or not option_kinds.core(action):
            return False
        limits = option_kinds.limits(self.observe_policy(), action) or {}
        incident = self.incidents.current_id()
        flagged = watch_observe.subjects(self.observe_flags())
        why = str((proposal.get("rationale") or {}).get("why_this_option") or proposal.get("agent_note") or "")[:300]
        refs = {"proposals": [proposal["proposal_id"]], "events": list(proposal.get("event_ids") or [])[:12]}
        seconds = proposal.get("duration_seconds") or limits.get("default_seconds") or 0
        if action == option_kinds.GATHER:
            started = self.watch.start_gather(incident, why)
            text = (f"{chosen_by} chose to gather more evidence: the analysis runs again on a window up to "
                    f"{limits.get('window_factor', 1)}x wider and reads up to {limits.get('paging_factor', 1)}x deeper"
                    if started else f"{chosen_by} chose to gather more evidence, which this incident already had")
            self.incident("gathering", text, stage="proposed", refs=refs, action=action)
        elif action == option_kinds.CLOSER:
            self.watch.start_closer(flagged, percent=int(limits.get("threshold_percent") or 100), seconds=int(seconds),
                                    scan_seconds=int(limits.get("scan_seconds") or self.watch.settings.scan_seconds),
                                    incident=incident)
            self.incident("watching_closer", f"{chosen_by} chose to watch closer for {int(seconds) // 60} min: "
                                             f"{', '.join(flagged) or 'the flagged units'} flag at "
                                             f"{limits.get('threshold_percent')}% of their rules' thresholds",
                          stage="proposed", refs=refs, action=action)
            self.close_incident("watching", "Bounded Response watches closer for a while; a new flag opens an incident")
        elif action == option_kinds.WAIT:
            self.watch.start_wait(seconds=int(seconds), incident=incident)
            self.incident("waiting", f"{chosen_by} chose to wait up to {int(seconds) // 60} min for new evidence; "
                                     "the analysis runs again then", stage="proposed", refs=refs, action=action)
        else:
            reason = why or "the Response agent asked for a person"
            self.watch.escalate(flagged, reason=reason, incident=incident)
            self.incident("escalated", f"{chosen_by} escalated it to a person: {reason}; Bounded Response stops "
                                       "proposing for it until a person clears it", stage="proposed", refs=refs,
                          action=action)
            # FINAL-03: who escalated, never why in the model's words (they may quote the evidence)
            self.notify("escalated", f"An incident was escalated to a person ({chosen_by}): Bounded Response proposes "
                        "nothing more for it until a person clears it.", incident_id=incident)
        self.observe_audit(action, proposal["proposal_id"], chosen_by)
        return True

    @staticmethod
    def observe_audit(action: str, subject: str, by: str) -> None:
        try:
            deps.RuntimeJournal().append("audit", {
                "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "event_type": "observe_option", "subject_id": subject,
                "details": f"{action} by={by[:60]}"})
        except Exception:
            pass  # recording describes what happened; the option changes nothing in the system

    def choose_observe(self, request: Request, proposal: dict[str, Any], candidate: dict[str, Any] | None,
                       data: dict[str, Any]) -> Any:
        """The operator chooses an observe option or escalation instead of the proposal: it runs at once, and the
        proposal's request is cleared."""
        action = data["action"]
        why = self.observe_unavailable().get(action)
        if (candidate is None or data["target"] != "" or not candidate.get("preconditions_hold")
                or action not in option_kinds.offered(proposal["observed_comparison"], self.observe_policy())
                or why is not None):
            return JSONResponse({"error": f"That option is not eligible now{': ' + why if why else ''}."},
                                status_code=409)
        where = self.where(request)
        self.note_request(proposal, "cleared", reason=f"the operator chose {option_kinds.label(action)} instead")
        self.response_state.update({"operator_choice": "observe", "approval_request": None, "autonomy": None,
                                    "message": f"You chose to {option_kinds.label(action)}; nothing changes in the "
                                               "system."})
        self.watch.note("agent", f"operator chose to {option_kinds.label(action)} instead of {proposal['action']}{where}")
        self.take_observe({"action": action, "proposal_id": proposal["proposal_id"],
                           "event_ids": proposal.get("event_ids") or [],
                           "rationale": {"why_this_option": f"the operator chose it instead of {proposal['action']}"}},
                          chosen_by="the operator" + where)
        return JSONResponse(deepcopy(self.response_state), headers={"Cache-Control": "no-store"})

    def observe_window(self, minutes: int) -> int:
        """The next analysis's window: wider when it answers a gather of evidence (OPT-5a)."""
        self.observe_gather = 0
        if not any(str(item.get("id", "")).startswith("gather-") for item in self.watch.pending):
            return minutes
        limits = option_kinds.limits(self.observe_policy(), option_kinds.GATHER) or {}
        self.observe_gather = int(limits.get("paging_factor") or 1)
        return min(60, minutes * int(limits.get("window_factor") or 1))

    def observe_deeper(self) -> None:
        """Deeper paging, and the container runtime read once where the project opted in (D21), for the analysis
        that answers a gather of evidence: called in its own task, so both hold for that task alone and end with it."""
        factor, self.observe_gather = getattr(self, "observe_gather", 0), 0
        if factor >= 1:
            option_kinds.RUNTIME_READ.set(True)
        if factor > 1:
            option_kinds.READ_LIMIT.set(100 * factor)

    def end_observe(self, what: str, by: str, incident: str | None = None) -> str | None:
        """A person ends a watch closer or a wait, or clears an escalation: None, or why it can't."""
        if what == "end_closer":
            done = self.watch.end_closer(f"ended by {by}")
        elif what == "end_wait":
            done = self.watch.end_wait(f"ended by {by}", analyze=True)
        elif what == "clear_escalation":
            cleared = self.watch.clear_escalation(incident, by)
            done = cleared is not None
            if done:
                self.incident("escalation_cleared", f"{by} cleared the escalation; flags about it are analyzed again")
        else:
            return "Unknown request."
        if not done:
            return f"There is no {ENDS[what]} to end."
        self.observe_audit(what, incident or "-", by)
        return None

    async def observe_end(self, request: Request) -> Any:
        """POST /api/observe: {"end": "end_closer" | "end_wait" | "clear_escalation", "incident"?}."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        body = await request.body()
        try:
            data = json.loads(body) if 0 < len(body) <= MAX_BODY else None
        except ValueError:
            data = None
        if (type(data) is not dict or set(data) - {"end", "incident"} or data.get("end") not in ENDS
                or (data.get("incident") is not None and (type(data["incident"]) is not str
                                                          or len(data["incident"]) > 40))):
            return JSONResponse({"error": "Send end (end_closer, end_wait or clear_escalation) and, optionally, the "
                                          "incident."}, status_code=400)
        why = self.end_observe(data["end"], "a person" + self.where(request), data.get("incident"))
        if why is not None:
            return JSONResponse({"error": why}, status_code=409)
        return JSONResponse({"status": "ended", "observing": self.watch.observe_view()})
