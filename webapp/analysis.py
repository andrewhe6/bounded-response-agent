"""The analysis: capture the warehouse evidence, run Monitor and then Decision, request approval.

One analysis makes one attempt per stage within decision 0002's model budget. A proposal only
waits for the operator; nothing here changes the lab.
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

import monitor
import warehouse_actions
import warehouse_mcp
import warehouse_mcp_control
import warehouse_watch
from webapp import deps
from webapp.mcp_tools import mcp


class Analysis:
    """Monitor and Decision over a capture; the routes `/api/monitor`, `/api/decision` and the start."""

    async def proposal_is_current(self) -> bool:
        proposal = self.decision_state["proposal"]
        report = self.monitor_state["report"]
        if (proposal is None or report is None or self.monitor_state["status"] != "completed"
                or self.monitor_state.get("mode") != "warehouse" or report.get("mode") != "warehouse"
                or proposal.get("mode") != "warehouse"):
            return False
        try:
            warehouse = self.warehouse_proposal_evidence
            if warehouse is None or warehouse.mode != "warehouse":
                return False
            captured, health = warehouse.data, warehouse.health
            catalog = warehouse.references.catalog()
            policy = warehouse.references.lookup("response_policies", "POL-WH-RESPONSE")
            entry = warehouse_actions.forward(proposal["action"])
            return (proposal.get("proposal_only") is True
                and entry is not None and proposal["target"] == entry.target
                and bool(proposal["mission_impact"])
                and report["report_id"] == proposal["report_id"]
                and report["run_id"] == proposal["run_id"] == warehouse.run_id
                and report["warehouse_evidence_digest"] == proposal["evidence_digest"] == warehouse.digest()
                and report["event_sequence"] == proposal["event_sequence"] == str(captured["latest_sequence"])
                and report["window_end"] == proposal["window_end"] == warehouse.end.isoformat()
                and report["window_start"] == proposal["window_start"]
                and report["window_minutes"] == warehouse.minutes
                and not captured["truncated"] and captured["dropped_events"] == 0
                and bool(captured["events"]) and len(captured["events"]) == captured["latest_sequence"]
                and all(e["event_id"] == f"evt-{i:06d}" for i, e in enumerate(captured["events"], 1))
                and health["telemetry"]["healthy"]
                and health["telemetry"]["retained_events"] == len(captured["events"])
                and health["telemetry"]["dropped_events"] == 0
                and catalog.get("status") == policy.get("status") == "ok"
                and report["reference_sha256"] == proposal["policy_sha256"] == catalog["sha256"] == policy["sha256"]
                and proposal["policy_version"] == catalog["version"]
                and policy["record"]["id"] == "POL-WH-RESPONSE"
                and proposal["action"] in policy["record"]["allowed_actions"]
                and await warehouse.is_current()
                # Reads yield to other requests: do not accept a replaced handoff/proposal.
                and self.decision_state["proposal"] is proposal
                and self.monitor_state["report"] is report and self.monitor_state["status"] == "completed"
                and self.monitor_state.get("mode") == "warehouse"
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

    async def run_monitor_worker(self, run_id: str, minutes: int, warehouse) -> None:
        def on_progress(entry: dict[str, Any]) -> None:
            self.monitor_state["trace"].append(entry)
            if entry.get("stage") == "model_request":
                self.monitor_state["api_rounds"] = entry["round"]
                self.monitor_state["message"] = f"Model round {entry['round']} is assessing evidence."
            elif entry.get("stage") == "tool_result" and entry.get("selected_by") == "model":
                self.monitor_state["model_tool_calls"] += 1
                self.monitor_state["message"] = f"Model selected {entry['tool']}."

        try:
            async with Client(mcp) as mcp_client:
                # Warehouse evidence is read through the capture-bound MCP tools (P2.3b).
                evidence_client = warehouse_mcp.WarehouseMcpClient(
                    mcp_client, warehouse_mcp.captures.register(warehouse))
                result = await deps.run_live_monitor(evidence_client, run_id, minutes, on_progress)
            if result["status"] == "completed":
                if not await warehouse.is_current():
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

    async def run_analysis_worker(self, run_id: str, minutes: int, warehouse) -> None:
        """Monitor, then Decision, once each, within the run's model budget (decision 0002).

        A stage that fails is not retried: every retry would spend model calls. When Monitor sets
        decision_review false, Decision records continued monitoring without a model call.
        """
        self.monitor_state.update({"status": "running", "trace": [], "api_rounds": 0, "model_tool_calls": 0,
                                   "message": "Monitor is reading evidence."})
        await self.run_monitor_worker(run_id, minutes, warehouse)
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
        if proposal["action"] == warehouse_actions.MONITOR:
            self.incident("proposed", f"Decision {proposal['proposal_id']}: continue monitoring; no control "
                                      "changes", stage="proposed", refs=refs, action=proposal["action"])
            self.close_incident("monitoring", "the agent keeps monitoring; nothing needed a response")
            return
        self.incident("proposed", f"Decision {proposal['proposal_id']} proposes {proposal['action']} -> "
                                  f"{proposal['target']}", stage="proposed", refs=refs, action=proposal["action"])

    async def request_approval(self) -> None:
        """C6a: an approval-required warehouse proposal is put to the operator through MCP."""
        proposal = self.decision_state["proposal"]
        if (self.decision_state["status"] != "completed" or proposal is None
                or proposal.get("mode") != "warehouse" or proposal.get("approval_required") is not True):
            return
        try:
            async with Client(mcp) as mcp_client:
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
            if (type(data) is not dict or set(data) != {"minutes", "mode"} or data["mode"] != "warehouse"
                    or type(data["minutes"]) is not int or not 1 <= data["minutes"] <= 60):
                raise ValueError("Supply warehouse mode and a 1-60 minute window.")
            settings = deps.load_settings()
        except (ValueError, TypeError, UnicodeError) as error:
            return JSONResponse({"error": str(error) or "Invalid Monitor request."}, status_code=400)
        return await self.launch_monitor(data["minutes"], settings)

    async def launch_monitor(self, minutes: int, settings, *, auto: bool = False, decide: bool = True) -> Any:
        """Start the analysis (Monitor, then Decision) on validated input, under stage_start_lock.

        `decide=False` runs Monitor alone; only the test seam below asks for that.
        """
        self.app.state.analysis_budget = None  # until this run has its own: a failed capture spends nothing
        self.clear_decision("Warehouse investigation only.")
        self.monitor_state.update({"status": "running", "mode": "warehouse", "report": None, "trace": [],
                                   "retryable": False,
                                   "message": "Capturing warehouse evidence.", "api_rounds": 0,
                                   "model_tool_calls": 0, "model": settings.model})
        try:
            warehouse = await deps.WarehouseEvidence().capture(minutes)
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.clear_decision("Warehouse investigation only.")
            self.monitor_state.update({"status": "unavailable", "mode": "warehouse", "report": None,
                                       "trace": [], "message": str(error), "api_rounds": 0,
                                       "model_tool_calls": 0, "model": settings.model})
            return JSONResponse(deepcopy(self.monitor_state), status_code=202)
        self.clear_decision("Decision runs after Monitor; any control needs your exact approval.")
        self.monitor_state.update({"status": "running", "mode": "warehouse", "message": "Monitor is reading evidence.",
                                   "retryable": False,
                                   "trace": [], "report": None, "api_rounds": 0,
                                   "model_tool_calls": 0, "model": settings.model})
        # An analysis shares one model budget between Monitor and Decision (decision 0002, P2.4d); an
        # automatic one also gets a tight round cap per stage. The Decision task inherits both,
        # because tasks copy the context they start in.
        self.app.state.analysis_budget = monitor.RunBudget()
        budget_token = monitor.RUN_BUDGET.set(self.app.state.analysis_budget)
        cap_token = monitor.ROUND_CAP.set(warehouse_watch.AUTO_ROUNDS) if auto else None
        try:
            self.app.state.monitor_task = asyncio.create_task(
                self.run_analysis_worker(warehouse.run_id, minutes, warehouse) if decide else
                self.run_monitor_worker(warehouse.run_id, minutes, warehouse))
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
        # The check reads the lab, so a review or a choice can replace the proposal meanwhile: only
        # the proposal that was checked may be marked stale, never its successor.
        if (self.decision_state["status"] == "completed" and not await self.proposal_is_current()
                and self.decision_state["proposal"] is proposal and self.decision_state["status"] == "completed"):
            self.decision_state.update({"status": "stale_evidence",
                                        "proposal": None, "stale_reason": self.stale_reason(proposal),
                                        # Whether the operator still owed it an answer; a lapsed monitoring
                                        # recommendation needs no notice.
                                        "stale_awaiting": bool(proposal.get("approval_required")),
                                        "message": "This proposal expired or the lab changed under it, so it no "
                                              "longer applies."})
        return JSONResponse(deepcopy(self.decision_state), headers={"Cache-Control": "no-store"})

    async def run_decision_worker(self, report: dict[str, Any], digest: str, warehouse) -> None:
        def on_progress(entry: dict[str, Any]) -> None:
            self.decision_state["trace"].append(entry)
            if entry.get("stage") == "model_request":
                self.decision_state["api_rounds"] = entry["round"]
                self.decision_state["message"] = f"Decision model round {entry['round']} is comparing actions."
            elif entry.get("stage") == "tool_result" and entry.get("selected_by") == "model":
                self.decision_state["model_tool_calls"] += 1
                self.decision_state["message"] = f"Decision model selected {entry['tool']}."

        try:
            async with Client(mcp) as mcp_client:
                evidence_client = warehouse_mcp.WarehouseMcpClient(
                    mcp_client, warehouse_mcp.captures.register(warehouse))
                result = await deps.run_live_decision(evidence_client, report, digest, on_progress)
            if result["status"] == "completed":
                catalog = warehouse.references.catalog()
                stale = (not await warehouse.is_current() or warehouse.digest() != digest
                         or result["proposal"].get("mode") != "warehouse"
                         or result["proposal"].get("proposal_only") is not True)
                if (stale
                        or self.monitor_state["report"] is None
                        or self.monitor_state["report"]["report_id"] != report["report_id"]
                        or catalog.get("sha256") != result["proposal"]["policy_sha256"]):
                    result = {**result, "status": "stale_evidence", "proposal": None,
                              "message": "The replay or policy changed during Decision review."}
                else:
                    proposal = result["proposal"]
                    warehouse_mcp_control.approvals.offer(proposal, deps.RuntimeJournal())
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
        if self.monitor_state.get("mode") != "warehouse" or report.get("mode") != "warehouse":
            return JSONResponse({"error": "Monitor and Decision modes do not match."}, status_code=409)
        try:
            settings = deps.load_settings()
        except ValueError as error:
            return JSONResponse({"error": str(error)}, status_code=400)
        self.clear_decision("Decision is reading evidence.")
        self.decision_state.update({"status": "running", "model": settings.model})
        try:
            warehouse = await deps.WarehouseDecisionEvidence().capture(
                report["window_minutes"], end=report["window_end"])
            digest = warehouse.digest()
            if (report.get("warehouse_evidence_digest") != digest
                    or report["run_id"] != warehouse.run_id):
                raise ValueError("Warehouse Monitor evidence changed or lacks a state binding. Rerun Monitor.")
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.decision_state.update({"status": "stale_evidence", "message": str(error)})
            return JSONResponse(deepcopy(self.decision_state), status_code=409)
        self.warehouse_proposal_evidence = warehouse
        # Decision spends from the budget of the Monitor run whose report it reviews.
        budget_token = monitor.RUN_BUDGET.set(self.app.state.analysis_budget)
        try:
            self.app.state.decision_task = asyncio.create_task(self.run_decision_worker(report, digest, warehouse))
        finally:
            monitor.RUN_BUDGET.reset(budget_token)
        return JSONResponse(deepcopy(self.decision_state), status_code=202,
                            headers={"Cache-Control": "no-store"})
