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
whose routine events never stop (health checks, a traffic generator), after `SETTLE_SCANS` scans in
a row with no new flag (Q7). The watch scans whenever the server runs, while it is switched on and the
system answers (N8). It starts a model analysis only while a dashboard is open (it polled
recently), unless the operator set `[watch] analyze_headless`; flagged activity otherwise waits,
and says so. A model that can't be reached keeps the flags, which are tried again after a growing
pause until they leave the evidence window (Z1b). Before each scan the server reconciles any operation a stopped server left unsettled
and renews its writer lease (product/operations.py). With the store (agent_store.py), its event cursor
and unanalyzed flags, the possible undos and repairs it already proposed and its model-call ledger survive
a restart: a restarted server resumes the same run where it left off and analyzes nothing again
(M1e).
"""

from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timedelta, timezone
from time import monotonic
from typing import Any, Awaitable, Callable

from product.detection.anomaly import AnomalyDetector, DetectionSettings
from product.events import common
from product.flowgraph import FlowGraph
from product.integration import served_system
from product.integration_settings import WatchSettings
from product import skills, techniques

# The defaults; the private settings' [watch] table may change the two marked (M1f).
SCAN_SECONDS = 2                           # [watch] scan_seconds (Q10c: events as they arrive)
DASHBOARD_TIMEOUT = timedelta(seconds=15)  # the dashboard polls every second
AUTO_ROUNDS = 2                            # model rounds per stage in an automatic analysis
AUTO_MINUTES = 60                          # the widest window ([watch] window_minutes may shorten it, Z5b)
LOG_LIMIT = 500  # with a SCAN line every 2 seconds: about 17 minutes of history
RUN_NOTES = "run_notes"                    # the store's setting that keeps what the watch carries (Z5c)
RETRY_REFUSED = timedelta(seconds=30)      # a refused automatic analysis keeps its flags and retries
# Z1b (D46): a model that can't be reached keeps the flags and is tried again after a growing pause, until
# they leave the evidence window. A try that can't reach it costs nothing; one that is answered badly does,
# so that is tried once more only.
PAUSES = tuple(timedelta(seconds=seconds) for seconds in (30, 60, 120, 240, 480, 900))
UNREACHABLE = "model_unavailable"
# Why an analysis that ended UNREACHABLE couldn't call the model: the model itself, or, under D66, the skills
# it would read, which a run then says (`skills.UNAVAILABLE`). Either way the flags are kept and tried again.
UNREACHED, NO_SKILLS = "the model can't be reached", "the agents' skills can't be used"
ANSWERED_BADLY = {"model_output_invalid", "model_refused", "budget_exhausted", "tool_limit_reached",
                  "api_round_limit_reached"}
SETTLED = {"completed", "reviewed", "denied", "recommended"}  # Response ended with an answer of its own
SECOND_LOOK = ("retry-", "lapsed-", "plan-")  # Bounded Response's own second look, not a new flag
# Flagged activity has settled at a scan with no new event, or, on a system whose routine traffic
# never stops (health checks, a traffic generator), once this many scans in a row brought no new flag.
SETTLE_SCANS = 3
UNDO_QUIET = timedelta(seconds=30)         # [watch] undo_quiet_seconds: quiet this long, propose the undo
RATE_WINDOW = timedelta(minutes=1)         # the dashboard's business rate per minute
GRAPH_SAVE = timedelta(seconds=30)         # S1: the flow graph is stored at most this often
STALE = {"stale_evidence", "stale_run"}    # the system changed under an analysis: worth one more try
BLOCKED = "Flagged activity can't be analyzed automatically yet; retrying every 30 seconds. See the log."
# N8: the scan runs whether or not a dashboard is open; an analysis waits for one unless the
# operator set [watch] analyze_headless.
HEADLESS_WAIT = ("{count} flagged event(s) wait for an analysis: open the dashboard, or set [watch] "
                 "analyze_headless to analyze without it.")
FINISHED = {"executor": {"verified", "rolled_back", "failed", "denied"},
            "rollback": {"restored", "path_restored_mission_not_restored", "service_restored_mission_not_restored",
                         "failed", "denied"}}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def text(value: Any, limit: int = 60) -> str:
    """A field from untrusted evidence, cut short for a log line."""
    return str(value)[:limit] if value is not None else "?"


class CallLedger:
    """Model calls Bounded Response's analyses spent in the last hour: a record for the Model tab, not a cap.

    Each analysis keeps its own cap (decision 0002: 8 calls and 150,000 tokens). With a store, each
    spend is written to its model ledger, and a new ledger starts from the hour already recorded there.
    """

    def __init__(self, window: timedelta = timedelta(hours=1), *,
                 store: Any = None, now: datetime | None = None) -> None:
        self.window, self.store = window, store
        self.entries: deque[tuple[datetime, int]] = deque()
        if store is not None:
            self.entries.extend(store.calls_since((now or now_utc()) - window))

    def used(self, now: datetime) -> int:
        while self.entries and now - self.entries[0][0] >= self.window:
            self.entries.popleft()
        return sum(calls for _, calls in self.entries)

    def record(self, now: datetime, calls: int) -> None:
        if calls > 0:
            self.entries.append((now, calls))
            if self.store is not None:
                self.store.record_calls(now, calls)


def _after(event: dict[str, Any], moment: datetime) -> bool:
    """Whether an event happened after a moment, by its own timestamp."""
    try:
        return datetime.fromisoformat(str(event.get("timestamp")).replace("Z", "+00:00")) > moment
    except ValueError:
        return False


class Watch:
    """The tick logic over one connector. The server supplies the stage snapshot and the starters."""

    def __init__(self, *, connector: Any, stages: Callable[[], dict[str, Any]],
                 start_analysis: Callable[[], Awaitable[bool | str]],
                 propose_undo: Callable[[str], Awaitable[str | None]] | None = None,
                 reader: Callable[[str], dict] | None = None,
                 clock: Callable[[], datetime] = now_utc, incidents: Any = None, store: Any = None,
                 settings: WatchSettings | None = None,
                 baseline: Callable[[], dict[str, Any] | None] | None = None,
                 detection: DetectionSettings | None = None,
                 prepare: Callable[[], Awaitable[None]] | None = None,
                 follow_up: Callable[[datetime], Awaitable[bool | str]] | None = None,
                 joins: Callable[[list[dict[str, Any]]], list[tuple[dict[str, Any], str]]] | None = None) -> None:
        self.connector, self.words = connector, connector.wording
        self.follow_up = follow_up  # Q27: the server's follow-up of its last action, started from a scan
        # FIX-7: which waiting flags join what is already answered (a request that waits for a person),
        # each with what it joins; they start no analysis.
        self.joins = joins
        self.stages, self.start_analysis, self.clock = stages, start_analysis, clock
        self.reader = reader or connector.reader()
        self.baseline = baseline or connector.reviewed_baseline  # the reviewed baseline the rules read
        self.settings = settings or WatchSettings()
        self.scan_seconds = self.settings.scan_seconds
        self.undo_quiet = timedelta(seconds=self.settings.undo_quiet_seconds)
        self.incidents = incidents             # an incidents.IncidentLog, or None
        self.store = store                     # an agent_store.AgentStore, or None: nothing persists
        self.propose_undo = propose_undo      # asks the server for an undo proposal; None, or why not
        self.prepare = prepare                # the server's work before each scan (N7: reconciliation, the lease)
        self.scanner = connector.scanner()
        # Anomalies in the system's counters (N5c): rates learned during a warm-up, and reviewed limits.
        self.detector = AnomalyDetector(scope=connector.metric_scope(), ignore=connector.metric_ignore(),
                                        describe=connector.describe_series, settings=detection, store=store,
                                        key=connector.id)
        self.ledger = CallLedger(store=store, now=clock())
        self.enabled = True
        self.resume_note = False             # Q21a: the first scan after it is enabled says what was lost
        self.paused_at: datetime | None = None  # when the instance was disabled: later events are never skipped
        self.last_seen: datetime | None = None
        self.status, self.message = "starting", "Waiting for the first scan."
        self.last_scan: dict[str, Any] | None = None
        self.log: deque[dict[str, Any]] = deque(maxlen=LOG_LIMIT)
        self.log_seq = 0                      # the newest log entry's number; the overview reads after one
        self.last_events: list[dict[str, Any]] = []  # the latest scan's run events, for the evidence view
        self.components: dict[str, Any] | None = None  # the latest scan's business counters
        # This run's events written while Bounded Response's own control or probes ran: not scanned.
        self.skipped: set[str] = set()
        # FIX-2: the events Bounded Response's own writes and probes made since the last scan, as the executor named
        # them; None when it couldn't (another connector, a cut list, a restart): then the whole window is skipped.
        self.own: set[str] | None = set()
        self.named = False  # an executor named its events since the last scan; a write nobody named counts as unknown
        self.rate_samples: deque[tuple[datetime, int]] = deque()  # the business count over the last minute
        # Flagged activity not yet analyzed: {"id", "event"}; an unhealthy-mission flag has no event.
        self.pending: list[dict[str, Any]] = []
        self.unflagged_scans = 0              # scans in a row with no new flag (SETTLE_SCANS)
        self.analyzed: list[dict[str, Any]] = []  # the flags the running analysis covers, for the map
        self.agent_controls: dict[str, dict[str, Any]] = {}  # from the server: its verified controls
        self.handed: list[dict[str, Any]] = []  # every flag the latest analysis covers, to keep if it fails (Z1b)
        self.tries = 0                        # tries in a row that couldn't reach the model
        self.kept_why = UNREACHED              # why they couldn't: the model, or its skills (D66)
        self.retried = 0                      # how many flags the analysis that is tried once more covered
        self.gave_up: dict[str, Any] | None = None  # flags that got no analysis, and why, until the next one
        self.analysis_inflight = False        # an automatic analysis this watch started
        self.manual_seen = False
        self.generation: int | None = None    # the server's execution counter at the last tick
        self.resync = False
        self.refusal: str | None = None
        self.retry_at: datetime | None = None  # after a refusal, when to try the analysis again
        self.problem: str | None = None       # the read problem currently shown, if any
        self.failures = 0                     # failed scans in a row
        self.healthy: bool | None = None
        self.logged: dict[str, str | None] = {"executor": None, "rollback": None}
        self.retrying = False                 # the analysis in flight is itself a retry
        self.awaiting: str | None = None      # the proposal that was waiting for the operator
        self.quiet_since: datetime | None = None  # the last flagged activity or control change
        self.offered: set[str] = set()        # possible undos and repairs already proposed automatically, by key
        self.resumed: dict[str, Any] | None = None  # the saved cursor this watch started from, until logged
        self._saved: tuple | None = None
        # S1: the current run's flow graph, from the scans; the latest counters and container reads,
        # which a graph built from a capture's events adds (Response's caution, the Mapper agent).
        self.graph: FlowGraph | None = None
        self.graph_problem: str | None = None
        # Z5c: what the connector keeps of the run from every scan (its approved changes and counts), or None.
        self.run_notes: dict[str, Any] | None = (store.get_setting(RUN_NOTES) if store is not None
                                                 and hasattr(store, "get_setting") else None)
        self._saved_notes = self._notes_key()
        self.last_metrics: dict[str, Any] | None = None
        self.last_runtime: dict[str, Any] | None = None
        self._graph_dirty = False
        self._graph_saved_at: datetime | None = None
        self._resume()

    # ----- persistence (M1e) -----

    def _resume(self) -> None:
        """Start from the saved cursor: the run, the last event scanned and the flags not yet analyzed."""
        cursor = self.store.load_cursor() if self.store is not None else None
        if not cursor or type(cursor.get("run_id")) is not str or type(cursor.get("sequence")) is not int:
            return
        self.scanner.run_id, self.scanner.sequence = cursor["run_id"], max(0, cursor["sequence"])
        now = self.clock().isoformat()
        self.pending = [{**item, "at": item["at"] if type(item.get("at")) is str else now}
                        for item in cursor.get("pending") or []
                        if type(item) is dict and type(item.get("id")) is str
                        and (item.get("event") is None or type(item.get("event")) is dict)][:200]
        self.offered = self.store.load_offered(cursor["run_id"])
        self.resync = bool(cursor.get("resync"))
        self.own = None if self.resync else set()  # a write before a restart: its own events can't be named now
        self.resumed = cursor
        self._saved = self._cursor_key()

    def _cursor_key(self) -> tuple:
        return (self.scanner.run_id, self.scanner.sequence, tuple(item["id"] for item in self.pending), self.resync)

    def _observe_flows(self, scan: dict[str, Any], new: list[dict[str, Any]], now: datetime) -> None:
        """S1: add this scan's new events, counters and container reads to the run's flow graph,
        model-free, and store it at most every 30 seconds. A restarted watch that resumes the same
        run continues the stored graph. Evidence the connector can't give is noted once and changes
        nothing."""
        run = scan["run_id"]
        if self.graph is None or self.graph.run_id != run:
            stored = (FlowGraph.restore(self.store.load_graph(run))
                      if self.store is not None and not scan["run_changed"] else None)
            self.graph = stored if stored is not None and stored.run_id == run else FlowGraph(
                served_system(self.connector), run)
            self._graph_dirty = True
        if scan.get("metrics") is not None:
            self.last_metrics = scan["metrics"]
        if scan.get("runtime") is not None:
            self.last_runtime = scan["runtime"]
        try:
            changed = self.graph.observe(self.connector.flow_evidence(new, scan.get("metrics"), scan.get("runtime")),
                                         at=now)
        except (ValueError, KeyError, TypeError, AttributeError):
            if self.graph_problem is None:
                self.note("warn", "the flow graph couldn't read this scan's flows; it keeps what it had")
            self.graph_problem = "The flow graph couldn't read the latest scan's flows."
            return
        self.graph_problem = None
        self._graph_dirty = self._graph_dirty or changed
        if (self.store is not None and self._graph_dirty
                and (self._graph_saved_at is None or now - self._graph_saved_at >= GRAPH_SAVE)):
            if self.store.save_graph(self.graph.snapshot()):
                self._graph_saved_at, self._graph_dirty = now, False

    def _notes_key(self) -> tuple | None:
        notes = self.run_notes
        return (notes.get("run_id"), notes.get("through"), notes.get("complete")) if type(notes) is dict else None

    def _carry(self, scan: dict[str, Any]) -> None:
        """Z5c: the connector adds this scan's new events to what it keeps of the run; a scan it can't read
        loses the record for this run."""
        carry = getattr(self.connector, "carry", None)
        if carry is None:
            return
        try:
            self.run_notes = carry(self.run_notes, scan)
        except (KeyError, TypeError, ValueError, AttributeError):
            self.run_notes = {**(self.run_notes or {}), "complete": False}

    def _persist(self) -> None:
        """Save the cursor, the unanalyzed flags and what is kept of the run, when they changed."""
        if self.store is None or self.scanner.run_id is None:
            return
        if self._notes_key() != self._saved_notes and self.store.set_setting(RUN_NOTES, self.run_notes):
            self._saved_notes = self._notes_key()
        key = self._cursor_key()
        if key != self._saved and self.store.save_cursor(self.scanner.run_id, self.scanner.sequence,
                                                         self.pending, self.resync):
            self._saved = key

    def _hand_over(self) -> None:
        """An analysis starts and covers every flag: the map keeps showing them until it ends."""
        self.analyzed = [item for item in self.pending
                         if item.get("event") is not None or item.get("anomaly") is not None]
        self.handed = list(self.pending)
        self.gave_up = None
        self.pending.clear()

    def _flag(self, identifier: str, event: dict[str, Any] | None = None, **fields: Any) -> None:
        """Flagged activity, or Bounded Response's own second look, waits for an analysis."""
        self.pending.append({"id": identifier, "event": event, "at": self.clock().isoformat(), **fields})

    # ----- tries again (Z1b) -----

    def _keep(self, now: datetime, stopped: dict[str, Any] | None = None) -> None:
        """The model couldn't be reached, or its skills couldn't be used (D66): the flags its analysis covered wait
        again, after a growing pause."""
        self.kept_why = NO_SKILLS if skills.UNAVAILABLE in str((stopped or {}).get("message") or "") else UNREACHED
        held = {item["id"] for item in self.pending}
        self.pending[:0] = [item for item in self.handed if item["id"] not in held]
        self.handed = []
        if not self.pending:
            return
        pause = PAUSES[min(self.tries, len(PAUSES) - 1)]
        self.tries += 1
        self.retry_at = now + pause
        line = (f"{self.kept_why}, so nothing is proposed: {len(self.pending)} flagged event(s) are kept and "
                f"tried again in {int(pause.total_seconds())} seconds (try {self.tries + 1})")
        self.note("warn", line)
        if self.tries == 1:
            self._incident("analysis_kept", line)

    def _once_more(self, now: datetime) -> None:
        self._flag(f"retry-{now.isoformat()}")
        self.retry_at = now + RETRY_REFUSED
        self.note("warn", "the analysis did not finish; Bounded Response tries it once more in "
                          f"{int(RETRY_REFUSED.total_seconds())} seconds")

    def _give_up(self, count: int, why: str, now: datetime, what: str = "analysis") -> None:
        """These flags get no answer: one line says why, and that it isn't tried again by itself."""
        line = (f"{count} flagged event(s) got no {what} ({why}), and Bounded Response doesn't try them again by "
                "itself: start an analysis (Analyze now, or bounded-agent analyze) if you still need one")
        self.gave_up = {"count": count, "what": what, "why": why[:160], "at": now.isoformat()}
        self.note("warn", line)
        self._incident("not_analyzed", line)

    def _leave_window(self, now: datetime) -> None:
        """Flags that were tried without success and have left the evidence window: no analysis can see them."""
        if not self.tries and self.refusal is None:
            return
        window = timedelta(minutes=self.settings.window_minutes)
        gone = [item for item in self.pending
                if type(item.get("at")) is str and now - datetime.fromisoformat(item["at"]) >= window]
        if not gone:
            return
        self.pending = [item for item in self.pending if item not in gone]
        self._give_up(len(gone), "they left the evidence window while " + (
            self.kept_why.replace("can't be", "couldn't be") if self.tries else f"no analysis could start: {(self.refusal or '')[:100]}"), now)
        if not self.pending:
            self.tries, self.retry_at, self.refusal = 0, None, None

    def retry_view(self) -> dict[str, Any] | None:
        """The next try, as `status`, the hub and the dashboard say it; None when nothing waits for one."""
        if self.retry_at is None or not self.pending:
            return None
        return {"at": self.retry_at.isoformat(), "tries": self.tries, "kept": len(self.pending),
                "why": self.kept_why if self.tries else self.refusal or "the analysis did not finish"}

    def follow_up_failed(self, stopped: dict[str, Any]) -> None:
        """A follow-up that got no report (Z1b): Detection's check alone decided it, and the flags it covered
        wait for an analysis of their own."""
        self.analyzed = []
        if stopped.get("status") == UNREACHABLE:
            self._keep(self.clock(), stopped)
            return
        self.give_back(lambda item: True)
        if self.pending:
            self.retry_at = self.clock() + RETRY_REFUSED

    def give_back(self, which: Callable[[dict[str, Any]], bool]) -> None:
        """Flags a follow-up covered and did not answer wait for an analysis of their own."""
        held = {item["id"] for item in self.pending}
        back = [item for item in self.handed if item["id"] not in held and which(item)]
        self.pending[:0] = back
        self.handed, self.analyzed = [], []
        if back:
            self.note("agent", f"{len(back)} flagged event(s) the follow-up doesn't answer wait for an analysis of their own")
            self._incident("flagged", f"{len(back)} flagged event(s) wait for an analysis of their own", stage="detected",
                           open_as="activity", title="Flagged during a follow-up",
                           refs={"events": [item["id"] for item in back if item.get("event") is not None]})

    def mark_resync(self) -> None:
        """Bounded Response is about to write to the system: its probe events are its own, even across a restart."""
        self.resync = True
        self._persist()

    def mark_own(self, events: Any) -> None:
        """FIX-2: the event IDs a write and its probes made, which the next scan leaves out; anything else in that
        window is read and flagged as usual. None (they can't be named) leaves the whole window out, as before."""
        if events is None:
            self.own = None
        elif self.own is not None:
            self.own.update(item for item in events if type(item) is str)
        self.named = True

    # ----- incidents -----

    def _incident(self, kind: str, text: str, **fields: Any) -> None:
        """Record one step on the open incident; recording never stops the scan."""
        if self.incidents is not None:
            try:
                self.incidents.record(kind, text, **fields)
            except Exception:
                pass

    def _close_incident(self, outcome: str, text: str) -> None:
        if self.incidents is not None:
            try:
                self.incidents.close(outcome, text)
            except Exception:
                pass

    # ----- state the dashboard reads -----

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

    def note(self, kind: str, text: str) -> None:
        self.log_seq += 1
        self.log.append({"seq": self.log_seq, "time": self.clock().isoformat(), "kind": kind, "text": text[:300]})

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
                "detection": self.detector.view()}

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

    def _retry_text(self) -> str:
        view = self.retry_view()
        if not self.tries or view is None:
            return "Flagged activity can't be analyzed yet; retrying every 30 seconds"
        return (f"{self.kept_why[0].upper()}{self.kept_why[1:]}: {view['kept']} flagged event(s) are kept and tried again at "
                f"{view['at'][11:19]} UTC (try {self.tries + 1})")

    # ----- one tick -----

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

    async def _tick(self) -> None:
        now, words, system = self.clock(), self.words, self.words.system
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
        try:
            scan = await asyncio.to_thread(self.scanner.scan, self.reader)
        except Exception as error:
            self.failures += 1
            # Classify known read errors and keep unexpected diagnostics private.
            problem = (self.connector.read_problem(error)
                       if isinstance(error, (ValueError, OSError, KeyError, TypeError)) else None)
            if problem is None or (problem.kind in self.connector.transient_problems and self.failures < 2):
                message = f"{system.capitalize()} read failed. Retrying on the next scan."
                self.note("scan", message)
                self._set("retrying", message)
                return
            self.note("scan", f"{system} read failed ({problem.kind.replace('_', ' ')})")
            if problem.kind != self.problem:
                self.problem = problem.kind
                self.note("warn", f"{str(problem)} No analysis until the {system} is ready.")
            self._set(problem.kind, str(problem))
            return
        self.failures = 0
        if self.problem is not None:
            self.note("info", f"{system} ready again")
            self.problem = None
        if self.status in self.connector.problem_kinds:
            self._set("watching", f"The {system} answers again.")
        # The common event format (Q10a): every event with its source ID, whatever the connector; one
        # that isn't in that shape is left out and said so, never guessed at.
        self._carry(scan)
        source = getattr(self.connector, "system", None) or self.connector.id
        new = [record for record in (common(source, event) for event in scan["new"]) if record is not None]
        if len(new) < len(scan["new"]):
            self.note("warn", f"{len(scan['new']) - len(new)} event(s) from the {system} weren't in the common event "
                              "format and were left out")
        rebased = False  # Bounded Response's own writes ran since the last scan: its counters aren't judged
        if self.quiet_since is None:
            self.quiet_since = now
        if self.resumed is not None:
            if not scan["run_changed"]:
                self.note("info", f"back on {system} run {scan['run_id'][:8]}… after a restart, from event "
                                  f"{self.resumed['sequence']}: what came before is not analyzed again"
                                  + (f"; {len(self.pending)} flagged event(s) still wait" if self.pending else ""))
            self.resumed = None
        if scan["run_changed"]:
            open_run = (self.incidents.current or {}).get("run_id") if self.incidents is not None else None
            if open_run not in (None, scan["run_id"]):
                self._close_incident("run_changed", f"the {system} started a new run")
            self.pending.clear()
            self.analyzed = []
            self.offered.clear()  # restore keys are event IDs, which a new run reuses
            self.skipped.clear()
            self.resync = False
            self.quiet_since = now
            self.note("info", f"watching {system} run {scan['run_id'][:8]}… ({scan['latest_sequence']} events)")
        elif self.resync:
            self.resync = False
            self.quiet_since = now  # a control just changed: the quiet period starts over
            # Found live (revision 12): a control that ended just before a disable left this skip for the
            # first scan after the enable, which then skipped what happened while the instance was
            # disabled. The Execution agent's probe events are older than that; anything later is read.
            paused_at, self.paused_at = self.paused_at, None
            later = [event for event in new if paused_at is not None and _after(event, paused_at)]
            own = self.own if self.named else None
            self.own, self.named = set(), False
            if own is None:  # the connector couldn't name its own events: the whole window is left out, as before
                left = [event for event in new if event not in later]
                self.note("info", f"scanning goes on from event {scan['latest_sequence']}; the Execution agent's own probe "
                                  "events were not scanned" + (f"; the {len(later)} event(s) since it was disabled are read"
                                                               if later else ""))
            else:  # FIX-2: only its own control and probe events are left out; what else happened is read
                left = [event for event in new if event["event_id"] in own]
                self.note("info", f"scanning goes on from event {scan['latest_sequence']}: Bounded Response's own "
                                  f"{len(left)} control and probe event(s) are left out, and the "
                                  f"{len(new) - len(left)} other event(s) since are read")
            self.skipped.update(event["event_id"] for event in left)  # the evidence view says so
            new = [event for event in new if event not in left]
            self.detector.rebaseline(scan["run_id"], scan.get("metrics"), now)
            rebased = True
            if scan["healthy"] is False and snap.get("mission_failed"):
                # The execution or rollback that just finished reported this; an analysis can't restore it.
                if self.healthy is not False:
                    self.note("agent", "the mission is unhealthy after Bounded Response's own control, as the Execution agent "
                                       "reported; nothing is analyzed while it is down (0 model calls)")
                self.healthy = False
        if self.resume_note:
            self.resume_note, self.paused_at = False, None
            lost = scan.get("lost") or 0
            self.note("info", f"enabled at event {scan['latest_sequence']}: "
                      + (f"{lost} event(s) left the system's retained log while the instance was disabled, unread"
                         if lost else "nothing was lost while the instance was disabled"))
        if scan["gap"] and new:
            self.note("warn", words.tail_gap)
        self._observe_flows(scan, new, now)
        record = self.baseline()
        view = self.connector.baseline_view(record)
        matches = [(event, self.connector.classify(event, view)) for event in new]
        # Section T (D50): what each flag is consistent with, from the reviewed rules' and limits' lists.
        tags = techniques.tag_map(self.connector, record)
        anomalies = [] if rebased else self.detector.observe(
            scan["run_id"], scan.get("metrics"), now, self.connector.metric_limits(record))
        alerts = (sum(1 for _, match in matches if match and match[1] == "alert")
                  + sum(1 for item in anomalies if item["kind"] == "alert"))
        # One line per tick: the health check, under what Bounded Response was doing when it ran.
        applied = self.connector.applied_controls(scan["controls"])
        # Applied controls this instance did not apply and verify itself: it can't propose their undo.
        mine = self.connector.own_controls(self.agent_controls, scan, tuple(applied))
        outside = [name for name in applied if name not in mine]
        outside_events = {name: scan["control_events"].get(name) for name in outside}
        health = words.health(scan)
        doing = self.activity(snap)
        if doing["kind"] in {"busy", "wait"}:
            self.note(doing["kind"], f"{doing['text']} · {health}")
        else:
            self.note("scan" if scan["healthy"] else "down",
                      f"{words.status_line(scan, [self.label(name) for name in applied])} · "
                      f"{len(new)} new event{'' if len(new) == 1 else 's'}"
                      + (f", {alerts} flagged" if alerts else ""))
        if alerts:
            self.quiet_since = now
        self.unflagged_scans = 0 if alerts else self.unflagged_scans + 1
        for event, match in matches:
            if match is None:
                continue
            rule, kind, summary = match
            tagged = techniques.rule_tags(tags, rule) if kind == "alert" else []
            line = (f"{'flagged' if kind == 'alert' else 'noted'}: {summary}"
                    + (f" (consistent with {', '.join(tagged)})" if tagged else "") + f" · {rule}, {event['event_id']}")
            self.note(kind, line)
            # A failed service is answered by the repair, not by an analysis (no control fits).
            if kind == "alert" and rule not in self.connector.repair_rules:
                self._flag(event["event_id"], event, rule=rule, techniques=tagged)
                self._incident("flagged", line, stage="detected", run_id=scan["run_id"],
                               open_as="activity", title=f"Flagged: {summary}",
                               refs={"events": [event["event_id"]], "rules": [rule], "techniques": tagged})
        for anomaly in anomalies:
            # An anomaly in the counters (N5c): an alert waits for an analysis like a flagged event;
            # a note (a drop) is only logged.
            tagged = techniques.clean(anomaly.get("techniques")) if anomaly["kind"] == "alert" else []
            line = (f"{'flagged' if anomaly['kind'] == 'alert' else 'noted'}: {anomaly['summary']}"
                    + (f" (consistent with {', '.join(tagged)})" if tagged else "")
                    + f" · {anomaly['rule']}, {anomaly['anomaly_id']}")
            self.note(anomaly["kind"], line)
            if anomaly["kind"] == "alert":
                self._flag(anomaly["anomaly_id"], anomaly=anomaly, rule=anomaly["rule"], techniques=tagged)
                self._incident("flagged", line, stage="detected", run_id=scan["run_id"],
                               open_as="activity", title=f"Flagged: {anomaly['summary']}",
                               refs={"anomalies": [anomaly["anomaly_id"]], "rules": [anomaly["rule"]],
                                     "techniques": tagged})
        if self.healthy is not False and scan["healthy"] is False:
            # Not analyzed: with the mission down no control is eligible. The restore below answers it.
            self.note("alert", words.mission_unhealthy)
            self._incident("mission_unhealthy", words.mission_unhealthy, run_id=scan["run_id"])
        elif self.healthy is False and scan["healthy"]:
            self.note("info", words.mission_healthy)
        self.healthy = scan["healthy"]
        self.last_events = scan["events"]
        self._sample_rate(now, scan)
        self.last_scan = {"time": now.isoformat(), "run_id": scan["run_id"], "sequence": scan["latest_sequence"],
                          "healthy": scan["healthy"], "business": scan.get("business"), "new_events": len(new),
                          "alerts": alerts, "complete": scan["complete"], "applied": applied, "outside": outside,
                          "outside_events": outside_events, "service_down_event": scan["service_down_event"],
                          "controls": {key: value for key, value in scan["controls"].items() if key != "run_id"}}
        busy = (snap["analysis_running"] or snap["investigation"]["status"] == "running"
                or snap["response"]["status"] == "running")
        if self.follow_up is not None and not busy and scan["healthy"] is not False and not self.spent(now) and (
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
        if busy or (new and self.unflagged_scans < SETTLE_SCANS):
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
        count = len(self.pending)
        # Only Bounded Response's own second look (a retry, a proposal the system changed under, or the next
        # step of a plan): no new flag.
        again = all(item["id"].startswith(SECOND_LOOK) for item in self.pending)
        planned = any(item["id"].startswith("plan-") for item in self.pending)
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

    def spent(self, now: datetime) -> bool:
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
        # waits for that, and a temporary one is never proposed by itself.
        candidate = next((item for item in rollback.get("candidates") or []
                          if item["key"] not in self.offered and item.get("auto", True)), None)
        if candidate is None:
            return
        quiet = int((now - self.quiet_since).total_seconds()) if self.quiet_since else 0
        if candidate["kind"] != "repair" and not urgent and quiet < self.undo_quiet.total_seconds():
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
        elif candidate["origin"] == "outside":
            self.note("agent", f"{reverses} was applied outside Bounded Response, and nothing has been flagged for "
                               f"{quiet} seconds: Bounded Response proposes lifting it, for your approval")
        else:
            self.note("agent", f"nothing flagged for {quiet} seconds since {reverses} was verified: Bounded Response "
                               "proposes its undo, for your approval")


async def run_forever(watch: Watch, interval: float | None = None) -> None:
    """Space tick starts by the interval (the watch's scan_seconds), with at most one tick in flight."""
    interval = interval or watch.scan_seconds
    while True:
        started = monotonic()
        try:
            await watch.tick()
        except Exception:  # never relay exception text into the dashboard
            watch.note("warn", "scan failed; retrying")
        await asyncio.sleep(max(0, interval - (monotonic() - started)))
