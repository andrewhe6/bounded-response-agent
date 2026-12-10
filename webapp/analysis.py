"""The analysis: capture the connected system's evidence, run Investigation and then Response, request approval.

One analysis makes one attempt per stage within decision 0002's model budget. A proposal only
waits for the operator; nothing here changes the system. Everything about the system comes from
the connector (`self.connector`).
"""

from __future__ import annotations

import asyncio
import inspect
import json
import secrets
from copy import deepcopy
from time import monotonic
from datetime import datetime, timezone
from typing import Any

from mcp import Client
from starlette.requests import Request
from starlette.responses import JSONResponse

from product import autonomy, response, flowgraph, flowmap, investigation, timing
from product import option_kinds
from product import steps as agent_steps
from product import watch as watch_loop
from product.approvals import approvals
from webapp import deps, permanence
from webapp.state import Stage


BOUNDARY_SECONDS = 5  # SPEED-4: how long an analysis holds at its boundary for an approval to be sent again


class Analysis(Stage):
    """Investigation and Response over a capture; the routes `/api/investigation`, `/api/response` and the start."""

    def reviewed_map(self) -> dict[str, Any] | None:
        """The system's pinned map (S3), or None: a draft or an unpinned map never counts."""
        try:
            found = self.connector.pinned_map()
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            return None
        return found.get("map") if found.get("status") == "pinned" else None

    def capture_graph(self, evidence: Any) -> dict[str, Any] | None:
        """S1: a capture's flow graph (the events it holds), with the watch's latest counters and
        container reads; None when the connector can't give it."""
        try:
            return flowgraph.from_capture(self.connector, evidence, self.watch.last_metrics, self.watch.last_runtime)
        except (ValueError, KeyError, TypeError, AttributeError):
            return None

    def flow_review(self, evidence: Any):
        """S4: what Response's comparison is reviewed against: the capture's graph, the watch's own graph of
        the run, so that a flow seen hours ago adds caution too (Z5d), and the pinned map."""
        graph, run, reviewed = self.capture_graph(evidence), self.run_graph(), self.reviewed_map()
        return lambda comparison: flowmap.review(comparison, graph, reviewed, run)

    def carried(self) -> dict[str, Any]:
        """What a capture freezes of earlier in the run (D48): the controls whose follow-up found their unit
        contained (Z5f), the watch's own record of the run (Z5c), and the events Bounded Response's own controls
        and probes made, as the executor named them (FIX-15)."""
        own = sorted(self.watch.named_own)
        return {"answered": deepcopy(self.answered), "run": deepcopy(self.watch.run_notes),
                **({"own": {"run_id": self.watch.scanner.run_id, "events": own}} if own else {})}

    def takes_carried(self, capture: Any) -> dict[str, Any]:
        """The keyword, for a connector whose capture takes it."""
        return {"carried": self.analysis_carried} if "carried" in inspect.signature(capture).parameters else {}

    async def proposal_is_current(self) -> bool:
        proposal = self.response_state["proposal"]
        report = self.investigation_state["report"]
        mode = self.connector.id
        if (proposal is None or report is None or self.investigation_state["status"] != "completed"
                or self.investigation_state.get("mode") != mode or report.get("mode") != mode
                or proposal.get("mode") != mode):
            return False
        try:
            # The connector checks the bindings, the capture and a fresh read of the system.
            current = await self.connector.proposal_current(proposal, report, self.proposal_evidence)
            return (current is True
                    # Reads yield to other requests: do not accept a replaced handoff/proposal.
                    and self.response_state["proposal"] is proposal
                    and self.investigation_state["report"] is report and self.investigation_state["status"] == "completed"
                    and self.investigation_state.get("mode") == mode
                    and datetime.now(timezone.utc) < datetime.fromisoformat(proposal["expires_at"]))
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            return False

    def stale_reason(self, proposal: dict[str, Any] | None) -> str:
        """Why a proposal stopped being current: its time ran out, or the evidence under it changed."""
        try:
            expired = datetime.now(timezone.utc) >= datetime.fromisoformat((proposal or {})["expires_at"])
        except (KeyError, TypeError, ValueError):
            expired = False
        return "expired" if expired else "evidence_changed"

    async def investigation_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        budget = self.app.state.analysis_budget
        return JSONResponse({**deepcopy(self.investigation_state), "analysis_running": self.analysis_running(),
                             "usage": budget.view() if budget is not None else None},
                            headers={"Cache-Control": "no-store"})

    async def run_investigation_worker(self, run_id: str, minutes: int, evidence) -> None:
        def on_progress(entry: dict[str, Any]) -> None:
            self.investigation_state["trace"].append(entry)
            self.time_trace("investigation", entry)
            self.trace_steps("investigation", entry)
            if entry.get("stage") == "model_request":
                self.investigation_state["api_rounds"] = entry["round"]
                self.investigation_state["message"] = f"Model round {entry['round']} is assessing evidence."
            elif entry.get("stage") == "tool_result" and entry.get("selected_by") == "model":
                self.investigation_state["model_tool_calls"] += 1
                self.investigation_state["message"] = f"Model selected {entry['tool']}."

        try:
            async with Client(self.mcp) as mcp_client:
                # The evidence is read through the connector's capture-bound MCP tools (P2.3b).
                evidence_client = self.connector.evidence_client(mcp_client, evidence)
                result = await deps.run_live_investigation(evidence_client, run_id, minutes, on_progress)
            if result["status"] == "completed":
                if not await evidence.is_current():
                    result = {**result, "status": "stale_run", "report": None,
                              "message": "Evidence changed during monitoring. Rerun Investigation."}
                else:
                    deps.RuntimeJournal().append("reports", result["report"])
            self.investigation_state.update({key: result[key] for key in ("status", "message", "report",
                                                        "trace", "api_rounds", "model_tool_calls", "model")})
            self.investigation_state["retryable"] = result.get("retryable", False)
            self.investigation_state["retry_after"] = result.get("retry_after")  # RUN-6: the provider's wait
        except ValueError as error:
            self.investigation_state.update({"status": "unavailable", "message": str(error), "report": None,
                                       "retryable": False})
        except Exception:
            self.investigation_state.update({"status": "unavailable",
                                       "retryable": False,
                                       "message": "The Investigation could not complete or save its report.", "report": None})

    def no_retry(self, state: dict[str, Any]) -> None:
        """An analysis makes one attempt per stage; a transient failure says how to try again."""
        if state.get("retryable"):
            state["message"] = f"{state['message']} No proposal."

    async def run_analysis_worker(self, run_id: str, minutes: int, evidence) -> None:
        """Investigation, then Response, once each, within the run's model budget (decision 0002).

        A stage that fails is not retried: every retry would spend model calls. When Investigation sets
        response_review false, Response records continued monitoring without a model call.
        """
        self.investigation_state.update({"status": "running", "trace": [], "api_rounds": 0, "model_tool_calls": 0,
                                   "message": "The Investigation agent is reading evidence."})
        following = self.last_follow_up if investigation.FOLLOW_UP.get() is not None else None
        self.observe_deeper()  # OPT-5a: deeper reads for this task alone, after a gather of evidence
        self.analysis_incident = self.incidents.current_id()  # SPEED-1: the incident this analysis's times go to
        # SPEED-3c: the Response agent's input, worked out while the Investigation agent runs
        self.response_ready = None
        early = None if following is not None else asyncio.create_task(self.prepare_response(evidence, minutes))
        began = timing.now_utc()
        await self.run_investigation_worker(run_id, minutes, evidence)
        self.time_stage("investigation", began, timing.now_utc(), str(self.investigation_state["status"]))
        for words in agent_steps.report_words(self.investigation_state.get("report") or {}):
            self.step("investigation", words)
        self.note_investigation_outcome()
        if self.investigation_state["status"] != "completed" or self.investigation_state["report"] is None:
            self.no_retry(self.investigation_state)
            self.response_state["message"] = "Analysis stopped at Investigation. See its status."
            if following is not None:  # Q27b: Detection's check alone decides, and says so
                self.watch.follow_up_failed(self.investigation_state)  # Z1b: the flags it covered wait again
                spent = self.app.state.analysis_budget  # FINAL-02: its own budget, or the system's for the day
                await self.decide_follow_up(following, None, (spent.spent_words() if spent is not None else
                                                              "the analysis's model budget was spent")
                                            if self.investigation_state["status"] == "budget_exhausted"
                                            else f"the Investigation agent ended {self.investigation_state['status']}")
                self.time_follow_up(began)
            return
        if following is not None and not await self.decide_follow_up(following, self.investigation_state["report"]):
            self.time_follow_up(began)
            # Contained, or a side effect answered by the undo's proposal. A contained finding is about the
            # action's target alone, so what was flagged elsewhere gets an analysis of its own (Z1).
            if (self.last_follow_up or {}).get("finding") == "contained":
                self.watch.give_back(lambda item: self.flagged_elsewhere(following, item))
            return
        if following is not None:
            self.time_follow_up(began)
        if early is not None:
            self.response_ready = await early
        if not await self.boundary(evidence):
            return
        with self.deciding_incident(self.analysis_incident, "the Response agent"):
            await self.respond_and_decide()

    async def respond_and_decide(self) -> None:
        """The Response agent, then the Policy Gate, bounded autonomy and the request: what decides the incident."""
        began = timing.now_utc()
        try:
            reply = await self.begin_response()
            if reply.status_code == 202:
                await self.slot().response_task  # SPEED-4: this analysis's own Response task
            elif self.response_state["status"] == "idle":
                self.response_state.update({"status": "unavailable", "message": json.loads(reply.body)["error"]})
        except Exception:
            self.response_state.update({"status": "unavailable", "proposal": None,
                                        "message": "Analysis could not start Response. Analyze the current run again."})
            return
        self.time_stage("response", began, timing.now_utc(), str(self.response_state["status"]))
        if self.response_state["status"] == "completed" and self.response_state.get("proposal"):
            for words in agent_steps.proposal_words(self.response_state["proposal"]):
                self.step("response", words)
        self.no_retry(self.response_state)
        self.note_response_outcome()
        # FIX-7: what it answers, for the flags that follow; nothing asked for a control that holds there now, or, beside
        # the page's analysis, for the request the page's already waits for; and a request for the same action and
        # target keeps its ID.
        self.remember_answered()
        if self.already_held() or self.joins_the_page_request():
            return
        self.keep_waiting_id()
        # Q11 (D34): one policy gate judges the request first; a denied one or a recommendation stops here.
        began = timing.now_utc()
        judged = self.judge_proposal()
        self.time_stage("gate", began, timing.now_utc(), str((self.response_state.get("gate") or {}).get("outcome") or ""))
        verdict = (self.response_state.get("proposal") or {}).get("gate") or self.response_state.get("gate") or {}
        if verdict.get("outcome"):
            self.step("gate", f"the Policy Gate judged it {verdict['outcome']}: {str(verdict.get('reason') or '')[:160]}")
        if not judged:
            return
        # Bounded autonomy (D11) acts only here, inside an analysis; otherwise the operator decides.
        began = timing.now_utc()
        if await self.try_autonomy():
            self.time_stage("automatic", began, timing.now_utc(), str((self.response_state.get("proposal") or {}).get("action")))
            return
        await self.request_approval()

    async def prepare_response(self, evidence: Any, minutes: int) -> dict[str, Any] | None:
        """SPEED-3c: Response's view of the capture the Investigation agent reads, and its preflight on it (the reads,
        the comparison, the flow review, the precedents and the Policy Gate's outcome for each option), while the
        Investigation agent runs; None when it can't be worked out (Response then reads it itself)."""
        began = timing.now_utc()
        try:
            capture = self.connector.response_capture
            end = getattr(evidence, "end", None)
            if end is None or not hasattr(end, "isoformat"):
                return None
            base = {"base": evidence} if "base" in inspect.signature(capture).parameters else {}
            seen = await capture(minutes, end=end.isoformat(), anomalies=self.analysis_anomalies, **base,
                                 **self.takes_carried(capture))
            settings = deps.load_settings()
            async with Client(self.mcp) as mcp_client:
                client = self.connector.evidence_client(mcp_client, seen)
                tokens = (response.FLOW_REVIEW.set(self.flow_review(seen)), response.GATE_VIEW.set(self.gate_view(seen)),
                          response.PRECEDENTS.set(self.precedents_reader(mcp_client, seen)))
                try:
                    bundle = await response.ResponseRunner(None, client, settings).prepare(minutes=minutes)
                finally:
                    response.PRECEDENTS.reset(tokens[2])
                    response.GATE_VIEW.reset(tokens[1])
                    response.FLOW_REVIEW.reset(tokens[0])
        except Exception:  # noqa: BLE001 - Response reads it itself, as before
            return None
        if "failed" in bundle:
            return None
        self.time_stage("response_ready", began, timing.now_utc(), "worked out beside the Investigation agent")
        return {"evidence": seen, "bundle": bundle}

    def gate_view(self, evidence: Any) -> Any:
        """SPEED-3c: the Policy Gate's outcome for each option of a comparison, on this capture's pinned policy, for
        the Response agent to read as data; the proposal it makes is judged again, as always."""
        def judged(comparison: dict[str, Any]) -> dict[str, Any]:
            found: dict[str, Any] = {}
            for item in comparison.get("candidates") or []:
                action = item.get("action")
                if type(action) is not str or option_kinds.changes_nothing(action, self.connector.catalog):
                    continue
                target = item.get("target") or next(iter(item.get("targets") or []), "")
                verdict = self.judge_now({"action": action, "target": target, "parameters": item.get("parameters") or {},
                                          "duration_seconds": item.get("duration_seconds")}, evidence)
                found[action] = {"target": target, "outcome": verdict.get("outcome"),
                                 "reason": str(verdict.get("reason") or "")[:200]}
            return found
        return judged

    async def boundary(self, evidence: Any) -> bool:
        """SPEED-4: between the Investigation and the Response agents, an approval that waits for this analysis goes
        first (FIX-10's hold, the clients sending it again every 2 s), and a control another analysis runs ends first.
        This analysis's state is kept aside meanwhile and put back after; when a control changed the system under its
        capture, the analysis stops as stale, and the watch reads again. False when it stopped. An analysis beside the
        page's never holds an approval up."""
        side = self.slot().side

        def controlling() -> bool:
            return self.executor_state["status"] in {"running", "ready"} or self.rollback_state["status"] == "running"

        def holding() -> bool:
            return not side and self.approval_held()
        if not holding() and not controlling():
            return True
        approved = holding()
        began, runs = timing.now_utc(), dict(self.control_runs)
        kept = (deepcopy(self.investigation_state), deepcopy(self.response_state), self.proposal_evidence)
        self.at_boundary = True
        try:
            deadline = monotonic() + BOUNDARY_SECONDS
            while monotonic() < deadline or controlling():
                if not side:
                    await self.drain_answers()  # DASH-11: the answers that waited for this boundary go now
                if not holding() and not controlling():
                    break
                await asyncio.sleep(0.2)
        finally:
            self.at_boundary = False
        for state, saved in zip((self.investigation_state, self.response_state), kept[:2]):
            state.clear()
            state.update(saved)
        self.proposal_evidence = kept[2]
        if self.control_runs == runs:
            return True
        which = "an approved control" if approved else "a control"
        self.time_stage("waited", began, timing.now_utc(), f"the analysis, while {which} ran")
        try:
            current = await evidence.is_current()
        except Exception:
            current = False
        if current:
            return True
        self.investigation_state.update({"status": "stale_run", "report": None,
                                         "message": f"{which.capitalize()} changed the system during this analysis; "
                                                    "it is read again."})
        self.response_state["message"] = f"Analysis stopped: {which} changed the system under it."
        self.incident("investigation_stopped", f"the analysis stopped after {which} changed the system under it; the "
                                               "watch reads it again")
        return False  # the watch tries a stale analysis once more (watch_state.STALE)

    def time_follow_up(self, began: Any) -> None:
        """SPEED-1: a follow-up, from its analysis's start to its finding (and DASH-2's step)."""
        found = self.last_follow_up or {}
        if found.get("finding"):
            self.step("investigation", f"follow-up of {found.get('action')} on {found.get('target')}: "
                                       f"{found['finding']}" + (f": {agent_steps.quoted(found['summary'])}"
                                                               if found.get("summary") else ""))
        self.time_stage("follow_up", began, timing.now_utc(), str((self.last_follow_up or {}).get("finding") or ""))

    def note_investigation_outcome(self) -> None:
        """Add Investigation's outcome to the open incident."""
        report = self.investigation_state.get("report")
        if self.investigation_state["status"] == "completed" and report:
            self.incident("assessed", f"the Investigation agent assessed the activity as {report['risk_level']} "
                                      f"({report['confidence']} confidence): {report['assessment']}",
                          stage="assessed", run_id=report["run_id"],
                          refs={"reports": [report["report_id"]], "events": report["event_ids"]})
        else:
            self.incident("investigation_stopped", f"the Investigation agent stopped ({self.investigation_state['status']}): "
                                             f"{self.investigation_state.get('message', '')}")

    def note_response_outcome(self) -> None:
        """Add Response's outcome to the open incident; continued monitoring closes it."""
        proposal = self.response_state.get("proposal")
        if self.response_state["status"] != "completed" or not proposal:
            self.incident("response_stopped", f"the Response agent stopped ({self.response_state['status']}): "
                                              f"{self.response_state.get('message', '')}")
            return
        refs = {"proposals": [proposal["proposal_id"]], "events": proposal["event_ids"]}
        if proposal["action"] == self.connector.catalog.MONITORING:
            self.incident("proposed", f"the Response agent's {proposal['proposal_id']}: continue monitoring; no control "
                                      "changes", stage="proposed", refs=refs, action=proposal["action"])
            self.close_incident("monitoring", "Bounded Response keeps monitoring; nothing needed a response")
            return
        if self.take_observe(proposal):  # OPT-5 (D82): a choice that changes nothing runs at once
            return
        fixed = proposal.get("fixed_order")  # Z1a: trusted code's own pick, after a reply it couldn't use
        who = (f"the Response agent's reply couldn't be used ({fixed['why']}), so trusted code" if fixed
               else "the Response agent")
        self.incident("proposed", f"{who} proposes, in {proposal['proposal_id']}, {proposal['action']} -> "
                                  f"{proposal['target']}", stage="proposed", refs=refs, action=proposal["action"])

    async def request_approval(self) -> None:
        """C6a: an approval-required proposal is put to the operator through MCP; in Observe only it
        stays a proposal on the record (D17)."""
        proposal = self.response_state["proposal"]
        if (self.response_state["status"] != "completed" or proposal is None
                or proposal.get("mode") != self.connector.id or proposal.get("approval_required") is not True):
            return
        if self.autonomy_mode == autonomy.OBSERVE:
            self.watch.note("agent", f"Observe only: {proposal['action']} is proposed for the record; "
                                     "nothing runs while Bounded Response observes only")
            self.incident("observed_only", f"Observe only: {proposal['action']} is proposed for the record; "
                                           "no approval is requested", refs={"proposals": [proposal["proposal_id"]]})
            return
        try:
            async with Client(self.mcp) as mcp_client:
                reply = await mcp_client.call_tool("request_operator_approval",
                                                      {"proposal_id": proposal["proposal_id"]})
            if reply.is_error or type(reply.structured_content) is not dict:
                raise ValueError
            result = reply.structured_content
        except Exception:
            result = {"status": "unavailable", "proposal_id": proposal["proposal_id"],
                      "limitations": ["The approval request could not be recorded."]}
        if self.response_state["proposal"] is proposal:
            self.response_state["approval_request"] = result
        if result.get("status") != "unavailable":
            self.time_stage("request", timing.now_utc(), None, proposal["action"])

    async def analysis_start(self, request: Request) -> Any:
        """Analyze now: Investigation, then Response, on the operator's click. The watch logs it."""
        reply = await self.start_investigation(request)
        task = getattr(self.app.state, "analysis_task", None)
        if (reply.status_code == 202 and task is not None and not task.done()
                and self.investigation_state["status"] != "unavailable"):
            self.watch.manual_started(self.where(request))
            task.add_done_callback(lambda _task: self.watch.manual_finished(self.watch_stages()))
        return reply

    async def start_investigation(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        if self.stage_start_lock.locked():
            return JSONResponse({"error": "An instance start is already active."}, status_code=409)
        async with self.stage_start_lock:
            return await self.prepare_investigation(request)

    def investigation_busy(self) -> JSONResponse | None:
        """Why Investigation can't start now, as the 409 to return, or None."""
        if getattr(self, "paused", False):
            return JSONResponse({"error": "This instance is disabled: enable it to analyze."}, status_code=409)
        if self.analysis_running() or self.investigation_state["status"] == "running":
            return JSONResponse({"error": "An Investigation run is already active."}, status_code=409)
        if self.response_state["status"] == "running":
            return JSONResponse({"error": "Wait for the Response agent to finish before running Investigation again."}, status_code=409)
        if self.executor_state["status"] == "running" or self.rollback_state["status"] == "running":
            return JSONResponse({"error": "Wait for the Execution agent to finish before running Investigation again."}, status_code=409)
        if self.watch.day_budget.spent():  # FINAL-02 (D85): no model call until the day's budget frees
            why = self.watch.day_budget.words()
            return JSONResponse({"error": f"{why[0].upper()}{why[1:]}."}, status_code=409)
        return None

    async def prepare_investigation(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        busy = self.investigation_busy()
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
            return JSONResponse({"error": str(error) or "Invalid Investigation request."}, status_code=400)
        return await self.launch_investigation(data["minutes"], settings)

    async def launch_investigation(self, minutes: int, settings, *, auto: bool = False, decide: bool = True) -> Any:
        """Start the analysis (Investigation, then Response) on validated input, under stage_start_lock.

        `decide=False` runs Investigation alone; only the test seam below asks for that.
        """
        mode = self.connector.id
        # Q12 (D36): a proposal still waiting for the operator moves to the inbox instead of being
        # replaced, so Bounded Response goes on analyzing new activity while it waits; with its analysis's
        # budget (FIX-14), which a re-think after its rejection spends.
        self.park_waiting()
        self.app.state.analysis_budget = None  # until this run has its own: a failed capture spends nothing
        self.clear_response(f"{mode.capitalize()} investigation only.")
        self.investigation_state.update({"status": "running", "mode": mode, "report": None, "trace": [],
                                   "retryable": False,
                                   "message": f"Capturing {mode} evidence.", "api_rounds": 0,
                                   "model_tool_calls": 0, "model": settings.model})
        try:
            # The run's anomalies so far are frozen into this analysis's evidence (N5c); Response's
            # capture gets the same ones, so both bind one digest.
            self.analysis_anomalies = self.watch.detector.evidence(self.watch.scanner.run_id or "")
            self.analysis_carried = self.carried()
            evidence = await self.connector.capture(minutes, anomalies=self.analysis_anomalies,
                                                    **self.takes_carried(self.connector.capture))
            self.analysis_evidence = evidence
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.clear_response(f"{mode.capitalize()} investigation only.")
            self.investigation_state.update({"status": "unavailable", "mode": mode, "report": None,
                                       "trace": [], "message": str(error), "api_rounds": 0,
                                       "model_tool_calls": 0, "model": settings.model})
            return JSONResponse(deepcopy(self.investigation_state), status_code=202)
        self.clear_response("The Response agent runs after the Investigation agent; any control needs your exact approval.")
        self.investigation_state.update({"status": "running", "mode": mode, "message": "The Investigation agent is reading evidence.",
                                   "retryable": False,
                                   "trace": [], "report": None, "api_rounds": 0,
                                   "model_tool_calls": 0, "model": settings.model})
        # An analysis shares one model budget between Investigation and Response (decision 0002, P2.4d), each call
        # also reserved against the system's budget for the day (FINAL-02); an automatic one also gets a tight round
        # cap per stage. The Response task inherits both, because tasks copy the context they start in.
        self.app.state.analysis_budget = investigation.RunBudget(on_spend=self.count_model_use,
                                                                 day=self.watch.day_budget)
        budget_token = investigation.RUN_BUDGET.set(self.app.state.analysis_budget)
        cap_token = investigation.ROUND_CAP.set(watch_loop.AUTO_ROUNDS) if auto else None
        try:
            self.app.state.investigation_task = asyncio.create_task(
                self.run_analysis_worker(evidence.run_id, minutes, evidence) if decide else
                self.run_investigation_worker(evidence.run_id, minutes, evidence))
        finally:
            if cap_token is not None:
                investigation.ROUND_CAP.reset(cap_token)
            investigation.RUN_BUDGET.reset(budget_token)
        if decide:
            self.app.state.analysis_task = self.app.state.investigation_task
        return JSONResponse({**deepcopy(self.investigation_state), "analysis_running": self.analysis_running()},
                            status_code=202,
                            headers={"Cache-Control": "no-store"})

    async def response_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        proposal = self.response_state["proposal"]
        # The check reads the system, so a review or a choice can replace the proposal meanwhile: only
        # the proposal that was checked may be marked stale, never its successor (mark_stale checks).
        if self.response_state["status"] == "completed" and not await self.proposal_is_current():
            self.mark_stale(proposal)
        return JSONResponse({**deepcopy(self.response_state), "deciding": self.deciding_for(self.response_state.get("proposal")),
                             "joined": self.joined_view(self.response_state.get("proposal")),
                             # OPT-7 (D74): why the proposal's change can't be undone, if it can't
                             "no_undo": permanence.no_undo(self.connector.catalog, (proposal or {}).get("action"))},
                            headers={"Cache-Control": "no-store"})

    async def run_response_worker(self, report: dict[str, Any], digest: str, evidence) -> None:
        def on_progress(entry: dict[str, Any]) -> None:
            self.response_state["trace"].append(entry)
            self.time_trace("response", entry)
            self.trace_steps("response", entry)
            if entry.get("stage") == "model_request":
                self.response_state["api_rounds"] = entry["round"]
                self.response_state["message"] = f"Response model round {entry['round']} is comparing actions."
            elif entry.get("stage") == "tool_result" and entry.get("selected_by") == "model":
                self.response_state["model_tool_calls"] += 1
                self.response_state["message"] = f"Response model selected {entry['tool']}."

        try:
            review = response.FLOW_REVIEW.set(self.flow_review(evidence))
            ready = getattr(self, "response_ready", None)
            early = response.PREPARED.set(ready["bundle"] if ready is not None and ready["evidence"] is evidence else None)
            gated = response.GATE_VIEW.set(self.gate_view(evidence))
            plan = response.APPROVED_PLAN.set(self.plan_view())  # Q13: an approved plan's next step
            # FIX-13 (D75): flags re-raised after a rejection: the rejected options are shown and never picked again
            rejected = self.take_reraise_rejections()
            excluded = response.REJECTIONS.set(rejected) if rejected else None
            unavailable = response.OBSERVE_UNAVAILABLE.set(self.observe_unavailable())  # OPT-5
            try:
                async with Client(self.mcp) as mcp_client:
                    evidence_client = self.connector.evidence_client(mcp_client, evidence)
                    past = response.PRECEDENTS.set(self.precedents_reader(mcp_client, evidence))  # U2
                    try:
                        result = await deps.run_live_response(evidence_client, report, digest, on_progress)
                    finally:
                        response.PRECEDENTS.reset(past)
            finally:
                if excluded is not None:
                    response.REJECTIONS.reset(excluded)
                response.OBSERVE_UNAVAILABLE.reset(unavailable)
                response.APPROVED_PLAN.reset(plan)
                response.GATE_VIEW.reset(gated)
                response.PREPARED.reset(early)
                response.FLOW_REVIEW.reset(review)
            if result.get("fixed"):  # Z1a: its reply couldn't be used, so trusted code's pick is offered
                result = {**result, "status": "completed", "proposal": result["fixed"], "retryable": False,
                          "message": result["fixed"]["agent_note"]}
            if result["status"] == "completed":
                catalog = evidence.references.catalog()
                stale = (not await evidence.is_current() or evidence.digest() != digest
                         or result["proposal"].get("mode") != self.connector.id
                         or result["proposal"].get("proposal_only") is not True)
                if (stale
                        or self.investigation_state["report"] is None
                        or self.investigation_state["report"]["report_id"] != report["report_id"]
                        or catalog.get("sha256") != result["proposal"]["policy_sha256"]):
                    result = {**result, "status": "stale_evidence", "proposal": None,
                              "message": "The replay or policy changed during Response review."}
                else:
                    proposal = result["proposal"]
                    # RUN-5: recorded first; a journal that can't be written (a full disk) offers nothing
                    deps.RuntimeJournal().append("audit", {
                        "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "event_type": "response_proposed", "subject_id": proposal["proposal_id"],
                        "details": f"{proposal['action']} target={proposal['target'] or 'none'} "
                                   f"report={report['report_id']}"
                                   + (" selected_by=application"
                                      if proposal.get("selected_by") == "application" else "")})
                    approvals.offer(proposal, deps.RuntimeJournal())
            self.response_state.update({key: result[key] for key in (
                "status", "message", "proposal", "trace", "api_rounds", "model_tool_calls", "model")})
            self.response_state["retryable"] = result.get("retryable", False)
            self.response_state["retry_after"] = result.get("retry_after")
        except Exception:
            self.response_state.update({"status": "unavailable",
                                        "retryable": False,
                                        "message": "The Response agent could not complete or record its proposal.",
                                        "proposal": None})

    async def investigation_only(self, minutes: int = 5) -> Any:
        if self.stage_start_lock.locked():
            return JSONResponse({"error": "An instance start is already active."}, status_code=409)
        async with self.stage_start_lock:
            busy = self.investigation_busy()
            if busy is not None:
                return busy
            return await self.launch_investigation(minutes, deps.load_settings(), decide=False)

    async def response_only(self) -> Any:
        if self.stage_start_lock.locked():
            return JSONResponse({"error": "An instance start is already active."}, status_code=409)
        async with self.stage_start_lock:
            if self.analysis_running():
                return JSONResponse({"error": "An analysis run is already active."}, status_code=409)
            return await self.begin_response()

    async def begin_response(self) -> Any:
        """Start Response on the accepted Investigation report; the analysis worker calls this."""
        if (self.investigation_state["status"] == "running" or self.response_state["status"] == "running"
                or self.executor_state["status"] == "running" or self.rollback_state["status"] == "running"):
            return JSONResponse({"error": "An instance run is already active."}, status_code=409)
        if self.investigation_state["status"] != "completed" or self.investigation_state["report"] is None:
            return JSONResponse({"error": "An accepted Investigation report is required."}, status_code=400)
        report = deepcopy(self.investigation_state["report"])
        if self.investigation_state.get("mode") != self.connector.id or report.get("mode") != self.connector.id:
            return JSONResponse({"error": "Investigation and Response modes do not match."}, status_code=409)
        try:
            settings = deps.load_settings()
        except ValueError as error:
            return JSONResponse({"error": str(error)}, status_code=400)
        self.clear_response("The Response agent is reading evidence.")
        self.response_state.update({"status": "running", "model": settings.model})
        try:
            capture = self.connector.response_capture
            ready = getattr(self, "response_ready", None)
            if (ready is not None and ready["evidence"].digest() == report.get("evidence_digest")
                    and ready["evidence"].run_id == report["run_id"] and ready["bundle"]["minutes"] == report["window_minutes"]
                    and ready["bundle"]["events_result"]["window_end"] == report["window_end"]):
                evidence = ready["evidence"]  # SPEED-3c: Response's view, read while the Investigation agent ran
            else:
                self.response_ready = None
                # Q16: Response reads the capture Investigation read, where the connector can hand it on.
                base = ({"base": self.analysis_evidence}
                        if "base" in inspect.signature(capture).parameters else {})
                evidence = await capture(report["window_minutes"], end=report["window_end"],
                                         anomalies=self.analysis_anomalies, **base, **self.takes_carried(capture))
            digest = evidence.digest()
            if (report.get("evidence_digest") != digest
                    or report["run_id"] != evidence.run_id):
                raise ValueError(f"{self.connector.id.capitalize()} Investigation evidence changed or lacks a state "
                                 "binding. Rerun Investigation.")
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.response_state.update({"status": "stale_evidence", "message": str(error)})
            return JSONResponse(deepcopy(self.response_state), status_code=409)
        self.proposal_evidence = evidence
        # Response spends from the budget of the Investigation run whose report it reviews.
        slot = self.slot()  # SPEED-4: an analysis beside the primary one spends its own budget
        budget_token = investigation.RUN_BUDGET.set(slot.budget if slot.side else self.app.state.analysis_budget)
        try:
            slot.response_task = asyncio.create_task(self.run_response_worker(report, digest, evidence))
            if not slot.side:
                self.app.state.response_task = slot.response_task
        finally:
            investigation.RUN_BUDGET.reset(budget_token)
        return JSONResponse(deepcopy(self.response_state), status_code=202,
                            headers={"Cache-Control": "no-store"})
