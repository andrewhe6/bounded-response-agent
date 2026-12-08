"""The automatic watch (decision D15's core loop): a model-free scan every few seconds.

Each tick asks the connector for one scan of the system (its run, health, controls and the events
since the last tick) and flags new events that match a reviewed detection rule. A flag means
"worth an analysis", never proof of intent. When flagged activity has settled, the watch starts one
automatic Investigation and Response analysis, which keeps decision 0002's per-analysis cap. It never
approves or executes anything itself: a proposal waits for the operator, and only bounded autonomy
(product/autonomy.py) may apply one.

Every tick logs one line that names what Bounded Response is doing: a health check, an analysis, an
execution, or waiting for the operator. `Watch.activity` gives the same answer between ticks.

The watch also asks the server for what would bring the system back to normal, and nothing
changes until the operator approves it:

- While the mission is unhealthy, flagged activity waits (no control is eligible then), and
  the watch at once asks for the repair of a failed service, or the undo of the control that broke
  the mission.
- When nothing has been flagged for a quiet period, it asks for the undo of each lasting control in
  effect, one at a time: Bounded Response's own, newest first, then those applied outside it (Z4).

Each of those is proposed automatically once.

A two-step plan (M3e) also brings one analysis: once a step whose proposal names `plan_next` is
verified, the watch analyzes the run again from fresh evidence.

Two cases need no model, so the watch logs them and analyzes nothing: every flagged event is an
attempt that a control this instance applied and verified has already stopped (an echo,
which the connector recognizes), or the mission turned unhealthy as the execution or rollback that
just finished reported.

Everything that knows the system comes from the connector (product/integration.py): the scan, the
rules, the echo, the problems a read can have, and the watch's own sentences about the system
(`connector.wording`). Flagged activity has settled at a scan with no new event or, on a system
whose routine events never stop (health checks, a traffic generator), once no new flag came for `[watch]
settle_seconds` (SPEED-2; three quiet scans before it). The watch scans whenever the server runs, while it is switched on and the
system answers (N8). It starts a model analysis only while a dashboard is open (it polled
recently), unless the operator set `[watch] analyze_headless`; flagged activity otherwise waits,
and says so. A model that can't be reached keeps the flags, which are tried again after a growing
pause until they leave the evidence window (Z1b). Before each scan the server reconciles any operation a stopped server left unsettled
and renews its writer lease (product/operations.py). With the store (agent_store.py), its event cursor
and unanalyzed flags, the possible undos and repairs it already proposed and its model-call ledger survive
a restart: a restarted server resumes the same run where it left off and analyzes nothing again
(M1e).

`Watch` is built of parts, each in a module of its own (CODE-4): the scan (`watch_scan.py`), settling
(`watch_settle.py`), tries again (`watch_retries.py`), the activity line and the log (`watch_activity.py`), the call
ledger (`watch_ledger.py`), and the state they share, with what survives a restart (`watch_state.py`).
"""

from __future__ import annotations

import asyncio
from time import monotonic

# The watch's parts are each in a module of their own (CODE-4): the scan, settling, retries, the activity line, the
# call ledger, and the state they share. What its callers use of them is imported here, as before.
from product.watch_activity import WatchActivity
from product.watch_ledger import CallLedger as CallLedger
from product.watch_observe import WatchObserve
from product.watch_retries import WatchRetries
from product.watch_scan import WatchScan
from product.watch_settle import WatchSettle
from product.watch_state import WatchState
from product.watch_state import (AUTO_MINUTES as AUTO_MINUTES, AUTO_ROUNDS as AUTO_ROUNDS, LOG_LIMIT as LOG_LIMIT,
                                 UNDO_QUIET as UNDO_QUIET, text as text)


class Watch(WatchScan, WatchSettle, WatchActivity, WatchRetries, WatchObserve, WatchState):
    """The tick logic over one connector. The server supplies the stage snapshot and the starters. Each tick reads
    one scan (WatchScan), then settles what it flagged (WatchSettle); the parts keep their state in WatchState."""

    async def wait_for_events(self, seconds: float) -> bool:
        """SPEED-2: wait up to `seconds` for the system's next event, where its scanner can (contract 1.4.0); True
        once it waited, False when it can't or the read failed (the loop then sleeps, as before)."""
        wait = getattr(self.scanner, "wait", None)
        if wait is None or seconds < 1 or not self.enabled:
            return False
        try:
            return bool(await asyncio.to_thread(wait, self.reader, seconds))
        except Exception:  # the next scan reads the system and says what is wrong
            return False

    async def tick(self) -> None:
        try:
            if self.prepare is not None:
                try:
                    await self.prepare()
                except Exception:
                    self.note("warn", "the server's work before this scan failed; it is tried again next scan")
            await self._tick()
        finally:
            self._persist()
            self.ticked_at = monotonic()  # FINAL-04: a watch that stops ticking is noticed (webapp/health.py)

    async def _tick(self) -> None:
        now = self.clock()
        if not self.enabled:
            if self.status != "paused":  # Q21a: a disabled instance says so
                self._set("off", "The automatic watch is off.")
            return
        snap = self.stages()
        self._observe(snap, now)
        executing = snap["executor"]["status"] == "running"
        if executing or snap["rollback"]["status"] == "running":
            self.resync = True
            activity = "the Execution agent" if executing else "rollback"
            self.note("busy", f"{self.activity(snap)['text']}; scans wait")
            self._set("waiting", f"Scanning goes on when {activity} finishes.")
            return
        scan = await self._read()
        if scan is None:
            return
        new, view = self._take(scan, snap, now)
        self._observe_tick(now)  # OPT-5: watching closer and a wait end when due
        await self._settle(scan, snap, new, view, now)


MIN_GAP = 0.25  # SPEED-2: the shortest time between two scans' starts, however fast events arrive


async def run_forever(watch: Watch, interval: float | None = None) -> None:
    """Space tick starts by the interval (the watch's scan_seconds), with at most one tick in flight. On a system
    whose reads may wait for new events (contract 1.4.0, SPEED-2), the time between scans is a wait for the next
    event instead: the scan runs as soon as one arrives, at most every MIN_GAP seconds."""
    while True:
        started = monotonic()
        try:
            await watch.tick()
        except Exception:  # never relay exception text into the dashboard
            watch.note("warn", "scan failed; retrying")
        # OPT-5b: watching closer shortens the watch's own interval while it lasts
        left = max(0, (interval or watch.scan_seconds) - (monotonic() - started))
        if await watch.wait_for_events(left):
            left = max(0, MIN_GAP - (monotonic() - started))
        await asyncio.sleep(left)
