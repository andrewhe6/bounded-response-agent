"""The Execution agent's run of an approved control, through its grant-bound MCP control tool (C7b).

The server holds the grant and the approved context; the tool's handler runs the Execution agent only
for that exact match, and the outcome is reported as the Execution agent verified it.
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

from product import timing
from product.approvals import denied, desk
from product.integration import served_system
from webapp import deps
from webapp.state import Stage

# What an execution's result says, in the log's words: a value that isn't true or false is unknown.
TOOK_EFFECT: dict[Any, str] = {True: "took effect", False: "did not take effect"}
MISSION_MET: dict[Any, str] = {True: "met", False: "not met"}
NOT_RECORDED = ("The operation could not be recorded before it was sent, or an earlier one is not settled yet; "
                "nothing changed.")


def verification_words(result: Any) -> str:
    """DASH-2: what the Execution agent's checks found, in words: the control's effect and the mission, apart."""
    found = result if type(result) is dict else {}
    parts = [f"outcome {found.get('status') or 'unknown'}"]
    for key, words in (("control_took_effect", "the control took effect"), ("mission_requirements_met", "the mission holds")):
        if type(found.get(key)) is bool:
            parts.append(f"{words}: {'yes' if found[key] else 'no'}")
    if found.get("control_event_id"):
        parts.append(f"read back as {str(found['control_event_id'])[:40]}")
    if found.get("reason"):
        parts.append(str(found["reason"])[:80])
    return "verification: " + "; ".join(parts)


class Execution(Stage):
    """`/api/executor` and its start; the control-tool handlers bound to the MCP desk."""

    def bind_desk(self) -> None:
        """Route the MCP control tools to this app's held contexts."""
        desk.bind(execute=self.execute_held, rollback=self.rollback_held,
                                        repair=self.repair_held)

    async def executor_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        if self.executor_state["status"] == "ready" and self.grant is not None:
            checked = self.grant
            available = await self.grants.available(checked, self.response_state["proposal"],
                                                              self.investigation_state["report"],
                                                              self.proposal_evidence)
            if not available and self.grant == checked and self.executor_state["status"] == "ready":
                self.grant = None
                self.grants.clear()
                self.executor_state.update({"status": "denied",
                                            "message": f"{self.connector.id.capitalize()} approval expired or evidence changed."})
        try:  # C6b: the newest audit entries, read-only, for the dashboard's audit list
            recent_audit = deps.RuntimeJournal().tail("audit", 15)
        except (OSError, ValueError, AttributeError):
            recent_audit = []
        return JSONResponse({**deepcopy(self.executor_state), "recent_audit": recent_audit},
                            headers={"Cache-Control": "no-store"})

    async def execute_held(self, grant_id: str, proposal_id: str, action: str, target: str) -> dict[str, Any]:
        context = self.held["execution"]
        if (context is None or not secrets.compare_digest(grant_id, context["grant"])
                or context["proposal"].get("proposal_id") != proposal_id
                or context["proposal"].get("action") != action or context["proposal"].get("target") != target):
            return denied()
        self.held["execution"] = None
        proposal = context["proposal"]
        return await self.journaled("control", proposal["proposal_id"], proposal["action"], proposal["target"],
                                    proposal.get("run_id"), self.executor_state.get("authorized_by") or "operator",
                                    lambda executor: executor.execute(grant_id, proposal, context["report"],
                                                                      context["evidence"]),
                                    operation_id=proposal.get("action_id"))

    async def rollback_held(self, grant_id: str, rollback_id: str, target: str) -> dict[str, Any]:
        context = self.held["rollback"]
        if (context is None or not secrets.compare_digest(grant_id, context["grant"])
                or context["rollback"].get("rollback_id") != rollback_id
                or context["rollback"].get("target") != target):
            return denied()
        self.held["rollback"] = None
        rollback = context["rollback"]
        return await self.journaled("rollback", rollback["rollback_id"], rollback["action"], rollback["target"],
                                    rollback.get("run_id"), "operator",
                                    lambda executor: executor.rollback(grant_id, rollback))

    async def repair_held(self, grant_id: str, repair_id: str, target: str) -> dict[str, Any]:
        context = self.held["repair"]
        if (context is None or not secrets.compare_digest(grant_id, context["grant"])
                or context["repair"].get("rollback_id") != repair_id
                or context["repair"].get("target") != target):
            return denied()
        self.held["repair"] = None
        repair = context["repair"]
        return await self.journaled("repair", repair["rollback_id"], repair["action"], repair["target"],
                                    repair.get("run_id"), "operator",
                                    lambda executor: executor.repair(grant_id, repair))

    async def journaled(self, kind: str, subject_id: str, action: str, target: str, run_id: Any,
                        authorized_by: str, run: Any, operation_id: str | None = None) -> dict[str, Any]:
        """Run one executor call as a journaled operation (N7): written before anything is sent,
        each write marked dispatched under the lease immediately before it goes, settled as it ends.
        If it raises, the operation stays unsettled and is reconciled through the connector."""
        operation = self.operations.begin(kind=kind, subject_id=subject_id, action=action, target=target,
                                          run_id=run_id, authorized_by=authorized_by, operation_id=operation_id)
        if operation is None:
            return denied(NOT_RECORDED)
        began, incident_id = timing.now_utc(), self.incidents.current_id()
        self.step("executor", f"journal entry {operation}: {kind} {action} -> {target or 'none'}, written before "
                              "anything is sent", incident_id)
        sent: list[datetime] = []
        dispatch = self.operations.dispatcher(operation)

        def before_write(write: str, sequence: int) -> bool:
            dispatched = dispatch(write, sequence)
            if dispatched and not sent:
                sent.append(timing.now_utc())  # SPEED-1: when the first write went
                self.step("executor", f"marked dispatched under the writer lease, then sent: {write}", incident_id)
            return dispatched
        setattr(before_write, "operation_id", getattr(dispatch, "operation_id", None))
        executor = self.connector.executor(self.grants, deps.RuntimeJournal(), before_write=before_write)
        try:
            result = await run(executor)
        except BaseException:
            self.reconcile_pending = True
            self.watch.mark_own(None)
            raise
        self.step("executor", verification_words(result), incident_id)
        if sent:
            note = action if kind == "control" else f"{kind} {action}"
            self.time_stage("applied", began, sent[0], note, incident_id)
            self.time_stage("verified", sent[0], timing.now_utc(), f"{note}: {result.get('status')}", incident_id)
        # FIX-2: what its own writes and probes made; a connector that can't name them leaves the scan as before.
        self.watch.mark_own(getattr(executor, "produced", None))
        if not self.operations.finish(operation, result):
            self.reconcile_pending = True
        return result

    async def reconcile_operations(self) -> None:
        """Settle what a stopped server left unsettled, through the connector's read-only lookup
        (N7); never resend. Runs at startup and before each scan until nothing is left. It renews
        this instance's lease too, and leaves the reconciling to the instance that holds it."""
        if not self.lease.hold() or not self.reconcile_pending:
            return
        if self.executor_state["status"] == "running" or self.rollback_state["status"] == "running":
            return  # this server's own operation is in flight, not left over
        for operation in self.operations.unsettled():
            found = None
            if operation.get("dispatches"):
                try:
                    found = await self.connector.lookup(operation)
                except (ValueError, OSError, KeyError, TypeError):
                    return  # the system can't be read now; the next scan asks again
            fields = self.operations.reconcile(operation, found)
            self.note_reconciled(operation, fields)
        self.reconcile_pending = bool(self.operations.unsettled())

    def note_reconciled(self, operation: dict[str, Any], fields: dict[str, Any]) -> None:
        verdict = fields["verdict"] if operation.get("dispatches") else "not_sent"
        self.history_reconciled(operation, verdict)
        outside = verdict == "applied" and fields.get("in_effect") is True
        text = (f"reconciled {operation['operation_id']} ({operation['kind']} {operation['action']}) left by a "
                f"stopped server: {verdict.replace('_', ' ')}: {fields['detail']}"
                + ("; it counts as a control outside Bounded Response, which you may lift" if outside else "")
                + "; nothing was sent again")
        audit_id: str | None = "AUD-" + secrets.token_hex(6).upper()
        try:
            deps.RuntimeJournal().append("audit", {
                "audit_id": audit_id, "created_at": datetime.now(timezone.utc).isoformat(),
                "event_type": "operation_reconciled", "subject_id": operation["operation_id"],
                "details": json.dumps({"verdict": verdict, "kind": operation["kind"], "action": operation["action"],
                                       "subject": operation["subject_id"],
                                       "control_event_id": fields.get("control_event_id")},
                                      separators=(",", ":"))})
        except (OSError, ValueError):
            audit_id = None
        self.watch.note("warn" if verdict in ("applied", "unknown") else "info", text)
        self.incident("reconciled", text, refs={"audits": [audit_id]} if audit_id else None)

    def operations_view(self) -> dict[str, Any]:
        """The journal and the lease, as the overview shows them."""
        return {"lease": self.lease.view(), "reconcile_pending": self.reconcile_pending,
                "recent": [{key: item.get(key) for key in (
                    "operation_id", "kind", "action", "target", "subject_id", "authorized_by", "state", "outcome",
                    "reason", "verdict", "detail", "created_at", "dispatched_at", "ended_at", "control_event_id")}
                    for item in self.operations.recent(10)]}

    async def startup(self) -> None:
        """The server is up: settle what a stopped server left, then start the watch, which scans
        whether or not a dashboard is open (N8)."""
        try:
            await self.reconcile_operations()
        except Exception:
            self.watch.note("warn", "reconciling an earlier operation failed; the next scan tries again")
        self.expire_after_restart()
        self.map_at_start()  # Q24a: attach's mapping, once a model is set up
        if self.watch_loop:
            self.start_watch_loop()
            self.start_health()  # FINAL-04: a thread that notices a stalled watch, a store it can't write, a budget spent

    def shutdown(self) -> None:
        task = getattr(self.app.state, "watch_task", None)
        if task is not None and not task.done():
            task.cancel()
        self.lease.release()
        self.end_health()
        self.end_forward()  # FINAL-06
        self.end_notify()  # FINAL-03: the instance's last words

    async def call_control_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        async with Client(self.mcp) as mcp_client:
            response = await mcp_client.call_tool(name, args)
        if response.is_error or type(response.structured_content) is not dict:
            raise RuntimeError("Control tool failed.")
        return response.structured_content

    async def run_executor(self, grant, proposal, report, evidence):
        try:
            self.held["execution"] = {"grant": grant, "proposal": proposal, "report": report, "evidence": evidence}
            name, args = self.connector.control_tool_call(proposal["action"], grant, proposal["proposal_id"],
                                                         proposal["target"])
            result = await self.call_control_tool(name, args)
            self.executor_state.update({"status": result["status"], "message": result["message"],
                "result": result, "trace": [{"stage": f"{self.connector.id}_execution_result", "result": result}]})
            if result["status"] == "verified" and result.get("control_event_id"):
                entry = self.connector.catalog.forward(result["action"])
                before = self.agent_controls.get(entry.name) or {}
                self.agent_controls[entry.name] = {"run_id": result["run_id"],
                                                   "control_event_id": result["control_event_id"]}
                if getattr(entry, "targeted", False):  # each target it holds, with its own event (Z4)
                    held = before.get("targets") or {} if before.get("run_id") == result["run_id"] else {}
                    self.agent_controls[entry.name]["targets"] = dict(
                        list({**held, proposal["target"]: result["control_event_id"]}.items())[-64:])
                # A targeted control's record keeps the target it was applied to, so its undo names it
                # (found by Q21b: an undo naming the action's description was refused).
                applied_to = proposal["target"] if getattr(entry, "targeted", False) else entry.target
                self.executions.append({"proposal_id": result["proposal_id"], "run_id": result["run_id"],
                                        "action": entry.name, "target": applied_to, "reversal": entry.reversal,
                                        "control_event_id": result["control_event_id"],
                                        "references": evidence.references})
                self.persist_controls()
                if self.rollback_state["status"] != "proposed":  # FIX-16: an undo kept offered stays
                    self.rollback_state.update({"status": "idle", "proposal": None, "result": None,
                                                "message": f"Verified {entry.name} can be undone with {entry.reversal} "
                                                      "after an exact operator approval." if entry.reversal else
                                                      f"Verified {entry.name}; it has no undo (D74)."})
        except Exception:
            # No exception text, credentials or control responses enter dashboard traces.
            self.executor_state.update({"status": "failed", "message": "Outcome unknown; inspect the system.",
                                        "result": None})
        finally:
            self.held["execution"] = None
            self.grants.clear()
            self.investigation_state.update({"status": "stale_evidence",
                                       "message": "Execution ended. Rerun Investigation."})
            self.record_finished("executor", self.executor_state, self.control_runs["execution"])
            self.note_execution_outcome(proposal)
            self.note_autonomy_outcome(proposal)
            self.recheck_kept_undo(proposal)
            if self.executor_state["status"] == "verified" and proposal.get("plan_next"):
                self.continue_plan(proposal)
            elif self.executor_state["status"] == "verified" and len(proposal.get("steps") or []) > 1:
                self.continue_own_plan(proposal)  # Q13: a plan's next step, from fresh evidence

    def continue_plan(self, proposal: dict[str, Any]) -> None:
        """The verified first step of a two-step plan (M3e): audit `plan_continued`, then let the watch
        analyze the run once more, so Response can propose the enabled step from fresh evidence.

        Nothing is approved or run here: the next step is a new proposal for the operator. When the
        audit can't be recorded, the plan stops here, unrecorded steps being never taken.
        """
        audit_id = "AUD-" + secrets.token_hex(6).upper()
        try:
            deps.RuntimeJournal().append("audit", {
                "audit_id": audit_id, "created_at": datetime.now(timezone.utc).isoformat(),
                "event_type": "plan_continued", "subject_id": proposal["proposal_id"],
                "details": json.dumps({"verified": proposal["action"], "plan_next": proposal["plan_next"],
                                       "run": proposal["run_id"], "model_called": False}, separators=(",", ":"))})
        except (OSError, ValueError):
            self.watch.note("warn", f"{proposal['proposal_id']}'s next step could not be recorded, so it is not "
                                    "analyzed automatically; use Analyze now")
            return
        self.incident("plan_continued", f"{proposal['action']} was verified and enables {proposal['plan_next']}: "
                                        "Bounded Response analyzes the run once more", refs={
                          "proposals": [proposal["proposal_id"]], "audits": [audit_id]})
        self.watch.continue_plan(proposal["proposal_id"], proposal["plan_next"])

    def note_execution_outcome(self, proposal: dict[str, Any]) -> None:
        """Add the Execution agent's reported outcome to the open incident, as the Execution agent verified it."""
        result = self.executor_state.get("result") or {}
        status = self.executor_state["status"]
        refs = {"proposals": [proposal["proposal_id"]],
                "events": [result["control_event_id"]] if result.get("control_event_id") else []}
        effect = TOOK_EFFECT.get(result.get("control_took_effect"), "unknown")
        mission = MISSION_MET.get(result.get("mission_requirements_met"), "unknown")
        self.note_request(proposal, "applied" if status == "verified" else "failed")
        self.history_outcome(proposal, status, result)
        self.notify_execution(proposal, status, self.executor_state.get("authorized_by") == "policy")  # FINAL-03
        if status == "verified":
            self.incident("verified", f"{proposal['action']} verified: the control {effect}; the mission "
                                      f"requirement is {mission}", stage="verified", refs=refs)
            self.incident_changed(proposal["action"])
            self.schedule_follow_up("control", proposal["action"], proposal["target"], proposal, result)  # Q27
        elif status == "rolled_back":
            self.incident("rolled_back", f"{proposal['action']} was rolled back ({result.get('reason') or 'failed'}): "
                                         f"the control {effect}; the mission requirement is {mission}",
                          stage="rolled_back", refs=refs)
        else:
            self.incident("execution_" + status, f"Execution: {status}: {self.executor_state.get('message', '')}",
                          refs=refs)

    def withdraw_restore(self, undo: dict[str, Any], proposal: dict[str, Any], why: str | None = None) -> None:
        """Record an undo or repair proposal withdrawn unanswered because a new control runs first."""
        why = why or f"{proposal['action']} -> {proposal['target']} runs first"
        try:
            self.store.save_request({"action_id": undo["rollback_id"], "connector": served_system(self.connector),
                                     "operation": undo["action"], "target": undo["target"], "parameters": {},
                                     "duration_seconds": None, "reason": f"withdrawn unanswered: {why}",
                                     "ended_at": datetime.now(timezone.utc).isoformat()}, "expired")
        except Exception:  # noqa: BLE001 - recording describes what happened; it never stops the control
            pass
        self.watch.note("info", f"the proposed {undo['action']} was withdrawn unanswered: {why}, so it no longer "
                                "describes the system; it can be asked for again")
        with self.undo_incident(undo):
            self.incident("undo_withdrawn", f"{undo['rollback_id']} ({undo['action']}) was withdrawn unanswered: {why}",
                          refs={"proposals": [undo["rollback_id"]]})
            if undo.get("incident_id") in self.incidents.side:  # FIX-16: its own incident, beside: nothing of it waits
                self.close_incident("closed", "the undo or repair it proposed was withdrawn unanswered")

    def keeps_undo(self, undo: dict[str, Any], proposal: dict[str, Any]) -> bool:
        """FIX-16: an undo stays offered while a new control runs on another target; a repair, or an undo of a control
        on the same target, is withdrawn as before. Its approval checks the system again before anything is sent."""
        return undo.get("kind") != "repair" and undo.get("target") != proposal.get("target")

    def recheck_kept_undo(self, proposal: dict[str, Any]) -> None:
        """After a new control: an undo kept offered (FIX-16) that the system no longer offers, or that the new control
        now needs, is withdrawn, and says why."""
        undo = self.rollback_state.get("proposal")
        if self.rollback_state["status"] != "proposed" or not undo or undo.get("kind") == "repair":
            return
        candidate = next((item for item in self.restore_candidates()
                          if item["key"] == undo.get("control_event_id")), None)
        if candidate is not None and not candidate.get("needed_by"):
            return
        self.rollback_state.update({"status": "idle", "proposal": None, "result": None,
                                    "message": "Nothing to undo or repair."})
        self.withdraw_restore(undo, proposal, f"{proposal['action']} -> {proposal['target']} ran, and "
                                              + ("needs it or hides it" if candidate is not None
                                                 else "the system no longer offers it"))

    def start_execution(self, proposal: dict[str, Any], *, authorized_by: str = "operator") -> None:
        """Called under review_lock after an exact approval, or bounded autonomy's policy
        authorization (`authorized_by="policy"`), is established."""
        grant, self.grant = self.grant, None
        # A pending undo or repair proposal no longer describes the system once a new control runs: it is
        # withdrawn unanswered, and the incident and the watch say so (found in the demo's rehearsal, where
        # the incident still asked for an answer to an undo that was gone).
        pending = self.rollback_state["proposal"] if self.rollback_state["status"] == "proposed" else None
        if pending is not None and self.keeps_undo(pending, proposal):
            pending = None  # FIX-16: it stays offered; checked again once the new control ends
        else:
            self.rollback_state.update({"status": "idle", "proposal": None, "result": None,
                                        "message": "Nothing to undo or repair."})
        if pending is not None:
            self.withdraw_restore(pending, proposal)
        self.executor_state.update({"status": "running", "message": f"Checking {self.connector.id} approval and readiness.",
                                    "trace": [], "result": None, "authorized_by": authorized_by})
        self.watch.mark_resync()
        self.incident("executing", f"The Execution agent is applying {proposal['action']} -> {proposal['target']} and "
                                   "verifying it", stage="executing", refs={"proposals": [proposal["proposal_id"]]})
        self.control_runs["execution"] += 1
        self.app.state.executor_task = asyncio.create_task(self.run_executor(
            grant, deepcopy(proposal), deepcopy(self.investigation_state["report"]), self.proposal_evidence))

    async def executor_start_checked(self, request: Request) -> Any:
        async with self.review_lock:
            if (self.executor_state["status"] != "ready" or self.grant is None
                    or self.rollback_state["status"] == "running"
                    or self.investigation_state.get("mode") != self.connector.id
                    or self.response_state["status"] != "reviewed"
                    or self.response_state["operator_choice"] != "approve"):
                return JSONResponse({"error": f"No matching unspent {self.connector.id} approval exists."}, status_code=409)
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > 512:
                    return JSONResponse({"error": "Request too large."}, status_code=413)
                body.extend(chunk)
            proposal = self.response_state["proposal"]
            try:
                data = json.loads(body)
                if (type(data) is not dict or set(data) != {"proposal_id", "action", "target"}
                        or any(type(v) is not str for v in data.values())):
                    raise ValueError
            except (ValueError, TypeError, UnicodeError):
                return JSONResponse({"error": "Invalid execution request."}, status_code=400)
            entry = self.connector.catalog.forward((proposal or {}).get("action"))
            if (proposal is None or proposal.get("mode") != self.connector.id
                    or entry is None or entry.control is None or not entry.executable
                    or proposal.get("target") != entry.target
                    or any(data[k] != proposal[k] for k in data)):
                return JSONResponse({"error": "The execution request does not match the approved action."}, status_code=409)
            self.start_execution(proposal)
            return JSONResponse(deepcopy(self.executor_state), status_code=202, headers={"Cache-Control": "no-store"})

    async def executor_start(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        return await self.executor_start_checked(request)
