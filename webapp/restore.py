"""Bringing the lab back to normal: the undo of a control in effect, or the order-service repair.

Trusted code builds each proposal from the execution records and the watch's latest scan, with
no model call; it runs only after the operator approves that exact proposal.
"""

from __future__ import annotations

import asyncio
import json
import secrets
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from integrations.warehouse import actions as warehouse_actions
from webapp import deps


class Restore:
    """`/api/rollback`, its request and its review; the undo and repair runs."""

    def audit_rollback(self, event_type: str, rollback: dict[str, Any], **details: Any) -> None:
        deps.RuntimeJournal().append("audit", {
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

    def rollback_busy(self) -> bool:
        return (self.rollback_state["status"] == "running" or self.executor_state["status"] == "running"
                or self.analysis_running() or self.monitor_state["status"] == "running"
                or self.decision_state["status"] == "running")

    def restore_candidates(self) -> list[dict[str, Any]]:
        """What would bring the lab back to normal, most urgent first; trusted code, no model.

        From the watch's latest scan and the agent's verified controls: the repair of a failed
        order service, then the undo of the agent's newest verified control, then the undo of each
        control applied outside the agent. Each has a stable key: the event it answers. Proposing
        one still rechecks it against a fresh read of the lab.
        """
        scan = self.watch.last_scan or {}
        run, applied = scan.get("run_id"), scan.get("applied") or []
        # A record stops counting once a scan after its control event shows the control gone (an
        # undo from the lab CLI, or a reset): the scan must have seen the event to judge it.
        before = len(self.executions)
        self.executions[:] = [record for record in self.executions if not scan or (
            record["run_id"] == run and (record["action"] in applied
                                         or scan["sequence"] < int(record["control_event_id"][4:])))]
        if len(self.executions) != before:
            self.persist_controls()
        found = []
        if scan.get("service_down_event"):
            entry = warehouse_actions.REGISTRY[warehouse_actions.REPAIR]
            found.append({"key": scan["service_down_event"], "kind": "repair", "origin": "agent",
                          "action": entry.name, "target": entry.target, "reverses": None,
                          "run_id": run, "proposal_id": None})
        if self.executions:
            top = self.executions[-1]
            found.append({"key": top["control_event_id"], "kind": "rollback", "origin": "agent",
                          "action": top["reversal"], "target": top["target"], "reverses": top["action"],
                          "run_id": top["run_id"], "proposal_id": top["proposal_id"]})
        mine = {record["action"] for record in self.executions}
        for name, event_id in (scan.get("outside_events") or {}).items():
            entry = warehouse_actions.forward(name)
            if event_id and entry is not None and name not in mine:
                found.append({"key": event_id, "kind": "rollback", "origin": "outside",
                              "action": entry.reversal, "target": entry.target, "reverses": name,
                              "run_id": run, "proposal_id": None})
        return found

    def sync_restore(self) -> None:
        """Refresh what the dashboard and the watch see could be restored."""
        found = self.restore_candidates()
        self.rollback_state["candidates"] = found
        self.rollback_state["available"] = bool(found) and self.rollback_state["status"] not in {"proposed", "running"}
        self.rollback_state["source"] = found[0] if self.rollback_state["available"] else None
        if self.rollback_state["status"] in {"idle", "available"}:
            self.rollback_state["status"] = "available" if self.rollback_state["available"] else "idle"

    async def rollback_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        self.sync_restore()
        return JSONResponse(deepcopy(self.rollback_state), headers={"Cache-Control": "no-store"})

    async def rollback_request(self, request: Request) -> Any:
        """The operator asks for one restore candidate's proposal; trusted code builds it, no model."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        async with self.review_lock:
            try:
                data = await self.read_body(request)
                if (type(data) is not dict or set(data) != {"key", "action", "target"}
                        or any(type(value) is not str for value in data.values())):
                    raise ValueError
            except (ValueError, TypeError, UnicodeError):
                return JSONResponse({"error": "Invalid rollback request."}, status_code=400)
            candidate = next((item for item in self.restore_candidates() if item["key"] == data["key"]), None)
            if candidate is None or any(data[key] != candidate[key] for key in ("action", "target")):
                return JSONResponse({"error": "Nothing matching can be restored now."}, status_code=409)
            status, error = await self.propose_rollback("operator", candidate["key"])
            if error:
                return JSONResponse({"error": error}, status_code=status)
            self.watch.note("agent", f"operator requested {candidate['action']}: awaiting your approval")
            self.sync_restore()
            return JSONResponse(deepcopy(self.rollback_state), headers={"Cache-Control": "no-store"})

    async def propose_rollback(self, proposed_by: str, key: str | None = None) -> tuple[int, str | None]:
        """Build the proposal for one restore candidate, under review_lock; no model.

        The operator asks for it, or the watch does. Either way it only proposes: the undo or the
        repair runs after an exact approval. Returns (HTTP status, error or None).
        """
        if self.rollback_busy() or self.rollback_state["status"] in {"proposed", "running"}:
            return 409, "Another undo or repair is pending or running."
        candidate = next((item for item in self.restore_candidates() if key is None or item["key"] == key), None)
        if candidate is None:
            return 409, "Nothing matching can be restored now."
        created = datetime.now(timezone.utc)
        common = {"mode": "warehouse", "kind": candidate["kind"], "action": candidate["action"],
                  "target": candidate["target"], "run_id": candidate["run_id"], "origin": candidate["origin"],
                  "created_at": created.isoformat(), "expires_at": (created + timedelta(minutes=15)).isoformat(),
                  "approval_required": True, "proposed_by": proposed_by}
        executor = deps.WarehouseExecutor(self.warehouse_grants, journal=deps.RuntimeJournal())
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
            self.rollback_state.update({"status": "denied", "proposal": None,
                                        "message": f"{noun} unavailable: {refusal}."})
            return 409, f"{noun} unavailable: {refusal}."
        try:
            self.audit_rollback("warehouse_repair_proposed" if candidate["kind"] == "repair"
                                else "warehouse_rollback_proposed", proposal, proposed_by=proposed_by)
        except (OSError, ValueError):
            return 503, f"{noun} request could not be recorded."
        self.rollback_state.update({"status": "proposed", "proposal": proposal, "result": None,
                                    "message": f"Approve the exact {proposal['action']} to restart the order service."
                                    if candidate["kind"] == "repair" else
                                    f"Approve the exact {proposal['action']} to undo {proposal['reverses']}."})
        what = ("the restart of the failed order service" if candidate["kind"] == "repair" else
                f"the undo of {proposal['reverses']}" + (" (applied outside the agent)"
                                                         if candidate["origin"] == "outside" else ""))
        self.incident("undo_proposed", f"{'the agent' if proposed_by == 'agent' else 'the operator'} asked for "
                                       f"{what}: {proposal['action']}, awaiting approval", stage="undo_proposed",
                      open_as="restore", run_id=candidate["run_id"], title=f"Restore the lab: {what}",
                      refs={"proposals": [proposal["rollback_id"]], "events": [candidate["key"]]})
        self.sync_restore()
        return 200, None

    def note_restore_outcome(self, kind: str, result: dict[str, Any]) -> None:
        """Add an undo's or a repair's reported outcome to the open incident; a full restore closes it."""
        status = result["status"]
        if status == "restored":
            self.incident("restored", f"{kind} restored the lab: {result.get('message', '')}", stage="restored")
            self.close_incident("restored", "the lab is back to normal")
        else:
            self.incident(f"{kind}_{status}", f"{kind}: {status}: {result.get('message', '')}")

    async def run_rollback(self, grant: str, rollback: dict[str, Any]) -> None:
        try:
            self.held["rollback"] = {"grant": grant, "rollback": rollback}
            result = await self.call_control_tool("rollback_action", {
                "grant_id": grant, "proposal_id": rollback["rollback_id"], "target": rollback["target"]})
        except Exception:
            result = {"status": "failed", "message": "Rollback outcome unknown; inspect the lab.",
                      "reason": "inconclusive_execution_error"}
        finally:
            self.held["rollback"] = None
            self.warehouse_grants.clear()
        self.rollback_state.update({"status": result["status"], "message": result["message"], "result": result})
        self.record_finished("rollback", self.rollback_state, self.control_runs["rollback"])
        self.note_restore_outcome("undo", result)
        if result["status"] in {"restored", "path_restored_mission_not_restored"}:
            self.agent_controls.pop(rollback["reverses"], None)  # the path is restored: no longer in effect
        if result["status"] != "denied":
            # Undone, or in an unknown state: either way the record no longer describes the lab.
            self.executions[:] = [record for record in self.executions
                                  if record["control_event_id"] != rollback.get("control_event_id")]
            self.monitor_state.update({"status": "stale_evidence",
                                       "message": "Warehouse rollback ended. Rerun Monitor."})
        self.persist_controls()
        self.sync_restore()

    async def run_repair(self, grant: str, repair: dict[str, Any]) -> None:
        try:
            self.held["repair"] = {"grant": grant, "repair": repair}
            result = await self.call_control_tool("restart_service", {
                "grant_id": grant, "proposal_id": repair["rollback_id"], "target": repair["target"]})
        except Exception:
            result = {"status": "failed", "message": "Repair outcome unknown; inspect the lab.",
                      "reason": "inconclusive_execution_error"}
        finally:
            self.held["repair"] = None
            self.warehouse_grants.clear()
        self.rollback_state.update({"status": result["status"], "message": result["message"], "result": result})
        self.record_finished("rollback", self.rollback_state, self.control_runs["rollback"])
        self.note_restore_outcome("repair", result)
        if result["status"] != "denied":
            self.monitor_state.update({"status": "stale_evidence",
                                       "message": "Warehouse repair ended. Rerun Monitor."})
        self.sync_restore()

    async def rollback_review(self, request: Request) -> Any:
        """P2.6b: an exact operator approval issues a one-use rollback grant and runs it."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        async with self.review_lock:
            try:
                data = await self.read_body(request)
                if (type(data) is not dict or set(data) != {"rollback_id", "action", "target", "choice"}
                        or any(type(value) is not str for value in data.values())
                        or data["choice"] not in {"approve", "reject"}):
                    raise ValueError
            except (ValueError, TypeError, UnicodeError):
                return JSONResponse({"error": "Invalid rollback review."}, status_code=400)
            rollback = self.rollback_state["proposal"]
            if (rollback is None or self.rollback_state["status"] != "proposed" or self.rollback_busy()
                    or any(data[key] != rollback[key] for key in ("rollback_id", "action", "target"))):
                return JSONResponse({"error": "No matching rollback proposal is pending."}, status_code=409)
            repair = rollback["kind"] == "repair"
            if data["choice"] == "reject":
                try:
                    self.audit_rollback("warehouse_repair_rejected" if repair else "warehouse_rollback_rejected",
                                        rollback, grant_issued=False)
                except (OSError, ValueError):
                    return JSONResponse({"error": "Rollback review could not be recorded."}, status_code=503)
                self.rollback_state.update({"status": "rejected", "proposal": None,
                                            "message": "Operator rejected the repair. Nothing changed." if repair else
                                                  "Operator rejected the rollback. No control changed."})
                self.watch.note("agent", "operator rejected the repair; the order service stays down" if repair else
                                f"operator rejected the undo; {rollback['reverses']} stays in effect")
                self.close_incident("repair_rejected" if repair else "undo_rejected",
                                    "the operator rejected the repair; the order service stays down" if repair else
                                    f"the operator kept {rollback['reverses']} in effect")
                self.sync_restore()
                return JSONResponse(deepcopy(self.rollback_state), headers={"Cache-Control": "no-store"})
            # The references the agent's own control was checked against, or the current ones.
            record = next((item for item in self.executions
                           if item["control_event_id"] == rollback.get("control_event_id")), None)
            references = (record or {}).get("references") or deps.WarehouseEvidence().references
            grant = (self.warehouse_grants.issue_repair(rollback, references) if repair
                     else self.warehouse_grants.issue_rollback(rollback, references))
            if grant is None:
                self.rollback_state.update({"status": "denied", "proposal": None,
                                            "message": "Rollback proposal expired or policy changed."})
                return JSONResponse({"error": "Rollback proposal expired or policy changed."}, status_code=409)
            try:
                self.audit_rollback("warehouse_rollback_approved", rollback, grant_issued=True,
                                    grant_expires_at=self.warehouse_grants.expiry(grant))
            except (OSError, ValueError):
                self.warehouse_grants.clear()
                return JSONResponse({"error": "Rollback review could not be recorded."}, status_code=503)
            self.rollback_state.update({"status": "running", "result": None,
                                        "message": f"Exact {rollback['action']} approved; Executor is applying it."})
            self.control_runs["rollback"] += 1
            self.watch.mark_resync()
            self.watch.note("agent", f"operator approved {'the repair' if repair else 'the undo'} "
                                     f"{rollback['action']}; Executor started")
            self.incident("undo_approved", f"the operator approved {rollback['action']}; the Executor is applying "
                                           "and verifying it", stage="approved",
                          refs={"proposals": [rollback["rollback_id"]]})
            self.app.state.rollback_task = asyncio.create_task(
                (self.run_repair if repair else self.run_rollback)(grant, deepcopy(rollback)))
            self.sync_restore()
            return JSONResponse(deepcopy(self.rollback_state), status_code=202, headers={"Cache-Control": "no-store"})
