"""The automatic warehouse watch: a deterministic scan every few seconds, with no model call.

Each tick reads `/health` and the event tail through the read-only adapter, and flags new events
that match fixed review rules. A flag means "worth an analysis", never proof of intent. When
flagged activity has settled, the watch starts one automatic Monitor and Decision analysis, within
decision 0002's monitoring-loop budget of 10 model calls per rolling hour. It never approves or
executes anything: a proposal still waits for the operator.

The watch runs only while it is switched on, the dashboard is open (it polled recently) and the
lab answers. Everything here is server memory; nothing is persisted.
"""

from __future__ import annotations

import asyncio
import re
from collections import deque
from datetime import datetime, timedelta, timezone
from time import monotonic
from typing import Any, Awaitable, Callable
from urllib.error import HTTPError

from warehouse_adapter import read_docker, validate_events

SCAN_SECONDS = 5
DASHBOARD_TIMEOUT = timedelta(seconds=15)  # the dashboard polls every second
HOURLY_CALLS = 10                          # decision 0002: the monitoring loop's calls per rolling hour
AUTO_ROUNDS = 2                            # model rounds per stage in an automatic analysis
RESERVE = 2 * AUTO_ROUNDS                  # the most an automatic analysis can spend
AUTO_MINUTES = 60                          # the widest window, so the whole run is reviewed
LOG_LIMIT = 500  # with a SCAN line every 5 seconds: about 40 minutes of history
RETRY_REFUSED = timedelta(seconds=30)      # a refused automatic analysis keeps its flags and retries
BLOCKED = "Flagged activity can't be analyzed automatically yet; retrying every 30 seconds. See the log."
FINISHED = {"executor": {"verified", "rolled_back", "failed", "denied"},
            "rollback": {"restored", "path_restored_mission_not_restored", "failed", "denied"}}
ARCHIVE = "archive.example.test"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _text(value: Any, limit: int = 60) -> str:
    return str(value)[:limit] if value is not None else "?"


def classify(event: dict[str, Any]) -> tuple[str, str] | None:
    """The fixed review rule an event matches, as (kind, summary), or None.

    `alert` events are worth an analysis; `info` events are context. These are string rules over
    modeled telemetry: a match is never proof of malicious intent.
    """
    kind, detail, source = event["event_type"], event["detail"], event["source_asset"]
    eid = event["event_id"]
    if kind == "process_start" and detail.get("approved_status") == "unknown":
        return "alert", f"{eid} process {_text(detail.get('process'))} started on {_text(source)} with unknown approval"
    if kind == "network_connection" and detail.get("destination") == ARCHIVE and source == "gateway":
        outcome = {"observed": "completed", "denied": "denied at the gateway"}.get(event["outcome"], "failed")
        return "alert", f"{eid} {_text(detail.get('process'))} upload to {ARCHIVE} {outcome}"
    if kind == "control_denial":
        return "alert", f"{eid} {_text(source)} refused activity: {_text(detail.get('reason'))}"
    if kind == "control_changed":
        return "alert", (f"{eid} control {_text(detail.get('action'))} on {_text(detail.get('target'), 80)} "
                         "changed outside the agent")
    if kind == "health_condition" and detail.get("available") is False:
        return "alert", f"{eid} order service reported unavailable"
    if kind == "change_record" and detail.get("status") == "approved":
        return "info", (f"{eid} approved change {_text(detail.get('change_id'))} recorded for "
                        f"{_text(detail.get('process'))}: {_text(detail.get('purpose'), 80)}")
    return None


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
    if not match or int(match[1]) != 2 or int(match[2]) < 1:
        raise LabProblem("incompatible", f"The lab reports contract {str(version)[:20]}, but this agent needs "
                         "2.1 or later. Clone the lab at the README's pinned tag and rebuild it "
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
            data = validate_events(reader("/events?limit=100&after=0"))
        except (ValueError, OSError, KeyError, TypeError) as error:
            raise read_problem(error) from None
        run_id = data["run_id"]
        if (type(health) is not dict or health.get("run_id") != run_id or run_id != ready_run
                or type(health.get("healthy")) is not bool or type(health.get("order_service")) is not dict):
            raise LabProblem("between_runs")
        changed = run_id != self.run_id or data["latest_sequence"] < self.sequence
        start = 0 if changed else self.sequence
        new = [e for e in data["events"] if int(e["event_id"][4:]) > start]
        first = int(data["events"][0]["event_id"][4:]) if data["events"] else data["latest_sequence"] + 1
        gap = first > start + 1 and data["latest_sequence"] > start
        self.run_id, self.sequence = run_id, data["latest_sequence"]
        return {"run_id": run_id, "run_changed": changed, "latest_sequence": data["latest_sequence"],
                "healthy": health["healthy"], "orders": health["order_service"].get("processed_orders"),
                "new": new, "gap": gap}


class CallBudget:
    """Model calls the watch spent in a rolling window (decision 0002's monitoring-loop cap)."""

    def __init__(self, limit: int = HOURLY_CALLS, window: timedelta = timedelta(hours=1)) -> None:
        self.limit, self.window = limit, window
        self.entries: deque[tuple[datetime, int]] = deque()

    def used(self, now: datetime) -> int:
        while self.entries and now - self.entries[0][0] >= self.window:
            self.entries.popleft()
        return sum(calls for _, calls in self.entries)

    def allows(self, now: datetime, reserve: int = RESERVE) -> bool:
        return self.used(now) + reserve <= self.limit

    def record(self, now: datetime, calls: int) -> None:
        if calls > 0:
            self.entries.append((now, calls))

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
                 reader: Callable[[str], dict] = read_docker,
                 clock: Callable[[], datetime] = now_utc) -> None:
        self.stages, self.start_analysis, self.reader, self.clock = stages, start_analysis, reader, clock
        self.scanner = Scanner()
        self.budget = CallBudget()
        self.enabled = True
        self.last_seen: datetime | None = None
        self.status, self.message = "starting", "Waiting for the first scan."
        self.last_scan: dict[str, Any] | None = None
        self.log: deque[dict[str, str]] = deque(maxlen=LOG_LIMIT)
        self.pending: list[str] = []          # flagged event IDs not yet analyzed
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

    # ----- state the dashboard reads -----

    def seen(self) -> None:
        """The dashboard polled; the watch may scan."""
        self.last_seen = self.clock()

    def note(self, kind: str, text: str) -> None:
        self.log.append({"time": self.clock().isoformat(), "kind": kind, "text": text[:300]})

    def view(self) -> dict[str, Any]:
        now = self.clock()
        return {"enabled": self.enabled, "status": self.status, "message": self.message,
                "interval_seconds": SCAN_SECONDS, "last_scan": self.last_scan,
                "pending_alerts": len(self.pending), "log": list(self.log),
                "budget": {"used": self.budget.used(now), "limit": self.budget.limit,
                           "window_minutes": int(self.budget.window.total_seconds() // 60),
                           "per_analysis": RESERVE}}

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
        for stage in ("executor", "rollback"):
            outcome = snap[stage]
            if (outcome["id"] and outcome["status"] in FINISHED[stage]
                    and self.logged[stage] != outcome["id"]):
                self.logged[stage] = outcome["id"]
                self.note("agent", f"{stage}: {outcome['status']}: {outcome['message']}")
        if snap["analysis_running"]:
            if not self.analysis_inflight and not self.manual_seen:
                self.manual_seen = True
                self.pending.clear()  # a manual analysis covers what was flagged
                self.note("agent", "manual analysis running; it covers the flagged activity")
            return
        self.manual_seen = False
        if not self.analysis_inflight:
            return
        self.analysis_inflight = False
        monitor, decision = snap["monitor"], snap["decision"]
        calls = int(monitor.get("api_rounds") or 0) + int(decision.get("api_rounds") or 0)
        self.budget.record(now, calls)
        if monitor["status"] != "completed":
            self.note("agent", f"Monitor stopped ({monitor['status']}): {monitor['message']} [{calls} model calls]")
        elif decision["status"] == "completed" and decision.get("action"):
            if decision["action"] == "continue_monitoring":
                self.note("agent", f"Monitor {monitor.get('risk_level')}; Decision {decision['proposal_id']}: "
                                   f"continue monitoring, no action needed [{calls} model calls]")
            else:
                self.note("alert", f"Decision {decision['proposal_id']} proposes {decision['action']} -> "
                                   f"{decision['target']}: awaiting your approval [{calls} model calls]")
        else:
            self.note("agent", f"Decision stopped ({decision['status']}): {decision['message']} "
                               f"[{calls} model calls]")

    async def tick(self) -> None:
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
            self.note("scan", f"skipped while {activity} is running")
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
        new = scan["new"]
        if scan["run_changed"]:
            self.pending.clear()
            self.resync = False
            self.note("info", f"watching lab run {scan['run_id'][:8]}… ({scan['latest_sequence']} events)")
        elif self.resync:
            self.resync = False
            self.note("info", f"resumed at event {scan['latest_sequence']}; the Executor's own probe events "
                              "were not scanned")
            new = []
        if scan["gap"] and new:
            self.note("warn", "some events left the lab's 100-event tail before this scan")
        matches = [(event, classify(event)) for event in new]
        alerts = sum(1 for _, match in matches if match and match[0] == "alert")
        mission = "healthy" if scan["healthy"] else "unhealthy"
        self.note("scan", f"run {scan['run_id'][:8]}… · event {scan['latest_sequence']} · "
                          f"mission {mission} · {len(new)} new, {alerts} flagged")
        for event, match in matches:
            if match is None:
                continue
            kind, text = match
            self.note(kind, text)
            if kind == "alert":
                self.pending.append(event["event_id"])
        if self.healthy is not False and scan["healthy"] is False:
            self.note("alert", "lab /health reports the mission unhealthy")
            self.pending.append(f"health-{scan['latest_sequence']}")
        elif self.healthy is False and scan["healthy"]:
            self.note("info", "lab /health reports the mission healthy again")
        self.healthy = scan["healthy"]
        self.last_scan = {"time": now.isoformat(), "run_id": scan["run_id"], "sequence": scan["latest_sequence"],
                          "healthy": scan["healthy"], "orders": scan["orders"], "new_events": len(new),
                          "alerts": alerts}
        busy = (snap["analysis_running"] or snap["monitor"]["status"] == "running"
                or snap["decision"]["status"] == "running")
        if not self.pending:
            self._set("watching", "No new suspicious activity." if not busy else "Analysis running.")
            return
        if new or busy:
            self._set("settling", f"{len(self.pending)} flagged event(s); waiting for the activity to settle.")
            return
        if not self.budget.allows(now):
            free = self.budget.free_at(now)
            if not self.budget_noted:
                self.budget_noted = True
                self.note("warn", f"model budget for automatic analysis used ({self.budget.limit} calls per hour); "
                                  f"next one after {free.isoformat() if free else 'the hour'}, or click Analyze")
            self._set("budget", "Flagged activity waits for the hourly model budget, or click Analyze.")
            return
        self.budget_noted = False
        if self.retry_at is not None and now < self.retry_at:
            self._set("blocked", BLOCKED)
            return
        count = len(self.pending)
        started = await self.start_analysis()
        if started is True:
            self.analysis_inflight = True
            self.refusal = self.retry_at = None
            self.pending.clear()
            self.note("agent", f"automatic analysis started for {count} flagged event(s): Monitor, then Decision")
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


async def run_forever(watch: Watch, interval: float = SCAN_SECONDS) -> None:
    """Space tick starts by the interval, with at most one tick in flight."""
    while True:
        started = monotonic()
        try:
            await watch.tick()
        except Exception:  # never relay exception text into the dashboard
            watch.note("warn", "scan failed; retrying")
        await asyncio.sleep(max(0, interval - (monotonic() - started)))
