"""The dashboard's read APIs (M1g): one overview snapshot, the incidents, and the run's evidence.

`GET /api/overview` replaces the page's per-stage polls with one read. It is cheap: it reads the
watch's latest scan instead of the system, and checks whether the waiting proposal is still current
at most once per scan, so a page polling every second costs one full system read per scan, not one per
poll. Approval always rechecks the proposal against a fresh read, whatever the overview said.
"""

from __future__ import annotations

import asyncio
import json
import secrets

import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from product import policy_draft, techniques
from product.integration import served_system
from webapp import deps, permanence
from webapp.state import Stage

NO_STORE = {"Cache-Control": "no-store"}
ID = re.compile(r"[A-Z]{3}-[A-Z0-9]{4,24}")  # DEC-, RBK-, RPR-, INC- and AUD- record IDs
AUDIT_LIMIT = 100      # audit entries `/api/audit` reads
LOG_DEFAULT = 200      # log lines in an overview without log_after
EVIDENCE_LIMIT = 1024  # a run's retained events, at most
REPORT_FIELDS = ("report_id", "created_at", "run_id", "risk_level", "confidence", "assessment", "observations",
                 "hypotheses", "missing_evidence", "event_ids", "reference_ids", "anomaly_ids", "response_review",
                 "limitations", "window_start", "window_end", "event_sequence", "model", "techniques",
                 "techniques_seen", "facts", "explanations")


STEPS_SHOWN = 60  # DASH-2: the newest steps the overview carries

class Overview(Stage):
    """`/api/overview`, `/api/incidents`, `/api/incidents/{id}` and `/api/evidence`."""

    _currency: tuple[tuple[str, str | None], bool] | None = None
    _effect: tuple[tuple[Any, int], dict[str, Any] | None] | None = None

    def mark_stale(self, proposal: dict[str, Any]) -> None:
        """The waiting proposal no longer applies: its time ran out, or the system changed under it."""
        if self.response_state["proposal"] is proposal and self.response_state["status"] == "completed":
            why = self.stale_reason(proposal)
            if proposal.get("approval_required") and self.response_state.get("operator_choice") is None:
                # Its record said that it still waited until a restart (found live, section X).
                self.note_request(proposal, "expired", reason="it waited past its proposal's lifetime"
                                  if why == "expired" else "the system changed before it was answered")
            self.response_state.update({"status": "stale_evidence",
                                        "proposal": None, "stale_reason": why,
                                        # Whether the operator still owed it an answer; a lapsed monitoring
                                        # recommendation needs no notice.
                                        "stale_awaiting": bool(proposal.get("approval_required")),
                                        "message": "This proposal expired or the system changed under it, so it no "
                                                   "longer applies."})

    async def proposal_currency(self) -> bool | None:
        """Whether the waiting proposal is still current, checked at most once per watch scan."""
        proposal = self.response_state.get("proposal")
        if self.response_state["status"] != "completed" or proposal is None:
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
        self.watch.seen()  # a dashboard is open: an operator can see what Bounded Response does
        task = self.app.state.watch_task
        if self.watch_loop and (task is None or task.done()):
            self.start_watch_loop()
        current = await self.proposal_currency()
        snap = self.watch_stages()
        watch, now = self.watch, self.watch.clock()
        report = self.investigation_state.get("report") or None
        budget = self.app.state.analysis_budget
        log = [entry for entry in watch.log if log_after is None or entry["seq"] > log_after]
        if log_after is None:
            log = log[-LOG_DEFAULT:]
        described, autonomy_now, records = (self.connector.describe(watch.last_scan, watch.problem),
                                            self.autonomy_view(), self.records_view())
        return JSONResponse({
            "server_time": now.isoformat(),
            "paused": getattr(self, "paused", False),
            "stage": self.loop_stage(),
            "system": {"status": watch.status, "message": watch.message, "problem": watch.problem,
                       "last_scan": deepcopy(watch.last_scan),
                       "components": deepcopy((watch.components or {}).get("components")),
                       "traffic": deepcopy((watch.components or {}).get("traffic")),
                       "business_per_minute": watch.rate_per_minute(), "flagged": self.flagged()},
            "connector": described,
            "readiness": self.readiness_view(described, autonomy_now, records),  # USE-2
            "served_system": served_system(self.connector).split("/")[-1],  # D71: the name the commands take
            "activity": watch.activity(snap),
            "watch": {"enabled": watch.enabled, "interval_seconds": watch.scan_seconds,
                      "undo_quiet_seconds": int(watch.undo_quiet.total_seconds()),
                      "window_minutes": watch.settings.window_minutes,
                      "pending_alerts": len(watch.pending), "analyze_headless": watch.settings.analyze_headless,
                      "retry": watch.retry_view(), "gave_up": deepcopy(watch.gave_up),
                      "observing": watch.observe_view()},  # OPT-5: watching closer, a wait, escalations
            "budgets": {"analysis": budget.view() if budget is not None else None,
                        "day": watch.day_budget.view()},  # FINAL-02: the system's model budget for the UTC day
            "incident": self.incidents.view_current(),
            "timing": self.incidents.latest_timing(),
            "steps": self.steps_view(),
            "analysis": {"running": self.analysis_running(), "beside": self.side_view(),
                         "investigation": {"status": self.investigation_state["status"],
                                     "message": self.investigation_state.get("message", ""),
                                     "api_rounds": self.investigation_state.get("api_rounds", 0),
                                     "report": {key: report.get(key) for key in REPORT_FIELDS} if report else None}},
            "response": {"status": self.response_state["status"], "message": self.response_state.get("message", ""),
                         "proposal": deepcopy(self.response_state.get("proposal")),
                         "current": current, "stale_reason": self.response_state.get("stale_reason"),
                         "stale_awaiting": self.response_state.get("stale_awaiting", False),
                         "operator_choice": self.response_state.get("operator_choice"),
                         "deciding": self.deciding_for(self.response_state.get("proposal")),
                         "autonomy": deepcopy(self.response_state.get("autonomy")),
                         "approval_request": deepcopy(self.response_state.get("approval_request")),
                         "effect": self.proposal_effect(),
                         "past": self.past_lines(self.response_state.get("proposal")),
                         "joined": self.joined_view(self.response_state.get("proposal")),  # FIX-13
                         "api_rounds": self.response_state.get("api_rounds", 0)},
            "execution": {"status": self.executor_state["status"], "message": self.executor_state.get("message", ""),
                          "authorized_by": self.executor_state.get("authorized_by"),
                          "result": deepcopy(self.executor_state.get("result"))},
            "restore": deepcopy(self.rollback_state), "inbox": {**self.inbox_view(), "plan": self.plan_view()},
            "autonomy": autonomy_now,
            "detection": self.detection_view(),
            "map": self.map_model(),
            "permanent_actions": permanence.permanent_actions(self.connector.catalog),  # DASH-12
            "flowmap": self.flowmap_view(),
            "operations": self.operations_view(),
            "history": self.history_view(),
            "expected": self.expected_view(),  # USE-5: marks and the baseline additions they suggest
            "notify": self.notifier.view(),  # FINAL-03: the channels, never a secret
            "store": {**self.store.status(), "records": records, "usage": self.usage_view()},
            "log": deepcopy(log), "log_next": watch.log_seq,
        }, headers=NO_STORE)

    def readiness_facts(self, described: dict[str, Any], autonomy_now: dict[str, Any],
                        records: dict[str, Any]) -> dict[str, Any]:
        """USE-2: what this instance knows of why it may not watch, analyze or act (product/readiness.py reads it)."""
        watch, now = self.watch, self.watch.clock()
        used = watch.ledger.used(now)
        frees = (watch.ledger.entries[0][0] + watch.ledger.window).isoformat() if watch.ledger.entries else None
        facts: dict[str, Any] = {
            "disabled": bool(getattr(self, "paused", False)), "watch_on": watch.enabled is not False,
            "problem": watch.problem, "model": deps.model_configured(),
            "unhealthy": not watch.problem and (watch.last_scan or {}).get("healthy") is False,
            "calls_used": used, "calls_cap": watch.settings.model_calls_per_hour, "calls_free_at": frees,
            "day_budget": watch.day_budget.view(),  # FINAL-02
            "mode": autonomy_now.get("mode"), "write_block": autonomy_now.get("write_block"),
            "chain_broken": list(records.get("broken") or []), "standing": autonomy_now.get("standing")}
        for key in ("pin_problem", "shipped", "control_token"):
            if key in described:
                facts[key] = described[key]
        if autonomy_now.get("eligible_actions"):
            facts.update(automatic_used=autonomy_now.get("used"), automatic_limit=autonomy_now.get("limit"),
                         automatic_frees_at=autonomy_now.get("budget_frees_at"))
        if described.get("actions") == 0:
            facts["no_actions"] = True
        return facts

    def readiness_view(self, described: dict[str, Any], autonomy_now: dict[str, Any],
                       records: dict[str, Any]) -> dict[str, Any]:
        """USE-2: what keeps this instance from watching, analyzing or acting, each with the one command that fixes it."""
        import os
        from product import paths, readiness
        system = served_system(self.connector).split("/")[-1]
        found = readiness.blockers(self.readiness_facts(described, autonomy_now, records), system,
                                   start=os.environ.get(paths.START_ENV) or None)
        return {"blockers": [item.view() for item in found], "summary": readiness.summary(found)}

    def records_view(self) -> dict[str, Any]:
        """H4 (T50): whether the journals and the decision history are the ones their chains record; checked at
        most once a minute, since a journal is read whole."""
        import time as clock
        cached = getattr(self, "_records_checked", None)
        if cached is not None and clock.monotonic() - cached[0] < 60:
            return cached[1]
        journal = deps.RuntimeJournal()
        verdicts = {"audit": journal.verify("audit").view(), "reports": journal.verify("reports").view(),
                    "decision history": self.store.history_check()}
        view = {"verdicts": verdicts,
                "broken": [f"{name} ({verdict['where'] or 'see bounded-agent check'})"
                           for name, verdict in verdicts.items() if verdict["status"] == "broken"]}
        self._records_checked = (clock.monotonic(), view)
        return view

    def usage_view(self) -> dict[str, Any]:
        """RUN-1: each part of the runtime folder's size, what the store keeps and the limits; at most every 30 s."""
        import time as clock
        from product import storage
        cached = getattr(self, "_usage_checked", None)
        if cached is not None and clock.monotonic() - cached[0] < 30:
            return cached[1]
        found = storage.usage(deps.RuntimeJournal().directory, self.store.limits)
        view = {**found, "line": storage.usage_line(found), "rows": self.store.counts()}
        self._usage_checked = (clock.monotonic(), view)
        return view

    def loop_stage(self) -> str:
        """Q25 (D41): where Bounded Response is in its loop now, from its state."""
        if getattr(self, "paused", False):
            return "paused"
        if self.executor_state["status"] == "running" or self.rollback_state["status"] == "running":
            return "acting"
        if getattr(self, "following", None) is not None:
            return "following_up"
        if self.investigation_state["status"] == "running":
            return "investigating"
        if self.response_state["status"] == "running" or self.analysis_running():
            return "responding" if self.investigation_state["status"] == "completed" else "investigating"
        if self.mapping_running():
            return "mapping"
        waiting = (self.response_state["status"] == "completed" and self.response_state.get("operator_choice") is None
                   and (self.response_state.get("proposal") or {}).get("approval_required")
                   and (self.response_state.get("proposal") or {}).get("action") != self.connector.catalog.MONITORING)
        if waiting or self.inbox or self.rollback_state["status"] == "proposed":
            return "waiting"
        return "watching"

    def map_model(self) -> dict[str, Any] | None:
        """The connector's map (N9): its topology, its state now, and its state after approving the
        waiting proposal, from the same simulation Response compared. It changes nothing."""
        watch, response = self.watch, self.response_state
        waiting = response["status"] == "completed" and response.get("operator_choice") is None
        try:
            view = self.connector.map_view(
                scan=watch.last_scan, components=(watch.components or {}).get("components"),
                flagged=self.flagged(), proposal=response.get("proposal"),
                effect=self.proposal_effect() if waiting else None, business_per_minute=watch.rate_per_minute())
            return {"topology": self.connector.topology(), **view}
        except (KeyError, TypeError, ValueError, AttributeError):
            return None

    def flagged(self) -> list[dict[str, Any]]:
        """The flagged events waiting for an analysis or covered by the running one, as the map
        highlights them (the connector says which host and destination each touches)."""
        return self.connector.flagged_rows((self.watch.analyzed + self.watch.pending)[-20:])

    def proposal_effect(self) -> dict[str, Any] | None:
        """What approving the waiting proposal would change, from the same pure simulation Response
        compared, on the proposal's own capture (the connector's `proposal_effect`). It changes nothing."""
        proposal, evidence = self.response_state.get("proposal"), self.proposal_evidence
        if not proposal or evidence is None or proposal.get("mode") != self.connector.id:
            return None
        key = (proposal.get("proposal_id"), id(evidence))
        if self._effect is not None and self._effect[0] == key:
            return deepcopy(self._effect[1])
        try:
            effect = self.connector.proposal_effect(proposal, evidence)
        except (KeyError, TypeError, ValueError, AttributeError):
            effect = None
        self._effect = (key, effect)
        return deepcopy(effect)

    def steps_view(self) -> dict[str, Any] | None:
        """DASH-2 (D70): the steps of the incident at hand (the running analysis's, else the open one, else the
        newest), the newest STEPS_SHOWN of them; a page or a terminal shows them as text."""
        at_hand = (getattr(self, "analysis_incident", None) if self.analysis_running() else None) \
            or self.incidents.current_id() or next((item["incident_id"] for item in self.incidents.list(1)), None)
        if at_hand is None:
            return None
        return {"incident_id": at_hand, "items": self.incidents.steps(at_hand, STEPS_SHOWN)}

    def policy_view(self) -> dict[str, Any]:
        """DASH-8: the pinned policy's editable values, the code's choices, the draft beside it and what it changes."""
        evidence_refs = self.connector.references()
        pinned = self.connector.pinned_policy(evidence_refs)
        where = getattr(self.connector, "policy_draft_path", lambda: None)()
        if pinned is None:
            return {"available": False, "why": "The system's policy isn't pinned: bounded-agent review pins it first."}
        drafted = None
        if where is not None and Path(where).is_file():
            try:
                drafted = json.loads(Path(where).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                drafted = None
        return {"available": where is not None, "editable": policy_draft.editable(pinned, self.connector.catalog),
                "why": None if where is not None else "This system's policy ships with Bounded Response: it changes "
                                                      "only by a reviewed pull request.",
                "draft": policy_draft.editable(drafted, self.connector.catalog) if drafted else None,
                "difference": policy_draft.difference(pinned, drafted) if drafted else []}

    async def policy_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            return JSONResponse(self.policy_view(), headers=NO_STORE)
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            return JSONResponse({"available": False, "why": "The policy couldn't be read."}, headers=NO_STORE)

    async def policy_draft(self, request: Request) -> Any:
        """DASH-8: the editor's changes, checked against the code's limits, written as a draft beside the pinned policy.
        Nothing is pinned here: only `bounded-agent review <system>` pins it."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await self.read_body(request, 16384)
            if type(data) is not dict or set(data) != {"changes"}:
                raise ValueError("Send {\"changes\": {...}}.")
            pinned = self.connector.pinned_policy(self.connector.references())
            where = getattr(self.connector, "policy_draft_path", lambda: None)()
            if pinned is None or where is None:
                raise ValueError("This system's policy can't be drafted here.")
            drafted = policy_draft.apply(pinned, data["changes"], self.connector.catalog)
        except (ValueError, TypeError, UnicodeError) as error:
            return JSONResponse({"error": str(error)[:300] or "Invalid changes."}, status_code=400)
        Path(where).write_text(json.dumps(drafted, indent=2) + "\n", encoding="utf-8", newline="\n")
        deps.RuntimeJournal().append("audit", {
            "audit_id": "AUD-" + secrets.token_hex(6).upper(), "created_at": datetime.now(timezone.utc).isoformat(),
            "event_type": "policy_drafted", "subject_id": self.connector.policy_id,
            "details": "; ".join(policy_draft.difference(pinned, drafted))[:400]})
        return JSONResponse({**self.policy_view(), "message": "Saved as a draft: only bounded-agent review pins it."},
                            headers=NO_STORE)

    async def system_check(self, request: Request) -> Any:
        """D71 (DASH-6a): the system check `check <system>` makes of the connected system, read-only: the connector's
        live checks, each with its status, its detail and how to fix it. Never a secret."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        check = getattr(self.connector, "system_check", None)
        if check is None:
            return JSONResponse({"checks": [], "error": "This system's connector has no system check of its own: "
                                                         "bounded-agent check runs the setup's."}, headers=NO_STORE)
        try:
            found = await asyncio.to_thread(check)
        except Exception:  # noqa: BLE001 - the page says so, never the exception's text
            return JSONResponse({"checks": [], "error": "The system check couldn't run."}, headers=NO_STORE)
        return JSONResponse({"checks": [{"status": item.status, "name": item.name, "detail": item.detail, "fix": item.fix}
                                        for item in found]}, headers=NO_STORE)

    async def incidents_list(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        found = self.incidents.list(50)
        # DASH-12: each incident with its decisions and what came of them, so one History shows both
        records = self.store.decisions() or []
        now = datetime.now(timezone.utc)
        rows: dict[str, list[dict[str, Any]]] = {}
        for item in records:
            if item.get("incident_id"):
                rows.setdefault(item["incident_id"], []).append(self.history_row(item, now))
        return JSONResponse({"incidents": [{**incident, "decisions": rows.get(incident["incident_id"], [])[:6],
                                            "permanent": permanence.applied(self.connector.catalog, incident)}
                                           for incident in found],
                             "open": (self.incidents.current or {}).get("incident_id"),
                             "beside": sorted(self.incidents.side)}, headers=NO_STORE)

    async def incident_detail(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        incident = self.incidents.get(request.path_params.get("incident_id", ""))
        if incident is None:
            return JSONResponse({"error": "Unknown incident."}, status_code=404)
        now = datetime.now(timezone.utc)  # DASH-12: its decisions and what came of them
        decisions = [self.history_row(item, now) for item in self.store.decisions() or []
                     if item.get("incident_id") == incident["incident_id"]]
        return JSONResponse({**incident, "decisions": decisions,
                             "permanent": permanence.applied(self.connector.catalog, incident)},
                            headers=NO_STORE)

    def incident_report(self, incident_id: str) -> dict[str, Any] | None:
        """USE-3: the incident's report (product/report.py), from Bounded Response's own records; None if unknown."""
        from product import report
        incident = self.incidents.get(incident_id)
        if incident is None:
            return None
        decisions = [item for item in self.store.decisions() or [] if item.get("incident_id") == incident["incident_id"]]
        try:
            kept = deps.RuntimeJournal().tail("reports", 100)  # the most a journal read returns
        except (OSError, ValueError):
            kept = []
        wanted = set((incident.get("refs") or {}).get("reports") or [])
        return report.build(incident, decisions, system=served_system(self.connector).split("/")[-1],
                            now=datetime.now(timezone.utc), reports=[item for item in kept if item.get("report_id") in wanted],
                            reviewed_map=self.reviewed_map(), candidates=self.rollback_state.get("candidates") or [])

    async def incident_report_route(self, request: Request) -> Any:
        """USE-3: `GET /api/incidents/{id}/report?format=md|json` as a download; `report <system>` reads the same."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        from product import report
        wanted = request.query_params.get("format", "md")
        if wanted not in {"md", "json"}:
            return JSONResponse({"error": "format is md or json."}, status_code=400)
        found = self.incident_report(request.path_params.get("incident_id", ""))
        if found is None:
            return JSONResponse({"error": "Unknown incident."}, status_code=404)
        if not self.standing().synthetic:  # REAL-1c (D78): a report of a real system's evidence goes out redacted
            from product import redact
            found = redact.deep(found)
        name = f"{found['system']}-{found['incident']['incident_id']}-report.{wanted}"
        body, media = ((report.as_json(found), "application/json") if wanted == "json"
                       else (report.markdown(found), "text/markdown; charset=utf-8"))
        return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                         "Cache-Control": "no-store"})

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
        """Model calls: the current analysis's own budget, the calls of the last hour with the hourly cap at
        which the watch starts no analysis (`[watch] model_calls_per_hour`, D64), today's against the system's
        budget for the day (FINAL-02), and what bounded autonomy did."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        watch, now = self.watch, self.watch.clock()
        budget = self.app.state.analysis_budget
        used = watch.ledger.used(now)  # also drops calls older than the window
        return JSONResponse({
            "today": watch.day_budget.view(),
            "last_hour": {"used": used, "window_minutes": int(watch.ledger.window.total_seconds() // 60),
                          "cap": watch.settings.model_calls_per_hour,
                          "entries": [{"at": at.isoformat(), "calls": calls} for at, calls in watch.ledger.entries]},
            "analysis": {"usage": budget.view() if budget is not None else None,
                         "investigation_rounds": self.investigation_state.get("api_rounds", 0),
                         "response_rounds": self.response_state.get("api_rounds", 0),
                         "model": self.response_state.get("model") or self.investigation_state.get("model")},
            "autonomy": {**self.autonomy_view(),
                         "ledger": self.store.autonomy_since(now - timedelta(days=1))[-100:]},
        }, headers=NO_STORE)

    async def evidence(self, request: Request) -> Any:
        """The run's events from the watch's latest scan, each with the rule it matched and its citations,
        and the run's anomalies in the system's counters (N5c), with theirs."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        scan = self.watch.last_scan or {}
        events = list(self.watch.last_events)[-EVIDENCE_LIMIT:]
        report = self.investigation_state.get("report") or {}
        proposal = self.response_state.get("proposal") or {}
        cited = {"report": set(report.get("event_ids") or []), "proposal": set(proposal.get("event_ids") or [])}
        cited_anomalies = {"report": set(report.get("anomaly_ids") or []),
                           "proposal": set(proposal.get("anomaly_ids") or [])}
        rows = []
        record = self.watch.baseline()
        view = self.connector.baseline_view(record)
        tags = techniques.tag_map(self.connector, record)
        for event in events:
            # Events written while Bounded Response's own control or probes ran were never scanned: no rule.
            match = None if event["event_id"] in self.watch.skipped else self.connector.classify(event, view)
            rows.append({**deepcopy(event),
                         "rule": match[0] if match else None, "flag": match[1] if match else None,
                         "summary": match[2] if match else None,
                         # T2 (D50): what the match is consistent with; evidence, never proof.
                         "techniques": techniques.rule_tags(tags, match[0]) if match and match[1] == "alert" else [],
                         "agent_run": event["event_id"] in self.watch.skipped,
                         "cited_by": [name for name, ids in cited.items() if event["event_id"] in ids]})
        return JSONResponse({"run_id": scan.get("run_id"), "sequence": scan.get("sequence"),
                             "complete": scan.get("complete"), "scanned_at": scan.get("time"),
                             "report_id": report.get("report_id"), "proposal_id": proposal.get("proposal_id"),
                             "events": rows,
                             "anomalies": [{**anomaly, "cited_by": [name for name, ids in cited_anomalies.items()
                                                                    if anomaly["anomaly_id"] in ids]}
                                           for anomaly in self.watch.detector.evidence(scan.get("run_id") or "")]},
                            headers=NO_STORE)
