"""The automatic watch's view of the stages, and what it may ask the server for.

The watch (product/watch.py) scans the connected system every few seconds with no model call while
the dashboard is open. It reads the stage snapshot here, may start one automatic analysis, and may
ask for an undo or repair proposal; approval always stays with the operator.
"""

from __future__ import annotations

import asyncio
import json
from copy import deepcopy
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from product import watch as watch_loop
from webapp import deps


class WatchWiring:
    """`/api/watch`; the stage snapshot and the hooks the watch calls."""

    def start_watch_loop(self) -> None:
        """The watch's background loop; started by the dashboard's first poll, never in tests."""
        self.app.state.watch_task = asyncio.create_task(watch_loop.run_forever(self.watch))

    def build_watch(self) -> None:
        try:
            settings = deps.load_watch_settings()
        except ValueError:
            settings = None  # the defaults; the scans report the invalid settings file
        self.watch = watch_loop.Watch(connector=self.connector, stages=self.watch_stages,
                                      start_analysis=self.watch_start_analysis,
                                      propose_undo=self.watch_propose_undo, incidents=self.incidents,
                                      store=self.store, settings=settings)
        self.app.state.watch = self.watch
        self.app.state.watch_task = None

    def watch_stages(self) -> dict[str, Any]:
        report = self.monitor_state.get("report") or {}
        proposal = self.decision_state.get("proposal") or {}
        self.sync_restore()
        undo = self.rollback_state.get("proposal") or {}
        return {"analysis_running": self.analysis_running(),
                "generation": self.control_runs["execution"] + self.control_runs["rollback"],
                "monitor": {"status": self.monitor_state["status"], "message": self.monitor_state.get("message", ""),
                            "risk_level": report.get("risk_level"),
                            "api_rounds": self.monitor_state.get("api_rounds", 0),
                            "retryable": bool(self.monitor_state.get("retryable"))},
                "decision": {"status": self.decision_state["status"], "message": self.decision_state.get("message", ""),
                             "action": proposal.get("action"), "target": proposal.get("target"),
                             "proposal_id": proposal.get("proposal_id"),
                             "api_rounds": self.decision_state.get("api_rounds", 0),
                             "retryable": bool(self.decision_state.get("retryable")),
                             "stale_reason": self.decision_state.get("stale_reason"),
                             "expires_at": proposal.get("expires_at"),
                             # Bounded autonomy (D11) authorized it: no operator decision is awaited.
                             "authorized_by_policy": self.decision_state.get("operator_choice") == "policy",
                             # A control the operator has not decided on yet.
                             "awaiting": (self.decision_state["status"] == "completed"
                                          and self.decision_state["operator_choice"] is None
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
                             "candidates": [{key: item[key] for key in ("key", "kind", "origin", "action", "reverses")}
                                            for item in self.rollback_state["candidates"]]},
                # The execution or rollback that finished last reported the mission requirement unmet.
                "mission_failed": bool((self.finished["last"] or {}).get("mission_failed")),
                "agent_controls": deepcopy(self.agent_controls)}

    async def watch_start_analysis(self) -> bool | str:
        """True if an automatic analysis started; False if a stage is busy; a refusal's reason otherwise."""
        if self.stage_start_lock.locked():
            return False
        async with self.stage_start_lock:
            if (self.analysis_running() or self.monitor_state["status"] == "running"
                    or self.decision_state["status"] == "running" or self.executor_state["status"] == "running"
                    or self.rollback_state["status"] == "running"):
                return False
            try:
                settings = deps.load_settings()
            except ValueError as error:
                return str(error)
            response = await self.launch_monitor(watch_loop.AUTO_MINUTES, settings, auto=True)
            if response.status_code != 202:
                return json.loads(response.body).get("error", "Refused.")
            if self.monitor_state["status"] == "unavailable":
                # The evidence capture failed, so nothing started: the watch keeps the flags and retries.
                # A fixed message; the capture's own error stays in the Monitor panel.
                return f"the {self.connector.id} evidence could not be captured; the flagged activity is kept"
            # The watch logs the outcome and counts the calls when the analysis ends, before an
            # approval or another analysis can change what the stages report.
            self.app.state.analysis_task.add_done_callback(
                lambda _task: self.watch.analysis_finished(self.watch_stages()))
            return True

    async def watch_propose_undo(self, key: str) -> str | None:
        """The watch's request for one restore candidate's proposal: None, or why not."""
        async with self.review_lock:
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
        self.watch.set_enabled(data["enabled"])
        return JSONResponse(self.watch.view(), headers={"Cache-Control": "no-store"})
