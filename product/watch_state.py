"""What every part of the watch shares (CODE-4, from product/watch.py): its timings and words, and the state it keeps
from one scan to the next, which survives a restart in the store (M1e)."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from product.detection.anomaly import AnomalyDetector, DetectionSettings
from product.flowgraph import FlowGraph
from product.integration_settings import WatchSettings
from product.model_calls import DayBudget
from product.watch_ledger import CallLedger, now_utc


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
# Bounded Response's own second look, not a new flag; OPT-5: gathering evidence, and a wait's deadline
SECOND_LOOK = ("retry-", "lapsed-", "plan-", "gather-", "wait-")
# Flagged activity has settled at a scan with no new event, or, on a system whose routine traffic
# never stops (health checks, a traffic generator), once this many scans in a row brought no new flag.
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


def text(value: Any, limit: int = 60) -> str:
    """A field from untrusted evidence, cut short for a log line."""
    return str(value)[:limit] if value is not None else "?"


def _after(event: dict[str, Any], moment: datetime) -> bool:
    """Whether an event happened after a moment, by its own timestamp."""
    try:
        return datetime.fromisoformat(str(event.get("timestamp")).replace("Z", "+00:00")) > moment
    except ValueError:
        return False


class WatchState:
    """The state every part of the watch shares, from one scan to the next, and what of it survives a restart
    (M1e). `Watch` (product/watch.py) is this state with each part's behavior: the scan, settling, retries and the
    activity line. What one part calls of another is declared at the end, for the type checker only."""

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
                 joins: Callable[[list[dict[str, Any]]], list[tuple[dict[str, Any], str]]] | None = None,
                 contain: Callable[[list[dict[str, Any]]], Awaitable[bool]] | None = None,
                 start_side: Callable[[list[dict[str, Any]]], Awaitable[bool]] | None = None) -> None:
        self.connector, self.words = connector, connector.wording
        self.contain = contain  # D73 (SPEED-5): the server's contain first, for a reviewed rule's flag the policy names
        self.start_side = start_side  # SPEED-4: an analysis of separate activity, beside the running one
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
        self.settle = timedelta(seconds=self.settings.settle_seconds)  # SPEED-2: quiet this long, it has settled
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
        # FINAL-02 (D85): the system's model budget for the UTC day, which every agent's calls are reserved against
        self.day_budget = DayBudget(self.settings.model_calls_per_day, self.settings.model_tokens_per_day,
                                    store=store, clock=clock)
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
        # FIX-15: of those, the ones the executor named as its own (FIX-2): a capture carries them as no activity.
        self.named_own: set[str] = set()
        # FIX-2: the events Bounded Response's own writes and probes made since the last scan, as the executor named
        # them; None when it couldn't (another connector, a cut list, a restart): then the whole window is skipped.
        self.own: set[str] | None = set()
        self.named = False  # an executor named its events since the last scan; a write nobody named counts as unknown
        self.rate_samples: deque[tuple[datetime, int]] = deque()  # the business count over the last minute
        # Flagged activity not yet analyzed: {"id", "event"}; an unhealthy-mission flag has no event.
        self.pending: list[dict[str, Any]] = []
        self.unflagged_scans = 0              # scans in a row with no new flag
        self.last_flagged: datetime | None = None  # SPEED-2: when the last new flag came (settle_seconds)
        self.analyzed: list[dict[str, Any]] = []  # the flags the running analysis covers, for the map
        self.agent_controls: dict[str, dict[str, Any]] = {}  # from the server: its verified controls
        # REAL-2 (D79): Bounded Response's own controls in effect at the last scan, with their run, so one the system
        # dropped (an app's own restart) is named rather than counted as in effect.
        self.held_own: dict[str, str] = {}
        self.sided: list[dict[str, Any]] = []  # SPEED-4: the flags analyses beside the running one cover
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
        self.ticked_at: float | None = None   # FINAL-04: when the last tick ended (monotonic), for the health thread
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
        load = getattr(self, "_observe_load", None)  # OPT-5: the observe options in force (product/watch_observe.py)
        if load is not None:
            load()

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
        persist = getattr(self, "_observe_persist", None)
        if persist is not None:
            persist()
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

    if TYPE_CHECKING:
        # WatchObserve
        def _escalation_hold(self) -> bool: ...
        def _observe_tick(self, now: datetime) -> None: ...
        def observe_view(self) -> dict[str, Any]: ...
        # WatchActivity
        def _close_incident(self, outcome: str, text: str) -> None: ...
        def _incident(self, kind: str, text: str, **fields: Any) -> None: ...
        def _time(self, stage: str, began: Any, ended: Any = None, note: str = "") -> None: ...
        def _step_flag(self, rule: str, summary: str) -> None: ...
        def _sample_rate(self, now: datetime, scan: dict[str, Any]) -> None: ...
        def _set(self, status: str, message: str) -> None: ...
        def activity(self, snap: dict[str, Any]) -> dict[str, Any]: ...
        def dashboard_open(self, now: datetime | None = None) -> bool: ...
        def label(self, action: Any) -> str: ...
        def note(self, kind: str, text: str, *, tick: dict[str, Any] | None = None, tagged: bool = True) -> None: ...
        # WatchRetries
        def _give_up(self, count: int, why: str, now: datetime, what: str = "analysis") -> None: ...
        def _keep(self, now: datetime, stopped: dict[str, Any] | None = None) -> None: ...
        def _leave_window(self, now: datetime) -> None: ...
        def _once_more(self, now: datetime) -> None: ...
        def _retry_text(self) -> str: ...
        def retry_view(self) -> dict[str, Any] | None: ...
        # WatchScan
        def _flag(self, identifier: str, event: dict[str, Any] | None = None, **fields: Any) -> None: ...
