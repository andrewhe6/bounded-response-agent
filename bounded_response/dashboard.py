"""Local operator dashboard on the existing MCP HTTP server; no model authority."""

from __future__ import annotations

import asyncio
import codecs
import json
import logging
import os
import re
import secrets
import sys
import webbrowser
from collections import deque
from copy import deepcopy
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from bounded_response import agent
from bounded_response.json_input import decode_json
from bounded_response.planning import ACTIONS
from bounded_response.response import ResponseControls
from bounded_response.response_agent import execute_approved_response
from bounded_response.trace import sanitize_trace_value, write_trace


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PRIVATE_CONFIG = Path.home() / ".bounded-response-conf" / "overrides.toml"
LIVE_SCENARIOS = ("cooling-egress", "cooling-lateral", "cooling-unknown")
LOGGER = logging.getLogger("bounded_response.dashboard")
MAX_BODY_BYTES = 4096
MAX_LOGS = 250
MAX_DETAIL_CHARS = 20_000
RUN_TIMEOUT_SECONDS = 240
TEST_TIMEOUT_SECONDS = 300
HST = timezone(timedelta(hours=-10), "HST")
CASE_DETAILS = {
    "dependent": {"title": "Suspicious Command Review", "flow": "Retrieve evt-002, assess command patterns, then recommend human review."},
    "alternate": {"title": "Event List and Inspection", "flow": "List two recent events, inspect evt-003, then report the returned evidence."},
    "unknown": {"title": "Missing Event Handling", "flow": "Look up an unknown event, report not_found, and explain the evidence limitation."},
    "activity": {"title": "User and IP Activity Correlation", "flow": "Query seven days of user and source-IP activity, then report counts and time windows."},
    "mission-aware": {"title": "External Threat: Preserve Cooling", "flow": "Read policy, compare three action impacts, then recommend scoped blocking with human approval."},
    "mission-conflict": {"title": "Lateral Threat: Cooling Conflict", "flow": "Read policy, compare three impacts, then report no_safe_action because isolation interrupts cooling."},
    "mission-unknown": {"title": "Missing Cooling Dependency Evidence", "flow": "Read policy, compare impacts, then report insufficient evidence. Live mode skips the LLM."},
}


def _catalog() -> dict[str, Any]:
    cases = [{"id": name, "prompt": data["prompt"], **CASE_DETAILS[name]} for name, data in agent.OFFLINE_SCENARIOS.items()]
    live = [{"id": data["scenario_id"], **CASE_DETAILS[name]} for name, data in agent.OFFLINE_SCENARIOS.items()
            if data.get("scenario_id") in LIVE_SCENARIOS]
    return {"cases": cases, "live_scenarios": live}


def _case_title(case: str | None) -> str:
    if case is None:
        return "Ready"
    for name, data in agent.OFFLINE_SCENARIOS.items():
        if case == name or case == data.get("scenario_id"):
            return CASE_DETAILS[name]["title"]
    return case or "Ready"


def _live_args() -> Any:
    """Read settings only. Credential contents are loaded after confirmed dispatch."""

    arguments = ["--config", str(PRIVATE_CONFIG)] if PRIVATE_CONFIG.is_file() else []
    args = agent._parse_args(arguments)
    agent._validate_limits(args.max_tool_calls, args.max_api_rounds, args.max_output_tokens)
    agent._validate_base_url(args.base_url)
    if not isinstance(args.model, str) or not args.model.strip() or args.max_tool_calls < 5:
        raise ValueError("A model and a budget of at least five MCP calls are required.")
    args.max_api_rounds = 1
    args.max_output_tokens = min(args.max_output_tokens, 800)
    return args


def live_configuration() -> dict[str, Any]:
    try:
        args = _live_args()
        has_key = Path(args.api_key_file).expanduser().is_file() if args.api_key_file else bool(os.environ.get("OPENAI_API_KEY"))
        return {"configured": has_key, "model": args.model, "max_output_tokens": args.max_output_tokens,
                "message": "Private configuration found." if has_key else "Set your private API key file or OPENAI_API_KEY."}
    except (ValueError, OSError, SystemExit):
        return {"configured": False, "model": None, "max_output_tokens": 800,
                "message": "Check private LLM settings. See GUIDE.md; demos and tests still work."}


def _detail(value: Any) -> str:
    text = json.dumps(sanitize_trace_value(value), indent=2, sort_keys=True, ensure_ascii=True)
    if len(text) > MAX_DETAIL_CHARS:
        return text[:MAX_DETAIL_CHARS] + "\n[Display truncated; full returned evidence is in the saved trace.]"
    return text


class Dashboard:
    """One bounded background job shared by every tab in this server session."""

    def __init__(self, mcp_url: str, *, controls: ResponseControls | None = None) -> None:
        self.mcp_url = mcp_url
        self.token = secrets.token_urlsafe(32)
        self.ready = False
        self.resetting = False
        self.task: asyncio.Task[None] | None = None
        self.process: asyncio.subprocess.Process | None = None
        self.logs: deque[dict[str, Any]] = deque(maxlen=MAX_LOGS)
        self.log_id = 0
        self.log_section: str | None = None
        self.configuration = live_configuration()
        self.job = self._idle_job()
        self.controls = controls or ResponseControls(lambda: PROJECT_ROOT / "examples" / "response_scenarios.json")
        self.approval_id: str | None = None
        self.planning_trace: dict[str, Any] | None = None
        self.response_outcome: dict[str, Any] | None = None
        self.response_trace_path: str | None = None

    @staticmethod
    def _idle_job() -> dict[str, Any]:
        return {"id": uuid4().hex[:8], "action": None, "case": None, "status": "idle", "stage": "Ready", "current_tool": None,
                                    "results": [], "tools": [], "completed_tools": 0, "expected_tools": 0,
                                    "api_requests": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
                                    "usage_available": True}

    def log(self, message: str, *, section: str | None = None) -> None:
        if section is not None and section != self.log_section:
            self._append_log(f"- [{section}] -", kind="section")
            self.log_section = section
        self._append_log(message)

    def _append_log(self, message: str, *, kind: str = "message") -> None:
        self.log_id += 1
        timestamp = datetime.now(HST).strftime("%H:%M:%S HST")
        self.logs.append({"id": self.log_id, "time": timestamp, "message": message, "kind": kind})
        LOGGER.info("[%s] %s", timestamp, message)

    def progress(self, event: dict[str, Any]) -> None:
        kind = event["event"]
        if kind == "discovery_started":
            self.job["stage"] = "Discovering MCP tools"
            self.log("Discovering read-only MCP tools.", section="MCP evidence")
        elif kind == "discovery_finished":
            self.log(f"Discovered {event['tool_count']} allowed tools.")
        elif kind == "tool_started":
            actor = event.get("actor")
            self.job.update(current_tool=event["name"], stage=actor or "Calling MCP tool")
            if actor:
                self.job["expected_tools"] = max(self.job["expected_tools"], self.job["completed_tools"] + 1)
            action = event.get("arguments", {}).get("action")
            scope = f" ({action})" if action in ACTIONS else ""
            self.log(f"Calling {event['name']}{scope}.", section=actor or "MCP evidence")
        elif kind == "tool_finished":
            self.job["tools"].append({"case": self.job["case"], "name": event["name"],
                                      "arguments": _detail(event["arguments"]), "result": _detail(event["result"]),
                                      "actor": event.get("actor")})
            self.job["completed_tools"] += 1
            self.job["current_tool"] = None
            self.log(f"{event['name']} returned {event['result'].get('status', 'unknown')}.")
        elif kind == "model_started":
            if event["live"]:
                self.job["api_requests"] += 1
                self.job.update(stage="Waiting for LLM proposal", usage_available=False)
                self.log("Calling the configured LLM once to propose a decision; no automatic retries.", section="LLM request")
            else:
                self.job["stage"] = "Scripted offline controller"
        elif kind == "model_finished" and self.job["action"] == "live":
            usage = event["usage"]
            self.job.update({key: usage[key] for key in ("input_tokens", "output_tokens", "total_tokens", "usage_available")})
            self.job["stage"] = "Validating LLM proposal"
            self.log("LLM response received; validating its proposal against the deterministic comparison.", section="Validation")
        elif kind == "model_failed":
            self.log(f"LLM request failed ({event['error_type']}); usage may be unavailable.", section="LLM request")
        elif kind == "model_validated":
            self.log(f"LLM validation: {event['code']}.", section="Validation")
        elif kind == "response_reconciling":
            self.log("Verification reply unavailable. Rechecking the same action once; no containment action is repeated.",
                     section=event["actor"])

    def snapshot(self) -> dict[str, Any]:
        return {"server": "ready" if self.ready else "starting", "mcp_url": self.mcp_url,
                "configuration": self.configuration, "resetting": self.resetting, "job": self.job, "logs": list(self.logs),
                "response": {"approval": self.controls.view(self.approval_id), "state": self.controls.state(),
                    "outcome": self.response_outcome, "trace_path": self.response_trace_path,
                    "evidence": self.controls.evidence(self.approval_id) if self.approval_id else None}}

    def start(self, action: str, case: str | None) -> bool:
        # No await between the busy check and assignment: atomic on the server loop.
        if self.resetting or (self.task is not None and not self.task.done()):
            return False
        self.controls.revoke_pending()
        self.approval_id = None
        self.planning_trace = None
        self.response_outcome = None
        self.response_trace_path = None
        cases = list(agent.OFFLINE_SCENARIOS) if action == "all" else [case]
        expected = 5 if action == "live" else (0 if action == "tests" else sum(len(agent.OFFLINE_SCENARIOS[item]["calls"]) for item in cases))
        self.job = {"id": uuid4().hex[:8], "action": action, "case": case, "status": "running",
                    "stage": "Starting", "current_tool": None, "results": [], "tools": [],
                    "completed_tools": 0, "expected_tools": expected, "api_requests": 0,
                    "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "usage_available": True}
        self.log(f"Button clicked: {action}" + (f" / {case}." if case else "."), section="Run")
        self.task = asyncio.create_task(self._run(action, cases))
        return True

    async def _run(self, action: str, cases: list[str | None]) -> None:
        try:
            if action == "tests":
                result = await asyncio.wait_for(self.run_tests(), TEST_TIMEOUT_SECONDS)
                self.job["results"].append(result)
            else:
                for case in cases:
                    self.job["case"] = case
                    self.log(f"Starting {'live' if action == 'live' else 'scripted offline'} case {case} over HTTP MCP.",
                             section=f"Scenario: {_case_title(case)}")
                    result = await asyncio.wait_for(self.run_live(case) if action == "live" else self.run_demo(case), RUN_TIMEOUT_SECONDS)
                    model_response = result.get("model_response") or {}
                    displayed = {"case": case, "status": result["status"],
                        "final_answer": result["final_answer"][:16_000], "trace_path": result.get("trace_path"),
                        "workflow": result.get("workflow"),
                        "model_proposal": model_response.get("proposal") if model_response.get("proposal_verified") else None,
                        "model_status": model_response.get("status"),
                        "model_validation": model_response.get("validation"),
                        "unverified_explanation": model_response.get("explanation") if model_response.get("status") == "accepted" else None}
                    if action == "live":
                        usage = result["api_usage"]
                        # Final trace counters remain authoritative if a progress
                        # observer was unavailable or a UI poll missed an event.
                        for key in ("input_tokens", "output_tokens", "total_tokens"):
                            self.job[key] = usage.get(key, self.job[key])
                        self.job["usage_available"] = usage["usage_available"]
                        self.job["api_requests"] = max(self.job["api_requests"], usage.get("requests_attempted", 0), len(usage.get("responses", [])),
                                                       1 if model_response.get("status") == "provider_error" else 0)
                        displayed["api_usage"] = {key: self.job[key] for key in (
                            "api_requests", "input_tokens", "output_tokens", "total_tokens", "usage_available")}
                        if model_response.get("status") == "provider_error":
                            displayed["model_error"] = {key: model_response[key] for key in (
                                "error_type", "http_status", "provider_code", "request_parameter") if model_response.get(key) is not None}
                        if model_response.get("status") == "not_requested":
                            self.log("LLM skipped: planning evidence is insufficient; no API request was made.", section="LLM request")
                    self.job["results"].append(displayed)
                    if action == "live" and case == "cooling-egress":
                        approval = self.controls.prepare(result, self.job["id"])
                        if approval:
                            self.approval_id = approval["approval_id"]
                            self.planning_trace = deepcopy(result)
                            self.log("Validated proposal awaits your action-bound decision. Approve authorizes one simulated block and rollback on failure.", section="Operator approval")
                        elif model_response.get("status") == "accepted":
                            self.log("The live proposal has no executable approval: current simulation/policy preconditions did not pass. Reset the simulation before repeating an already completed block.", section="Operator approval")
                    self.log(f"Case {case} finished: {result['status']}.", section="Result")
                    if result["status"] != "completed":
                        self.log("Stopped at the first failed case; remaining cases were not run.")
                        break
            failed = any(item["status"] != "completed" for item in self.job["results"])
            self.job.update(status="failed" if failed else "completed", stage="Awaiting operator decision" if self.approval_id else "Finished", current_tool=None)
            self.log(f"Run {self.job['status']}. API requests: {self.job['api_requests']}; "
                     + (f"total tokens: {self.job['total_tokens']}." if self.job["usage_available"] else "token usage unavailable."), section="Result")
        except asyncio.CancelledError:
            self.job.update(status="cancelled", stage="Resetting" if self.resetting else "Server shutting down", current_tool=None)
            self.log("Run cancelled by dashboard reset." if self.resetting else "Run cancelled by server shutdown.")
            raise
        except Exception as error:
            self.job.update(status="failed", stage="Stopped", current_tool=None)
            self.job["results"].append({"case": self.job["case"], "status": "failed",
                                       "final_answer": f"Run failed ({type(error).__name__}). Check server logs and private configuration; no action was taken."})
            self.log(f"Run failed ({type(error).__name__}); exception text suppressed.", section="Result")

    def _save_response_trace(self, phase: str) -> None:
        planning = self.planning_trace or {}
        evidence = self.controls.evidence(self.approval_id)
        approval = evidence.get("approval") or {}
        response_status = (self.response_outcome or {}).get("status", approval.get("status", "unavailable"))
        status = self.job["status"] if self.response_outcome else (
            "running" if response_status == "approved" else "completed" if response_status == "rejected" else "cancelled")
        summaries = {
            "approved": "Operator approval recorded; simulated execution and verification are pending.",
            "rejected": "Operator rejected the recommended action; this response made no containment change.",
            "verified": "Simulated external-flow containment was verified; cooling monitoring and the approved scope were preserved.",
            "rolled_back": "Containment failed. Rollback restored the synthetic baseline and restoration was verified. Human review is required.",
            "recovery_failed": "Containment could not be verified and restoration was not verified. Human review is required.",
            "denied": "Execution was denied; no successful containment is claimed. Human review is required.",
            "cancelled": "Response was cancelled. Containment is not assumed; inspect execution and recovery evidence.",
            "unavailable": "Response could not be verified. Human review is required.",
        }
        answer = summaries.get(response_status, "Approval is unavailable for execution; containment is not assumed.")
        if phase == "system_reset":
            answer += (" System reset restored the current synthetic baseline; previous response outcomes are historical."
                       if evidence["state"]["status"] == "ready" else
                       " Reset could not load a valid simulation source; current state is unavailable.")
        trace = {**planning, "trace_kind": "response", "status": status, "final_answer": answer,
            "planning_status": planning.get("status"), "planning_final_answer": planning.get("final_answer"),
            "response_phase": phase, "response_status": response_status,
            "operator_response": evidence, "response_outcome": self.response_outcome, "response_api_requests": 0}
        self.response_trace_path = str(write_trace(trace, PROJECT_ROOT / "runtime" / "traces"))

    def decide_response(self, decision: str, approval_id: str, job_id: str) -> bool:
        # The HTTP operator seam supplies only a decision and two bound lookup IDs.
        # Persist the decision before any MCP thread can consume its approval.
        if (self.resetting or self.task is not None and not self.task.done()
                or self.job["action"] != "live" or self.job["case"] != "cooling-egress"
                or self.job["status"] != "completed" or self.approval_id != approval_id or self.job["id"] != job_id):
            return False
        with self.controls.lock:
            result = self.controls.decide(approval_id, job_id, decision)
            if result["status"] == "denied":
                return False
            self.log(f"Button clicked: {decision}. Scope: {result['approval']['asset_id']} → {result['approval']['destination_ip']}.", section="Operator approval")
            try:
                self._save_response_trace("operator_decision")
            except (OSError, ValueError, TypeError):
                self.controls.revoke_pending()
                self.log("Decision audit could not be saved. Execution is blocked; no simulation change was made.")
                self.job["stage"] = "Execution blocked: audit unavailable"
                return False
        if decision == "reject":
            self.job["stage"] = "Recommendation rejected; simulation unchanged"
            self.log("Recommendation rejected. No execution tools or additional API requests were used.")
        else:
            self.job.update(status="running", stage="Dispatching approved simulation", current_tool=None)
            self.job["expected_tools"] += 2
            self.task = asyncio.create_task(self._run_response(result["approval"]))
        return True

    async def _run_response(self, approval: dict[str, Any]) -> None:
        try:
            self.response_outcome = await execute_approved_response(self.mcp_url, approval, progress=self.progress)
            verified = self.response_outcome["status"] == "verified"
            self.job.update(status="completed" if verified else "failed", stage=(
                "Containment verified; cooling preserved" if verified else
                "Containment failed; restoration verified" if self.response_outcome["status"] == "rolled_back" else
                "Response needs human review"), current_tool=None)
            self.log(self.job["stage"] + ". No additional API requests were made.", section="Response result")
        except asyncio.CancelledError:
            self.job.update(status="cancelled", stage="Response cancelled", current_tool=None)
            self.response_outcome = {"status": "cancelled", "simulation_only": True, "verification_passed": False,
                "human_review_required": True, "limitations": ["Response cancelled; inspect the recorded execution and recovery evidence."]}
            self.log("Response cancelled; recovery evidence recorded. Reset also restores the synthetic baseline.", section="Response result")
            raise
        except Exception as error:
            self.job.update(status="failed", stage="Response needs human review", current_tool=None)
            self.response_outcome = {"status": "unavailable", "simulation_only": True, "verification_passed": False,
                "human_review_required": True, "limitations": [f"Response controller unavailable ({type(error).__name__}); containment is not assumed."]}
            self.log("Response could not be verified. Review observed simulation state; reset restores the baseline.", section="Response result")
        finally:
            try:
                self._save_response_trace("response_finished")
            except (OSError, ValueError, TypeError):
                self.log("Response trace could not be saved. Audit evidence remains available in this server session.", section="Audit")
                if self.response_outcome:
                    self.response_outcome.setdefault("limitations", []).append("Final trace unavailable; session audit is still visible.")

    async def run_demo(self, case: str) -> dict[str, Any]:
        return await agent.run_offline_agent(case, agent.OFFLINE_SCENARIOS[case]["prompt"],
            mcp_server_url=self.mcp_url, trace_directory=PROJECT_ROOT / "runtime" / "traces", progress=self.progress)

    async def run_live(self, case: str) -> dict[str, Any]:
        args = _live_args()
        self.configuration = live_configuration()
        # Only this confirmed job reads the credential. HTTP cannot supply settings.
        config = agent.AgentConfig(model=args.model, api_key=agent.load_api_key(args.api_key_file),
            base_url=args.base_url, mcp_server_url=self.mcp_url, trace_directory=Path(args.trace_directory),
            max_tool_calls=args.max_tool_calls, max_api_rounds=1, max_output_tokens=args.max_output_tokens, scenario_id=case)
        return await agent.run_agent(config,
            f"Compare responses for synthetic scenario {case} and explain the least disruptive effective permitted choice and required approval.",
            progress=self.progress)

    async def run_tests(self) -> dict[str, Any]:
        self.job["stage"] = "Running automated tests"
        self.log("Running the fixed pytest suite command; no real LLM requests.", section="Automated tests")
        # The operator authorized this local button. It is not an MCP/model tool.
        temporary = PROJECT_ROOT / ".venv" / f"pytest-{uuid4().hex}"
        self.process = await asyncio.create_subprocess_exec(sys.executable, "-m", "pytest", "-q", "--basetemp", str(temporary),
            cwd=PROJECT_ROOT, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        output = ""
        pending_line = ""
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        try:
            assert self.process.stdout is not None
            while chunk := await self.process.stdout.read(4096):
                text = decoder.decode(chunk)
                output = (output + text)[-MAX_DETAIL_CHARS:]
                pending_line += text
                lines = pending_line.split("\n")
                pending_line = lines.pop()
                for line in lines:
                    if line.strip():
                        self.log(line[:500])
                if len(pending_line) > 2000:
                    self.log(pending_line[:500] + " [Long output line shortened.]")
                    pending_line = ""
            remaining = decoder.decode(b"", final=True)
            output = (output + remaining)[-MAX_DETAIL_CHARS:]
            if (pending_line + remaining).strip():
                self.log((pending_line + remaining)[:500])
            code = await self.process.wait()
        finally:
            if self.process.returncode is None:
                try:
                    self.process.terminate()
                except ProcessLookupError:
                    pass
                try:
                    await asyncio.wait_for(self.process.wait(), 5)
                except TimeoutError:
                    self.process.kill()
                    await self.process.wait()
            self.process = None
        return {"case": "Automated tests", "status": "completed" if code == 0 else "failed",
                "final_answer": output, "exit_code": code}

    async def _cancel_job(self) -> None:
        if self.task is not None and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass

    async def reset(self) -> bool:
        if self.resetting:
            return False
        self.resetting = True
        previous_job = self.job
        self.job["stage"] = "Resetting; cancelling active run"
        self.log("Button clicked: reset. Waiting for active run cleanup.", section="Reset")
        try:
            await self._cancel_job()
            previous_requests = previous_job["api_requests"]
            restored = self.controls.reset()
            if self.approval_id:
                try:
                    self._save_response_trace("system_reset")
                except (OSError, ValueError, TypeError):
                    LOGGER.info("Reset trace unavailable; session audit retained.")
            self.approval_id = None
            self.planning_trace = None
            self.response_outcome = None
            self.response_trace_path = None
            self.task = None
            self.job = self._idle_job()
            self.logs.clear()
            self.log_section = None
            self.log("System reset: dashboard cleared and synthetic network baseline restored." if restored["status"] == "ready"
                     else "Dashboard cleared; simulation source unavailable. Containment remains blocked.", section="Reset")
            if previous_requests:
                self.log(f"Previous run started {previous_requests} API request(s). Tokens already spent are not refunded by reset.")
            return True
        finally:
            self.resetting = False

    async def close(self) -> None:
        self.ready = False
        await self._cancel_job()
        self.controls.revoke_pending()


async def _open_when_ready(host: str, port: int, url: str) -> None:
    for _ in range(50):
        await asyncio.sleep(0.1)
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=0.2)
            writer.close()
            await writer.wait_closed()
        except (OSError, TimeoutError):
            continue
        try:
            opened = await asyncio.to_thread(webbrowser.open, url, new=2)
            if not opened:
                LOGGER.info("Open the dashboard manually at %s", url)
        except Exception as error:
            LOGGER.info("Browser opening unavailable (%s); open %s manually.", type(error).__name__, url)
        return


def add_dashboard(app: Starlette, *, host: str, port: int, mcp_path: str, open_browser: bool = True,
                  controls: ResponseControls | None = None) -> Starlette:
    """Retain the SDK app's lifespan and MCP routes on the same HTTP listener."""

    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("The operator dashboard must bind to a loopback address; use --headless for other HTTP bindings.")
    if (type(port) is not int or not 1 <= port <= 65535 or not isinstance(mcp_path, str)
            or not re.fullmatch(r"/[A-Za-z0-9/_-]{1,127}", mcp_path) or mcp_path.rstrip("/") in {"/api/state", "/api/run"}):
        raise ValueError("Use a valid port and a distinct absolute MCP endpoint path.")
    address = f"[{host}]" if host == "::1" else host
    url = f"http://{address}:{port}"
    controller = Dashboard(url + mcp_path, controls=controls)
    app.state.dashboard = controller
    authorities = {f"{item}:{port}" for item in ("127.0.0.1", "localhost", "[::1]")}
    if port == 80:
        authorities.update({"127.0.0.1", "localhost", "[::1]"})
    origins = {f"http://{item}" for item in authorities}

    def authorized(request: Request, *, require_token: bool = True) -> bool:
        return (request.headers.get("host") in authorities
                and ("origin" not in request.headers or request.headers["origin"] in origins)
                and (not require_token or secrets.compare_digest(request.headers.get("x-dashboard-token", "").encode("utf-8"), controller.token.encode("ascii"))))

    async def home(request: Request) -> Any:
        if not authorized(request, require_token=False):
            return JSONResponse({"error": "Local dashboard access only."}, status_code=403)
        bootstrap = json.dumps({"token": controller.token, **_catalog()}).replace("<", "\\u003c")
        nonce = secrets.token_urlsafe(16)
        html = Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8").replace("__BOOTSTRAP__", bootstrap).replace("__NONCE__", nonce)
        return HTMLResponse(html, headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY",
            "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})

    async def state(request: Request) -> Any:
        if not authorized(request):
            return JSONResponse({"error": "Dashboard token and local origin required."}, status_code=403)
        return JSONResponse(controller.snapshot(), headers={"Cache-Control": "no-store"})

    async def run(request: Request) -> Any:
        if not authorized(request):
            return JSONResponse({"error": "Dashboard token and local origin required."}, status_code=403)
        body = bytearray()
        try:
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_BODY_BYTES:
                    return JSONResponse({"error": "Request too large."}, status_code=413)
                body.extend(chunk)
            data = decode_json(body.decode("utf-8"))
        except (ValueError, RecursionError):
            return JSONResponse({"error": "Use a valid JSON request."}, status_code=400)
        if isinstance(data, dict) and data.get("action") in ("approve", "reject"):
            if (set(data) != {"action", "approval_id", "job_id"}
                    or not isinstance(data["approval_id"], str) or not re.fullmatch(r"[a-f0-9]{32}", data["approval_id"])
                    or not isinstance(data["job_id"], str) or not re.fullmatch(r"[a-f0-9]{8}", data["job_id"])):
                return JSONResponse({"error": "Use the displayed approval and run identifiers only."}, status_code=400)
            if not controller.ready:
                return JSONResponse({"error": "Server is not ready."}, status_code=503)
            if not controller.decide_response(data["action"], data["approval_id"], data["job_id"]):
                return JSONResponse({"error": "Approval expired, changed, consumed, or another run is active. Review current status."}, status_code=409)
            return JSONResponse({"job_id": controller.job["id"]}, status_code=202 if data["action"] == "approve" else 200)
        if not isinstance(data, dict) or set(data) - {"action", "case", "confirmed"}:
            return JSONResponse({"error": "Only action, case, and confirmed are accepted."}, status_code=400)
        action, case = data.get("action"), data.get("case")
        valid = (action == "demo" and isinstance(case, str) and case in agent.OFFLINE_SCENARIOS
                 or action == "live" and isinstance(case, str) and case in LIVE_SCENARIOS and data.get("confirmed") is True
                 or action in ("all", "tests", "reset") and case is None)
        if not valid:
            return JSONResponse({"error": "Choose a listed case; live runs require explicit confirmation."}, status_code=400)
        if not controller.ready:
            return JSONResponse({"error": "Server is not ready."}, status_code=503)
        if action == "reset":
            if not await controller.reset():
                return JSONResponse({"error": "Reset is already in progress."}, status_code=409)
            return JSONResponse({"job_id": controller.job["id"], "reset": True})
        if action == "live":
            controller.configuration = live_configuration()
            if not controller.configuration["configured"]:
                return JSONResponse({"error": "Configure the private model and key before a live run."}, status_code=409)
        if not controller.start(action, case):
            controller.log("Button click rejected: another run is active.")
            return JSONResponse({"error": "Another run is active."}, status_code=409)
        return JSONResponse({"job_id": controller.job["id"]}, status_code=202)

    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application: Starlette) -> Any:
        async with original_lifespan(application) as original_state:
            controller.ready = True
            controller.log(f"Dashboard ready at {url}. Read-only planning and operator-approved synthetic controls; LLM not contacted.", section="Server")
            browser_task = asyncio.create_task(_open_when_ready(host, port, url)) if open_browser else None
            try:
                yield original_state
            finally:
                if browser_task is not None:
                    browser_task.cancel()
                    try:
                        await browser_task
                    except asyncio.CancelledError:
                        pass
                await controller.close()

    app.router.lifespan_context = lifespan
    app.router.routes.extend([Route("/", home), Route("/api/state", state), Route("/api/run", run, methods=["POST"])])
    return app
