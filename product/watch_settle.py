"""Settling (CODE-4, from product/watch.py): once flagged activity has settled, what comes of it: a follow-up of
Bounded Response's last action, the restore while the mission is down, nothing when its own control already
stopped it, a join to a request that answers it (D64), a wait, or an automatic analysis."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from product.watch_state import BLOCKED, HEADLESS_WAIT, RETRY_REFUSED, SECOND_LOOK
from product.watch_state import WatchState


def activity(item: dict[str, Any]) -> tuple[str, str]:
    """SPEED-4: what one flag is about, to tell separate activity apart: its rule, and the client, account, host or
    source its event names."""
    event = item.get("event") or {}
    detail = event.get("detail") or {}
    subject = next((str(detail[key]) for key in ("address", "client", "user", "account", "host", "destination")
                    if detail.get(key)), str(event.get("source_asset") or ""))
    return str(item.get("rule") or ""), subject


class WatchSettle(WatchState):
    """What comes of flagged activity once it has settled."""

    async def _settle(self, scan: dict[str, Any], snap: dict[str, Any], new: list[dict[str, Any]], view: Any,
                      now: datetime) -> None:
        """Once the flagged activity has settled, what comes of it: a follow-up, the restore while the mission
        is down, nothing when a control already stopped it, a wait (a retry's pause, no dashboard, a request that
        already answers it, this hour's or today's model budget), else an automatic analysis."""
        words = self.words
        busy = (snap["analysis_running"] or snap["investigation"]["status"] == "running"
                or snap["response"]["status"] == "running")
        # With today's model budget spent, the follow-up starts too: the Detection agent's check alone decides it
        # (FINAL-02), so a control's follow-up never waits for the next day.
        if self.follow_up is not None and not busy and scan["healthy"] is not False and not self.hour_spent(now) and (
                begun := await self.follow_up(now)):
            # Q27: the follow-up of Bounded Response's last action covers what was flagged since it, unless
            # it was decided with no analysis at all (`begun` is then "decided").
            if begun is True:
                self._hand_over()
            self._set("following_up", "Following up Bounded Response's last action: what did it do?")
            return
        if scan["healthy"] is False:
            # No control is eligible while the mission is down, so flagged activity waits and
            # the watch asks at once for what would restore the system.
            if not busy:
                await self._offer_restore(now, urgent=True)
            self._set("unhealthy", words.unhealthy_status
                      + (f" {len(self.pending)} flagged event(s) wait until it recovers." if self.pending else ""))
            return
        self._leave_window(now)
        if not self.pending:
            self._set("watching", "No new suspicious activity." if not busy else "Analysis running.")
            if not busy:
                await self._offer_restore(now, urgent=False)
            return
        if self._escalation_hold():  # OPT-5c: flags about an escalated unit wait for a person
            return
        if not busy and await self._contain_first():
            return
        if busy and await self._beside(now, new):
            return
        if busy or (new and not self.settled(now) and not self.at_once()):
            self._set("settling", f"{len(self.pending)} flagged event(s); waiting for the activity to settle.")
            return
        stopped = self.connector.contained(self.pending, self.connector.own_controls(self.agent_controls, scan),
                                           view)
        if stopped:
            summary = (f"contained: {len(self.pending)} flagged event(s) were stopped by Bounded Response's own "
                       f"verified {', '.join(stopped)}; no analysis needed (0 model calls)")
            self.note("agent", summary)
            self._incident("echo", summary, refs={"events": [item["id"] for item in self.pending]})
            if self.incidents is not None and not self.incidents.stage_reached("verified"):
                self._close_incident("contained", "Bounded Response's own verified control stopped the attempts")
            self.pending.clear()
            self._set("watching", "The latest flagged activity was stopped by Bounded Response's own verified control.")
            return
        if self.retry_at is not None and now < self.retry_at:
            self._set("blocked", self._retry_text() + "." if self.tries else BLOCKED)
            return
        if not self.dashboard_open(now) and not self.settings.analyze_headless:
            if self.status != "headless":
                self.note("info", "no dashboard is open, so the flagged activity waits for one before a model is "
                                  "called; the scan goes on")
            self._set("headless", HEADLESS_WAIT.format(count=len(self.pending)))
            return
        if self._join(now):
            return
        if self.day_budget.spent():
            # FINAL-02 (D85): no model call until 00:00 UTC; the flags are kept until they leave the window.
            why = self.day_budget.words()
            if self.status != "day_budget":
                self.note("warn", f"{why}: flags are kept until they leave the window, and no analysis starts; a "
                                  "follow-up is decided by the Detection agent's check alone")
            self._set("day_budget", f"{why[0].upper()}{why[1:]}. {len(self.pending)} flagged event(s) wait.")
            return
        if self.spent(now):
            # FIX-7 (D64): the flags wait, and are kept until they leave the window; nothing is analyzed this hour.
            if self.status != "budget":
                self.note("warn", f"this hour's model budget is spent ({self.ledger.used(now)} of "
                                  f"{self.settings.model_calls_per_hour} calls): flags are kept, and no analysis or "
                                  "follow-up starts until it frees up")
            self._set("budget", f"This hour's model budget is spent ({self.ledger.used(now)} of "
                                f"{self.settings.model_calls_per_hour} calls); {len(self.pending)} flagged event(s) "
                                "wait.")
            return
        beside = {activity(item) for item in self.sided}
        if beside and any(activity(item) in beside for item in self.pending if item.get("event") is not None):
            # SPEED-4: the activity an analysis beside it covers waits for that analysis to end
            self._set("settling", "Flags of the activity the analysis beside it covers wait for it to end.")
            return
        count = len(self.pending)
        # Only Bounded Response's own second look (a retry, a proposal the system changed under, or the next
        # step of a plan): no new flag.
        again = all(item["id"].startswith(SECOND_LOOK) for item in self.pending)
        planned = any(item["id"].startswith("plan-") for item in self.pending)
        flagged_at = min((item["at"] for item in self.pending if item.get("at")), default=None)
        started = await self.start_analysis()
        if started is True:
            self.analysis_inflight = True
            self.retrying = again and any(item["id"].startswith("retry-") for item in self.pending)
            self.refusal = self.retry_at = None
            self._hand_over()
            self.note("agent", "automatic analysis started for the plan's next step: Investigation, then Response"
                      if again and planned else "automatic analysis started again: Investigation, then Response" if again
                      else f"automatic analysis started for {count} flagged event(s): Investigation, then Response")
            self._incident("analysis_started", "automatic analysis started: Investigation, then Response",
                           open_as="activity", title="Analysis of flagged activity")
            self._time("settled", flagged_at or now, now, "again" if again else f"{count} flag(s)")
            if self.incidents is not None:
                try:
                    self.incidents.step("detection", f"settled: {count} flag(s) go to one analysis, Investigation "
                                                     "then Response")
                except Exception:
                    pass
            self._set("analyzing", "Automatic analysis running.")
        elif isinstance(started, str):
            # e.g. missing model settings, or a failed evidence capture: say so once, keep the flags,
            # and try again after a pause rather than on every scan.
            if started != self.refusal:
                self.refusal = started
                self.note("warn", f"automatic analysis refused: {started[:200]}")
            self.retry_at = now + RETRY_REFUSED
            self._set("blocked", BLOCKED)
        else:
            self._set("settling", "Another stage is busy; the analysis starts when it finishes.")

    def settled(self, now: datetime) -> bool:
        """SPEED-2: flagged activity has settled once no new flag came for `[watch] settle_seconds`, whatever routine
        events keep arriving; a scan with no new event at all settles it at once (see `_settle`)."""
        return self.last_flagged is None or now - self.last_flagged >= self.settle

    async def _beside(self, now: datetime, new: list[dict[str, Any]]) -> bool:
        """SPEED-4: flags of activity separate from what the running analyses cover, once settled as for any analysis,
        start an analysis beside them (the server says whether there is room); flags of the same activity wait for
        them, as before."""
        settled = not new or self.settled(now) or self.at_once()
        if (self.start_side is None or not self.pending or self.spent(now) or not settled
                or not (self.dashboard_open(now) or self.settings.analyze_headless)):
            return False
        self._join(now)  # what joins a request that waits needs no analysis at all (FIX-7)
        covered = {activity(item) for item in [*self.handed, *self.sided]}
        fresh = [item for item in self.pending if not item["id"].startswith(SECOND_LOOK) and item.get("event") is not None
                 and activity(item) not in covered]
        if not fresh or not await self.start_side(fresh):
            return False
        gone = {item["id"] for item in fresh}
        self.pending[:] = [item for item in self.pending if item["id"] not in gone]
        self.sided.extend(fresh)
        if not self.pending:
            self._set("analyzing", "Analyses running side by side.")
            return True
        return False

    def side_finished(self, flags: list[dict[str, Any]], *, again: bool) -> None:
        """SPEED-4: an analysis beside the running one ended; flags it couldn't answer wait for the next analysis."""
        gone = {item["id"] for item in flags}
        self.sided = [item for item in self.sided if item["id"] not in gone]
        if again:
            held = {item["id"] for item in self.pending}
            self.pending.extend(item for item in flags if item["id"] not in held)
            self.note("agent", f"{len(flags)} flagged event(s) the analysis beside it couldn't answer wait for the next "
                               "analysis")

    async def _contain_first(self) -> bool:
        """D73 (SPEED-5): new flags, each tried once, may contain first before the activity settles; the server says
        whether the policy names their rule. The flags stay: the analysis that follows answers them."""
        if self.contain is None:
            return False
        fresh = [item for item in self.pending if not item.get("contain_tried") and item.get("rule")
                 and not item["id"].startswith(SECOND_LOOK)]
        if not fresh:
            return False
        for item in fresh:
            item["contain_tried"] = True
        if not await self.contain(fresh):
            return False
        self._set("containing", "Contain first: the Execution agent applies trusted code's pick.")
        return True

    def at_once(self) -> bool:
        """SPEED-2: a flag of a reviewed rule that says its flag starts an analysis without settling."""
        rules: frozenset[str] = getattr(self.connector, "analyze_at_once", frozenset())
        return any(item.get("rule") in rules for item in self.pending)

    def spent(self, now: datetime) -> bool:
        """No analysis may start: this hour's model budget is spent, or today's (FINAL-02, D85)."""
        return self.hour_spent(now) or self.day_budget.spent()

    def hour_spent(self, now: datetime) -> bool:
        """FIX-7 (D64): the last hour's model calls reached `[watch] model_calls_per_hour`."""
        return self.ledger.used(now) >= self.settings.model_calls_per_hour

    def _join(self, now: datetime) -> bool:
        """FIX-7: flags on what is already answered (a request that waits for a person), by the same rule
        and techniques, join it with no model call; what is new is analyzed. True when nothing is left."""
        if self.joins is None:
            return False
        candidates = [item for item in self.pending if not item["id"].startswith(SECOND_LOOK)]
        joined = self.joins(candidates) if candidates else []
        if not joined:
            return False
        by_what: dict[str, list[str]] = {}
        for item, what in joined:
            by_what.setdefault(what, []).append(item["id"])
        gone = {identifier for identifiers in by_what.values() for identifier in identifiers}
        self.pending[:] = [item for item in self.pending if item["id"] not in gone]
        for what, identifiers in by_what.items():
            text = (f"{len(identifiers)} flagged event(s) join {what}: the same activity, already answered, so no new "
                    "analysis (0 model calls)")
            self.note("agent", text)
            refs = {"events": [item for item in identifiers if not item.startswith("ANOM-")][:12],
                    "anomalies": [item for item in identifiers if item.startswith("ANOM-")][:12]}
            self._incident("joined", text, refs={key: value for key, value in refs.items() if value})
        if self.pending:
            return False
        self._set("watching", "The latest flagged activity joined what is already answered.")
        return True

    async def _offer_restore(self, now: datetime, *, urgent: bool) -> None:
        """Ask the server to propose the first possible undo or repair not yet proposed automatically.

        A repair is asked for at once. An undo waits for the quiet period, unless the mission is
        down (`urgent`). Each option is proposed automatically once; nothing changes until the
        operator approves, and the operator can still request it later.
        """
        snap = self.stages()  # after this tick's scan, which the options come from
        rollback = snap["rollback"]
        if (self.propose_undo is None or rollback["status"] in {"proposed", "running"}
                or snap["response"].get("awaiting")):
            return
        # Z4a: each lasting control's undo once, newest first, one at a time; one that a later control needs
        # waits for that, and a temporary one is never proposed by itself. FIX-17: the watch alone proposes
        # undos (never while an analysis runs, a follow-up's included); one a follow-up found a side effect of
        # goes first, without the quiet period.
        candidates = rollback.get("candidates") or []
        due = next((item for item in candidates if item.get("due")), None)
        candidate = due or next((item for item in candidates if item["key"] not in self.offered
                                 and item.get("auto", True)), None)
        if candidate is None:
            return
        quiet = int((now - self.quiet_since).total_seconds()) if self.quiet_since else 0
        if candidate["kind"] != "repair" and not urgent and due is None and quiet < self.undo_quiet.total_seconds():
            return
        self.offered.add(candidate["key"])
        if self.store is not None and self.scanner.run_id:
            self.store.add_offered(self.scanner.run_id, candidate["key"])
        refusal = await self.propose_undo(candidate["key"])
        reverses = f'"{self.label(candidate.get("reverses"))}"'
        what = self.words.repair_offer if candidate["kind"] == "repair" else f"the undo of {reverses}"
        if refusal is not None:
            self.note("warn", f"{what} can't be proposed: {refusal[:200]}")
        elif candidate["kind"] == "repair":
            self.note("agent", self.words.repair_needed)
        elif urgent:
            self.note("agent", self.words.mission_stopped(reverses))
        elif due is not None:
            self.note("agent", f"the follow-up found a side effect of {reverses}: Bounded Response proposes its undo, "
                               "for your approval")
        elif candidate["origin"] == "outside":
            self.note("agent", f"{reverses} was applied outside Bounded Response, and nothing has been flagged for "
                               f"{quiet} seconds: Bounded Response proposes lifting it, for your approval")
        else:
            self.note("agent", f"nothing flagged for {quiet} seconds since {reverses} was verified: Bounded Response "
                               "proposes its undo, for your approval")
