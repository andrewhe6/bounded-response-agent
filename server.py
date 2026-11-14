"""Local dashboard and bounded MCP tools for the synthetic IT environment."""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Any, Sequence

from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from environment import ITEnvironment
from decision import run_live_decision, snapshot_digest
from executor import ExecutorAuthority
import monitor
from monitor import load_settings, run_live_monitor
from reference_store import ReferenceStore
from runtime_store import RuntimeJournal
import warehouse_actions
import warehouse_mcp
import warehouse_mcp_control
import warehouse_decision
from warehouse_adapter import WarehouseEvidence
from warehouse_decision import WarehouseDecisionEvidence
from warehouse_grant import WarehouseGrantAuthority
from warehouse_executor import WarehouseExecutor
import warehouse_watch


environment = ITEnvironment()
references = ReferenceStore()
mcp = MCPServer(
    "synthetic-it-environment",
    instructions="Read synthetic evidence. A response tool can change only approved, in-memory synthetic controls.",
)
_executor_authority: ExecutorAuthority | None = None
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
Minutes = Annotated[int, Field(strict=True, ge=1, le=60)]
Limit = Annotated[int, Field(strict=True, ge=1, le=100)]
ReferenceId = Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[A-Z0-9-]+$")]


@mcp.tool(annotations=READ_ONLY)
def get_it_environment() -> dict[str, Any]:
    """Read normal workflow, service dependencies, and current synthetic state."""

    return environment.context()


@mcp.tool(annotations=READ_ONLY)
def get_it_recent_events(minutes: Minutes = 5, limit: Limit = 50) -> dict[str, Any]:
    """Read synthetic events in a bounded window relative to the replay clock."""

    return environment.recent_events(minutes, limit)


@mcp.tool(annotations=READ_ONLY)
def get_reference_catalog() -> dict[str, Any]:
    """List reviewed synthetic reference IDs, version, and source digest."""

    return references.catalog()


@mcp.tool(annotations=READ_ONLY)
def get_reference_asset(asset_id: ReferenceId) -> dict[str, Any]:
    """Read one synthetic asset and its stated dependencies."""

    return references.lookup("assets", asset_id)


@mcp.tool(annotations=READ_ONLY)
def get_reference_baseline(baseline_id: ReferenceId) -> dict[str, Any]:
    """Read one routine activity baseline; deviation is not proof of intent."""

    return references.lookup("baselines", baseline_id)


@mcp.tool(annotations=READ_ONLY)
def get_behavior_guide(guide_id: ReferenceId) -> dict[str, Any]:
    """Read investigation signals, benign explanations, and evidence needs."""

    return references.lookup("behavior_guides", guide_id)


@mcp.tool(annotations=READ_ONLY)
def get_response_policy(policy_id: ReferenceId, capture_id: Annotated[str, Field(
        pattern=r"^(WHC-[A-F0-9]{16})?$")] = "") -> dict[str, Any]:
    """Read planning guidance; this grants no action approval or authority.

    Without a capture ID it reads the reporting policy, or the reviewed warehouse policy
    by its ID. With one it reads that warehouse capture's reviewed policy.
    """

    return warehouse_mcp.response_policy(references, policy_id, capture_id or None)


# Read-only warehouse evidence tools, each bound to a server-held capture ID (P2.3a).
warehouse_mcp.register_tools(mcp)
# Warehouse approval requests (C6a). Never offered to Monitor or Decision.
warehouse_mcp_control.register_tools(mcp)


@mcp.tool(annotations=ToolAnnotations(read_only_hint=False, open_world_hint=False))
def execute_approved_response(grant_id: Annotated[str, Field(min_length=32, max_length=64,
                              pattern=r"^[A-Za-z0-9_-]+$")],
                              proposal_id: Annotated[str, Field(min_length=5, max_length=48,
                              pattern=r"^DEC-[A-Z0-9-]+$")],
                              action: Annotated[str, Field(pattern=r"^(continue_monitoring|block_one_destination|isolate_workstation)$")],
                              target: Annotated[str, Field(max_length=100)]) -> dict[str, Any]:
    """Apply one exact dashboard-approved response to in-memory synthetic controls."""
    if _executor_authority is None:
        return {"status": "denied", "message": "No local Executor authority is active."}
    return _executor_authority.execute(grant_id, proposal_id, action, target)


FOLLOW_UP_FIELDS = ("selected_by", "replaces_selected_by", "after_rejection", "agent_note", "rejected_actions")


def create_app(*, port: int = 8000, watch_loop: bool = True) -> Any:
    """Add a token-protected local UI to the same HTTP server as MCP.

    `watch_loop` starts the automatic warehouse watch's background loop on the dashboard's first
    poll; tests turn it off and call the watch's tick directly.
    """

    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("port must be 1-65535")
    session = environment
    global _executor_authority
    authority = ExecutorAuthority(session, references, RuntimeJournal())
    warehouse_grants = WarehouseGrantAuthority()
    _executor_authority = authority
    executor_grant: str | None = None
    warehouse_grant: str | None = None
    warehouse_proposal_evidence = None
    review_lock = asyncio.Lock()
    stage_start_lock = asyncio.Lock()
    token = secrets.token_urlsafe(32)
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    allowed_origins = {f"http://{host}" for host in allowed_hosts}
    app = mcp.streamable_http_app(streamable_http_path="/mcp", stateless_http=True,
                                  json_response=True, host="127.0.0.1")
    app.state.it_environment = session
    app.state.warehouse_grants = warehouse_grants
    app.state.dashboard_token = token
    monitor_state: dict[str, Any] = {"status": "idle", "message": "Run a scenario, then start the Monitor.",
                                     "trace": [], "report": None, "api_rounds": 0,
                                     "model_tool_calls": 0, "model": None}
    app.state.monitor_state = monitor_state
    decision_state: dict[str, Any] = {"status": "idle", "message": "Run Monitor before Decision.",
                                      "trace": [], "proposal": None, "operator_choice": None,
                                      "approval_request": None,
                                      "api_rounds": 0, "model_tool_calls": 0, "model": None}
    app.state.decision_state = decision_state
    executor_state: dict[str, Any] = {"status": "idle", "message": "Approve a Decision proposal first.",
                                      "trace": [], "result": None}
    app.state.executor_state = executor_state
    # Restoring the lab (P2.6, extended): the operator-approved undo of a control in effect, or the
    # repair of a failed order service (lab contract 2.2). `source` is the first thing that could be
    # restored, for the dashboard's request button; `candidates` lists them all, most urgent first.
    rollback_state: dict[str, Any] = {"status": "idle", "message": "Nothing to restore.",
                                      "available": False, "proposal": None, "result": None, "source": None,
                                      "candidates": []}
    app.state.rollback_state = rollback_state
    # The agent's verified controls still in effect, oldest first: an undo reverses the newest.
    # Server-held; never sent to the browser as is.
    executions: list[dict[str, Any]] = []
    control_runs = {"execution": 0, "rollback": 0}  # lab writes started; the watch skips their probes
    # Controls this agent applied and verified, by forward action: the run and the agent's own control
    # event. A restored rollback removes one. The watch uses them to recognize attempts they stopped.
    agent_controls: dict[str, dict[str, str]] = {}
    app.state.analysis_budget = None  # the current warehouse analysis's model budget (monitor.RunBudget)
    # The most recently finished execution or rollback. A new analysis clears the Outcome panel but not
    # this, so the watch logs every outcome and knows when the one that just ended failed the mission.
    finished: dict[str, Any] = {"last": None}

    def record_finished(stage: str, state: dict[str, Any], count: int) -> None:
        finished["last"] = {"id": f"{'execution' if stage == 'executor' else 'rollback'}-{count}",
                            "status": state["status"], "message": state.get("message", ""),
                            "mission_failed": (state.get("result") or {}).get("mission_requirements_met") is False,
                            # What the log calls it: a repair shares the rollback stage.
                            "label": "repair" if (state.get("proposal") or {}).get("kind") == "repair" else stage}
        watch.record_outcome(stage, finished["last"])

    def analysis_running() -> bool:
        task = getattr(app.state, "analysis_task", None)
        return task is not None and not task.done()

    def clear_decision(message: str) -> None:
        nonlocal executor_grant, warehouse_grant
        executor_grant = None
        warehouse_grant = None
        authority.clear()
        warehouse_grants.clear()
        warehouse_mcp_control.approvals.clear()
        executor_state.update({"status": "idle", "message": "Approve a Decision proposal first.",
                               "trace": [], "result": None})
        decision_state.update({"status": "idle", "message": message, "trace": [],
                               "retryable": False, "stale_reason": None, "stale_awaiting": False,
                               "proposal": None, "operator_choice": None, "approval_request": None,
                               "api_rounds": 0, "model_tool_calls": 0, "model": None})

    async def proposal_is_current() -> bool:
        proposal = decision_state["proposal"]
        report = monitor_state["report"]
        mode = (proposal or {}).get("mode", "reporting")
        if (report is None or monitor_state["status"] != "completed"
                or monitor_state.get("mode", "reporting") != mode
                or report.get("mode", "reporting") != mode):
            return False
        if proposal is not None and proposal.get("mode") == "warehouse":
            try:
                warehouse = warehouse_proposal_evidence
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
                    and decision_state["proposal"] is proposal
                    and monitor_state["report"] is report and monitor_state["status"] == "completed"
                    and monitor_state.get("mode") == "warehouse"
                    and datetime.now(timezone.utc) < datetime.fromisoformat(proposal["expires_at"]))
            except (ValueError, OSError, KeyError, TypeError, AttributeError):
                return False
        catalog = references.catalog()
        return (proposal is not None and report is not None
                and report["report_id"] == proposal["report_id"]
                and snapshot_digest(session.snapshot()) == proposal["evidence_digest"]
                and catalog.get("status") == "ok"
                and catalog["sha256"] == proposal["policy_sha256"]
                and datetime.now(timezone.utc) < datetime.fromisoformat(proposal["expires_at"]))

    def stale_reason(proposal: dict[str, Any] | None) -> str:
        """Why a proposal stopped being current: its time ran out, or the evidence under it changed."""
        try:
            expired = datetime.now(timezone.utc) >= datetime.fromisoformat(proposal["expires_at"])
        except (KeyError, TypeError, ValueError):
            expired = False
        return "expired" if expired else "evidence_changed"

    def authorized(request: Request, *, require_token: bool = True) -> bool:
        return (request.headers.get("host") in allowed_hosts
                and ("origin" not in request.headers or request.headers["origin"] in allowed_origins)
                and (not require_token or secrets.compare_digest(
                    request.headers.get("x-dashboard-token", ""), token)))

    async def home(request: Request) -> Any:
        if not authorized(request, require_token=False):
            return JSONResponse({"error": "Local dashboard only."}, status_code=403)
        nonce = secrets.token_urlsafe(16)
        bootstrap = json.dumps({"token": token}).replace("<", "\\u003c")
        html = (Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
                .replace("__BOOTSTRAP__", bootstrap).replace("__NONCE__", nonce))
        return HTMLResponse(html, headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY",
            "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})

    async def state(request: Request) -> Any:
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        return JSONResponse(session.snapshot(), headers={"Cache-Control": "no-store"})

    async def command(request: Request) -> Any:
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        if (analysis_running() or monitor_state["status"] == "running" or decision_state["status"] == "running"
                or executor_state["status"] == "running"):
            return JSONResponse({"error": "Wait for the agent run to finish before changing the replay."},
                                status_code=409)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 512:
                return JSONResponse({"error": "Request too large."}, status_code=413)
            body.extend(chunk)
        try:
            data = json.loads(body)
            if not isinstance(data, dict) or set(data) != {"command"}:
                raise ValueError("Supply exactly one synthetic command.")
            before = session.snapshot()
            result = session.run(data["command"])
        except (ValueError, TypeError, UnicodeError) as error:
            return JSONResponse({"error": str(error) or "Invalid request."}, status_code=400)
        after = result["environment"]
        if (before["run_id"] != after["run_id"] or before["replay_time"] != after["replay_time"]
                or before["state"] != after["state"]):
            monitor_state.update({"status": "idle", "message": "Replay changed. Run Monitor for the current evidence.",
                                  "trace": [], "report": None, "api_rounds": 0,
                                  "model_tool_calls": 0, "model": None})
            clear_decision("Replay changed. Run Monitor and Decision again.")
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    async def monitor_status(request: Request) -> Any:
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        budget = app.state.analysis_budget
        return JSONResponse({**deepcopy(monitor_state), "analysis_running": analysis_running(),
                             "usage": budget.view() if budget is not None else None},
                            headers={"Cache-Control": "no-store"})

    async def run_monitor_worker(run_id: str, minutes: int, warehouse=None) -> None:
        def on_progress(entry: dict[str, Any]) -> None:
            monitor_state["trace"].append(entry)
            if entry.get("stage") == "model_request":
                monitor_state["api_rounds"] = entry["round"]
                monitor_state["message"] = f"Model round {entry['round']} is assessing evidence."
            elif entry.get("stage") == "tool_result" and entry.get("selected_by") == "model":
                monitor_state["model_tool_calls"] += 1
                monitor_state["message"] = f"Model selected {entry['tool']}."

        try:
            async with Client(mcp) as mcp_client:
                # Warehouse evidence is read through the capture-bound MCP tools (P2.3b).
                evidence_client = mcp_client if warehouse is None else warehouse_mcp.WarehouseMcpClient(
                    mcp_client, warehouse_mcp.captures.register(warehouse))
                result = await run_live_monitor(evidence_client, run_id, minutes, on_progress)
            if result["status"] == "completed":
                if ((warehouse is None and session.run_id != run_id)
                        or (warehouse is not None and not await warehouse.is_current())):
                    result = {**result, "status": "stale_run", "report": None,
                              "message": "Evidence changed during monitoring. Rerun Monitor."}
                else:
                    RuntimeJournal().append("reports", result["report"])
            monitor_state.update({key: result[key] for key in ("status", "message", "report",
                                                        "trace", "api_rounds", "model_tool_calls", "model")})
            monitor_state["retryable"] = result.get("retryable", False)
        except ValueError as error:
            monitor_state.update({"status": "unavailable", "message": str(error), "report": None,
                                  "retryable": False})
        except Exception:
            monitor_state.update({"status": "unavailable",
                                  "retryable": False,
                                  "message": "The Monitor could not complete or save its report.", "report": None})

    def no_retry(state: dict[str, Any]) -> None:
        """An analysis makes one attempt per stage; a transient failure says how to try again."""
        if state.get("retryable"):
            state["message"] = f"{state['message']} No proposal."

    async def run_analysis_worker(run_id: str, minutes: int, warehouse) -> None:
        """Monitor, then Decision, once each, within the run's model budget (decision 0002).

        A stage that fails is not retried: every retry would spend model calls. When Monitor sets
        decision_review false, Decision records continued monitoring without a model call.
        """
        monitor_state.update({"status": "running", "trace": [], "api_rounds": 0, "model_tool_calls": 0,
                              "message": "Monitor is reading evidence."})
        await run_monitor_worker(run_id, minutes, warehouse)
        if monitor_state["status"] != "completed" or monitor_state["report"] is None:
            no_retry(monitor_state)
            decision_state["message"] = "Analysis stopped at Monitor. See its status."
            return
        try:
            response = await begin_decision()
            if response.status_code == 202:
                await app.state.decision_task
            elif decision_state["status"] == "idle":
                decision_state.update({"status": "unavailable", "message": json.loads(response.body)["error"]})
        except Exception:
            decision_state.update({"status": "unavailable", "proposal": None,
                                   "message": "Analysis could not start Decision. Analyze the current run again."})
            return
        no_retry(decision_state)
        await request_approval()

    async def request_approval() -> None:
        """C6a: an approval-required warehouse proposal is put to the operator through MCP."""
        proposal = decision_state["proposal"]
        if (decision_state["status"] != "completed" or proposal is None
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
        if decision_state["proposal"] is proposal:
            decision_state["approval_request"] = result

    async def monitor_start(request: Request) -> Any:
        return await start_monitor(request)

    async def analysis_start(request: Request) -> Any:
        """Analyze now: Monitor, then Decision, on the operator's click. The watch logs it."""
        response = await start_monitor(request, analyze=True)
        task = getattr(app.state, "analysis_task", None)
        if (response.status_code == 202 and task is not None and not task.done()
                and monitor_state["status"] != "unavailable"):
            watch.manual_started()
            task.add_done_callback(lambda _task: watch.manual_finished(watch_stages()))
        return response

    async def start_monitor(request: Request, *, analyze: bool = False) -> Any:
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        if stage_start_lock.locked():
            return JSONResponse({"error": "An agent start is already active."}, status_code=409)
        async with stage_start_lock:
            return await prepare_monitor(request, analyze=analyze)

    async def prepare_monitor(request: Request, *, analyze: bool) -> Any:
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        if analysis_running() or monitor_state["status"] == "running":
            return JSONResponse({"error": "A Monitor run is already active."}, status_code=409)
        if decision_state["status"] == "running":
            return JSONResponse({"error": "Wait for Decision to finish before rerunning Monitor."}, status_code=409)
        if executor_state["status"] == "running" or rollback_state["status"] == "running":
            return JSONResponse({"error": "Wait for Executor to finish before rerunning Monitor."}, status_code=409)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 128:
                return JSONResponse({"error": "Request too large."}, status_code=413)
            body.extend(chunk)
        try:
            data = json.loads(body)
            if (type(data) is not dict or set(data) not in ({"minutes"}, {"minutes", "mode"})
                    or data.get("mode", "reporting") not in ("reporting", "warehouse")
                    or type(data["minutes"]) is not int or not 1 <= data["minutes"] <= 60):
                raise ValueError("Choose reporting or warehouse mode and a 1-60 minute window.")
            settings = load_settings()
            if analyze and data.get("mode") != "warehouse":
                raise ValueError("Combined analysis requires warehouse mode.")
        except (ValueError, TypeError, UnicodeError) as error:
            return JSONResponse({"error": str(error) or "Invalid Monitor request."}, status_code=400)
        return await launch_monitor(data["minutes"], data.get("mode", "reporting"), analyze, settings)

    async def launch_monitor(minutes: int, mode: str, analyze: bool, settings, *, auto: bool = False) -> Any:
        """Start Monitor (or the combined analysis) on validated input, under stage_start_lock."""
        warehouse = None
        app.state.analysis_budget = None  # until this run has its own: a failed capture spends nothing
        if mode == "warehouse":
            clear_decision("Warehouse investigation only.")
            monitor_state.update({"status": "running", "mode": mode, "report": None, "trace": [],
                                  "retryable": False,
                                  "message": "Capturing warehouse evidence.", "api_rounds": 0,
                                  "model_tool_calls": 0, "model": settings.model})
            try:
                warehouse = await WarehouseEvidence().capture(minutes)
            except (ValueError, OSError, KeyError, TypeError) as error:
                clear_decision("Warehouse investigation only.")
                monitor_state.update({"status": "unavailable", "mode": mode, "report": None,
                                      "trace": [], "message": str(error), "api_rounds": 0,
                                      "model_tool_calls": 0, "model": settings.model})
                return JSONResponse(deepcopy(monitor_state), status_code=202)
        snapshot = session.snapshot() if warehouse is None else {
            "run_id": warehouse.run_id, "event_count": len(warehouse.data["events"])}
        if warehouse is None and snapshot["event_count"] == 0:
            return JSONResponse({"error": "Run a synthetic command or scenario first."}, status_code=400)
        clear_decision("Decision runs after Monitor; any control needs your exact approval."
                       if warehouse is not None else
                       "Monitor rerun started. Run Decision after the new report is accepted.")
        monitor_state.update({"status": "running", "mode": mode, "message": "Monitor is reading evidence.",
                              "retryable": False,
                              "trace": [], "report": None, "api_rounds": 0,
                              "model_tool_calls": 0, "model": settings.model})
        # A warehouse analysis shares one model budget between Monitor and Decision (decision 0002,
        # P2.4d); an automatic one also gets a tight round cap per stage. The Decision task inherits
        # both, because tasks copy the context they start in.
        app.state.analysis_budget = monitor.RunBudget() if warehouse is not None else None
        budget_token = monitor.RUN_BUDGET.set(app.state.analysis_budget)
        cap_token = monitor.ROUND_CAP.set(warehouse_watch.AUTO_ROUNDS) if auto else None
        try:
            app.state.monitor_task = asyncio.create_task(
                run_analysis_worker(snapshot["run_id"], minutes, warehouse) if analyze else
                run_monitor_worker(snapshot["run_id"], minutes, warehouse))
        finally:
            if cap_token is not None:
                monitor.ROUND_CAP.reset(cap_token)
            monitor.RUN_BUDGET.reset(budget_token)
        if analyze:
            app.state.analysis_task = app.state.monitor_task
        return JSONResponse({**deepcopy(monitor_state), "analysis_running": analysis_running()}, status_code=202,
                            headers={"Cache-Control": "no-store"})

    async def decision_status(request: Request) -> Any:
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        proposal = decision_state["proposal"]
        # The check reads the lab, so a review or a choice can replace the proposal meanwhile: only
        # the proposal that was checked may be marked stale, never its successor.
        if (decision_state["status"] == "completed" and not await proposal_is_current()
                and decision_state["proposal"] is proposal and decision_state["status"] == "completed"):
            decision_state.update({"status": "stale_evidence",
                                   "proposal": None, "stale_reason": stale_reason(proposal),
                                   # Whether the operator still owed it an answer; a lapsed monitoring
                                   # recommendation needs no notice.
                                   "stale_awaiting": bool(proposal.get("approval_required")),
                                   "message": "This proposal expired or the lab changed under it, so it no "
                                              "longer applies."})
        return JSONResponse(deepcopy(decision_state), headers={"Cache-Control": "no-store"})

    async def run_decision_worker(report: dict[str, Any], digest: str, warehouse=None) -> None:
        def on_progress(entry: dict[str, Any]) -> None:
            decision_state["trace"].append(entry)
            if entry.get("stage") == "model_request":
                decision_state["api_rounds"] = entry["round"]
                decision_state["message"] = f"Decision model round {entry['round']} is comparing actions."
            elif entry.get("stage") == "tool_result" and entry.get("selected_by") == "model":
                decision_state["model_tool_calls"] += 1
                decision_state["message"] = f"Decision model selected {entry['tool']}."

        try:
            async with Client(mcp) as mcp_client:
                evidence_client = mcp_client if warehouse is None else warehouse_mcp.WarehouseMcpClient(
                    mcp_client, warehouse_mcp.captures.register(warehouse))
                result = await run_live_decision(evidence_client, report, digest, on_progress)
            if result["status"] == "completed":
                catalog = references.catalog() if warehouse is None else warehouse.references.catalog()
                stale = (snapshot_digest(session.snapshot()) != digest if warehouse is None else
                         not await warehouse.is_current() or warehouse.digest() != digest
                         or result["proposal"].get("mode") != "warehouse"
                         or result["proposal"].get("proposal_only") is not True)
                if (stale
                        or monitor_state["report"] is None
                        or monitor_state["report"]["report_id"] != report["report_id"]
                        or catalog.get("sha256") != result["proposal"]["policy_sha256"]):
                    result = {**result, "status": "stale_evidence", "proposal": None,
                              "message": "The replay or policy changed during Decision review."}
                else:
                    proposal = result["proposal"]
                    if proposal.get("mode") == "warehouse":
                        warehouse_mcp_control.approvals.offer(proposal, RuntimeJournal())
                    RuntimeJournal().append("audit", {
                        "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "event_type": "decision_proposed", "subject_id": proposal["proposal_id"],
                        "details": f"{proposal['action']} target={proposal['target'] or 'none'} report={report['report_id']}"
                                   + (" selected_by=application" if proposal.get("selected_by") == "application" else "")})
            decision_state.update({key: result[key] for key in (
                "status", "message", "proposal", "trace", "api_rounds", "model_tool_calls", "model")})
            decision_state["retryable"] = result.get("retryable", False)
        except Exception:
            decision_state.update({"status": "unavailable",
                                   "retryable": False,
                                   "message": "Decision could not complete or record its proposal.",
                                   "proposal": None})

    async def decision_start(request: Request) -> Any:
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        if stage_start_lock.locked():
            return JSONResponse({"error": "An agent start is already active."}, status_code=409)
        async with stage_start_lock:
            if analysis_running():
                return JSONResponse({"error": "An analysis run is already active."}, status_code=409)
            return await begin_decision()

    async def begin_decision() -> Any:
        nonlocal warehouse_proposal_evidence
        if (monitor_state["status"] == "running" or decision_state["status"] == "running"
                or executor_state["status"] == "running" or rollback_state["status"] == "running"):
            return JSONResponse({"error": "An agent run is already active."}, status_code=409)
        if monitor_state["status"] != "completed" or monitor_state["report"] is None:
            return JSONResponse({"error": "An accepted Monitor report is required."}, status_code=400)
        report = deepcopy(monitor_state["report"])
        mode = monitor_state.get("mode", "reporting")
        if report.get("mode", "reporting") != mode:
            return JSONResponse({"error": "Monitor and Decision modes do not match."}, status_code=409)
        snapshot = session.snapshot()
        catalog = references.catalog()
        if mode != "warehouse" and (snapshot["run_id"] != report["run_id"]
                or snapshot["replay_time"] != report["window_end"]
                or catalog.get("sha256") != report["reference_sha256"]):
            return JSONResponse({"error": "The Monitor report is stale. Rerun Monitor."}, status_code=409)
        try:
            settings = load_settings()
        except ValueError as error:
            return JSONResponse({"error": str(error)}, status_code=400)
        digest = snapshot_digest(snapshot)
        clear_decision("Decision is reading evidence.")
        decision_state.update({"status": "running", "model": settings.model})
        warehouse = None
        if mode == "warehouse":
            try:
                warehouse = await WarehouseDecisionEvidence().capture(
                    report["window_minutes"], end=report["window_end"])
                digest = warehouse.digest()
                if (report.get("warehouse_evidence_digest") != digest
                        or report["run_id"] != warehouse.run_id):
                    raise ValueError("Warehouse Monitor evidence changed or lacks a state binding. Rerun Monitor.")
            except (ValueError, OSError, KeyError, TypeError) as error:
                decision_state.update({"status": "stale_evidence", "message": str(error)})
                return JSONResponse(deepcopy(decision_state), status_code=409)
        warehouse_proposal_evidence = warehouse
        # A warehouse Decision spends from the budget of the Monitor run whose report it reviews.
        budget_token = monitor.RUN_BUDGET.set(app.state.analysis_budget if warehouse is not None else None)
        try:
            app.state.decision_task = asyncio.create_task(run_decision_worker(report, digest, warehouse))
        finally:
            monitor.RUN_BUDGET.reset(budget_token)
        return JSONResponse(deepcopy(decision_state), status_code=202,
                            headers={"Cache-Control": "no-store"})

    async def decision_review(request: Request) -> Any:
        async with review_lock:
            return await record_decision_review(request)

    def alternative_proposal(proposal: dict[str, Any], candidate: dict[str, Any], reason: str,
                             **fields: Any) -> dict[str, Any]:
        """A proposal for another candidate of the same checked comparison; trusted code, no model.

        It keeps the replaced proposal's report, evidence digest, policy, comparison and expiry, so
        the grant authority checks it exactly as it checks a model's proposal.
        """
        comparison = proposal["observed_comparison"]
        others = [item for item in comparison["candidates"] if item["action"] != candidate["action"]]
        affected = "; ".join(f"{item['function']}: {item['effect']}" for item in candidate["affected_functions"])
        kept = {key: value for key, value in proposal.items() if key not in FOLLOW_UP_FIELDS}
        return {**kept, "proposal_id": "DEC-" + secrets.token_hex(6).upper(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "action": candidate["action"], "target": candidate["target"],
                "reason": reason[:2000],
                "mission_impact": f"{candidate['mission_disruption']} Affected functions: {affected or 'none'}."[:1000],
                "alternatives": [{"action": item["action"], "tradeoff": item["mission_disruption"][:300]}
                                 for item in others],
                "event_ids": (candidate["supporting_event_ids"] or proposal["event_ids"])[:12],
                "preconditions": ["The fresh lab state still equals the approved capture.",
                                  f"{candidate['action']} is not already in effect.",
                                  "The Executor rechecks the policy, the grant and this action's own "
                                  "preconditions before any write."],
                "approval_required": True,
                "replaces_proposal_id": proposal["proposal_id"],
                "less_disruptive_eligible": warehouse_decision.less_disruptive_eligible(
                    comparison, candidate["action"]),
                **fields}

    def after_rejection(proposal: dict[str, Any]) -> dict[str, Any] | None:
        """What the agent proposes when the operator rejects a containment, or None to stand down.

        First the next less disruptive candidate that the application's checks find eligible and
        able to stop the observed activity, skipping what this operator already rejected. When
        there is none, the agent's own recommendation once more; rejecting that ends it. An action
        the operator chose themselves is never suggested back to them. No model is called.
        """
        if (proposal.get("mode") != "warehouse" or proposal["action"] == warehouse_actions.MONITOR
                or proposal.get("after_rejection") == "resuggested" or warehouse_proposal_evidence is None):
            return None
        comparison = proposal["observed_comparison"]
        rejected = [*proposal.get("rejected_actions", []), proposal["action"]]
        policy = warehouse_proposal_evidence.references.lookup("response_policies", "POL-WH-RESPONSE")
        if policy.get("status") != "ok":
            return None
        lesser = set(warehouse_decision.less_disruptive_eligible(comparison, proposal["action"])) - set(rejected)
        eligible = [item for item in comparison["candidates"] if item["action"] in lesser
                    and warehouse_actions.selectable(item["action"], policy["record"]) is None]
        if eligible:
            candidate = max(eligible, key=lambda item: item["disruption_rank"])
            return alternative_proposal(
                proposal, candidate,
                f"The operator rejected {proposal['action']} ({proposal['proposal_id']}). {candidate['action']} is "
                "the next less disruptive response that the application's checks find eligible and able to stop "
                f"the observed activity. {candidate['could_stop']}",
                selected_by="application", after_rejection="less_disruptive", rejected_actions=rejected,
                agent_note=f"You rejected {proposal['action']}. This is the next less disruptive response that "
                           "would still stop the observed activity.")
        if proposal.get("selected_by") == "operator":
            return None
        return {**proposal, "proposal_id": "DEC-" + secrets.token_hex(6).upper(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "replaces_proposal_id": proposal["proposal_id"],
                "after_rejection": "resuggested", "rejected_actions": rejected,
                "agent_note": f"You rejected {proposal['action']}. The checks find no less disruptive response "
                              "that would stop the observed activity, so the agent suggests it once more. "
                              "Rejecting it again ends this response; monitoring continues."}

    async def decision_choose(request: Request) -> Any:
        """C6c: the operator picks another checked candidate; trusted code builds its proposal.

        The new proposal keeps the model proposal's evidence, digest, policy, comparison and
        expiry. Only a policy-allowed, executable, approval-required candidate whose
        preconditions hold now can be chosen, and it still needs the normal exact approval.
        """
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        async with review_lock:
            try:
                data = await read_body(request)
                if (type(data) is not dict or set(data) != {"proposal_id", "action", "target"}
                        or any(type(value) is not str for value in data.values())):
                    raise ValueError
            except (ValueError, TypeError, UnicodeError):
                return JSONResponse({"error": "Invalid operator selection."}, status_code=400)
            proposal = decision_state["proposal"]
            if (decision_state["status"] != "completed" or proposal is None or proposal.get("mode") != "warehouse"
                    or decision_state["operator_choice"] is not None or executor_state["status"] == "running"
                    or rollback_state["status"] == "running"
                    or data["proposal_id"] != proposal["proposal_id"]):
                return JSONResponse({"error": "No pending warehouse proposal to choose from."}, status_code=409)
            comparison = proposal["observed_comparison"]
            candidate = next((item for item in comparison["candidates"] if item["action"] == data["action"]), None)
            policy = warehouse_proposal_evidence.references.lookup("response_policies", "POL-WH-RESPONSE") \
                if warehouse_proposal_evidence is not None else {}
            if (candidate is None or data["action"] in {proposal["action"], warehouse_actions.MONITOR}
                    or data["target"] != candidate["target"] or not candidate["preconditions_hold"]
                    or not candidate["executable"] or policy.get("status") != "ok"
                    or warehouse_actions.selectable(data["action"], policy["record"]) is not None):
                return JSONResponse({"error": "That alternative is not eligible now."}, status_code=409)
            if not await proposal_is_current():
                return JSONResponse({"error": "Proposal expired or evidence changed."}, status_code=409)
            chosen = alternative_proposal(
                proposal, candidate,
                f"Operator selected {data['action']} from the application-checked comparison "
                f"instead of the proposed {proposal['action']} ({proposal['proposal_id']}). "
                f"{candidate['could_stop']}",
                selected_by="operator",
                # What the operator chose instead of: a model's proposal, or the application's
                # monitoring when Monitor found routine activity.
                replaces_selected_by=proposal.get("selected_by") or "model",
                **({"rejected_actions": proposal["rejected_actions"]} if proposal.get("rejected_actions") else {}))
            try:
                RuntimeJournal().append("audit", {
                    "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "event_type": "warehouse_operator_selected", "subject_id": chosen["proposal_id"],
                    "details": json.dumps({"selected_by": "operator", "action": chosen["action"],
                                           "target": chosen["target"], "replaced_proposal": proposal["proposal_id"],
                                           "replaced_action": proposal["action"],
                                           "replaced_selected_by": chosen["replaces_selected_by"],
                                           "run": chosen["run_id"], "evidence": chosen["evidence_digest"]},
                                          separators=(",", ":"))})
            except (OSError, ValueError):
                return JSONResponse({"error": "Operator selection could not be recorded."}, status_code=503)
            warehouse_mcp_control.approvals.offer(chosen, RuntimeJournal())
            decision_state.update({"proposal": chosen, "approval_request": None,
                                   "message": f"Operator selected {chosen['action']}. Approve it to execute, "
                                              "or reject it."})
            watch.note("agent", f"operator chose {chosen['action']} instead of {proposal['action']}: "
                                "awaiting your approval")
            return JSONResponse(deepcopy(decision_state), headers={"Cache-Control": "no-store"})

    async def record_decision_review(request: Request) -> Any:
        nonlocal executor_grant, warehouse_grant
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        if executor_state["status"] == "running" or rollback_state["status"] == "running":
            return JSONResponse({"error": "Wait for Executor to finish."}, status_code=409)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 512:
                return JSONResponse({"error": "Request too large."}, status_code=413)
            body.extend(chunk)
        try:
            data = json.loads(body)
            if (type(data) is not dict or set(data) not in (
                    {"proposal_id", "action", "target", "choice"},
                    {"proposal_id", "action", "target", "choice", "execute"})
                    or data["choice"] not in {"approve", "reject"}
                    or type(data.get("execute", False)) is not bool
                    or any(type(data[key]) is not str for key in ("proposal_id", "action", "target", "choice"))):
                raise ValueError("Supply the displayed proposal, action, target, and choice.")
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Invalid operator decision."}, status_code=400)
        proposal = decision_state["proposal"]
        if (decision_state["status"] != "completed" or proposal is None
                or decision_state["operator_choice"] is not None):
            return JSONResponse({"error": "No pending Decision proposal exists."}, status_code=409)
        if any(data[key] != proposal[key] for key in ("proposal_id", "action", "target")):
            return JSONResponse({"error": "Operator decision does not match this proposal."}, status_code=409)
        if not await proposal_is_current():
            if decision_state["proposal"] is proposal:
                decision_state.update({"status": "stale_evidence", "stale_reason": stale_reason(proposal),
                                       "message": "Proposal expired or evidence changed."})
            return JSONResponse({"error": "Proposal expired or evidence changed."}, status_code=409)
        choice = data["choice"]
        warehouse_review = proposal.get("mode") == "warehouse"
        # Only a registered control gets a grant; monitoring is acknowledged without one.
        warehouse_approval = (warehouse_review and choice == "approve"
                              and proposal["action"] != warehouse_actions.MONITOR)
        if warehouse_approval:
            warehouse_grant = await warehouse_grants.issue(proposal, monitor_state["report"],
                                                            warehouse_proposal_evidence)
            if warehouse_grant is None or not await proposal_is_current():
                warehouse_grant = None
                warehouse_grants.clear()
                return JSONResponse({"error": "Reviewed policy, proposal, or evidence changed."}, status_code=409)
        event_type = ("decision_rejected" if choice == "reject" else
                      "decision_approved" if proposal["approval_required"] else "decision_acknowledged")
        details = f"{proposal['action']} target={proposal['target'] or 'none'}; execution pending"
        if warehouse_review:
            event_type = "warehouse_" + event_type
            details = json.dumps({"choice": choice,
                "run": proposal["run_id"], "report": proposal["report_id"],
                "action": proposal["action"], "target": proposal["target"],
                "evidence": proposal["evidence_digest"], "sequence": proposal["event_sequence"],
                "policy": "POL-WH-RESPONSE", "version": proposal["policy_version"],
                "sha256": proposal["policy_sha256"], "policy_reviewed": True,
                "grant_issued": warehouse_approval,
                "grant_expires_at": warehouse_grants.expiry(warehouse_grant) if warehouse_approval else None,
                **({"selected_by": "operator"} if proposal.get("selected_by") == "operator" else {})},
                separators=(",", ":"))
        try:
            RuntimeJournal().append("audit", {
                "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "event_type": event_type, "subject_id": proposal["proposal_id"],
                "details": details})
        except (OSError, ValueError):
            if warehouse_approval:
                warehouse_grant = None
                warehouse_grants.clear()
            return JSONResponse({"error": "Operator decision could not be recorded."}, status_code=503)
        warehouse_mcp_control.approvals.resolve(proposal["proposal_id"], choice)
        if decision_state.get("approval_request"):
            decision_state["approval_request"] = warehouse_mcp_control.approvals.status(proposal["proposal_id"])
        decision_state.update({"status": "reviewed", "operator_choice": choice,
                               "message": ("Operator approved the exact proposal. Run Executor to apply it "
                                           "to synthetic controls."
                                           if choice == "approve" else
                                           "Operator rejected the proposal. No control action executed.")})
        if warehouse_review:
            executor_grant = None
            authority.clear()
            decision_state["message"] = (
                f"Exact warehouse {proposal['action']} approved; a one-use grant is held by the server. "
                "Run Executor to apply and verify it." if warehouse_approval else
                "Warehouse review recorded. No control grant issued.")
            executor_state.update({"status": "ready" if warehouse_approval else "blocked",
                                   "message": f"Approved exact {proposal['action']} is ready for Executor."
                                   if warehouse_approval else "No warehouse control grant issued.",
                                   "trace": [], "result": None})
            if warehouse_approval and data.get("execute", False):
                start_warehouse_execution(proposal)
                decision_state["message"] = (
                    f"Exact warehouse {proposal['action']} approved and Executor started. "
                    "See Outcome for its checks and result.")
                watch.note("agent", f"operator approved {proposal['action']}; Executor started")
            elif choice == "reject":
                answer_rejection(proposal)
        elif choice == "approve":
            executor_grant = authority.issue(proposal)
            executor_state.update({"status": "ready", "message": "Approved proposal is ready for Executor.",
                                   "trace": [], "result": None})
        return JSONResponse(deepcopy(decision_state), headers={"Cache-Control": "no-store"})

    def answer_rejection(proposal: dict[str, Any]) -> None:
        """Offer the agent's follow-up to a rejected warehouse proposal, under review_lock."""
        if proposal["action"] == warehouse_actions.MONITOR:
            return  # nothing was proposed to change, so there is nothing to step down from
        followup = after_rejection(proposal)
        if followup is not None:
            again = followup["after_rejection"] == "resuggested"
            try:
                RuntimeJournal().append("audit", {
                    "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "event_type": "warehouse_followup_proposed", "subject_id": followup["proposal_id"],
                    "details": json.dumps({"after_rejection": followup["after_rejection"],
                                           "action": followup["action"], "target": followup["target"],
                                           "rejected_proposal": proposal["proposal_id"],
                                           "rejected_action": proposal["action"],
                                           "run": followup["run_id"], "evidence": followup["evidence_digest"],
                                           "model_called": False}, separators=(",", ":"))})
            except (OSError, ValueError):
                followup = None  # unrecorded, so not offered: the rejection stands as final
        if followup is None:
            decision_state["message"] = ("Rejected. No control changed. The agent stands down and keeps "
                                         "monitoring; it proposes again only if new suspicious activity appears.")
            watch.note("agent", f"operator rejected {proposal['action']}; the agent stands down and keeps monitoring")
            return
        warehouse_mcp_control.approvals.offer(followup, RuntimeJournal())
        decision_state.update({"status": "completed", "operator_choice": None, "proposal": followup,
                               "approval_request": None, "message": followup["agent_note"]})
        executor_state.update({"status": "idle", "message": "Approve a Decision proposal first.",
                               "trace": [], "result": None})
        watch.note("agent", f"operator rejected {proposal['action']}; " + (
            f"nothing less disruptive would stop the activity, so the agent suggests {followup['action']} "
            "once more: awaiting your approval" if again else
            f"the agent proposes the less disruptive {followup['action']}: awaiting your approval"))

    async def executor_status(request: Request) -> Any:
        nonlocal warehouse_grant
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        if executor_state["status"] == "ready" and warehouse_grant is not None:
            held = warehouse_grant
            available = await warehouse_grants.available(held, decision_state["proposal"],
                monitor_state["report"], warehouse_proposal_evidence)
            if not available and warehouse_grant == held and executor_state["status"] == "ready":
                warehouse_grant = None
                warehouse_grants.clear()
                executor_state.update({"status": "denied", "message": "Warehouse approval expired or evidence changed."})
        try:  # C6b: the newest audit entries, read-only, for the dashboard's audit list
            recent_audit = RuntimeJournal().tail("audit", 15)
        except (OSError, ValueError, AttributeError):
            recent_audit = []
        return JSONResponse({**deepcopy(executor_state), "recent_audit": recent_audit},
                            headers={"Cache-Control": "no-store"})

    # C7b: the approved control runs through its MCP control tool. The server holds the grant and
    # the approved context; the tool's handler below runs the Executor only for that exact match.
    held: dict[str, Any] = {"execution": None, "rollback": None, "repair": None}

    async def execute_held(grant_id: str, proposal_id: str, action: str, target: str) -> dict[str, Any]:
        context = held["execution"]
        if (context is None or not secrets.compare_digest(grant_id, context["grant"])
                or context["proposal"].get("proposal_id") != proposal_id
                or context["proposal"].get("action") != action or context["proposal"].get("target") != target):
            return warehouse_mcp_control.denied()
        held["execution"] = None
        return await WarehouseExecutor(warehouse_grants, journal=RuntimeJournal()).execute(
            grant_id, context["proposal"], context["report"], context["evidence"])

    async def rollback_held(grant_id: str, rollback_id: str, target: str) -> dict[str, Any]:
        context = held["rollback"]
        if (context is None or not secrets.compare_digest(grant_id, context["grant"])
                or context["rollback"].get("rollback_id") != rollback_id
                or context["rollback"].get("target") != target):
            return warehouse_mcp_control.denied()
        held["rollback"] = None
        return await WarehouseExecutor(warehouse_grants, journal=RuntimeJournal()).rollback(
            grant_id, context["rollback"])

    async def repair_held(grant_id: str, repair_id: str, target: str) -> dict[str, Any]:
        context = held["repair"]
        if (context is None or not secrets.compare_digest(grant_id, context["grant"])
                or context["repair"].get("rollback_id") != repair_id
                or context["repair"].get("target") != target):
            return warehouse_mcp_control.denied()
        held["repair"] = None
        return await WarehouseExecutor(warehouse_grants, journal=RuntimeJournal()).repair(
            grant_id, context["repair"])

    warehouse_mcp_control.desk.bind(execute=execute_held, rollback=rollback_held, repair=repair_held)

    async def call_control_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
        async with Client(mcp) as mcp_client:
            response = await mcp_client.call_tool(name, args)
        if response.is_error or type(response.structured_content) is not dict:
            raise RuntimeError("Control tool failed.")
        return response.structured_content

    async def run_warehouse_executor(grant, proposal, report, evidence):
        try:
            held["execution"] = {"grant": grant, "proposal": proposal, "report": report, "evidence": evidence}
            name, args = warehouse_mcp_control.tool_call(proposal["action"], grant, proposal["proposal_id"],
                                                         proposal["target"])
            result = await call_control_tool(name, args)
            executor_state.update({"status": result["status"], "message": result["message"],
                "result": result, "trace": [{"stage": "warehouse_execution_result", "result": result}]})
            if result["status"] == "verified" and result.get("control_event_id"):
                entry = warehouse_actions.forward(result["action"])
                agent_controls[entry.name] = {"run_id": result["run_id"],
                                              "control_event_id": result["control_event_id"]}
                executions.append({"proposal_id": result["proposal_id"], "run_id": result["run_id"],
                                   "action": entry.name, "target": entry.target, "reversal": entry.reversal,
                                   "control_event_id": result["control_event_id"],
                                   "references": evidence.references})
                rollback_state.update({"status": "idle", "proposal": None, "result": None,
                                       "message": f"Verified {entry.name} can be undone with {entry.reversal} "
                                                  "after an exact operator approval."})
        except Exception:
            # No exception text, credentials or control responses enter dashboard traces.
            executor_state.update({"status": "failed", "message": "Warehouse outcome unknown; inspect the lab.",
                                   "result": None})
        finally:
            held["execution"] = None
            warehouse_grants.clear()
            monitor_state.update({"status": "stale_evidence", "message": "Warehouse execution ended. Rerun Monitor."})
            record_finished("executor", executor_state, control_runs["execution"])

    def start_warehouse_execution(proposal: dict[str, Any]) -> None:
        """Called under review_lock after an exact warehouse approval is established."""
        nonlocal warehouse_grant
        grant, warehouse_grant = warehouse_grant, None
        # A pending undo or repair proposal no longer describes the lab once a new control runs.
        rollback_state.update({"status": "idle", "proposal": None, "result": None, "message": "Nothing to restore."})
        executor_state.update({"status": "running", "message": "Checking warehouse approval and readiness.",
                               "trace": [], "result": None})
        control_runs["execution"] += 1
        app.state.executor_task = asyncio.create_task(run_warehouse_executor(
            grant, deepcopy(proposal), deepcopy(monitor_state["report"]), warehouse_proposal_evidence))

    async def warehouse_executor_start(request: Request) -> Any:
        async with review_lock:
            if (executor_state["status"] != "ready" or warehouse_grant is None
                    or rollback_state["status"] == "running"
                    or monitor_state.get("mode") != "warehouse"
                    or decision_state["status"] != "reviewed" or decision_state["operator_choice"] != "approve"):
                return JSONResponse({"error": "No matching unspent warehouse approval exists."}, status_code=409)
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > 512:
                    return JSONResponse({"error": "Request too large."}, status_code=413)
                body.extend(chunk)
            proposal = decision_state["proposal"]
            try:
                data = json.loads(body)
                if (type(data) is not dict or set(data) != {"proposal_id", "action", "target"}
                        or any(type(v) is not str for v in data.values())):
                    raise ValueError
            except (ValueError, TypeError, UnicodeError):
                return JSONResponse({"error": "Invalid Executor request."}, status_code=400)
            entry = warehouse_actions.forward((proposal or {}).get("action"))
            if (proposal is None or proposal.get("mode") != "warehouse"
                    or entry is None or entry.control is None or not entry.executable
                    or proposal.get("target") != entry.target
                    or any(data[k] != proposal[k] for k in data)):
                return JSONResponse({"error": "Executor request does not match the approved action."}, status_code=409)
            start_warehouse_execution(proposal)
            return JSONResponse(deepcopy(executor_state), status_code=202, headers={"Cache-Control": "no-store"})

    async def read_body(request: Request, limit: int = 512) -> Any:
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > limit:
                raise ValueError("Request too large.")
            body.extend(chunk)
        return json.loads(body)

    def audit_rollback(event_type: str, rollback: dict[str, Any], **details: Any) -> None:
        RuntimeJournal().append("audit", {
            "audit_id": "AUD-" + secrets.token_hex(6).upper(),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "event_type": event_type, "subject_id": rollback["rollback_id"],
            "details": json.dumps({"run": rollback["run_id"], "kind": rollback["kind"],
                                   "action": rollback["action"], "target": rollback["target"],
                                   "reverses": rollback.get("reverses"), "origin": rollback.get("origin"),
                                   "source_proposal": rollback.get("source_proposal_id"),
                                   "control_event": rollback.get("control_event_id"),
                                   "failure_event": rollback.get("failure_event_id"), **details},
                                  separators=(",", ":"))})

    def rollback_busy() -> bool:
        return (rollback_state["status"] == "running" or executor_state["status"] == "running"
                or analysis_running() or monitor_state["status"] == "running"
                or decision_state["status"] == "running")

    def restore_candidates() -> list[dict[str, Any]]:
        """What would bring the lab back to normal, most urgent first; trusted code, no model.

        From the watch's latest scan and the agent's verified controls: the repair of a failed
        order service, then the undo of the agent's newest verified control, then the undo of each
        control applied outside the agent. Each has a stable key: the event it answers. Proposing
        one still rechecks it against a fresh read of the lab.
        """
        scan = watch.last_scan or {}
        run, applied = scan.get("run_id"), scan.get("applied") or []
        # A record stops counting once a scan after its control event shows the control gone (an
        # undo from the lab CLI, or a reset): the scan must have seen the event to judge it.
        executions[:] = [record for record in executions if not scan or (
            record["run_id"] == run and (record["action"] in applied
                                         or scan["sequence"] < int(record["control_event_id"][4:])))]
        found = []
        if scan.get("service_down_event"):
            entry = warehouse_actions.REGISTRY[warehouse_actions.REPAIR]
            found.append({"key": scan["service_down_event"], "kind": "repair", "origin": "agent",
                          "action": entry.name, "target": entry.target, "reverses": None,
                          "run_id": run, "proposal_id": None})
        if executions:
            top = executions[-1]
            found.append({"key": top["control_event_id"], "kind": "rollback", "origin": "agent",
                          "action": top["reversal"], "target": top["target"], "reverses": top["action"],
                          "run_id": top["run_id"], "proposal_id": top["proposal_id"]})
        mine = {record["action"] for record in executions}
        for name, event_id in (scan.get("outside_events") or {}).items():
            entry = warehouse_actions.forward(name)
            if event_id and entry is not None and name not in mine:
                found.append({"key": event_id, "kind": "rollback", "origin": "outside",
                              "action": entry.reversal, "target": entry.target, "reverses": name,
                              "run_id": run, "proposal_id": None})
        return found

    def sync_restore() -> None:
        """Refresh what the dashboard and the watch see could be restored."""
        found = restore_candidates()
        rollback_state["candidates"] = found
        rollback_state["available"] = bool(found) and rollback_state["status"] not in {"proposed", "running"}
        rollback_state["source"] = found[0] if rollback_state["available"] else None
        if rollback_state["status"] in {"idle", "available"}:
            rollback_state["status"] = "available" if rollback_state["available"] else "idle"

    async def rollback_status(request: Request) -> Any:
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        sync_restore()
        return JSONResponse(deepcopy(rollback_state), headers={"Cache-Control": "no-store"})

    async def rollback_request(request: Request) -> Any:
        """The operator asks for one restore candidate's proposal; trusted code builds it, no model."""
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        async with review_lock:
            try:
                data = await read_body(request)
                if (type(data) is not dict or set(data) != {"key", "action", "target"}
                        or any(type(value) is not str for value in data.values())):
                    raise ValueError
            except (ValueError, TypeError, UnicodeError):
                return JSONResponse({"error": "Invalid rollback request."}, status_code=400)
            candidate = next((item for item in restore_candidates() if item["key"] == data["key"]), None)
            if candidate is None or any(data[key] != candidate[key] for key in ("action", "target")):
                return JSONResponse({"error": "Nothing matching can be restored now."}, status_code=409)
            status, error = await propose_rollback("operator", candidate["key"])
            if error:
                return JSONResponse({"error": error}, status_code=status)
            watch.note("agent", f"operator requested {candidate['action']}: awaiting your approval")
            sync_restore()
            return JSONResponse(deepcopy(rollback_state), headers={"Cache-Control": "no-store"})

    async def propose_rollback(proposed_by: str, key: str | None = None) -> tuple[int, str | None]:
        """Build the proposal for one restore candidate, under review_lock; no model.

        The operator asks for it, or the watch does. Either way it only proposes: the undo or the
        repair runs after an exact approval. Returns (HTTP status, error or None).
        """
        if rollback_busy() or rollback_state["status"] in {"proposed", "running"}:
            return 409, "Another undo or repair is pending or running."
        candidate = next((item for item in restore_candidates() if key is None or item["key"] == key), None)
        if candidate is None:
            return 409, "Nothing matching can be restored now."
        created = datetime.now(timezone.utc)
        common = {"mode": "warehouse", "kind": candidate["kind"], "action": candidate["action"],
                  "target": candidate["target"], "run_id": candidate["run_id"], "origin": candidate["origin"],
                  "created_at": created.isoformat(), "expires_at": (created + timedelta(minutes=15)).isoformat(),
                  "approval_required": True, "proposed_by": proposed_by}
        executor = WarehouseExecutor(warehouse_grants, journal=RuntimeJournal())
        if candidate["kind"] == "repair":
            proposal = {"rollback_id": "RPR-" + secrets.token_hex(6).upper(), **common,
                        "reverses": None, "failure_event_id": candidate["key"]}
            refusal = await executor.check_repair(proposal)
        else:
            proposal = {"rollback_id": "RBK-" + secrets.token_hex(6).upper(), **common,
                        "reverses": candidate["reverses"], "source_proposal_id": candidate["proposal_id"],
                        "control_event_id": candidate["key"]}
            refusal = await executor.check_rollback(proposal)
        noun = "Repair" if candidate["kind"] == "repair" else "Rollback"
        if refusal:
            rollback_state.update({"status": "denied", "proposal": None,
                                   "message": f"{noun} unavailable: {refusal}."})
            return 409, f"{noun} unavailable: {refusal}."
        try:
            audit_rollback("warehouse_repair_proposed" if candidate["kind"] == "repair"
                           else "warehouse_rollback_proposed", proposal, proposed_by=proposed_by)
        except (OSError, ValueError):
            return 503, f"{noun} request could not be recorded."
        rollback_state.update({"status": "proposed", "proposal": proposal, "result": None,
                               "message": f"Approve the exact {proposal['action']} to restart the order service."
                               if candidate["kind"] == "repair" else
                               f"Approve the exact {proposal['action']} to undo {proposal['reverses']}."})
        sync_restore()
        return 200, None

    async def run_rollback(grant: str, rollback: dict[str, Any]) -> None:
        try:
            held["rollback"] = {"grant": grant, "rollback": rollback}
            result = await call_control_tool("rollback_action", {
                "grant_id": grant, "proposal_id": rollback["rollback_id"], "target": rollback["target"]})
        except Exception:
            result = {"status": "failed", "message": "Rollback outcome unknown; inspect the lab.",
                      "reason": "inconclusive_execution_error"}
        finally:
            held["rollback"] = None
            warehouse_grants.clear()
        rollback_state.update({"status": result["status"], "message": result["message"], "result": result})
        record_finished("rollback", rollback_state, control_runs["rollback"])
        if result["status"] in {"restored", "path_restored_mission_not_restored"}:
            agent_controls.pop(rollback["reverses"], None)  # the path is restored: no longer in effect
        if result["status"] != "denied":
            # Undone, or in an unknown state: either way the record no longer describes the lab.
            executions[:] = [record for record in executions
                             if record["control_event_id"] != rollback.get("control_event_id")]
            monitor_state.update({"status": "stale_evidence", "message": "Warehouse rollback ended. Rerun Monitor."})
        sync_restore()

    async def run_repair(grant: str, repair: dict[str, Any]) -> None:
        try:
            held["repair"] = {"grant": grant, "repair": repair}
            result = await call_control_tool("restart_service", {
                "grant_id": grant, "proposal_id": repair["rollback_id"], "target": repair["target"]})
        except Exception:
            result = {"status": "failed", "message": "Repair outcome unknown; inspect the lab.",
                      "reason": "inconclusive_execution_error"}
        finally:
            held["repair"] = None
            warehouse_grants.clear()
        rollback_state.update({"status": result["status"], "message": result["message"], "result": result})
        record_finished("rollback", rollback_state, control_runs["rollback"])
        if result["status"] != "denied":
            monitor_state.update({"status": "stale_evidence", "message": "Warehouse repair ended. Rerun Monitor."})
        sync_restore()

    async def rollback_review(request: Request) -> Any:
        """P2.6b: an exact operator approval issues a one-use rollback grant and runs it."""
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        async with review_lock:
            try:
                data = await read_body(request)
                if (type(data) is not dict or set(data) != {"rollback_id", "action", "target", "choice"}
                        or any(type(value) is not str for value in data.values())
                        or data["choice"] not in {"approve", "reject"}):
                    raise ValueError
            except (ValueError, TypeError, UnicodeError):
                return JSONResponse({"error": "Invalid rollback review."}, status_code=400)
            rollback = rollback_state["proposal"]
            if (rollback is None or rollback_state["status"] != "proposed" or rollback_busy()
                    or any(data[key] != rollback[key] for key in ("rollback_id", "action", "target"))):
                return JSONResponse({"error": "No matching rollback proposal is pending."}, status_code=409)
            repair = rollback["kind"] == "repair"
            if data["choice"] == "reject":
                try:
                    audit_rollback("warehouse_repair_rejected" if repair else "warehouse_rollback_rejected",
                                   rollback, grant_issued=False)
                except (OSError, ValueError):
                    return JSONResponse({"error": "Rollback review could not be recorded."}, status_code=503)
                rollback_state.update({"status": "rejected", "proposal": None,
                                       "message": "Operator rejected the repair. Nothing changed." if repair else
                                                  "Operator rejected the rollback. No control changed."})
                watch.note("agent", "operator rejected the repair; the order service stays down" if repair else
                                    f"operator rejected the undo; {rollback['reverses']} stays in effect")
                sync_restore()
                return JSONResponse(deepcopy(rollback_state), headers={"Cache-Control": "no-store"})
            # The references the agent's own control was checked against, or the current ones.
            record = next((item for item in executions
                           if item["control_event_id"] == rollback.get("control_event_id")), None)
            references = record["references"] if record else WarehouseEvidence().references
            grant = (warehouse_grants.issue_repair(rollback, references) if repair
                     else warehouse_grants.issue_rollback(rollback, references))
            if grant is None:
                rollback_state.update({"status": "denied", "proposal": None,
                                       "message": "Rollback proposal expired or policy changed."})
                return JSONResponse({"error": "Rollback proposal expired or policy changed."}, status_code=409)
            try:
                audit_rollback("warehouse_rollback_approved", rollback, grant_issued=True,
                               grant_expires_at=warehouse_grants.expiry(grant))
            except (OSError, ValueError):
                warehouse_grants.clear()
                return JSONResponse({"error": "Rollback review could not be recorded."}, status_code=503)
            rollback_state.update({"status": "running", "result": None,
                                   "message": f"Exact {rollback['action']} approved; Executor is applying it."})
            control_runs["rollback"] += 1
            watch.note("agent", f"operator approved {'the repair' if repair else 'the undo'} "
                                f"{rollback['action']}; Executor started")
            app.state.rollback_task = asyncio.create_task(
                (run_repair if repair else run_rollback)(grant, deepcopy(rollback)))
            sync_restore()
            return JSONResponse(deepcopy(rollback_state), status_code=202, headers={"Cache-Control": "no-store"})

    async def executor_start(request: Request) -> Any:
        nonlocal executor_grant
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        if (monitor_state.get("mode") == "warehouse"
                or (decision_state.get("proposal") or {}).get("mode") == "warehouse"):
            return await warehouse_executor_start(request)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 512:
                return JSONResponse({"error": "Request too large."}, status_code=413)
            body.extend(chunk)
        try:
            data = json.loads(body)
            if (type(data) is not dict or set(data) != {"proposal_id", "action", "target"}
                    or any(type(value) is not str for value in data.values())):
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Invalid Executor request."}, status_code=400)
        proposal = decision_state["proposal"]
        if (executor_state["status"] != "ready" or executor_grant is None
                or decision_state["status"] != "reviewed" or decision_state["operator_choice"] != "approve"
                or proposal is None or any(data[key] != proposal[key] for key in data)):
            return JSONResponse({"error": "No matching unspent operator approval exists."}, status_code=409)
        if not await proposal_is_current():
            executor_grant = None
            authority.clear()
            executor_state.update({"status": "denied", "message": "Proposal expired or evidence changed.",
                                   "result": None})
            return JSONResponse({"error": "Proposal expired or evidence changed."}, status_code=409)
        grant = executor_grant
        executor_grant = None
        executor_state.update({"status": "running", "message": "Executor is checking and applying the approved action.",
                               "trace": [], "result": None})
        try:
            async with Client(mcp) as client:
                response = await client.call_tool("execute_approved_response", {
                    "grant_id": grant, **data})
            if response.is_error or type(response.structured_content) is not dict:
                raise RuntimeError("Executor tool failed.")
            result = response.structured_content
            executor_state.update({"status": result["status"], "message": result["message"],
                "result": result, "trace": [{"stage": "mcp_tool_result", "tool": "execute_approved_response",
                                              "proposal_id": proposal["proposal_id"], "result": result}]})
            if result["status"] == "verified" and result.get("before") != result.get("after"):
                monitor_state["status"] = "stale_evidence"
                monitor_state["message"] = "Synthetic controls changed. Run Monitor before another Decision."
        except Exception:
            executor_state.update({"status": "failed", "message": "Executor tool was unavailable; inspect synthetic state.",
                                   "result": None})
        return JSONResponse(deepcopy(executor_state), headers={"Cache-Control": "no-store"})

    # The automatic warehouse watch (warehouse_watch.py): a model-free scan every 5 seconds while
    # the dashboard is open, and an automatic Monitor and Decision analysis of flagged activity.
    def watch_stages() -> dict[str, Any]:
        report = monitor_state.get("report") or {}
        proposal = decision_state.get("proposal") or {}
        sync_restore()
        undo = rollback_state.get("proposal") or {}
        return {"analysis_running": analysis_running(),
                "generation": control_runs["execution"] + control_runs["rollback"],
                "monitor": {"status": monitor_state["status"], "message": monitor_state.get("message", ""),
                            "risk_level": report.get("risk_level"), "api_rounds": monitor_state.get("api_rounds", 0),
                            "retryable": bool(monitor_state.get("retryable"))},
                "decision": {"status": decision_state["status"], "message": decision_state.get("message", ""),
                             "action": proposal.get("action"), "target": proposal.get("target"),
                             "proposal_id": proposal.get("proposal_id"),
                             "api_rounds": decision_state.get("api_rounds", 0),
                             "retryable": bool(decision_state.get("retryable")),
                             "stale_reason": decision_state.get("stale_reason"),
                             "expires_at": proposal.get("expires_at"),
                             # A warehouse control the operator has not decided on yet.
                             "awaiting": (decision_state["status"] == "completed"
                                          and decision_state["operator_choice"] is None
                                          and proposal.get("mode") == "warehouse"
                                          and proposal.get("approval_required") is True)},
                "executor": {"status": executor_state["status"], "message": executor_state.get("message", ""),
                             "id": f"execution-{control_runs['execution']}" if control_runs["execution"] else None},
                "rollback": {"status": rollback_state["status"], "message": rollback_state.get("message", ""),
                             "id": f"rollback-{control_runs['rollback']}" if control_runs["rollback"] else None,
                             "label": "repair" if undo.get("kind") == "repair" else "rollback",
                             "action": undo.get("action"), "kind": undo.get("kind"),
                             "reverses": undo.get("reverses"), "expires_at": undo.get("expires_at"),
                             # What could be proposed next, most urgent first (see restore_candidates).
                             "candidates": [{key: item[key] for key in ("key", "kind", "origin", "action", "reverses")}
                                            for item in rollback_state["candidates"]]},
                # The execution or rollback that finished last reported the mission requirement unmet.
                "mission_failed": bool((finished["last"] or {}).get("mission_failed")),
                "agent_controls": deepcopy(agent_controls)}

    async def watch_start_analysis() -> bool | str:
        """True if an automatic analysis started; False if a stage is busy; a refusal's reason otherwise."""
        if stage_start_lock.locked():
            return False
        async with stage_start_lock:
            if (analysis_running() or monitor_state["status"] == "running"
                    or decision_state["status"] == "running" or executor_state["status"] == "running"
                    or rollback_state["status"] == "running"):
                return False
            try:
                settings = load_settings()
            except ValueError as error:
                return str(error)
            response = await launch_monitor(warehouse_watch.AUTO_MINUTES, "warehouse", True, settings, auto=True)
            if response.status_code != 202:
                return json.loads(response.body).get("error", "Refused.")
            if monitor_state["status"] == "unavailable":
                # The evidence capture failed, so nothing started: the watch keeps the flags and retries.
                # A fixed message; the capture's own error stays in the Monitor panel.
                return "the warehouse evidence could not be captured; the flagged activity is kept"
            # The watch logs the outcome and counts the calls when the analysis ends, before an
            # approval or another analysis can change what the stages report.
            app.state.analysis_task.add_done_callback(lambda _task: watch.analysis_finished(watch_stages()))
            return True

    async def watch_propose_undo(key: str) -> str | None:
        """The watch's request for one restore candidate's proposal: None, or why not."""
        async with review_lock:
            return (await propose_rollback("agent", key))[1]

    watch = warehouse_watch.Watch(stages=watch_stages, start_analysis=watch_start_analysis,
                                  propose_undo=watch_propose_undo)
    app.state.watch = watch
    app.state.watch_task = None

    async def watch_status(request: Request) -> Any:
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        watch.seen()
        task = app.state.watch_task
        if watch_loop and (task is None or task.done()):
            app.state.watch_task = asyncio.create_task(warehouse_watch.run_forever(watch))
        return JSONResponse(watch.view(), headers={"Cache-Control": "no-store"})

    async def watch_toggle(request: Request) -> Any:
        if not authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await read_body(request, 64)
            if type(data) is not dict or set(data) != {"enabled"} or type(data["enabled"]) is not bool:
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Supply exactly {\"enabled\": true|false}."}, status_code=400)
        watch.set_enabled(data["enabled"])
        return JSONResponse(watch.view(), headers={"Cache-Control": "no-store"})

    app.router.routes.extend([Route("/", home), Route("/api/state", state),
                              Route("/api/command", command, methods=["POST"]),
                              Route("/api/monitor", monitor_status),
                              Route("/api/monitor/start", monitor_start, methods=["POST"]),
                              Route("/api/analysis/start", analysis_start, methods=["POST"]),
                              Route("/api/decision", decision_status),
                              Route("/api/decision/start", decision_start, methods=["POST"]),
                              Route("/api/decision/review", decision_review, methods=["POST"]),
                              Route("/api/decision/choose", decision_choose, methods=["POST"]),
                              Route("/api/executor", executor_status),
                              Route("/api/executor/start", executor_start, methods=["POST"]),
                              Route("/api/rollback", rollback_status),
                              Route("/api/rollback/request", rollback_request, methods=["POST"]),
                              Route("/api/rollback/review", rollback_review, methods=["POST"]),
                              Route("/api/watch", watch_status),
                              Route("/api/watch", watch_toggle, methods=["POST"])])
    return app


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000, help="Loopback HTTP port (default: 8000)")
    args = parser.parse_args(argv)
    app = create_app(port=args.port)
    import uvicorn
    print(f"Synthetic IT dashboard: http://127.0.0.1:{args.port}")
    print(f"Read-only MCP endpoint: http://127.0.0.1:{args.port}/mcp")
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
