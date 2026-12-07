"""The watch's activity line and what the dashboard reads of it (CODE-4, from product/watch.py): the log, the status,
what Bounded Response is doing, the incident's timeline, how each stage ended, and the business rate."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from product import option_kinds
from product.watch_state import (ANSWERED_BADLY, DASHBOARD_TIMEOUT, FINISHED, RATE_WINDOW, SECOND_LOOK, SETTLED, STALE,
                                 UNREACHABLE)
from product.watch_state import WatchState


class WatchActivity(WatchState):
    """The log, the status, the activity line and the incidents' timeline."""

    def _incident(self, kind: str, text: str, **fields: Any) -> None:
        """Record one step on the open incident; recording never stops the scan."""
        if self.incidents is not None:
            try:
                self.incidents.record(kind, text, **fields)
            except Exception:
                pass

    def _time(self, stage: str, began: Any, ended: Any = None, note: str = "") -> None:
        """SPEED-1: one stage's span on the open incident; recording never stops the scan."""
        if self.incidents is not None:
            try:
                self.incidents.time(stage, began, ended, note=note)
            except Exception:
                pass

    def _close_incident(self, outcome: str, text: str) -> None:
        if self.incidents is not None:
            try:
                self.incidents.close(outcome, text)
            except Exception:
                pass

    def label(self, action: Any) -> str:
        return self.connector.catalog.label(action)

    def seen(self) -> None:
        """The dashboard polled: an operator can see what Bounded Response does."""
        self.last_seen = self.clock()

    def dashboard_open(self, now: datetime | None = None) -> bool:
        """Whether a dashboard polled recently. The scan runs either way (N8); an analysis starts
        without one only when `[watch] analyze_headless` is on."""
        now = now or self.clock()
        return self.last_seen is not None and now - self.last_seen <= DASHBOARD_TIMEOUT

    def note(self, kind: str, text: str, *, tick: dict[str, Any] | None = None, tagged: bool = True) -> None:
        """One log line. DASH-12: a line says which incident it belongs to (the analysis's own, beside the open one,
        or the open one), unless `tagged` is off; a scan's own line carries `tick` ({"base", "new", "flagged"}) so a
        page can fold a stretch of them into one line that counts the time."""
        self.log_seq += 1
        entry: dict[str, Any] = {"seq": self.log_seq, "time": self.clock().isoformat(), "kind": kind, "text": text[:300]}
        incident = None
        if tagged and self.incidents is not None:
            try:
                incident = self.incidents.current_id()
            except Exception:
                incident = None
        if incident:
            entry["incident"] = incident
        if tick is not None:
            entry["tick"] = {"base": str(tick.get("base", ""))[:200], "new": int(tick.get("new") or 0),
                             "flagged": int(tick.get("flagged") or 0)}
        self.log.append(entry)

    def view(self) -> dict[str, Any]:
        now = self.clock()
        return {"enabled": self.enabled, "status": self.status, "message": self.message,
                "activity": self.activity(self.stages()),
                "interval_seconds": self.scan_seconds, "last_scan": self.last_scan,
                "undo_quiet_seconds": int(self.undo_quiet.total_seconds()),
                "window_minutes": self.settings.window_minutes,
                "pending_alerts": len(self.pending), "log": list(self.log),
                "retry": self.retry_view(), "gave_up": self.gave_up,
                "model_calls": {"used": self.ledger.used(now), "cap": self.settings.model_calls_per_hour,
                                "window_minutes": int(self.ledger.window.total_seconds() // 60)},
                "analyze_headless": self.settings.analyze_headless, "dashboard_open": self.dashboard_open(now),
                "detection": self.detector.view(),
                "observing": self.observe_view()}  # OPT-5 (D82): watching closer, a wait, escalations

    def activity(self, snap: dict[str, Any]) -> dict[str, Any]:
        """What Bounded Response is doing now, as {"kind", "text"}; a wait also carries "expires_at".

        The kinds are `scan` (health checks, nothing else going on), `busy` (a stage or the settling
        of flagged activity), `wait` (the operator's turn), `down` (the system can't be read, or its
        mission is unhealthy) and `off`.
        """
        if not self.enabled:
            return {"kind": "off", "text": "The watch is off"}
        executor, rollback, response = snap["executor"], snap["rollback"], snap["response"]
        if executor["status"] == "running":
            return {"kind": "busy", "text": f"Applying and verifying: {self.label(response.get('action'))}"}
        if rollback["status"] == "running":
            return {"kind": "busy", "text": self.words.repair_running
                    if rollback.get("kind") == "repair"
                    else f"Applying and verifying the undo: {self.label(rollback.get('action'))}"}
        if response["status"] == "running":
            return {"kind": "busy", "text": "the Response agent is choosing an option"}
        if snap["analysis_running"] or snap["investigation"]["status"] == "running":
            return {"kind": "busy", "text": "the Investigation agent is reading the evidence"}
        if self.status in self.connector.problem_kinds:
            return {"kind": "down", "text": self.message}
        if response.get("awaiting") and response.get("observe_only"):
            return {"kind": "scan", "text": "Observing only: the proposal to " + self.label(response.get("action"))
                                            + " is kept for the record, and nothing runs"}
        if response.get("awaiting"):
            return {"kind": "wait", "text": "Your turn: approve or reject the proposal to "
                                            + self.label(response.get("action")),
                    "expires_at": response.get("expires_at")}
        if rollback["status"] == "proposed":
            return {"kind": "wait", "text": "Your turn: approve or reject the proposal to "
                                            + self.label(rollback.get("action")),
                    "expires_at": rollback.get("expires_at")}
        if self.status == "unhealthy":
            return {"kind": "down", "text": self.words.unhealthy}
        if self.pending:
            return {"kind": "busy", "text": self._retry_text() if self.status == "blocked" else
                    f"{len(self.pending)} flagged event(s) wait for a dashboard before an analysis"
                    if self.status == "headless"
                    else self.message if self.status in ("budget", "day_budget")  # FIX-7, FINAL-02: until it frees
                    else f"{len(self.pending)} flagged event(s): the analysis starts when the activity settles"}
        if self.last_scan is None:
            return {"kind": "scan", "text": "Starting the first health check"}
        if self.last_scan["healthy"] is False:
            return {"kind": "down", "text": self.words.unhealthy}
        return {"kind": "scan", "text": f"Watching: a health check every {self.scan_seconds} seconds, all quiet"}

    def record_outcome(self, stage: str, outcome: dict[str, Any]) -> None:
        """Log a finished execution or rollback once. The server calls this as soon as one ends, so
        an analysis started right after it can't hide the outcome; ticks also check, as a fallback."""
        if outcome["id"] and outcome["status"] in FINISHED[stage] and self.logged[stage] != outcome["id"]:
            self.logged[stage] = outcome["id"]
            self.note("agent", f"{outcome.get('label') or stage}: {outcome['status']}: {outcome['message']}")

    def continue_plan(self, proposal_id: str, plan_next: str) -> None:
        """The verified first step of a two-step plan (M3e): analyze the run once more.

        The first step is verified, so the next analysis reads fresh evidence and Response may
        propose the step it enabled. It waits for the activity to settle like any flag, and Analyze
        now covers it too. It is one analysis: the plan is not repeated.
        """
        self._flag(f"plan-{proposal_id}")
        self.note("agent", f"{proposal_id} was verified and enables {plan_next}: Bounded Response analyzes the run "
                           "once more, from fresh evidence, so the Response agent can propose it")
        self._persist()

    def set_enabled(self, enabled: bool) -> None:
        if enabled != self.enabled:
            self.enabled = enabled
            self.note("info", "watch switched on" if enabled else "watch switched off")
            if not enabled:
                self.status, self.message = "off", "The automatic watch is off."
            elif self.status == "off":  # found live (section Z): it still said so until the next scan
                self.status, self.message = "starting", "Scanning goes on at the next scan."

    def _set(self, status: str, message: str) -> None:
        self.status, self.message = status, message

    def _observe(self, snap: dict[str, Any], now: datetime) -> None:
        """Log what Bounded Response's stages did since the last tick."""
        generation = snap["generation"]
        if self.generation is not None and generation != self.generation:
            self.resync = True  # an execution or rollback ran: its probe events are Bounded Response's own
        self.generation = generation
        self.agent_controls = snap.get("agent_controls") or {}
        for stage in ("executor", "rollback"):
            self.record_outcome(stage, snap[stage])
        self._lapsed(snap["response"])
        if snap["analysis_running"]:
            if not self.analysis_inflight and not self.manual_seen:
                self.manual_seen = True
                covered = len(self.pending)
                self._hand_over()  # a manual analysis covers what was flagged
                self.note("agent", f"manual analysis running; it covers the {covered} flagged event(s)"
                                   if covered else "manual analysis running")
            return
        self.manual_seen = False
        self.analysis_finished(snap, now)

    def _lapsed(self, response: dict[str, Any]) -> None:
        """A proposal that waited for the operator and lapsed without a decision.

        If the system changed under it, the flagged activity is still unanswered, so the run is
        analyzed once more. If it only expired, the operator let it pass: monitoring continues.
        """
        waited, self.awaiting = self.awaiting, response.get("proposal_id") if response.get("awaiting") else None
        if waited is None or self.awaiting is not None or response["status"] not in STALE:
            return
        if response.get("stale_reason") == "authority_revoked":
            return  # withdrawn by the server (N6), which logged and recorded why; analyzing again is the operator's call
        if response.get("stale_reason") == "evidence_changed":
            self.note("warn", f"the {self.words.system} changed before {waited} was decided, so it no longer "
                              "applies; Bounded Response analyzes the run again")
            self._flag(f"lapsed-{waited}")
            self._incident("lapsed", f"the {self.words.system} changed before {waited} was decided; Bounded Response "
                                     "analyzes again", refs={"proposals": [waited]})
        else:
            self.note("info", f"{waited} expired without a decision; monitoring continues")
            self._incident("expired", f"{waited} expired without a decision; monitoring continues",
                           refs={"proposals": [waited]})

    def analysis_finished(self, snap: dict[str, Any], now: datetime | None = None) -> None:
        """Count the automatic analysis's model calls and log its outcome, once.

        The server calls this when the analysis task ends, before an approval or a new analysis can
        change the stages it reports; a tick also calls it, as a fallback.

        An analysis that couldn't reach the model keeps its flags and is tried again after a growing pause
        (Z1b). One that the model answered badly, or a change in the system cut short, is tried once more
        after 30 seconds, because nothing else would answer the flagged activity; a retry is never
        retried, and then one line says so.
        """
        if not self.analysis_inflight:
            return
        self.analysis_inflight = False
        self.analyzed = []
        now = now or self.clock()
        calls, stopped = self._outcome(snap)
        self.ledger.record(now, calls)
        retry, self.retrying = self.retrying, False
        if stopped is None:
            self.tries, self.handed = 0, []
            return
        if stopped["status"] == UNREACHABLE:
            self._keep(now, stopped)
            return
        self.tries = 0  # the model answered, or wasn't what failed
        early = stopped is snap["investigation"]  # it stopped before Response
        self.retried = sum(1 for item in self.handed if not item["id"].startswith(SECOND_LOOK)) or self.retried
        self.handed = []
        if not retry and ((early and stopped["status"] in ANSWERED_BADLY) or stopped.get("retryable")
                          or stopped["status"] in STALE):
            self._once_more(now)
        elif stopped["status"] not in SETTLED:
            self._give_up(self.retried, str(stopped.get("message") or stopped["status"])[:120].rstrip(". "), now,
                          what="analysis" if early else "proposal")

    def manual_started(self, where: str = "") -> None:
        """The operator asked for an analysis (`where`: from the terminal or the hub): it covers what was
        flagged, and the log says so at once."""
        covered = len(self.pending)
        self._hand_over()
        self.manual_seen = True  # so the next tick doesn't announce it again
        self.retry_at = self.refusal = None
        self.note("agent", f"you started an analysis{where}: Investigation, then Response"
                           + (f"; it covers the {covered} flagged event(s)" if covered else ""))
        self._incident("analysis_started", f"the operator started an analysis{where}: Investigation, then Response",
                       open_as="activity", title="Analysis requested by the operator")

    def manual_finished(self, snap: dict[str, Any]) -> None:
        """Log the outcome of an analysis the operator started.

        Its model calls count against that analysis's own budget (decision 0002's 8 calls and
        150,000 tokens), and it is never retried: the operator can click again. The flags it covered
        are kept when the model couldn't be reached (Z1b).
        """
        self.analyzed = []
        calls, stopped = self._outcome(snap)
        self.ledger.record(self.clock(), calls)
        if stopped is not None and stopped["status"] == UNREACHABLE:
            self._keep(self.clock(), stopped)
        else:
            self.tries, self.handed = 0, []

    def _outcome(self, snap: dict[str, Any]) -> tuple[int, dict[str, Any] | None]:
        """Log how an analysis ended. Returns its model calls, and the stage that stopped it, if any."""
        investigation, response = snap["investigation"], snap["response"]
        calls = int(investigation.get("api_rounds") or 0) + int(response.get("api_rounds") or 0)
        stopped = None
        if investigation["status"] != "completed":
            stopped = investigation
            self.note("agent", f"the Investigation agent stopped ({investigation['status']}): {investigation['message']} · {calls} model calls")
        elif response["status"] == "reviewed" and response.get("authorized_by_policy") and response.get("action"):
            self.note("alert", f"the Response agent proposes to {self.label(response['action'])}; authorized "
                               f"automatically by policy · {response['proposal_id']}, {calls} model calls")
        elif response["status"] == "completed" and response.get("action"):
            if response["action"] == self.connector.catalog.MONITORING:
                self.note("agent", f"the Investigation agent rates the risk {investigation.get('risk_level')}; Response: keep monitoring, "
                                   f"no action needed · {response['proposal_id']}, {calls} model calls")
            elif option_kinds.core(response["action"]):  # OPT-5 (D82): it ran at once, with nothing to approve
                self.note("agent", f"the Response agent chose to {option_kinds.label(response['action'])}; nothing "
                                   f"changes in the system · {response['proposal_id']}, {calls} model calls")
            elif response.get("observe_only"):
                self.note("alert", f"the Response agent proposes to {self.label(response['action'])}: kept for the record, "
                                   f"since Bounded Response observes only · {response['proposal_id']}, {calls} model calls")
            else:
                who = (f"the Response agent's reply couldn't be used ({response['fixed_order']}), so trusted code"
                       if response.get("fixed_order") else "the Response agent")
                self.note("alert", f"{who} proposes to {self.label(response['action'])}: awaiting your "
                                   f"approval · {response['proposal_id']}, {calls} model calls")
                self.awaiting = response["proposal_id"]  # known at once, should it lapse before a tick
        else:
            stopped = response
            self.note("agent", f"the Response agent stopped ({response['status']}): {response['message']} · "
                               f"{calls} model calls")
        return calls, stopped

    def _sample_rate(self, now: datetime, scan: dict[str, Any]) -> None:
        """Keep a minute of the system's business count (the connector's `business_count`)."""
        self.components = scan.get("components")
        count = self.connector.business_count(scan)
        if count is None:
            return
        if self.rate_samples and (scan["run_changed"] or count < self.rate_samples[-1][1]):
            self.rate_samples.clear()  # a new run counts from zero
        self.rate_samples.append((now, count))
        while len(self.rate_samples) > 2 and now - self.rate_samples[1][0] >= RATE_WINDOW:
            self.rate_samples.popleft()

    def rate_per_minute(self) -> float | None:
        """The business count's rate per minute over the last minute of scans, or None before two
        samples."""
        if len(self.rate_samples) < 2:
            return None
        (first, low), (last, high) = self.rate_samples[0], self.rate_samples[-1]
        span = (last - first).total_seconds()
        return round((high - low) * 60 / span, 1) if span > 0 else None
