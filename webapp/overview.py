"""The dashboard's read APIs (M1g): one overview snapshot, the incidents, and the run's evidence.

`GET /api/overview` replaces the page's per-stage polls with one read. It is cheap: it reads the
watch's latest scan instead of the lab, and checks whether the waiting proposal is still current at
most once per scan, so a page polling every second costs one full lab read per scan, not one per
poll. Approval always rechecks the proposal against a fresh read, whatever the overview said.
"""

from __future__ import annotations

import re
from copy import deepcopy
from datetime import timedelta
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

import warehouse_decision
import warehouse_impact
import warehouse_watch
from webapp import deps

NO_STORE = {"Cache-Control": "no-store"}
ID = re.compile(r"[A-Z]{3}-[A-Z0-9]{4,24}")  # DEC-, RBK-, RPR-, INC- and AUD- record IDs
AUDIT_LIMIT = 100      # audit entries `/api/audit` reads
LOG_DEFAULT = 200      # log lines in an overview without log_after
EVIDENCE_LIMIT = 1024  # a run's retained events (lab contract 2.2)
REPORT_FIELDS = ("report_id", "created_at", "run_id", "risk_level", "confidence", "assessment", "observations",
                 "hypotheses", "missing_evidence", "event_ids", "reference_ids", "decision_review", "limitations",
                 "window_start", "window_end", "event_sequence", "model")


class Overview:
    """`/api/overview`, `/api/incidents`, `/api/incidents/{id}` and `/api/evidence`."""

    _currency: tuple[tuple[str, str | None], bool] | None = None
    _effect: tuple[tuple[Any, int], dict[str, Any] | None] | None = None

    def mark_stale(self, proposal: dict[str, Any]) -> None:
        """The waiting proposal no longer applies: its time ran out, or the lab changed under it."""
        if self.decision_state["proposal"] is proposal and self.decision_state["status"] == "completed":
            self.decision_state.update({"status": "stale_evidence",
                                        "proposal": None, "stale_reason": self.stale_reason(proposal),
                                        # Whether the operator still owed it an answer; a lapsed monitoring
                                        # recommendation needs no notice.
                                        "stale_awaiting": bool(proposal.get("approval_required")),
                                        "message": "This proposal expired or the lab changed under it, so it no "
                                                   "longer applies."})

    async def proposal_currency(self) -> bool | None:
        """Whether the waiting proposal is still current, checked at most once per watch scan."""
        proposal = self.decision_state.get("proposal")
        if self.decision_state["status"] != "completed" or proposal is None:
            return None
        key = (proposal["proposal_id"], (self.watch.last_scan or {}).get("time"))
        if self._currency is not None and self._currency[0] == key:
            return self._currency[1]
        current = await self.proposal_is_current()
        if not current:
            self.mark_stale(proposal)
        self._currency = (key, current)
        return current

    async def overview(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        raw = request.query_params.get("log_after")
        try:
            log_after = None if raw is None else int(raw)
            if log_after is not None and not 0 <= log_after <= 10**12:
                raise ValueError
        except ValueError:
            return JSONResponse({"error": "log_after must be a log sequence number."}, status_code=400)
        self.watch.seen()  # the dashboard is open: the watch may scan
        task = self.app.state.watch_task
        if self.watch_loop and (task is None or task.done()):
            self.start_watch_loop()
        current = await self.proposal_currency()
        snap = self.watch_stages()
        watch, now = self.watch, self.watch.clock()
        report = self.monitor_state.get("report") or None
        budget = self.app.state.analysis_budget
        log = [entry for entry in watch.log if log_after is None or entry["seq"] > log_after]
        if log_after is None:
            log = log[-LOG_DEFAULT:]
        return JSONResponse({
            "server_time": now.isoformat(),
            "lab": {"status": watch.status, "message": watch.message, "problem": watch.problem,
                    "last_scan": deepcopy(watch.last_scan),
                    "components": deepcopy((watch.components or {}).get("components")),
                    "traffic": deepcopy((watch.components or {}).get("traffic")),
                    "orders_per_minute": watch.orders_per_minute(), "flagged": self.flagged()},
            "activity": watch.activity(snap),
            "watch": {"enabled": watch.enabled, "interval_seconds": watch.scan_seconds,
                      "undo_quiet_seconds": int(watch.undo_quiet.total_seconds()),
                      "pending_alerts": len(watch.pending)},
            "budgets": {"hourly": {"used": watch.budget.used(now), "limit": watch.budget.limit,
                                   "window_minutes": int(watch.budget.window.total_seconds() // 60),
                                   "per_analysis": warehouse_watch.RESERVE},
                        "analysis": budget.view() if budget is not None else None},
            "incident": deepcopy(self.incidents.current),
            "analysis": {"running": self.analysis_running(),
                         "monitor": {"status": self.monitor_state["status"],
                                     "message": self.monitor_state.get("message", ""),
                                     "api_rounds": self.monitor_state.get("api_rounds", 0),
                                     "report": {key: report.get(key) for key in REPORT_FIELDS} if report else None}},
            "decision": {"status": self.decision_state["status"], "message": self.decision_state.get("message", ""),
                         "proposal": deepcopy(self.decision_state.get("proposal")),
                         "current": current, "stale_reason": self.decision_state.get("stale_reason"),
                         "stale_awaiting": self.decision_state.get("stale_awaiting", False),
                         "operator_choice": self.decision_state.get("operator_choice"),
                         "autonomy": deepcopy(self.decision_state.get("autonomy")),
                         "approval_request": deepcopy(self.decision_state.get("approval_request")),
                         "effect": self.proposal_effect(),
                         "api_rounds": self.decision_state.get("api_rounds", 0)},
            "execution": {"status": self.executor_state["status"], "message": self.executor_state.get("message", ""),
                          "authorized_by": self.executor_state.get("authorized_by"),
                          "result": deepcopy(self.executor_state.get("result"))},
            "restore": deepcopy(self.rollback_state),
            "autonomy": self.autonomy_view(),
            "store": self.store.status(),
            "log": deepcopy(log), "log_next": watch.log_seq,
        }, headers=NO_STORE)

    def flagged(self) -> list[dict[str, Any]]:
        """The flagged events still waiting for an analysis, as the map highlights them."""
        rows = []
        for item in self.watch.pending[-20:]:
            event = item.get("event")
            if event is None:
                continue
            detail = event.get("detail") or {}
            rows.append({"event_id": event.get("event_id"), "rule": item.get("rule"),
                         "host": event.get("workstation_id") if event.get("source_asset") == "gateway"
                         else detail.get("host") or event.get("source_asset"),
                         "destination": detail.get("destination")})
        return rows

    def proposal_effect(self) -> dict[str, Any] | None:
        """What approving the waiting proposal would change, from the same pure simulation Decision
        compared (`simulate_response`), on the proposal's own capture. It changes nothing."""
        proposal, evidence = self.decision_state.get("proposal"), self.warehouse_proposal_evidence
        if not proposal or evidence is None or proposal.get("mode") != "warehouse":
            return None
        key = (proposal.get("proposal_id"), id(evidence))
        if self._effect is not None and self._effect[0] == key:
            return deepcopy(self._effect[1])
        try:
            flows = warehouse_impact.suspicious_flows(evidence.data["events"],
                                                      warehouse_decision.reviewed_baseline(evidence.references))
            predicted = warehouse_impact.simulate_response(proposal["action"], {
                "controls": evidence.controls,
                "order_service_available": evidence.health["order_service"]["available"]}, flows=flows)
            effect = ({"action": proposal["action"], "controls_before": predicted["controls_before"],
                       "controls_after": predicted["controls_after"], "flows": predicted.get("flows", []),
                       "mission_requirement_met": predicted["mission_requirement_met"]}
                      if predicted.get("status") == "ok" else None)
        except (KeyError, TypeError, ValueError, AttributeError):
            effect = None
        self._effect = (key, effect)
        return deepcopy(effect)

    async def incidents_list(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        return JSONResponse({"incidents": self.incidents.list(50),
                             "open": (self.incidents.current or {}).get("incident_id")}, headers=NO_STORE)

    async def incident_detail(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        incident = self.incidents.get(request.path_params.get("incident_id", ""))
        if incident is None:
            return JSONResponse({"error": "Unknown incident."}, status_code=404)
        return JSONResponse(incident, headers=NO_STORE)

    async def audit(self, request: Request) -> Any:
        """The newest audit entries, newest first: all, or one proposal's, or one incident's."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        proposal, incident = request.query_params.get("proposal"), request.query_params.get("incident")
        if ((proposal is not None and not ID.fullmatch(proposal))
                or (incident is not None and not ID.fullmatch(incident))):
            return JSONResponse({"error": "proposal and incident must be record IDs."}, status_code=400)
        try:
            entries = deps.RuntimeJournal().tail("audit", AUDIT_LIMIT)
        except (OSError, ValueError, AttributeError):
            return JSONResponse({"entries": [], "available": False}, headers=NO_STORE)
        if incident is not None:
            record = self.incidents.get(incident)
            if record is None:
                return JSONResponse({"error": "Unknown incident."}, status_code=404)
            audits, proposals = set(record["refs"].get("audits") or []), set(record["refs"].get("proposals") or [])
            entries = [e for e in entries if e.get("audit_id") in audits or e.get("subject_id") in proposals]
        if proposal is not None:
            entries = [e for e in entries if e.get("subject_id") == proposal]
        return JSONResponse({"entries": entries, "available": True}, headers=NO_STORE)

    async def model_use(self, request: Request) -> Any:
        """Model calls: the current analysis's own budget, the watch's hourly ledger, and what bounded
        autonomy did."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        watch, now = self.watch, self.watch.clock()
        budget = self.app.state.analysis_budget
        used = watch.budget.used(now)  # also drops calls older than the window
        return JSONResponse({
            "hourly": {"used": used, "limit": watch.budget.limit,
                       "window_minutes": int(watch.budget.window.total_seconds() // 60),
                       "per_analysis": warehouse_watch.RESERVE,
                       "entries": [{"at": at.isoformat(), "calls": calls} for at, calls in watch.budget.entries]},
            "analysis": {"usage": budget.view() if budget is not None else None,
                         "monitor_rounds": self.monitor_state.get("api_rounds", 0),
                         "decision_rounds": self.decision_state.get("api_rounds", 0),
                         "model": self.decision_state.get("model") or self.monitor_state.get("model")},
            "autonomy": {**self.autonomy_view(),
                         "ledger": self.store.autonomy_since(now - timedelta(days=1))[-100:]},
        }, headers=NO_STORE)

    async def evidence(self, request: Request) -> Any:
        """The run's events from the watch's latest scan, each with the rule it matched and its citations."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        scan = self.watch.last_scan or {}
        events = list(self.watch.last_events)[-EVIDENCE_LIMIT:]
        report = self.monitor_state.get("report") or {}
        proposal = self.decision_state.get("proposal") or {}
        cited = {"report": set(report.get("event_ids") or []), "proposal": set(proposal.get("event_ids") or [])}
        rows = []
        view = warehouse_watch.BaselineView(self.watch.baseline())
        for event in events:
            # Events written while the agent's own control or probes ran were never scanned: no rule.
            match = None if event["event_id"] in self.watch.skipped else warehouse_watch.classify(event, view)
            rows.append({**deepcopy(event),
                         "rule": match[0] if match else None, "flag": match[1] if match else None,
                         "summary": match[2] if match else None,
                         "agent_run": event["event_id"] in self.watch.skipped,
                         "cited_by": [name for name, ids in cited.items() if event["event_id"] in ids]})
        return JSONResponse({"run_id": scan.get("run_id"), "sequence": scan.get("sequence"),
                             "complete": scan.get("complete"), "scanned_at": scan.get("time"),
                             "report_id": report.get("report_id"), "proposal_id": proposal.get("proposal_id"),
                             "events": rows}, headers=NO_STORE)
