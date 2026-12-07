"""An analysis after every action (Q27, decision D41): what each verified control or undo did.

After the Execution agent verifies a control (automatic or approved, each plan step too) or an undo, a
follow-up is due once the system settles (`[watch] follow_up_seconds`, 30 by default). The watch
starts it on its next scan with nothing else running, with no dashboard open too: Investigation runs
with the action as its `follow_up` context and reports a finding (contained, continuing or a side
effect), which trusted code checks against Detection, run again over the events since the action:

- not `contained` while the Detection agent still flags the action's target since it;
- not `side_effect` without a unit other than the action's target and an event of the capture;
- not `continuing` while the Detection agent flags nothing since it, unless it cites an event since it.

Bounded Response's own events (the control's, and the Execution agent's probes, which the watch leaves out
after a write) are never "since the action", and the follow-up's input names them. A finding that fails a
check becomes `continuing`, with the reason; a `continuing` that fails its check becomes `contained`, as the
Detection agent's check alone would decide. With the analysis's budget spent, or today's model budget
(FINAL-02), or no model, Detection's check alone decides, and says so. Then: contained closes the incident (a
lasting control is offered for undo after the quiet period, as before); continuing lets Response
propose the next step through the gate; a side effect has the undo proposed by the watch at its next scan,
without the quiet period, which waits for an exact approval like any undo (FIX-17: the watch alone proposes
undos; its quiet period never offers one while the follow-up's analysis runs). One follow-up per action and at most three per incident; disabling
drops a due one with a note; Observe only applies nothing, so nothing follows up.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from product import autonomy, investigation
from product.detection.rules import lookup
from webapp import deps
from webapp.state import ANSWERED_SETTING, Stage

MAX_FOLLOW_UPS = 3
OWN_EVENTS = 40  # the newest of Bounded Response's own events a follow-up names


class FollowUp(Stage):
    def init_follow_up(self) -> None:
        self.follow_ups: list[dict[str, Any]] = []      # due, oldest first
        self.following: dict[str, Any] | None = None    # the follow-up running now (Q25's stage)
        self.follow_up_counts: dict[str, int] = {}      # per incident
        self.last_follow_up: dict[str, Any] | None = None
        self.undo_due: set[str] = set()                  # FIX-17: undos a side effect calls for, proposed next

    def follow_up_seconds(self) -> int:
        return int(getattr(self.watch.settings, "follow_up_seconds", 30))

    def schedule_follow_up(self, kind: str, action: str, target: str, values: dict[str, Any],
                           result: dict[str, Any]) -> None:
        """A verified control or undo: its follow-up is due once the system settles."""
        if getattr(self, "paused", False) or self.autonomy_mode == autonomy.OBSERVE:
            return
        incident = (self.incidents.current or {}).get("incident_id") or "none"
        done = self.follow_up_counts.get(incident, 0)
        if done >= MAX_FOLLOW_UPS:
            self.watch.note("agent", f"no follow-up of {action}: this incident had its {MAX_FOLLOW_UPS} follow-ups")
            return
        self.follow_up_counts = {incident: done + 1}  # the open incident's count; an older one's is done
        now = self.watch.clock()
        duration = values.get("duration_seconds")
        ends = result.get("expires_at") or ((now + timedelta(seconds=duration)).isoformat()
                                            if type(duration) is int and duration > 0 else None)
        entry = {"kind": kind, "action": action, "target": target,
                 "parameters": dict(values.get("parameters") or {}), "duration_seconds": values.get("duration_seconds"),
                 "applied_at": now.isoformat(), "verification": {"status": result.get("status"),
                                                                 "message": str(result.get("message") or "")[:240]},
                 "ends_at": ends, "control_event_id": result.get("control_event_id"),
                 "run_id": (self.watch.last_scan or {}).get("run_id"),
                 # The events since the action: after the last scan before it (its sequence, where the
                 # system numbers its events), else after its time.
                 "after_sequence": (self.watch.last_scan or {}).get("sequence"),
                 "due_at": (now + timedelta(seconds=self.follow_up_seconds())).isoformat(), "incident_id": incident,
                 "number": done + 1, "decision_id": values.get("proposal_id")}
        self.follow_ups.append(entry)
        self.watch.note("agent", f"a follow-up analysis of {action} on {target} runs once it has settled "
                                 f"({self.follow_up_seconds()} s; {done + 1} of {MAX_FOLLOW_UPS} in this incident)")

    def drop_follow_ups(self, why: str) -> None:
        for entry in self.follow_ups:
            self.watch.note("agent", f"the follow-up of {entry['action']} on {entry['target']} is dropped: {why}")
        self.follow_ups.clear()

    def follow_up_context(self, entry: dict[str, Any]) -> dict[str, Any]:
        """What Investigation is told of the action: never a grant, token or operation ID. The events Bounded
        Response made itself (its controls' events and the Execution agent's probes) are named, so a probe that
        runs a path again to check it isn't read as the activity going on."""
        return {**{key: entry[key] for key in ("kind", "action", "target", "parameters", "duration_seconds",
                                               "applied_at", "verification", "ends_at")},
                "made_by_bounded_response": sorted(self.watch.skipped)[-OWN_EVENTS:]}

    async def watch_follow_up(self, now: datetime) -> bool | str:
        """The watch's hook, each scan: start the oldest due follow-up when nothing else runs. True when
        its analysis started (it covers what was flagged since), "decided" when Detection's check alone
        decided it."""
        if not self.follow_ups or getattr(self, "paused", False):
            return False
        due = next((item for item in self.follow_ups if now >= datetime.fromisoformat(item["due_at"])), None)
        if (due is None or self.stage_start_lock.locked() or self.approval_held() or self.analysis_running()
                or self.investigation_state["status"] == "running" or self.response_state["status"] == "running"
                or self.executor_state["status"] in {"running", "ready"} or self.rollback_state["status"] == "running"):
            return False
        self.follow_ups.remove(due)
        self.last_follow_up = self.following = due
        self.incident("follow_up", f"Bounded Response follows up {due['action']} on {due['target']}: what did it do?",
                      stage="following_up")
        self.watch.note("agent", f"follow-up analysis of {due['action']} on {due['target']}: the Investigation agent looks at "
                                 "the events since it")
        try:
            settings = deps.load_settings()
            # FINAL-02 (D85): no model call until today's model budget frees, so the check alone decides
            alone = "today's model budget is spent" if self.watch.day_budget.spent() else None
        except ValueError:
            alone = "no model is set up"
        if alone is not None:
            try:
                self.analysis_evidence = await self.connector.capture(self.watch.settings.window_minutes)
            except (ValueError, OSError, KeyError, TypeError):
                self.analysis_evidence = None
            await self.decide_follow_up(due, None, alone)
            return "decided"
        token = investigation.FOLLOW_UP.set(self.follow_up_context(due))
        try:
            async with self.stage_start_lock:
                reply = await self.launch_investigation(self.watch.settings.window_minutes, settings, auto=True)
        finally:
            investigation.FOLLOW_UP.reset(token)
        if reply.status_code != 202 or self.investigation_state["status"] == "unavailable":
            self.analysis_evidence = None  # an older capture says nothing of what the action did
            await self.decide_follow_up(due, None, "its evidence couldn't be captured")
            return "decided"
        # Found live (revision 12): the follow-up is the watch's own analysis, not a manual one, and
        # its model calls go in the ledger like any analysis's.
        self.watch.manual_seen = True
        budget, task = self.app.state.analysis_budget, getattr(self.app.state, "analysis_task", None)
        if task is not None and budget is not None:
            task.add_done_callback(lambda _task: self.watch.ledger.record(self.watch.clock(), budget.calls)
                                   if budget.calls else None)
        return True

    def note_answered(self, entry: dict[str, Any]) -> None:
        """Z5f: a verified control that its follow-up found contained its unit: what was flagged there before
        it is answered, until something flags the unit again. Kept for the run, across a restart."""
        if entry["kind"] != "control" or not entry.get("control_event_id") or not entry.get("run_id"):
            return
        record = {key: entry[key] for key in ("run_id", "action", "target", "control_event_id")}
        self.answered = [item for item in self.answered if item.get("run_id") == entry["run_id"]][-63:] + [record]
        self.store.set_setting(ANSWERED_SETTING, self.answered)

    def flagged_elsewhere(self, entry: dict[str, Any], item: dict[str, Any]) -> bool:
        """Whether a flag the follow-up covered isn't at the action's target, so its finding says nothing of it."""
        targeting = getattr(self.connector.catalog.forward(entry["action"]), "targeting", None) or {}
        path, event = targeting.get("target_from"), item.get("event")
        return event is None or (path is not None and lookup(event, path) != entry["target"])

    def events_since(self, entry: dict[str, Any], events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The events since the action, without Bounded Response's own: the control's event and the Execution
        agent's probes, which the watch left out after the write (FIX-2). Found in the demo's rehearsal: an
        undo's probe ran the flagged path once to check it was open again, and its follow-up read that as the
        activity continuing, so the control was applied again."""
        since, after = datetime.fromisoformat(entry["applied_at"]), entry.get("after_sequence")
        own = self.watch.skipped
        found = []
        for event in events:
            if event.get("event_id") in own:
                continue
            if type(after) is int and type(event.get("sequence")) is int:
                if event["sequence"] <= after:
                    continue
            else:
                try:
                    when = datetime.fromisoformat(str(event.get("timestamp")).replace("Z", "+00:00"))
                except ValueError:
                    continue
                if when < since:
                    continue
            found.append(event)
        return found

    def flagged_since(self, entry: dict[str, Any], events: list[dict[str, Any]]) -> list[str]:
        """Detection, run again over the events since the action: the IDs of those it still flags at
        the action's target (any flag, for an action with an exact target)."""
        view = self.connector.baseline_view(self.watch.baseline())
        targeting = getattr(self.connector.catalog.forward(entry["action"]), "targeting", None) or {}
        path = targeting.get("target_from")
        found: list[Any] = []
        for event in self.events_since(entry, events):
            match = self.connector.classify(event, view)
            if match is None or match[1] != "alert":
                continue
            if path is None or lookup(event, path) == entry["target"]:
                found.append(event.get("event_id"))
        return found

    async def decide_follow_up(self, entry: dict[str, Any], report: dict[str, Any] | None, alone: str | None = None
                               ) -> bool:
        """Check the finding, record it and act on it; True when Response should propose the next step."""
        evidence = self.analysis_evidence
        what = f"{entry['action']} on {entry['target']}"
        if evidence is None:  # found in section Z: no events, so nothing was flagged, so it was `contained`
            self.last_follow_up = {**entry, "finding": "unchecked", "summary": "its evidence couldn't be captured"}
            self.following = None
            self.incident("follow_up", f"the follow-up of {what} couldn't be checked: its evidence couldn't be captured")
            self.watch.note("warn", f"the follow-up of {what} couldn't be checked: its evidence couldn't be captured")
            return False
        events = list(evidence.data.get("events") or [])
        flagged = self.flagged_since(entry, events)
        if report is None or type(report.get("follow_up")) is not dict:
            finding = "continuing" if flagged else "contained"
            summary = (f"the Detection agent's check alone decides ({alone or 'the analysis gave no finding'}): "
                       + (f"it still flags {entry['target']} ({', '.join(flagged[:3])})" if flagged else
                          "nothing is flagged since the action"))
        else:
            claimed = report["follow_up"]
            finding, summary = claimed["finding"], claimed["summary"]
            refusal = None
            if finding == "contained" and flagged:
                refusal = f"the Detection agent still flags {entry['target']} since the action ({', '.join(flagged[:3])})"
            elif finding == "side_effect":
                captured = {event.get("event_id") for event in events}
                if not [unit for unit in claimed["units"] if unit != entry["target"]]:
                    refusal = "a side effect names a unit other than the action's target"
                elif not set(claimed["evidence_ids"]) & captured:
                    refusal = "a side effect cites an event of the capture"
            elif finding == "continuing" and not flagged:
                later = {event.get("event_id") for event in self.events_since(entry, events)}
                if not set(claimed["evidence_ids"]) & later:
                    refusal = ("continuing cites an event since the action other than Bounded Response's own control "
                               "and probes")
            if refusal and finding == "continuing":
                # Nothing since the action shows it continuing, and Detection flags nothing since: its check
                # decides, as it does with no finding at all.
                self.watch.note("agent", f"the follow-up's finding 'continuing' was refused: {refusal}; the Detection "
                                         "agent's check decides: nothing is flagged since the action")
                finding, summary = "contained", f"Refused 'continuing': {refusal}. {summary}"
            elif refusal:
                self.watch.note("agent", f"the follow-up's finding '{finding}' was refused: {refusal}; it counts as "
                                         "continuing")
                finding, summary = "continuing", f"Refused '{claimed['finding']}': {refusal}. {summary}"
        self.last_follow_up = {**entry, "finding": finding, "summary": summary[:300]}
        self.following = None
        self.incident("follow_up", f"follow-up of {what}: {finding.replace('_', ' ')}. {summary}"[:400],
                      stage="followed_up")
        self.watch.note("agent", f"follow-up of {what}: {finding.replace('_', ' ')}")
        self.history_follow_up(entry, finding, flagged)
        if finding == "contained":
            self.note_answered(entry)
            self.close_incident("contained", f"the follow-up found {what} contained the activity")
            return False
        if finding == "side_effect":
            if entry.get("control_event_id") and entry["kind"] == "control":
                self.undo_next(entry)
            return False
        return True

    def undo_next(self, entry: dict[str, Any]) -> None:
        """FIX-17: a side effect calls for its control's undo. The watch alone proposes undos: it proposes this one
        at its next scan once this analysis has ended, without waiting for the quiet period. Found in the demo's
        rehearsals: the follow-up proposed it itself while its own analysis still ran, was refused as busy, and
        logged that refusal two seconds before the quiet period proposed the same undo."""
        key, undo = entry["control_event_id"], self.rollback_state.get("proposal") or {}
        if self.rollback_state["status"] in {"proposed", "running"} and undo.get("control_event_id") == key:
            self.watch.note("agent", f"the follow-up found a side effect of {entry['action']}: its undo already "
                                     "waits for your approval")
            return
        self.undo_due.add(key)
        self.watch.note("agent", f"the follow-up found a side effect of {entry['action']}: Bounded Response proposes "
                                 "its undo next, for your approval")
