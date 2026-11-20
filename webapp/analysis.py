"""The analysis: capture the connected system's evidence, run Monitor and then Decision, request approval.

One analysis makes one attempt per stage within decision 0002's model budget. A proposal only
waits for the operator; nothing here changes the system. Everything about the system comes from
the connector (`self.connector`).
"""

from __future__ import annotations

import asyncio
import json
import secrets
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from mcp import Client
from starlette.requests import Request
from starlette.responses import JSONResponse

from product import autonomy, decision, flowgraph, flowmap, monitor
from product import watch as watch_loop
from product.approvals import approvals
from webapp import deps


class Analysis:
    """Monitor and Decision over a capture; the routes `/api/monitor`, `/api/decision` and the start."""

    def reviewed_map(self) -> dict[str, Any] | None:
        """The system's pinned map (S3), or None: a draft or an unpinned map never counts."""
        try:
            found = self.connector.pinned_map()
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            return None
        return found.get("map") if found.get("status") == "pinned" else None

    def capture_graph(self, evidence: Any) -> dict[str, Any] | None:
        """S1: a capture's flow graph (the whole run's events), with the watch's latest counters and
        container reads; None when the connector can't give it."""
        try:
            return flowgraph.from_capture(self.connector, evidence, self.watch.last_metrics, self.watch.last_runtime)
        except (ValueError, KeyError, TypeError, AttributeError):
            return None

    def flow_review(self, evidence: Any):
        """S4: what Decision's comparison is reviewed against: the capture's graph and the pinned map."""
        graph, reviewed = self.capture_graph(evidence), self.reviewed_map()
        return lambda comparison: flowmap.review(comparison, graph, reviewed)

    async def proposal_is_current(self) -> bool:
        proposal = self.decision_state["proposal"]
        report = self.monitor_state["report"]
        mode = self.connector.id
        if (proposal is None or report is None or self.monitor_state["status"] != "completed"
                or self.monitor_state.get("mode") != mode or report.get("mode") != mode
                or proposal.get("mode") != mode):
            return False
        try:
            # The connector checks the bindings, the capture and a fresh read of the system.
            current = await self.connector.proposal_current(proposal, report, self.proposal_evidence)
            return (current is True
                    # Reads yield to other requests: do not accept a replaced handoff/proposal.
                    and self.decision_state["proposal"] is proposal
                    and self.monitor_state["report"] is report and self.monitor_state["status"] == "completed"
                    and self.monitor_state.get("mode") == mode
                    and datetime.now(timezone.utc) < datetime.fromisoformat(proposal["expires_at"]))
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            return False

    def stale_reason(self, proposal: dict[str, Any] | None) -> str:
        """Why a proposal stopped being current: its time ran out, or the evidence under it changed."""
        try:
            expired = datetime.now(timezone.utc) >= datetime.fromisoformat(proposal["expires_at"])
        except (KeyError, TypeError, ValueError):
            expired = False
        return "expired" if expired else "evidence_changed"

    async def monitor_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        budget = self.app.state.analysis_budget
        return JSONResponse({**deepcopy(self.monitor_state), "analysis_running": self.analysis_running(),
                             "usage": budget.view() if budget is not None else None},
                            headers={"Cache-Control": "no-store"})

    async def run_monitor_worker(self, run_id: str, minutes: int, evidence) -> None:
        def on_progress(entry: dict[str, Any]) -> None:
            self.monitor_state["trace"].append(entry)
            if entry.get("stage") == "model_request":
                self.monitor_state["api_rounds"] = entry["round"]
                self.monitor_state["message"] = f"Model round {entry['round']} is assessing evidence."
            elif entry.get("stage") == "tool_result" and entry.get("selected_by") == "model":
                self.monitor_state["model_tool_calls"] += 1
                self.monitor_state["message"] = f"Model selected {entry['tool']}."

        try:
            async with Client(self.mcp) as mcp_client:
                # The evidence is read through the connector's capture-bound MCP tools (P2.3b).
                evidence_client = self.connector.evidence_client(mcp_client, evidence)
                result = await deps.run_live_monitor(evidence_client, run_id, minutes, on_progress)
            if result["status"] == "completed":
                if not await evidence.is_current():
                    result = {**result, "status": "stale_run", "report": None,
                              "message": "Evidence changed during monitoring. Rerun Monitor."}
                else:
                    deps.RuntimeJournal().append("reports", result["report"])
            self.monitor_state.update({key: result[key] for key in ("status", "message", "report",
                                                        "trace", "api_rounds", "model_tool_calls", "model")})
            self.monitor_state["retryable"] = result.get("retryable", False)
        except ValueError as error:
            self.monitor_state.update({"status": "unavailable", "message": str(error), "report": None,
                                       "retryable": False})
        except Exception:
            self.monitor_state.update({"status": "unavailable",
                                       "retryable": False,
                                       "message": "The Monitor could not complete or save its report.", "report": None})

    def no_retry(self, state: dict[str, Any]) -> None:
        """An analysis makes one attempt per stage; a transient failure says how to try again."""
        if state.get("retryable"):
            state["message"] = f"{state['message']} No proposal."

    async def run_analysis_worker(self, run_id: str, minutes: int, evidence) -> None:
        """Monitor, then Decision, once each, within the run's model budget (decision 0002).

        A stage that fails is not retried: every retry would spend model calls. When Monitor sets
        decision_review false, Decision records continued monitoring without a model call.
        """
        self.monitor_state.update({"status": "running", "trace": [], "api_rounds": 0, "model_tool_calls": 0,
                                   "message": "Monitor is reading evidence."})
        await self.run_monitor_worker(run_id, minutes, evidence)
        self.note_monitor_outcome()
        if self.monitor_state["status"] != "completed" or self.monitor_state["report"] is None:
            self.no_retry(self.monitor_state)
            self.decision_state["message"] = "Analysis stopped at Monitor. See its status."
            return
        try:
            response = await self.begin_decision()
            if response.status_code == 202:
                await self.app.state.decision_task
            elif self.decision_state["status"] == "idle":
                self.decision_state.update({"status": "unavailable", "message": json.loads(response.body)["error"]})
        except Exception:
            self.decision_state.update({"status": "unavailable", "proposal": None,
                                        "message": "Analysis could not start Decision. Analyze the current run again."})
            return
        self.no_retry(self.decision_state)
        self.note_decision_outcome()
        # Bounded autonomy (D11) acts only here, inside an analysis; otherwise the operator decides.
        if await self.try_autonomy():
            return
        await self.request_approval()

    def note_monitor_outcome(self) -> None:
        """Add Monitor's outcome to the open incident."""
        report = self.monitor_state.get("report")
        if self.monitor_state["status"] == "completed" and report:
            self.incident("assessed", f"Monitor assessed the activity as {report['risk_level']} "
                                      f"({report['confidence']} confidence): {report['assessment']}",
                          stage="assessed", run_id=report["run_id"],
                          refs={"reports": [report["report_id"]], "events": report["event_ids"]})
        else:
            self.incident("monitor_stopped", f"Monitor stopped ({self.monitor_state['status']}): "
                                             f"{self.monitor_state.get('message', '')}")

    def note_decision_outcome(self) -> None:
        """Add Decision's outcome to the open incident; continued monitoring closes it."""
        proposal = self.decision_state.get("proposal")
        if self.decision_state["status"] != "completed" or not proposal:
            self.incident("decision_stopped", f"Decision stopped ({self.decision_state['status']}): "
                                              f"{self.decision_state.get('message', '')}")
            return
        refs = {"proposals": [proposal["proposal_id"]], "events": proposal["event_ids"]}
        if proposal["action"] == self.connector.catalog.MONITOR:
            self.incident("proposed", f"Decision {proposal['proposal_id']}: continue monitoring; no control "
                                      "changes", stage="proposed", refs=refs, action=proposal["action"])
            self.close_incident("monitoring", "the agent keeps monitoring; nothing needed a response")
            return
        self.incident("proposed", f"Decision {proposal['proposal_id']} proposes {proposal['action']} -> "
                                  f"{proposal['target']}", stage="proposed", refs=refs, action=proposal["action"])

    async def request_approval(self) -> None:
        """C6a: an approval-required proposal is put to the operator through MCP; in observe-only it
        stays a proposal on the record (D17)."""
        proposal = self.decision_state["proposal"]
        if (self.decision_state["status"] != "completed" or proposal is None
                or proposal.get("mode") != self.connector.id or proposal.get("approval_required") is not True):
            return
        if self.autonomy_mode == autonomy.OBSERVE:
            self.watch.note("agent", f"observe-only: {proposal['action']} is proposed for the record; "
                                     "nothing runs while the agent observes only")
            self.incident("observed_only", f"observe-only: {proposal['action']} is proposed for the record; "
                                           "no approval is requested", refs={"proposals": [proposal["proposal_id"]]})
            return
        try:
            async with Client(self.mcp) as mcp_client:
                response = await mcp_client.call_tool("request_operator_approval",
                                                      {"proposal_id": proposal["proposal_id"]})
            if response.is_error or type(response.structured_content) is not dict:
                raise ValueError
            result = response.structured_content
        except Exception:
            result = {"status": "unavailable", "proposal_id": proposal["proposal_id"],
                      "limitations": ["The approval request could not be recorded."]}
        if self.decision_state["proposal"] is proposal:
            self.decision_state["approval_request"] = result

    async def analysis_start(self, request: Request) -> Any:
        """Analyze now: Monitor, then Decision, on the operator's click. The watch logs it."""
        response = await self.start_monitor(request)
        task = getattr(self.app.state, "analysis_task", None)
        if (response.status_code == 202 and task is not None and not task.done()
                and self.monitor_state["status"] != "unavailable"):
            self.watch.manual_started()
            task.add_done_callback(lambda _task: self.watch.manual_finished(self.watch_stages()))
        return response

    async def start_monitor(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        if self.stage_start_lock.locked():
            return JSONResponse({"error": "An agent start is already active."}, status_code=409)
        async with self.stage_start_lock:
            return await self.prepare_monitor(request)

    def monitor_busy(self) -> JSONResponse | None:
        """Why Monitor can't start now, as the 409 to return, or None."""
        if self.analysis_running() or self.monitor_state["status"] == "running":
            return JSONResponse({"error": "A Monitor run is already active."}, status_code=409)
        if self.decision_state["status"] == "running":
            return JSONResponse({"error": "Wait for Decision to finish before rerunning Monitor."}, status_code=409)
        if self.executor_state["status"] == "running" or self.rollback_state["status"] == "running":
            return JSONResponse({"error": "Wait for Executor to finish before rerunning Monitor."}, status_code=409)
        return None

    async def prepare_monitor(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        busy = self.monitor_busy()
        if busy is not None:
            return busy
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 128:
                return JSONResponse({"error": "Request too large."}, status_code=413)
            body.extend(chunk)
        try:
            data = json.loads(body)
            if (type(data) is not dict or set(data) != {"minutes", "mode"} or data["mode"] != self.connector.id
                    or type(data["minutes"]) is not int or not 1 <= data["minutes"] <= 60):
                raise ValueError(f"Supply {self.connector.id} mode and a 1-60 minute window.")
            settings = deps.load_settings()
        except (ValueError, TypeError, UnicodeError) as error:
            return JSONResponse({"error": str(error) or "Invalid Monitor request."}, status_code=400)
        return await self.launch_monitor(data["minutes"], settings)

    async def launch_monitor(self, minutes: int, settings, *, auto: bool = False, decide: bool = True) -> Any:
        """Start the analysis (Monitor, then Decision) on validated input, under stage_start_lock.

        `decide=False` runs Monitor alone; only the test seam below asks for that.
        """
        mode = self.connector.id
        self.app.state.analysis_budget = None  # until this run has its own: a failed capture spends nothing
        self.clear_decision(f"{mode.capitalize()} investigation only.")
        self.monitor_state.update({"status": "running", "mode": mode, "report": None, "trace": [],
                                   "retryable": False,
                                   "message": f"Capturing {mode} evidence.", "api_rounds": 0,
                                   "model_tool_calls": 0, "model": settings.model})
        try:
            # The run's anomalies so far are frozen into this analysis's evidence (N5c); Decision's
            # capture gets the same ones, so both bind one digest.
            self.analysis_anomalies = self.watch.detector.evidence(self.watch.scanner.run_id or "")
            evidence = await self.connector.capture(minutes, anomalies=self.analysis_anomalies)
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.clear_decision(f"{mode.capitalize()} investigation only.")
            self.monitor_state.update({"status": "unavailable", "mode": mode, "report": None,
                                       "trace": [], "message": str(error), "api_rounds": 0,
                                       "model_tool_calls": 0, "model": settings.model})
            return JSONResponse(deepcopy(self.monitor_state), status_code=202)
        self.clear_decision("Decision runs after Monitor; any control needs your exact approval.")
        self.monitor_state.update({"status": "running", "mode": mode, "message": "Monitor is reading evidence.",
                                   "retryable": False,
                                   "trace": [], "report": None, "api_rounds": 0,
                                   "model_tool_calls": 0, "model": settings.model})
        # An analysis shares one model budget between Monitor and Decision (decision 0002, P2.4d); an
        # automatic one also gets a tight round cap per stage. The Decision task inherits both,
        # because tasks copy the context they start in.
        self.app.state.analysis_budget = monitor.RunBudget()
        budget_token = monitor.RUN_BUDGET.set(self.app.state.analysis_budget)
        cap_token = monitor.ROUND_CAP.set(watch_loop.AUTO_ROUNDS) if auto else None
        try:
            self.app.state.monitor_task = asyncio.create_task(
                self.run_analysis_worker(evidence.run_id, minutes, evidence) if decide else
                self.run_monitor_worker(evidence.run_id, minutes, evidence))
        finally:
            if cap_token is not None:
                monitor.ROUND_CAP.reset(cap_token)
            monitor.RUN_BUDGET.reset(budget_token)
        if decide:
            self.app.state.analysis_task = self.app.state.monitor_task
        return JSONResponse({**deepcopy(self.monitor_state), "analysis_running": self.analysis_running()},
                            status_code=202,
                            headers={"Cache-Control": "no-store"})

    async def decision_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        proposal = self.decision_state["proposal"]
        # The check reads the system, so a review or a choice can replace the proposal meanwhile: only
        # the proposal that was checked may be marked stale, never its successor (mark_stale checks).
        if self.decision_state["status"] == "completed" and not await self.proposal_is_current():
            self.mark_stale(proposal)
        return JSONResponse(deepcopy(self.decision_state), headers={"Cache-Control": "no-store"})

    async def run_decision_worker(self, report: dict[str, Any], digest: str, evidence) -> None:
        def on_progress(entry: dict[str, Any]) -> None:
            self.decision_state["trace"].append(entry)
            if entry.get("stage") == "model_request":
                self.decision_state["api_rounds"] = entry["round"]
                self.decision_state["message"] = f"Decision model round {entry['round']} is comparing actions."
            elif entry.get("stage") == "tool_result" and entry.get("selected_by") == "model":
                self.decision_state["model_tool_calls"] += 1
                self.decision_state["message"] = f"Decision model selected {entry['tool']}."

        try:
            review = decision.FLOW_REVIEW.set(self.flow_review(evidence))
            try:
                async with Client(self.mcp) as mcp_client:
                    evidence_client = self.connector.evidence_client(mcp_client, evidence)
                    result = await deps.run_live_decision(evidence_client, report, digest, on_progress)
            finally:
                decision.FLOW_REVIEW.reset(review)
            if result["status"] == "completed":
                catalog = evidence.references.catalog()
                stale = (not await evidence.is_current() or evidence.digest() != digest
                         or result["proposal"].get("mode") != self.connector.id
                         or result["proposal"].get("proposal_only") is not True)
                if (stale
                        or self.monitor_state["report"] is None
                        or self.monitor_state["report"]["report_id"] != report["report_id"]
                        or catalog.get("sha256") != result["proposal"]["policy_sha256"]):
                    result = {**result, "status": "stale_evidence", "proposal": None,
                              "message": "The replay or policy changed during Decision review."}
                else:
                    proposal = result["proposal"]
                    approvals.offer(proposal, deps.RuntimeJournal())
                    deps.RuntimeJournal().append("audit", {
                        "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "event_type": "decision_proposed", "subject_id": proposal["proposal_id"],
                        "details": f"{proposal['action']} target={proposal['target'] or 'none'} "
                                   f"report={report['report_id']}"
                                   + (" selected_by=application"
                                      if proposal.get("selected_by") == "application" else "")})
            self.decision_state.update({key: result[key] for key in (
                "status", "message", "proposal", "trace", "api_rounds", "model_tool_calls", "model")})
            self.decision_state["retryable"] = result.get("retryable", False)
        except Exception:
            self.decision_state.update({"status": "unavailable",
                                        "retryable": False,
                                        "message": "Decision could not complete or record its proposal.",
                                        "proposal": None})

    async def monitor_only(self, minutes: int = 5) -> Any:
        if self.stage_start_lock.locked():
            return JSONResponse({"error": "An agent start is already active."}, status_code=409)
        async with self.stage_start_lock:
            busy = self.monitor_busy()
            if busy is not None:
                return busy
            return await self.launch_monitor(minutes, deps.load_settings(), decide=False)

    async def decision_only(self) -> Any:
        if self.stage_start_lock.locked():
            return JSONResponse({"error": "An agent start is already active."}, status_code=409)
        async with self.stage_start_lock:
            if self.analysis_running():
                return JSONResponse({"error": "An analysis run is already active."}, status_code=409)
            return await self.begin_decision()

    async def begin_decision(self) -> Any:
        """Start Decision on the accepted Monitor report; the analysis worker calls this."""
        if (self.monitor_state["status"] == "running" or self.decision_state["status"] == "running"
                or self.executor_state["status"] == "running" or self.rollback_state["status"] == "running"):
            return JSONResponse({"error": "An agent run is already active."}, status_code=409)
        if self.monitor_state["status"] != "completed" or self.monitor_state["report"] is None:
            return JSONResponse({"error": "An accepted Monitor report is required."}, status_code=400)
        report = deepcopy(self.monitor_state["report"])
        if self.monitor_state.get("mode") != self.connector.id or report.get("mode") != self.connector.id:
            return JSONResponse({"error": "Monitor and Decision modes do not match."}, status_code=409)
        try:
            settings = deps.load_settings()
        except ValueError as error:
            return JSONResponse({"error": str(error)}, status_code=400)
        self.clear_decision("Decision is reading evidence.")
        self.decision_state.update({"status": "running", "model": settings.model})
        try:
            evidence = await self.connector.decision_capture(report["window_minutes"], end=report["window_end"],
                                                             anomalies=self.analysis_anomalies)
            digest = evidence.digest()
            if (report.get("evidence_digest") != digest
                    or report["run_id"] != evidence.run_id):
                raise ValueError(f"{self.connector.id.capitalize()} Monitor evidence changed or lacks a state "
                                 "binding. Rerun Monitor.")
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.decision_state.update({"status": "stale_evidence", "message": str(error)})
            return JSONResponse(deepcopy(self.decision_state), status_code=409)
        self.proposal_evidence = evidence
        # Decision spends from the budget of the Monitor run whose report it reviews.
        budget_token = monitor.RUN_BUDGET.set(self.app.state.analysis_budget)
        try:
            self.app.state.decision_task = asyncio.create_task(self.run_decision_worker(report, digest, evidence))
        finally:
            monitor.RUN_BUDGET.reset(budget_token)
        return JSONResponse(deepcopy(self.decision_state), status_code=202,
                            headers={"Cache-Control": "no-store"})
