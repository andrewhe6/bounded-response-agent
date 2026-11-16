"""The automatic warehouse watch: a deterministic scan every few seconds, with no model call.

Each tick reads `/ready`, `/health`, `/controls` and the event tail through the read-only adapter,
and flags new events that match a review rule (R1-R6, I1 in `RULES`). Three of the rules compare the
event with the reviewed baseline's approved processes, flows and inventory reads. A flag means
"worth an analysis", never proof of intent. When flagged activity has settled, the watch starts one automatic Monitor and Decision
analysis, within decision 0002's monitoring-loop budget of 10 model calls per rolling hour. It
never approves or executes anything: a proposal still waits for the operator.

Every tick logs one line that names what the agent is doing: a health check, an analysis, an
execution, or waiting for the operator. `Watch.activity` gives the same answer between ticks.

The watch also asks the server for what would bring the lab back to normal, and nothing changes
until the operator approves it:

- While the mission is unhealthy, flagged activity waits (no containment is eligible then), and
  the watch at once asks for the repair of a failed order service, or the undo of the control
  that broke the mission.
- When nothing has been flagged for a quiet period, it asks for the undo of the agent's newest
  verified control, then of each control applied outside the agent.

Each of those is proposed automatically once.

A two-step plan (M3e) also brings one analysis: once a backup whose proposal names `plan_next` is
verified, the watch analyzes the run again from fresh evidence, so Decision can propose the
isolation the backup made possible. It waits for the hourly budget like any flag.

Two cases need no model, so the watch logs them and analyzes nothing: every flagged event is an
attempt, on a flow the baseline doesn't approve, that a control this agent applied and verified
has already stopped (a containment echo), or the mission turned unhealthy as the execution or
rollback that just finished reported.

The watch runs only while it is switched on, the dashboard is open (it polled recently) and the
lab answers. With the agent store (agent_store.py), its event cursor and unanalyzed flags, the
restore candidates it already proposed and its hourly model ledger survive a restart: a restarted
server resumes the same run where it left off and analyzes nothing again (M1e).
"""

from __future__ import annotations

import asyncio
import re
from collections import deque
from datetime import datetime, timedelta, timezone
from time import monotonic
from typing import Any, Awaitable, Callable
from urllib.error import HTTPError

import warehouse_actions as actions
from integration_settings import WatchSettings
from warehouse_adapter import events_path, read_docker, read_run_events, validate_components, validate_controls
from warehouse_impact import EFFECTS, BaselineView, closes

# The defaults; the private settings' [watch] table may change the three marked (M1f).
SCAN_SECONDS = 5                           # [watch] scan_seconds
DASHBOARD_TIMEOUT = timedelta(seconds=15)  # the dashboard polls every second
HOURLY_CALLS = 10                          # [watch] hourly_model_calls; decision 0002's default
AUTO_ROUNDS = 2                            # model rounds per stage in an automatic analysis
RESERVE = 2 * AUTO_ROUNDS                  # the most an automatic analysis can spend
AUTO_MINUTES = 60                          # the widest window, so the whole run is reviewed
LOG_LIMIT = 500  # with a SCAN line every 5 seconds: about 40 minutes of history
RETRY_REFUSED = timedelta(seconds=30)      # a refused automatic analysis keeps its flags and retries
UNDO_QUIET = timedelta(seconds=30)         # [watch] undo_quiet_seconds: quiet this long, propose the undo
ORDER_RATE_WINDOW = timedelta(minutes=1)   # the dashboard's orders per minute
LAB_DOWN = {"unreachable", "no_run", "between_runs", "incompatible", "settings", "invalid", "retrying"}
STALE = {"stale_evidence", "stale_run"}    # the lab changed under an analysis: worth one more try
UNHEALTHY = ("the lab is unhealthy: orders are not being processed, and the agent has nothing more it may "
             "propose; "
             "recover it in the lab (`demo.py fault clear`, or `demo.py reset` for a fresh run)")
BLOCKED = "Flagged activity can't be analyzed automatically yet; retrying every 30 seconds. See the log."
FINISHED = {"executor": {"verified", "rolled_back", "failed", "denied"},
            "rollback": {"restored", "path_restored_mission_not_restored", "service_restored_mission_not_restored",
                         "failed", "denied"}}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _text(value: Any, limit: int = 60) -> str:
    return str(value)[:limit] if value is not None else "?"


# The watch's review rules (M3b). Every flag names its rule, in the log, the incident and the
# evidence view. The reviewed baseline's approved processes, flows and inventory reads (reference
# 0.6.0) decide R1-R3; the others need no baseline.
RULES = {
    "R1": "a process outside the baseline, with unknown approval, or as an unexpected account",
    "R2": "an upload on a flow the baseline doesn't approve",
    "R3": "an inventory read beyond the baseline's readers or bound",
    "R4": "a control refused or denied activity",
    "R5": "a control changed outside the agent",
    "R6": "the order service unavailable",
    "I1": "an approved change recorded",
}


def reviewed_baseline() -> dict[str, Any] | None:
    """The reviewed baseline record the rules read, or None when the reference is unavailable."""
    from reference_store import ReferenceStore
    from warehouse_decision import BASELINE_ID

    result = ReferenceStore().lookup("baselines", BASELINE_ID)
    return result["record"] if result.get("status") == "ok" else None


def classify(event: dict[str, Any], baseline: BaselineView | dict[str, Any] | None = None
             ) -> tuple[str, str, str] | None:
    """The review rule an event matches, as (rule ID, kind, summary), or None.

    `alert` events are worth an analysis; `info` events are context. The rules compare modeled
    telemetry with the reviewed baseline: a match is never proof of malicious intent.
    """
    view = baseline if isinstance(baseline, BaselineView) else BaselineView(baseline)
    kind, detail, source = event["event_type"], event["detail"], event["source_asset"]
    eid = event["event_id"]
    if kind == "process_start":
        process, account = detail.get("process"), detail.get("account")
        why = ("with unknown approval" if detail.get("approved_status") == "unknown" else
               "outside the baseline" if not view.approved(source, process) else
               "as an account the baseline doesn't expect"
               if account is not None and account != view.account(source, process) else None)
        if why is None:
            return None
        named = f" as {_text(account)}" if account is not None else ""
        return "R1", "alert", f"{eid} process {_text(process)} started on {_text(source)}{named} {why}"
    if kind == "network_connection" and source == "gateway":
        process, destination = detail.get("process"), detail.get("destination")
        outcome = {"observed": "completed", "denied": "denied at the gateway"}.get(event["outcome"], "failed")
        if (event.get("workstation_id"), process, destination) not in view.flows:
            return "R2", "alert", f"{eid} {_text(process)} upload to {_text(destination)} {outcome}, a flow outside the baseline"
        if event["outcome"] != "observed":
            return "R4", "alert", f"{eid} approved {_text(process)} upload to {_text(destination)} {outcome}"
        return None
    if kind == "db_query":
        rows = detail.get("rows")
        if (detail.get("process") in view.readers and detail.get("table") == view.table
                and detail.get("query") != "bulk_export" and type(rows) is int and rows <= view.max_rows):
            return None
        return "R3", "alert", (f"{eid} {_text(detail.get('process'))} as {_text(detail.get('account'))} read "
                               f"{_text(rows)} rows of {_text(detail.get('table'))} ({_text(detail.get('query'))}), "
                               "beyond the baseline's readers or bound")
    if kind == "control_denial":
        return "R4", "alert", f"{eid} {_text(source)} refused activity: {_text(detail.get('reason'))}"
    if kind == "control_changed":
        return "R5", "alert", (f"{eid} control {_text(detail.get('action'))} on {_text(detail.get('target'), 80)} "
                               "changed outside the agent")
    if kind == "health_condition" and detail.get("available") is False:
        return "R6", "alert", f"{eid} order service reported unavailable"
    if kind == "change_record" and detail.get("status") == "approved":
        return "I1", "info", (f"{eid} approved change {_text(detail.get('change_id'))} recorded for "
                              f"{_text(detail.get('process'))}: {_text(detail.get('purpose'), 80)}")
    return None


# The controls whose effect shows up as a stopped attempt: an upload the gateway denied, or an
# activity the workstation refused. Their reversals and effects come from the registries.
ECHO_CONTROLS = ("restrict_network_flow", "block_one_destination", "disable_account", "isolate_workstation")
# The two that act at the gateway, and the refusal each of the other two makes the workstation log.
GATEWAY_CONTROLS = ("restrict_network_flow", "block_one_destination")
REFUSALS = {"account disabled": ("disable_account",), "workstation isolated": ("isolate_workstation",)}


def _in_effect(action: str, controls: dict[str, Any]) -> bool:
    """Whether /controls shows this forward control applied now."""
    part, field, value = EFFECTS[action]
    return controls[part][field] == value


def applied_controls(controls: dict[str, Any]) -> list[str]:
    """The registered forward controls /controls shows applied now, least disruptive first."""
    return [entry.name for entry in actions.FORWARD if entry.name in EFFECTS and _in_effect(entry.name, controls)]


def _sequence(event_id: str) -> int:
    return int(event_id[4:])


def own_controls(agent: dict[str, dict[str, str]], scan: dict[str, Any],
                 names: tuple[str, ...] = ECHO_CONTROLS) -> dict[str, int]:
    """The agent's verified controls still in effect, each with its own control event's sequence.

    `agent` maps a forward action to the run and the agent's own control event. A control counts
    only if /controls shows it applied now, the event tail still shows everything since the
    agent's control event, and no later `control_changed` touched the same control (an operator
    could have undone it and applied it again from the lab CLI). `names` limits the answer; by
    default, to the controls that can stop an attempt.
    """
    events, active = scan["events"], {}
    first = _sequence(events[0]["event_id"]) if events else scan["latest_sequence"] + 1
    for action, record in agent.items():
        if (action not in names or record.get("run_id") != scan["run_id"]
                or not _in_effect(action, scan["controls"])):
            continue
        mark = _sequence(record["control_event_id"])
        pair = (action, actions.REGISTRY[action].reversal)
        if first > mark + 1 or any(
                e["event_type"] == "control_changed" and _sequence(e["event_id"]) > mark
                and e["detail"].get("action") in pair for e in events):
            continue
        active[action] = mark
    return active


def _origin(event: dict[str, Any]) -> tuple[Any, Any]:
    """The host and process an attempt's event belongs to: a gateway upload, a process start or
    an inventory read (lab contract 3.0.0)."""
    detail = event["detail"]
    if event["event_type"] == "network_connection":
        return event.get("workstation_id"), detail.get("process")
    if event["event_type"] == "db_query":
        return detail.get("host"), detail.get("process")
    return event["source_asset"], detail.get("process")


def _stopped_by(event: dict[str, Any], active: dict[str, int], view: BaselineView) -> str | None:
    """The agent control that stopped this attempt after the control was applied, or None.

    Only uploads on flows the reviewed baseline doesn't approve count, and only when the control's
    scope covers the flow (M3d): a block that also denies an approved upload is a disruption worth
    an analysis, not a contained attack. Without the baseline no upload counts, so the watch fails
    toward an analysis.
    """
    kind, detail = event["event_type"], event["detail"]
    if event["outcome"] != "denied":
        return None
    if kind == "network_connection" and event["source_asset"] == "gateway":
        host, process, destination = event.get("workstation_id"), detail.get("process"), detail.get("destination")
        if not view.flows or (host, process, destination) in view.flows:
            return None
        flow = {"host": host, "process": process, "account": None, "destination": destination}
        candidates = tuple(name for name in GATEWAY_CONTROLS if closes(name, flow))
    elif kind == "control_denial":
        candidates = REFUSALS.get(detail.get("reason"), ())
    else:
        return None
    sequence = _sequence(event["event_id"])
    return next((name for name in candidates if name in active and sequence > active[name]), None)


def contained(flagged: list[dict[str, Any]], active: dict[str, int],
              baseline: BaselineView | dict[str, Any] | None = None) -> list[str] | None:
    """The agent controls that stopped every flagged attempt, or None if any flag needs an analysis.

    A denied upload on a flow the baseline doesn't approve, or a refused activity, counts when one
    of the agent's own active controls was applied before it and explains it. The start of the
    same process on the same host, and its inventory read, count too, but only when the same batch
    holds an upload of theirs such a control denied, and they came after that control. Anything
    else (a completed upload, a denied approved upload, a control changed outside the agent, an
    unhealthy mission) needs an analysis.
    """
    if not flagged or not active or any(item["event"] is None for item in flagged):
        return None
    view = baseline if isinstance(baseline, BaselineView) else BaselineView(baseline)
    stopped = {item["id"]: _stopped_by(item["event"], active, view) for item in flagged}
    # Each host and process with an upload an agent control denied in this batch, and the
    # earliest such control's event.
    denied: dict[tuple[Any, Any], int] = {}
    for item in flagged:
        control = stopped[item["id"]]
        if control and item["event"]["event_type"] == "network_connection":
            origin = _origin(item["event"])
            denied[origin] = min(denied.get(origin, active[control]), active[control])
    for item in flagged:
        event = item["event"]
        if stopped[item["id"]]:
            continue
        origin = _origin(event)
        if (event["event_type"] in ("process_start", "db_query") and origin in denied
                and _sequence(event["event_id"]) > denied[origin]):
            continue
        return None
    return sorted({control for control in stopped.values() if control})


LAB_DIR_HINT = "from the lab's warehouse folder"
PROBLEMS = {
    "unreachable": ("The lab isn't answering at read_url. Start Docker Desktop, then run "
                    f"`docker compose up -d --wait` {LAB_DIR_HINT}."),
    "no_run": ("The lab is up but has no active run, as after a restart. Run `demo.py reset`, a scenario, "
               "or any `demo.py attack` (it starts a run itself)."),
    "between_runs": "The lab is between runs or mid-reset; retrying.",
    "invalid": "The lab's reads are malformed; retrying. If this persists, rebuild the lab at its pinned tag.",
}
# Kinds that can clear up on their own: reported only after two failed scans in a row.
TRANSIENT = {"unreachable", "between_runs", "invalid"}


class LabProblem(ValueError):
    """Why a scan failed, as a kind the dashboard shows and a message that says how to fix it."""

    def __init__(self, kind: str, message: str | None = None) -> None:
        super().__init__(message or PROBLEMS[kind])
        self.kind = kind


def read_problem(error: Exception) -> LabProblem:
    """Classify a failed read. The adapter wraps the original error as its cause."""
    if isinstance(error, LabProblem):
        return error
    if str(error).startswith("Warehouse settings invalid"):
        return LabProblem("settings", f"{str(error)[:200]} Fix ~/.bounded-response-conf/integrations.toml.")
    cause = error.__cause__ or error
    if isinstance(cause, HTTPError):
        return LabProblem("between_runs" if cause.code == 409 else "invalid")
    if isinstance(cause, OSError):  # refused, reset, timed out, no route
        return LabProblem("unreachable")
    return LabProblem("invalid")


def check_ready(ready: Any) -> str:
    """The run the lab's coordinator and every peer agree on, or the problem that stops the scan."""
    if type(ready) is not dict or ready.get("ready") is not True:
        raise LabProblem("invalid")
    version = ready.get("contract_version")
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version) if type(version) is str else None
    if not match or int(match[1]) != 3:
        raise LabProblem("incompatible", f"The lab reports contract {str(version)[:20]}, but this agent needs "
                         "3.0 or a later 3.x. Clone the lab at the README's pinned tag and rebuild it "
                         "(`docker compose up -d --build --wait`).")
    run = ready.get("run_id")
    peers = ready.get("peers")
    if run is None or type(peers) is not dict or any(peer != run for peer in peers.values()):
        raise LabProblem("no_run")
    return run


class Scanner:
    """The event cursor: which run and sequence the watch has already looked at."""

    def __init__(self) -> None:
        self.run_id: str | None = None
        self.sequence = 0

    def scan(self, reader: Callable[[str], dict]) -> dict[str, Any]:
        try:
            ready_run = check_ready(reader("/ready"))
            health = reader("/health")
            data = read_run_events(lambda after: reader(events_path(after)))
            run_id = data["run_id"]
            if (type(health) is not dict or health.get("run_id") != run_id or run_id != ready_run
                    or type(health.get("healthy")) is not bool or type(health.get("order_service")) is not dict
                    or type(health.get("telemetry")) is not dict):
                raise LabProblem("between_runs")
            controls = reader("/controls")
            if type(controls) is dict and controls.get("run_id") != run_id:
                raise LabProblem("between_runs")
            controls = validate_controls(controls, run_id)
        except (ValueError, OSError, KeyError, TypeError) as error:
            raise read_problem(error) from None
        try:
            # The business traffic (lab contract 3.0): shown on the dashboard, never analyzed. A
            # missing or malformed read leaves it out and the scan stands.
            components = validate_components(reader("/components"), run_id)
        except (ValueError, OSError, KeyError, TypeError):
            components = None
        changed = run_id != self.run_id or data["latest_sequence"] < self.sequence
        start = 0 if changed else self.sequence
        events = data["events"]
        new = [e for e in events if _sequence(e["event_id"]) > start]
        first = _sequence(events[0]["event_id"]) if events else data["latest_sequence"] + 1
        gap = first > start + 1 and data["latest_sequence"] > start
        self.run_id, self.sequence = run_id, data["latest_sequence"]
        # The whole run is readable: what Decision needs before any containment (complete_run_history).
        # Each forward control's latest change in the readable history: the event that applied it,
        # or None once its reversal came later. A failed order service: its latest failure event.
        changes: dict[str, str | None] = {}
        down = None
        for event in events:
            action = event["detail"].get("action")
            if event["event_type"] == "control_changed" and type(action) is str:
                entry = actions.REGISTRY.get(action)
                if actions.forward(action) is not None:
                    changes[action] = event["event_id"]
                elif entry is not None and entry.reverses:
                    changes[entry.reverses] = None
            elif event["event_type"] == "health_condition" and event["detail"].get("available") is False:
                down = event["event_id"]
        available = health["order_service"].get("available") is not False
        complete = (not data["truncated"] and data["dropped_events"] == 0
                    and health["telemetry"].get("dropped_events") == 0 and len(events) == data["latest_sequence"])
        return {"run_id": run_id, "run_changed": changed, "latest_sequence": data["latest_sequence"],
                "healthy": health["healthy"], "orders": health["order_service"].get("processed_orders"),
                "new": new, "gap": gap, "events": events, "controls": controls, "complete": complete,
                "control_events": changes, "service_down_event": None if available else down,
                "components": components}


class CallBudget:
    """Model calls the watch spent in a rolling window (decision 0002's monitoring-loop cap).

    With a store, each spend is written to its model ledger, and a new budget starts from the
    window's spends already recorded there.
    """

    def __init__(self, limit: int = HOURLY_CALLS, window: timedelta = timedelta(hours=1), *,
                 store: Any = None, now: datetime | None = None) -> None:
        self.limit, self.window, self.store = limit, window, store
        self.entries: deque[tuple[datetime, int]] = deque()
        if store is not None:
            self.entries.extend(store.calls_since((now or now_utc()) - window))

    def used(self, now: datetime) -> int:
        while self.entries and now - self.entries[0][0] >= self.window:
            self.entries.popleft()
        return sum(calls for _, calls in self.entries)

    def allows(self, now: datetime, reserve: int = RESERVE) -> bool:
        return self.used(now) + reserve <= self.limit

    def record(self, now: datetime, calls: int) -> None:
        if calls > 0:
            self.entries.append((now, calls))
            if self.store is not None:
                self.store.record_calls(now, calls)

    def free_at(self, now: datetime, reserve: int = RESERVE) -> datetime | None:
        """When enough calls age out of the window for one more automatic analysis."""
        if self.allows(now, reserve):
            return now
        used = self.used(now)
        for at, calls in self.entries:
            used -= calls
            if used + reserve <= self.limit:
                return at + self.window
        return None


class Watch:
    """The tick logic. The server supplies the stage snapshot and the analysis starter."""

    def __init__(self, *, stages: Callable[[], dict[str, Any]],
                 start_analysis: Callable[[], Awaitable[bool | str]],
                 propose_undo: Callable[[], Awaitable[str | None]] | None = None,
                 reader: Callable[[str], dict] = read_docker,
                 clock: Callable[[], datetime] = now_utc, incidents: Any = None, store: Any = None,
                 settings: WatchSettings | None = None,
                 baseline: Callable[[], dict[str, Any] | None] = reviewed_baseline) -> None:
        self.stages, self.start_analysis, self.reader, self.clock = stages, start_analysis, reader, clock
        self.baseline = baseline              # the reviewed baseline the rules read (M3b)
        self.settings = settings or WatchSettings()
        self.scan_seconds = self.settings.scan_seconds
        self.undo_quiet = timedelta(seconds=self.settings.undo_quiet_seconds)
        self.incidents = incidents             # an incidents.IncidentLog, or None
        self.store = store                     # an agent_store.AgentStore, or None: nothing persists
        self.propose_undo = propose_undo      # asks the server for an undo proposal; None, or why not
        self.scanner = Scanner()
        self.budget = CallBudget(self.settings.hourly_model_calls, store=store, now=clock())
        self.enabled = True
        self.last_seen: datetime | None = None
        self.status, self.message = "starting", "Waiting for the first scan."
        self.last_scan: dict[str, Any] | None = None
        self.log: deque[dict[str, Any]] = deque(maxlen=LOG_LIMIT)
        self.log_seq = 0                      # the newest log entry's number; the overview reads after one
        self.last_events: list[dict[str, Any]] = []  # the latest scan's run events, for the evidence view
        self.components: dict[str, Any] | None = None  # the latest scan's /components (business traffic)
        # This run's events written while the agent's own control or probes ran: not scanned.
        self.skipped: set[str] = set()
        self.order_samples: deque[tuple[datetime, int]] = deque()  # accepted orders over the last minute
        # Flagged activity not yet analyzed: {"id", "event"}; an unhealthy-mission flag has no event.
        self.pending: list[dict[str, Any]] = []
        self.agent_controls: dict[str, dict[str, str]] = {}  # from the server: its verified controls
        self.analysis_inflight = False        # an automatic analysis this watch started
        self.manual_seen = False
        self.generation: int | None = None    # the server's execution counter at the last tick
        self.resync = False
        self.budget_noted = False
        self.refusal: str | None = None
        self.retry_at: datetime | None = None  # after a refusal, when to try the analysis again
        self.problem: str | None = None       # the lab problem currently shown, if any
        self.failures = 0                     # failed scans in a row
        self.healthy: bool | None = None
        self.logged: dict[str, str | None] = {"executor": None, "rollback": None}
        self.retrying = False                 # the analysis in flight is itself a retry
        self.awaiting: str | None = None      # the proposal that was waiting for the operator
        self.quiet_since: datetime | None = None  # the last flagged activity or control change
        self.offered: set[str] = set()        # restore candidates already proposed automatically, by key
        self.resumed: dict[str, Any] | None = None  # the saved cursor this watch started from, until logged
        self._saved: tuple | None = None
        self._resume()

    # ----- persistence (M1e) -----

    def _resume(self) -> None:
        """Start from the saved cursor: the run, the last event scanned and the flags not yet analyzed."""
        cursor = self.store.load_cursor() if self.store is not None else None
        if not cursor or type(cursor.get("run_id")) is not str or type(cursor.get("sequence")) is not int:
            return
        self.scanner.run_id, self.scanner.sequence = cursor["run_id"], max(0, cursor["sequence"])
        self.pending = [item for item in cursor.get("pending") or []
                        if type(item) is dict and type(item.get("id")) is str
                        and (item.get("event") is None or type(item.get("event")) is dict)][:200]
        self.offered = self.store.load_offered(cursor["run_id"])
        self.resync = bool(cursor.get("resync"))
        self.resumed = cursor
        self._saved = self._cursor_key()

    def _cursor_key(self) -> tuple:
        return (self.scanner.run_id, self.scanner.sequence, tuple(item["id"] for item in self.pending), self.resync)

    def _persist(self) -> None:
        """Save the cursor and the unanalyzed flags when either changed."""
        if self.store is None or self.scanner.run_id is None:
            return
        key = self._cursor_key()
        if key != self._saved and self.store.save_cursor(self.scanner.run_id, self.scanner.sequence,
                                                         self.pending, self.resync):
            self._saved = key

    def mark_resync(self) -> None:
        """The agent is about to write to the lab: its probe events are its own, even across a restart."""
        self.resync = True
        self._persist()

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

    def seen(self) -> None:
        """The dashboard polled; the watch may scan."""
        self.last_seen = self.clock()

    def note(self, kind: str, text: str) -> None:
        self.log_seq += 1
        self.log.append({"seq": self.log_seq, "time": self.clock().isoformat(), "kind": kind, "text": text[:300]})

    def view(self) -> dict[str, Any]:
        now = self.clock()
        return {"enabled": self.enabled, "status": self.status, "message": self.message,
                "activity": self.activity(self.stages()),
                "interval_seconds": self.scan_seconds, "last_scan": self.last_scan,
                "undo_quiet_seconds": int(self.undo_quiet.total_seconds()),
                "pending_alerts": len(self.pending), "log": list(self.log),
                "budget": {"used": self.budget.used(now), "limit": self.budget.limit,
                           "window_minutes": int(self.budget.window.total_seconds() // 60),
                           "per_analysis": RESERVE}}

    def activity(self, snap: dict[str, Any]) -> dict[str, Any]:
        """What the agent is doing now, as {"kind", "text"}; a wait also carries "expires_at".

        The kinds are `scan` (health checks, nothing else going on), `busy` (a stage or the settling
        of flagged activity), `wait` (the operator's turn), `down` (the lab can't be read, or its
        mission is unhealthy) and `off`.
        """
        if not self.enabled:
            return {"kind": "off", "text": "the watch is off"}
        executor, rollback, decision = snap["executor"], snap["rollback"], snap["decision"]
        if executor["status"] == "running":
            return {"kind": "busy", "text": f"Executor is applying and verifying {_text(decision.get('action'))}"}
        if rollback["status"] == "running":
            return {"kind": "busy", "text": "Executor is restarting the order service" if rollback.get("kind") == "repair"
                    else f"Executor is applying the undo {_text(rollback.get('action'))}"}
        if decision["status"] == "running":
            return {"kind": "busy", "text": "Decision is choosing the least disruptive response"}
        if snap["analysis_running"] or snap["monitor"]["status"] == "running":
            return {"kind": "busy", "text": "Monitor is assessing the evidence"}
        if self.status in LAB_DOWN:
            return {"kind": "down", "text": self.message}
        if decision.get("awaiting"):
            return {"kind": "wait", "text": f"waiting for your approval: {_text(decision.get('action'))}",
                    "expires_at": decision.get("expires_at")}
        if rollback["status"] == "proposed":
            what = "the repair" if rollback.get("kind") == "repair" else "the undo"
            return {"kind": "wait", "text": f"waiting for your approval of {what}: {_text(rollback.get('action'))}",
                    "expires_at": rollback.get("expires_at")}
        if self.status == "unhealthy":
            return {"kind": "down", "text": UNHEALTHY}
        if self.pending:
            return {"kind": "busy", "text": {
                "budget": "flagged activity waits for the hourly model budget",
                "blocked": "flagged activity can't be analyzed yet; retrying every 30 seconds",
            }.get(self.status, f"{len(self.pending)} flagged event(s); waiting for the activity to settle")}
        if self.last_scan is None:
            return {"kind": "scan", "text": "starting the first health check"}
        if self.last_scan["healthy"] is False:
            return {"kind": "down", "text": UNHEALTHY}
        return {"kind": "scan", "text": f"health check every {self.scan_seconds} seconds; nothing needs a response"}

    def record_outcome(self, stage: str, outcome: dict[str, Any]) -> None:
        """Log a finished execution or rollback once. The server calls this as soon as one ends, so
        an analysis started right after it can't hide the outcome; ticks also check, as a fallback."""
        if outcome["id"] and outcome["status"] in FINISHED[stage] and self.logged[stage] != outcome["id"]:
            self.logged[stage] = outcome["id"]
            self.note("agent", f"{outcome.get('label') or stage}: {outcome['status']}: {outcome['message']}")

    def continue_plan(self, proposal_id: str, plan_next: str) -> None:
        """The verified first step of a two-step plan (M3e): analyze the run once more.

        The backup is verified, so the next analysis reads fresh evidence and Decision may propose
        the step it enabled. It waits for the activity to settle and for the hourly budget like any
        flag, and Analyze now covers it too. It is one analysis: the plan is not repeated.
        """
        self.pending.append({"id": f"plan-{proposal_id}", "event": None})
        self.note("agent", f"{proposal_id} was verified and enables {plan_next}: the agent analyzes the run "
                           "once more, from fresh evidence, so Decision can propose it")
        self._persist()

    def set_enabled(self, enabled: bool) -> None:
        if enabled != self.enabled:
            self.enabled = enabled
            self.note("info", "watch switched on" if enabled else "watch switched off")
            if not enabled:
                self.status, self.message = "off", "The automatic watch is off."

    # ----- one tick -----

    def _set(self, status: str, message: str) -> None:
        self.status, self.message = status, message

    def _observe(self, snap: dict[str, Any], now: datetime) -> None:
        """Log what the agent's stages did since the last tick."""
        generation = snap["generation"]
        if self.generation is not None and generation != self.generation:
            self.resync = True  # an execution or rollback ran: its probe events are the agent's own
        self.generation = generation
        self.agent_controls = snap.get("agent_controls") or {}
        for stage in ("executor", "rollback"):
            self.record_outcome(stage, snap[stage])
        self._lapsed(snap["decision"])
        if snap["analysis_running"]:
            if not self.analysis_inflight and not self.manual_seen:
                self.manual_seen = True
                covered = len(self.pending)
                self.pending.clear()  # a manual analysis covers what was flagged
                self.note("agent", f"manual analysis running; it covers the {covered} flagged event(s)"
                                   if covered else "manual analysis running")
            return
        self.manual_seen = False
        self.analysis_finished(snap, now)

    def _lapsed(self, decision: dict[str, Any]) -> None:
        """A proposal that waited for the operator and lapsed without a decision.

        If the lab changed under it, the flagged activity is still unanswered, so the run is
        analyzed once more. If it only expired, the operator let it pass: monitoring continues.
        """
        waited, self.awaiting = self.awaiting, decision.get("proposal_id") if decision.get("awaiting") else None
        if waited is None or self.awaiting is not None or decision["status"] not in STALE:
            return
        if decision.get("stale_reason") == "evidence_changed":
            self.note("warn", f"the lab changed before {waited} was decided, so it no longer applies; "
                              "the agent analyzes the run again")
            self.pending.append({"id": f"lapsed-{waited}", "event": None})
            self._incident("lapsed", f"the lab changed before {waited} was decided; the agent analyzes again",
                           refs={"proposals": [waited]})
        else:
            self.note("info", f"{waited} expired without a decision; monitoring continues")
            self._incident("expired", f"{waited} expired without a decision; monitoring continues",
                           refs={"proposals": [waited]})

    def analysis_finished(self, snap: dict[str, Any], now: datetime | None = None) -> None:
        """Count the automatic analysis's model calls and log its outcome, once.

        The server calls this when the analysis task ends, before an approval or a new analysis can
        change the stages it reports; a tick also calls it, as a fallback.

        An analysis that a model error or a change in the lab cut short is tried once more after a
        pause, because nothing else would answer the flagged activity. A retry is never retried.
        """
        if not self.analysis_inflight:
            return
        self.analysis_inflight = False
        now = now or self.clock()
        calls, stopped = self._outcome(snap)
        self.budget.record(now, calls)
        retry, self.retrying = self.retrying, False
        if stopped is not None and not retry and (stopped.get("retryable") or stopped["status"] in STALE):
            self.pending.append({"id": f"retry-{now.isoformat()}", "event": None})
            self.retry_at = now + RETRY_REFUSED
            self.note("warn", "the analysis did not finish; the agent tries it once more in "
                              f"{int(RETRY_REFUSED.total_seconds())} seconds")

    def manual_started(self) -> None:
        """The operator clicked Analyze now: it covers what was flagged, and the log says so at once."""
        covered = len(self.pending)
        self.pending.clear()
        self.manual_seen = True  # so the next tick doesn't announce it again
        self.retry_at = self.refusal = None
        self.budget_noted = False
        self.note("agent", "you started an analysis: Monitor, then Decision"
                           + (f"; it covers the {covered} flagged event(s)" if covered else ""))
        self._incident("analysis_started", "the operator started an analysis: Monitor, then Decision",
                       open_as="activity", title="Analysis requested by the operator")

    def manual_finished(self, snap: dict[str, Any]) -> None:
        """Log the outcome of an analysis the operator started.

        Its model calls count against that analysis's own budget (decision 0002's 8 calls and
        150,000 tokens), not the monitoring loop's hourly one, and it is never retried: the
        operator can click again.
        """
        self._outcome(snap)

    def _outcome(self, snap: dict[str, Any]) -> tuple[int, dict[str, Any] | None]:
        """Log how an analysis ended. Returns its model calls, and the stage that stopped it, if any."""
        monitor, decision = snap["monitor"], snap["decision"]
        calls = int(monitor.get("api_rounds") or 0) + int(decision.get("api_rounds") or 0)
        stopped = None
        if monitor["status"] != "completed":
            stopped = monitor
            self.note("agent", f"Monitor stopped ({monitor['status']}): {monitor['message']} [{calls} model calls]")
        elif decision["status"] == "reviewed" and decision.get("authorized_by_policy") and decision.get("action"):
            self.note("alert", f"Decision {decision['proposal_id']} proposes {decision['action']} -> "
                               f"{decision['target']}: authorized by policy (bounded autonomy) [{calls} model calls]")
        elif decision["status"] == "completed" and decision.get("action"):
            if decision["action"] == "continue_monitoring":
                self.note("agent", f"Monitor {monitor.get('risk_level')}; Decision {decision['proposal_id']}: "
                                   f"continue monitoring, no action needed [{calls} model calls]")
            else:
                self.note("alert", f"Decision {decision['proposal_id']} proposes {decision['action']} -> "
                                   f"{decision['target']}: awaiting your approval [{calls} model calls]")
                self.awaiting = decision["proposal_id"]  # known at once, should it lapse before a tick
        else:
            stopped = decision
            self.note("agent", f"Decision stopped ({decision['status']}): {decision['message']} "
                               f"[{calls} model calls]")
        return calls, stopped

    def _sample_orders(self, now: datetime, scan: dict[str, Any]) -> None:
        """Keep a minute of the order service's accepted count, from the business traffic."""
        components = scan.get("components")
        self.components = components
        if components is None:
            return
        if self.order_samples and (scan["run_changed"] or components["components"]["order-service"]["accepted"]
                                   < self.order_samples[-1][1]):
            self.order_samples.clear()  # a new run counts from zero
        self.order_samples.append((now, components["components"]["order-service"]["accepted"]))
        while len(self.order_samples) > 2 and now - self.order_samples[1][0] >= ORDER_RATE_WINDOW:
            self.order_samples.popleft()

    def orders_per_minute(self) -> float | None:
        """Accepted orders per minute over the last minute of scans, or None before two samples."""
        if len(self.order_samples) < 2:
            return None
        (first, low), (last, high) = self.order_samples[0], self.order_samples[-1]
        span = (last - first).total_seconds()
        return round((high - low) * 60 / span, 1) if span > 0 else None

    async def tick(self) -> None:
        try:
            await self._tick()
        finally:
            self._persist()

    async def _tick(self) -> None:
        now = self.clock()
        if not self.enabled:
            self._set("off", "The automatic watch is off.")
            return
        if self.last_seen is None or now - self.last_seen > DASHBOARD_TIMEOUT:
            self._set("paused", "Paused while the dashboard is closed.")
            return
        snap = self.stages()
        self._observe(snap, now)
        executing = snap["executor"]["status"] == "running"
        if executing or snap["rollback"]["status"] == "running":
            self.resync = True
            activity = "the Executor" if executing else "rollback"
            self.note("busy", f"{self.activity(snap)['text']}; health checks paused")
            self._set("waiting", f"Scanning resumes when {activity} finishes.")
            return
        try:
            scan = await asyncio.to_thread(self.scanner.scan, self.reader)
        except Exception as error:
            self.failures += 1
            # Classify known read errors and keep unexpected diagnostics private.
            problem = read_problem(error) if isinstance(error, (ValueError, OSError, KeyError, TypeError)) else None
            if problem is None or (problem.kind in TRANSIENT and self.failures < 2):
                message = "Lab read failed. Retrying on the next scan."
                self.note("scan", message)
                self._set("retrying", message)
                return
            self.note("scan", f"lab read failed ({problem.kind.replace('_', ' ')})")
            if problem.kind != self.problem:
                self.problem = problem.kind
                self.note("warn", f"{str(problem)} No analysis until the lab is ready.")
            self._set(problem.kind, str(problem))
            return
        self.failures = 0
        if self.problem is not None:
            self.note("info", "lab ready again")
            self.problem = None
        if self.status in LAB_DOWN:
            self._set("watching", "The lab answers again.")
        new = scan["new"]
        if self.quiet_since is None:
            self.quiet_since = now
        if self.resumed is not None:
            if not scan["run_changed"]:
                self.note("info", f"resumed lab run {scan['run_id'][:8]}… after a restart, from event "
                                  f"{self.resumed['sequence']}: what came before is not analyzed again"
                                  + (f"; {len(self.pending)} flagged event(s) still wait" if self.pending else ""))
            self.resumed = None
        if scan["run_changed"]:
            open_run = (self.incidents.current or {}).get("run_id") if self.incidents is not None else None
            if open_run not in (None, scan["run_id"]):
                self._close_incident("run_changed", "the lab started a new run")
            self.pending.clear()
            self.offered.clear()  # restore keys are event IDs, which a new run reuses
            self.skipped.clear()
            self.resync = False
            self.quiet_since = now
            self.note("info", f"watching lab run {scan['run_id'][:8]}… ({scan['latest_sequence']} events)")
        elif self.resync:
            self.resync = False
            self.quiet_since = now  # a control just changed: the quiet period starts over
            self.note("info", f"resumed at event {scan['latest_sequence']}; the Executor's own probe events "
                              "were not scanned")
            self.skipped.update(event["event_id"] for event in new)  # the evidence view says so
            new = []
            if scan["healthy"] is False and snap.get("mission_failed"):
                # The execution or rollback that just finished reported this; an analysis can't restore it.
                if self.healthy is not False:
                    self.note("agent", "the mission is unhealthy after the agent's own control, as the Executor "
                                       "reported; nothing is analyzed while it is down (0 model calls)")
                self.healthy = False
        if scan["gap"] and new:
            self.note("warn", "some events left the lab's 100-event tail before this scan")
        view = BaselineView(self.baseline())
        matches = [(event, classify(event, view)) for event in new]
        alerts = sum(1 for _, match in matches if match and match[1] == "alert")
        # One line per tick: the health check, under what the agent was doing when it ran.
        applied = applied_controls(scan["controls"])
        # Applied controls this agent did not apply and verify itself: it can't propose their undo.
        outside = [name for name in applied if name not in own_controls(self.agent_controls, scan, tuple(applied))]
        outside_events = {name: scan["control_events"].get(name) for name in outside}
        health = f"lab {'healthy' if scan['healthy'] else 'UNHEALTHY'}"
        doing = self.activity(snap)
        if doing["kind"] in {"busy", "wait"}:
            self.note(doing["kind"], f"{doing['text']} · {health}")
        else:
            self.note("scan" if scan["healthy"] else "down",
                      f"{health} · {_text(scan['orders'])} orders · controls: "
                      f"{', '.join(applied) or 'none'} · {len(new)} new event{'' if len(new) == 1 else 's'}"
                      + (f", {alerts} flagged" if alerts else ""))
        if alerts:
            self.quiet_since = now
        for event, match in matches:
            if match is None:
                continue
            rule, kind, text = match
            self.note(kind, f"{rule} {text}")
            # A service failure (R6) is answered by the repair, not by an analysis (no containment fits).
            if kind == "alert" and rule != "R6":
                self.pending.append({"id": event["event_id"], "event": event, "rule": rule})
                self._incident("flagged", f"{rule} {text}", stage="detected", run_id=scan["run_id"],
                               open_as="activity", title=f"Flagged: {text.split(' ', 1)[-1]}",
                               refs={"events": [event["event_id"]], "rules": [rule]})
        if self.healthy is not False and scan["healthy"] is False:
            # Not analyzed: with the mission down no containment is eligible. The restore below answers it.
            self.note("alert", "lab /health reports the mission unhealthy")
            self._incident("mission_unhealthy", "lab /health reports the mission unhealthy", run_id=scan["run_id"])
        elif self.healthy is False and scan["healthy"]:
            self.note("info", "lab /health reports the mission healthy again")
        self.healthy = scan["healthy"]
        self.last_events = scan["events"]
        self._sample_orders(now, scan)
        self.last_scan = {"time": now.isoformat(), "run_id": scan["run_id"], "sequence": scan["latest_sequence"],
                          "healthy": scan["healthy"], "orders": scan["orders"], "new_events": len(new),
                          "alerts": alerts, "complete": scan["complete"], "applied": applied, "outside": outside,
                          "outside_events": outside_events, "service_down_event": scan["service_down_event"],
                          "controls": {key: value for key, value in scan["controls"].items() if key != "run_id"}}
        busy = (snap["analysis_running"] or snap["monitor"]["status"] == "running"
                or snap["decision"]["status"] == "running")
        if scan["healthy"] is False:
            # No containment is eligible while the mission is down, so flagged activity waits and
            # the watch asks at once for what would restore the lab.
            if not busy:
                await self._offer_restore(now, urgent=True)
            self._set("unhealthy", "The lab is unhealthy: orders are not being processed."
                      + (f" {len(self.pending)} flagged event(s) wait until it recovers." if self.pending else ""))
            return
        if not self.pending:
            self._set("watching", "No new suspicious activity." if not busy else "Analysis running.")
            if not busy:
                await self._offer_restore(now, urgent=False)
            return
        if new or busy:
            self._set("settling", f"{len(self.pending)} flagged event(s); waiting for the activity to settle.")
            return
        stopped = contained(self.pending, own_controls(self.agent_controls, scan), view)
        if stopped:
            text = (f"contained: {len(self.pending)} flagged event(s) were stopped by the agent's own "
                    f"verified {', '.join(stopped)}; no analysis needed (0 model calls)")
            self.note("agent", text)
            self._incident("echo", text, refs={"events": [item["id"] for item in self.pending]})
            if self.incidents is not None and not self.incidents.stage_reached("verified"):
                self._close_incident("contained", "the agent's own verified control stopped the attempts")
            self.pending.clear()
            self._set("watching", "The latest flagged activity was stopped by the agent's own verified control.")
            return
        if self.budget.limit < RESERVE:
            # [watch] hourly_model_calls leaves no room for an automatic analysis; the operator can still start one.
            if not self.budget_noted:
                self.budget_noted = True
                self.note("warn", f"automatic analysis is off ([watch] hourly_model_calls = {self.budget.limit}, "
                                  f"and an analysis may need {RESERVE}): use Analyze now")
            self._set("budget", "Automatic analysis is off in the settings. Use Analyze now.")
            return
        if not self.budget.allows(now):
            free = self.budget.free_at(now)
            minutes = max(1, -(-int((free - now).total_seconds()) // 60)) if free else 60
            used = f"{self.budget.used(now)} of {self.budget.limit} model calls used this hour"
            if not self.budget_noted:
                self.budget_noted = True
                self.note("warn", f"{used}, and an analysis may need {RESERVE}: the flagged activity is analyzed "
                                  f"in about {minutes} minute(s), or now with Analyze now")
            self._set("budget", f"{used}. The flagged activity is analyzed in about {minutes} minute(s), "
                                "or use Analyze now.")
            return
        self.budget_noted = False
        if self.retry_at is not None and now < self.retry_at:
            self._set("blocked", BLOCKED)
            return
        count = len(self.pending)
        # Only the agent's own second look (a retry, a proposal the lab changed under, or the next
        # step of a plan): no new flag.
        again = all(item["id"].startswith(("retry-", "lapsed-", "plan-")) for item in self.pending)
        planned = any(item["id"].startswith("plan-") for item in self.pending)
        started = await self.start_analysis()
        if started is True:
            self.analysis_inflight = True
            self.retrying = again and any(item["id"].startswith("retry-") for item in self.pending)
            self.refusal = self.retry_at = None
            self.pending.clear()
            self.note("agent", "automatic analysis started for the plan's next step: Monitor, then Decision"
                      if again and planned else "automatic analysis started again: Monitor, then Decision" if again
                      else f"automatic analysis started for {count} flagged event(s): Monitor, then Decision")
            self._incident("analysis_started", "automatic analysis started: Monitor, then Decision",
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
            self._set("settling", "Another agent stage is busy; the analysis starts when it finishes.")

    async def _offer_restore(self, now: datetime, *, urgent: bool) -> None:
        """Ask the server to propose the first restore candidate not yet proposed automatically.

        A repair is asked for at once. An undo waits for the quiet period, unless the mission is
        down (`urgent`). Each candidate is proposed automatically once; nothing changes until the
        operator approves, and the operator can still request it later.
        """
        snap = self.stages()  # after this tick's scan, which the candidates come from
        rollback = snap["rollback"]
        if (self.propose_undo is None or rollback["status"] in {"proposed", "running"}
                or snap["decision"].get("awaiting")):
            return
        candidate = next((item for item in rollback.get("candidates") or [] if item["key"] not in self.offered), None)
        if candidate is None:
            return
        quiet = int((now - self.quiet_since).total_seconds()) if self.quiet_since else 0
        if candidate["kind"] != "repair" and not urgent and quiet < self.undo_quiet.total_seconds():
            return
        self.offered.add(candidate["key"])
        if self.store is not None and self.scanner.run_id:
            self.store.add_offered(self.scanner.run_id, candidate["key"])
        refusal = await self.propose_undo(candidate["key"])
        reverses = _text(candidate.get("reverses"))
        what = ("the restart of the order service" if candidate["kind"] == "repair" else
                f"the undo of {reverses}")
        if refusal is not None:
            self.note("warn", f"{what} can't be proposed: {refusal[:200]}")
        elif candidate["kind"] == "repair":
            self.note("agent", "the order service has failed: the agent proposes restarting it, for your approval")
        elif urgent:
            self.note("agent", f"the mission is down while {reverses} is in effect: the agent proposes its undo, "
                               "for your approval")
        elif candidate["origin"] == "outside":
            self.note("agent", f"{reverses} was applied outside the agent, and nothing has been flagged for "
                               f"{quiet} seconds: the agent proposes lifting it, for your approval")
        else:
            self.note("agent", f"nothing flagged for {quiet} seconds since {reverses} was verified: the agent "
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
