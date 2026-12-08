"""Watch the watcher (FINAL-04): an instance's own health, and what it tells a person when it stops working.

`GET /api/health`, behind the local API token only (the terminal and the hub; `status` prints it), answers with the
instance's version and how long it has run, its last scan and how long ago, its last analysis, today's model budget,
whether its store can be written, its journals' sizes, its records' chains and its notifications, and the problems
among them. A thread of its own looks every 30 seconds, so it notices even when the server's loop is stuck, and
notifies (FINAL-03) once per occurrence, again only after the problem cleared:

- `watch_stalled`: the watch is on and enabled, and hasn't ticked for `STALL_SCANS` scans' time (at least a minute);
- `store_unwritable`: the store is unavailable or failed, so nothing it decides survives a restart;
- `budget_spent`: the day's model budget is spent (FINAL-02), so no model is called until 00:00 UTC.

An instance that stopped without a clean stop can't say so itself: the hub and the login entry notice it
(bounded_agent/agents.py, `notice_unclean`).
"""

from __future__ import annotations

import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from webapp import deps
from webapp.state import Stage

NO_STORE = {"Cache-Control": "no-store"}
EVERY = 30.0          # seconds between the health thread's looks
STALL_SCANS = 10      # scans' time without a tick before the watch counts as stalled
STALL_MINIMUM = 60.0  # and never less than this many seconds


class Health(Stage):
    def init_health(self) -> None:
        self.started_at = datetime.now(timezone.utc)
        self.started_clock = time.monotonic()
        self.health_said: set[str] = set()
        self._health_stop = threading.Event()
        self._health_thread: threading.Thread | None = None

    def start_health(self) -> None:
        """The thread that looks every 30 seconds: started with the server, never in tests (they call
        `check_health`)."""
        if self._health_thread is not None:
            return
        def run() -> None:
            while not self._health_stop.wait(EVERY):
                try:
                    self.check_health()
                except Exception:  # a look that fails never stops the instance
                    pass
        self._health_thread = threading.Thread(target=run, name="health", daemon=True)
        self._health_thread.start()

    def end_health(self) -> None:
        self._health_stop.set()

    def health_problems(self, now: float | None = None) -> list[tuple[str, str]]:
        """What keeps this instance from working as it should now, as (kind, words)."""
        now = time.monotonic() if now is None else now
        found: list[tuple[str, str]] = []
        watch = self.watch
        limit = max(STALL_MINIMUM, STALL_SCANS * float(watch.settings.scan_seconds))
        ticked = getattr(watch, "ticked_at", None)
        since = now - (ticked if ticked is not None else self.started_clock)
        if watch.enabled and not getattr(self, "paused", False) and self.watch_loop and since > limit:
            found.append(("watch_stalled", f"The watch hasn't scanned for {int(since)} seconds (it scans every "
                                           f"{watch.settings.scan_seconds}): nothing new is flagged until it does. "
                                           "Start the instance again (bounded-agent stop, then start)."))
        status = self.store.status()
        if not status["available"] or status["problem"]:
            found.append(("store_unwritable", "The store can't be written: what the instance decides won't survive a "
                                              "restart, and nothing runs automatically. See bounded-agent check."))
        budget = watch.day_budget.view()
        if budget.get("spent"):
            found.append(("budget_spent", "Today's model budget is spent: no model is called until 00:00 UTC; "
                                          "detection, flags and your approvals go on."))
        return found

    def check_health(self, now: float | None = None) -> list[str]:
        """Notify each problem once, and again only after it cleared; the kinds found now."""
        found = self.health_problems(now)
        kinds = {kind for kind, _words in found}
        for kind, words in found:
            if kind not in self.health_said:
                self.notify(kind, words, key=f"{kind}:{secrets.token_hex(4)}")
        self.health_said = kinds
        return sorted(kinds)

    def health_view(self) -> dict[str, Any]:
        """The instance's own health: what `status`, the hub and `/api/health` show. Never a secret or evidence."""
        from product import __version__
        watch, now = self.watch, time.monotonic()
        scan = watch.last_scan or {}
        ticked = getattr(watch, "ticked_at", None)
        try:
            reports = deps.RuntimeJournal().tail("reports", 1)
        except (OSError, ValueError):
            reports = []
        last = reports[0] if reports else {}
        try:
            journals = deps.RuntimeJournal().sizes()
        except OSError:
            journals = {}
        notify = self.notifier.view()
        return {
            "system": self.system_name(), "version": __version__,
            "started_at": self.started_at.isoformat(timespec="seconds"),
            "uptime_seconds": int(now - self.started_clock),
            "state": "disabled" if getattr(self, "paused", False) else ("watching" if watch.enabled else "watch off"),
            "watch": {"last_scan_at": scan.get("time"), "scan_seconds": watch.settings.scan_seconds,
                      "seconds_since_tick": int(now - ticked) if ticked is not None else None,
                      "problem": watch.problem},
            "analysis": {"running": self.analysis_running(), "last_report_at": last.get("created_at"),
                         "last_risk": last.get("risk_level")},
            "budget": watch.day_budget.view(),
            "store": {key: value for key, value in self.store.status().items() if key in ("available", "problem")},
            "journals": journals,
            "records": {"broken": list(self.records_view().get("broken") or [])},
            "notify": {"on": notify["on"], "queued": notify["queued"],
                       "failing": [item["channel"] for item in notify["channels"] if item.get("last_error")]},
            "forward": self.forward_view(),  # FINAL-06: where the records go, and how far each destination took them
            "problems": [{"kind": kind, "words": words} for kind, words in self.health_problems(now)],
        }

    async def health_status(self, request: Request) -> Any:
        """`GET /api/health`: for the terminal and the hub, with the local API token; the page's token doesn't open
        it (the page has the overview)."""
        given = request.headers.get("x-dashboard-token", "")
        if not self.authorized(request) or not secrets.compare_digest(given.encode(), self.api_token.encode()):
            return JSONResponse({"error": "Local API token required (agent.token in the runtime folder)."},
                                status_code=403)
        return JSONResponse(self.health_view(), headers=NO_STORE)
