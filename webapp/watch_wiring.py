"""The automatic watch's view of the stages, and what it may ask the server for.

The watch (product/watch.py) scans the connected system every few seconds with no model call,
from the server's start (N8). It reads the stage snapshot here, may start one automatic analysis
(while a dashboard is open, or always with `[watch] analyze_headless`), and may ask for an undo or
repair proposal; approval always stays with the operator.
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import secrets
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from product import autonomy
from product import watch as watch_loop
from webapp import deps
from webapp.state import Stage


class WatchWiring(Stage):
    """`/api/watch` and `/api/detection`; the stage snapshot and the hooks the watch calls."""

    def start_watch_loop(self) -> None:
        """The watch's background loop: started with the server, and again by a poll if it ever
        stopped; never in tests, which tick the watch themselves."""
        # A context of its own: started by a poll, it would otherwise run as the poll's operator (TRUST-1)
        self.app.state.watch_task = asyncio.create_task(watch_loop.run_forever(self.watch), context=contextvars.Context())

    def build_watch(self) -> None:
        try:
            settings = deps.load_watch_settings()
        except ValueError:
            settings = None  # the defaults; the scans report the invalid settings file
        try:
            detection = deps.load_detection_settings()
        except ValueError:
            detection = None
        self.watch = watch_loop.Watch(connector=self.connector, stages=self.watch_stages,
                                      start_analysis=self.watch_start_analysis,
                                      propose_undo=self.watch_propose_undo, incidents=self.incidents,
                                      store=self.store, settings=settings, detection=detection,
                                      prepare=self.before_scan, follow_up=self.watch_follow_up,
                                      joins=self.joins_answered, contain=self.watch_contain,
                                      start_side=self.watch_start_side)
        self.app.state.watch = self.watch
        self.app.state.watch_task = None

    async def before_scan(self) -> None:
        """Before each scan: settle what a stopped server left (N7), then run the answers whose step ended (DASH-11)."""
        await self.reconcile_operations()
        await self.drain_answers()
        self.check_records()  # FINAL-03: a broken chain is said, with or without a dashboard open
        self.report_due()  # the email channel's reports, on their schedule
        self.forward_due()  # FINAL-06: the records go where [forward] says

    def watch_stages(self) -> dict[str, Any]:
        self.check_authority()  # N6: a reference change revokes pending authority before anything reads it
        self.sweep_side()  # SPEED-4: separate activity that was answered closes its incident
        report = self.investigation_state.get("report") or {}
        proposal = self.response_state.get("proposal") or {}
        self.sync_restore()
        undo = self.rollback_state.get("proposal") or {}
        return {"analysis_running": self.analysis_running(),
                "generation": self.control_runs["execution"] + self.control_runs["rollback"],
                "investigation": {"status": self.investigation_state["status"], "message": self.investigation_state.get("message", ""),
                            "risk_level": report.get("risk_level"),
                            "api_rounds": self.investigation_state.get("api_rounds", 0),
                            "retryable": bool(self.investigation_state.get("retryable")),
                            "retry_after": self.investigation_state.get("retry_after")},
                "response": {"status": self.response_state["status"], "message": self.response_state.get("message", ""),
                             "action": proposal.get("action"), "target": proposal.get("target"),
                             "proposal_id": proposal.get("proposal_id"),
                             # Z1a: trusted code's own pick, after a reply it couldn't use.
                             "fixed_order": (proposal.get("fixed_order") or {}).get("why"),
                             "api_rounds": self.response_state.get("api_rounds", 0),
                             "retryable": bool(self.response_state.get("retryable")),
                             "retry_after": self.response_state.get("retry_after"),
                             "stale_reason": self.response_state.get("stale_reason"),
                             "expires_at": proposal.get("expires_at"),
                             # Bounded autonomy (D11) authorized it: no operator decision is awaited.
                             "authorized_by_policy": self.response_state.get("operator_choice") == "policy",
                             # Observe only (D17): a waiting proposal is kept for the record; nothing runs.
                             "observe_only": self.autonomy_mode == autonomy.OBSERVE,
                             # A control the operator has not decided on yet.
                             "awaiting": (self.response_state["status"] == "completed"
                                          and self.response_state["operator_choice"] is None
                                          and proposal.get("mode") == self.connector.id
                                          and proposal.get("approval_required") is True)},
                "executor": {"status": self.executor_state["status"], "message": self.executor_state.get("message", ""),
                             "id": (f"execution-{self.control_runs['execution']}"
                                    if self.control_runs["execution"] else None)},
                "rollback": {"status": self.rollback_state["status"], "message": self.rollback_state.get("message", ""),
                             "id": (f"rollback-{self.control_runs['rollback']}"
                                    if self.control_runs["rollback"] else None),
                             "label": "repair" if undo.get("kind") == "repair" else "rollback",
                             "action": undo.get("action"), "kind": undo.get("kind"),
                             "reverses": undo.get("reverses"), "expires_at": undo.get("expires_at"),
                             # What could be proposed next, most urgent first (see restore_candidates).
                             "candidates": [{**{key: item[key] for key in ("key", "kind", "origin", "action", "reverses")},
                                             "auto": item.get("auto", True) and not item.get("needed_by"),
                                             # FIX-17: a follow-up found a side effect; proposed next
                                             "due": item["key"] in self.undo_due}
                                            for item in self.rollback_state["candidates"]]},
                # The execution or rollback that finished last reported the mission requirement unmet.
                "mission_failed": bool((self.finished["last"] or {}).get("mission_failed")),
                "agent_controls": deepcopy(self.agent_controls)}

    async def watch_start_analysis(self) -> bool | str:
        """True if an automatic analysis started; False if a stage is busy; a refusal's reason otherwise."""
        if self.stage_start_lock.locked() or self.approval_held():
            return False
        async with self.stage_start_lock:
            if (self.analysis_running() or self.investigation_state["status"] == "running"
                    or self.response_state["status"] == "running" or self.executor_state["status"] == "running"
                    or self.rollback_state["status"] == "running"):
                return False
            try:
                settings = deps.load_settings()
            except ValueError as error:
                return str(error)
            # OPT-5a: wider after a gather of evidence, within the pinned policy's limits
            response = await self.launch_investigation(self.observe_window(self.watch.settings.window_minutes),
                                                       settings, auto=True)
            if response.status_code != 202:
                return json.loads(response.body).get("error", "Refused.")
            if self.investigation_state["status"] == "unavailable":
                # The evidence capture failed, so nothing started: the watch keeps the flags and retries.
                # A fixed message; the capture's own error stays in the Investigation panel.
                return f"the {self.connector.id} evidence could not be captured; the flagged activity is kept"
            # The watch logs the outcome and counts the calls when the analysis ends, before an
            # approval or another analysis can change what the stages report.
            self.app.state.analysis_task.add_done_callback(
                lambda _task: self.watch.analysis_finished(self.watch_stages()))
            return True

    async def watch_propose_undo(self, key: str) -> str | None:
        """The watch's request for one possible undo or repair's proposal: None, or why not."""
        async with self.review_lock:
            self.undo_due.discard(key)  # proposed once, whatever comes of it
            return (await self.propose_rollback("agent", key))[1]

    async def watch_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        self.watch.seen()
        task = self.app.state.watch_task
        if self.watch_loop and (task is None or task.done()):
            self.start_watch_loop()
        return JSONResponse(self.watch.view(), headers={"Cache-Control": "no-store"})

    async def watch_toggle(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await self.read_body(request, 64)
            if type(data) is not dict or set(data) != {"enabled"} or type(data["enabled"]) is not bool:
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Supply exactly {\"enabled\": true|false}."}, status_code=400)
        if data["enabled"] and getattr(self, "paused", False):
            return JSONResponse({"error": "This instance is disabled: enable it to watch."}, status_code=409)
        if data["enabled"] != self.watch.enabled:
            try:
                deps.RuntimeJournal().append("audit", {
                    "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "event_type": "watch_switched", "subject_id": "watch",
                    "details": json.dumps({"on": data["enabled"], "by": "operator", "source": self.source_of(request)},
                                          separators=(",", ":"))})
            except (OSError, ValueError):
                if not data["enabled"]:  # watching less happens only once it is recorded
                    return JSONResponse({"error": "The switch could not be recorded, so the watch stays on."},
                                        status_code=503)
        self.watch.set_enabled(data["enabled"])
        return JSONResponse(self.watch.view(), headers={"Cache-Control": "no-store"})

    def detection_view(self) -> dict[str, Any]:
        """The anomaly detector (N5c): learning or ready, the warm-up, this run's alert anomalies,
        and the reviewed limits it checks whether or not it has learned."""
        try:
            limits = self.connector.metric_limits(self.watch.baseline())
        except (KeyError, TypeError, ValueError, AttributeError):
            limits = []
        settings = self.watch.detector.settings
        return {**self.watch.detector.view(), "limits": deepcopy(limits),
                "settings": {"warmup_seconds": settings.warmup_seconds, "spike_sigma": settings.spike_sigma,
                             "spike_ratio": settings.spike_ratio}}

    async def detection_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        return JSONResponse(self.detection_view(), headers={"Cache-Control": "no-store"})

    async def detection_relearn(self, request: Request) -> Any:
        """The operator's `{"relearn": true}`: forget the learned rates and learn them again, audited.

        While it learns, only first-seen series, spikes and drops wait: the reviewed limits and the
        event rules keep flagging. Because relearning weakens detection for a while, it happens only
        once the audit entry is written.
        """
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await self.read_body(request, 64)
            if type(data) is not dict or set(data) != {"relearn"} or data["relearn"] is not True:
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Supply exactly {\"relearn\": true}."}, status_code=400)
        detector = self.watch.detector
        try:
            deps.RuntimeJournal().append("audit", {
                "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "event_type": "detection_relearned", "subject_id": "anomaly_detector",
                "details": json.dumps({"by": "operator", "state_before": detector.state,
                                       "series_forgotten": len(detector.profile["series"]),
                                       "source": self.source_of(request)},
                                      separators=(",", ":"))})
        except (OSError, ValueError):
            return JSONResponse({"error": "The request could not be recorded, so the learned rates stay."},
                                status_code=503)
        detector.relearn()
        self.watch.note("agent", f"the operator asked the detector{self.where(request)} to learn the counters' rates again: until it "
                                 "is ready, only the reviewed limits and the event rules flag")
        return JSONResponse(self.detection_view(), headers={"Cache-Control": "no-store"})
