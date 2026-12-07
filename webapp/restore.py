"""Bringing the system back to normal: the undo of a control in effect, or the repair of a failed service.

Trusted code builds each proposal from the execution records and the watch's latest scan, with
no model call; it runs only after the operator approves that exact proposal.
"""

from __future__ import annotations

import asyncio
import json
import secrets
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

from starlette.requests import Request
from starlette.responses import JSONResponse

from product import incidents
from product.integration import served_system
from product.timeutil import timestamp
from webapp import deps
from webapp.state import Stage


class Restore(Stage):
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

    @contextmanager
    def undo_incident(self, undo: dict[str, Any] | None) -> Iterator[None]:
        """FIX-16: an undo's or a repair's steps are recorded on its own incident, which stays open beside activity
        flagged while it waits (incidents.IncidentLog.record)."""
        incident_id = (undo or {}).get("incident_id")
        token = incidents.ACTIVE.set(incident_id) if incident_id and incident_id in self.incidents.side else None
        try:
            yield
        finally:
            if token is not None:
                incidents.ACTIVE.reset(token)

    def rollback_busy(self) -> bool:
        return (self.rollback_state["status"] == "running" or self.executor_state["status"] == "running"
                or self.analysis_between() or self.investigation_state["status"] == "running"
                or self.response_state["status"] == "running")

    def analysis_between(self) -> bool:
        """An analysis runs and isn't holding at its boundary between stages (SPEED-4)."""
        return self.analysis_running() and not self.at_boundary

    def restore_candidates(self) -> list[dict[str, Any]]:
        """What would bring the system back to normal, most urgent first; trusted code, no model.

        From the watch's latest scan and Bounded Response's verified controls, as the connector reads them:
        the repair of a failed service, then the undo of each lasting control in effect, Bounded Response's
        own newest first and then those applied outside it, then of each temporary one (Z4; only when a
        person asks). Each has a stable key: the event it answers. Proposing one still rechecks it against
        a fresh read of the system.
        """
        scan = self.watch.last_scan or {}
        # A record stops counting once a scan shows its control gone (an undo outside Bounded Response, or
        # a reset); the connector judges it.
        before = len(self.executions)
        self.executions[:] = self.connector.live_executions(scan, self.executions)
        if len(self.executions) != before:
            self.persist_controls()
        return self.connector.restore_candidates(scan, self.executions)

    def expire_restore(self) -> None:
        """Z1d: a proposed undo or repair that nobody answered in time is listed as expired; it can be
        asked for again."""
        undo = self.rollback_state.get("proposal")
        now = datetime.now(timezone.utc)
        if self.rollback_state["status"] != "proposed" or not undo or now < timestamp(undo["expires_at"]):
            return
        self.rollback_state.update({"status": "idle", "proposal": None,
                                    "message": f"The proposed {undo['action']} expired unanswered; you can ask for it again."})
        self.store.save_request({"action_id": undo["rollback_id"], "connector": served_system(self.connector),
                                 "operation": undo["action"], "target": undo["target"], "parameters": {},
                                 "duration_seconds": None, "reason": "it waited past its proposal's lifetime",
                                 "ended_at": now.isoformat()}, "expired")
        self.watch.quiet_since = self.watch.clock()
        self.watch.note("info", f"the proposed {undo['action']} expired without an answer; nothing changed")
        with self.undo_incident(undo):
            self.incident("expired", f"{undo['rollback_id']} ({undo['action']}) expired without an answer",
                          refs={"proposals": [undo["rollback_id"]]})

    def sync_restore(self) -> None:
        """Refresh what the dashboard and the watch see could be restored."""
        self.expire_restore()
        found = self.restore_candidates()
        # Q20b: each undo names the action ID of the control it undoes, so the terminal can ask for it.
        applied = {item.get("proposal_id"): item.get("action_id") for item in self.store.requests(("applied",), limit=200)}
        for item in found:
            if item.get("proposal_id") in applied:
                item["action_id"] = applied[item["proposal_id"]]
        self.rollback_state["candidates"] = found
        self.rollback_state["available"] = bool(found) and self.rollback_state["status"] not in {"proposed", "running"}
        # The first that nothing stands in the way of; none of them, the first.
        ready = next((item for item in found if not item.get("needed_by")), found[0] if found else None)
        self.rollback_state["source"] = ready if self.rollback_state["available"] else None
        if self.rollback_state["status"] in {"idle", "available"}:
            self.rollback_state["status"] = "available" if self.rollback_state["available"] else "idle"

    async def rollback_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        self.sync_restore()
        return JSONResponse(deepcopy(self.rollback_state), headers={"Cache-Control": "no-store"})

    async def rollback_request(self, request: Request) -> Any:
        """The operator asks for one possible undo or repair's proposal; trusted code builds it, no model."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        async with self.review_lock:
            try:
                data = await self.read_body(request)
                # `cleanup`: asked for while the instance is being disabled or detached (U3).
                cleanup = data.pop("cleanup", False) if type(data) is dict else False
                if (type(data) is not dict or set(data) != {"key", "action", "target"} or type(cleanup) is not bool
                        or any(type(value) is not str for value in data.values())):
                    raise ValueError
            except (ValueError, TypeError, UnicodeError):
                return JSONResponse({"error": "Invalid rollback request."}, status_code=400)
            candidate = next((item for item in self.restore_candidates() if item["key"] == data["key"]), None)
            if candidate is None or any(data[key] != candidate[key] for key in ("action", "target")):
                return JSONResponse({"error": "Nothing matching can be undone or repaired now."}, status_code=409)
            status, error = await self.propose_rollback("operator", candidate["key"], cleanup=cleanup)
            if error:
                return JSONResponse({"error": error}, status_code=status)
            self.watch.note("agent", f"operator requested {candidate['action']} on {candidate['target']}"
                                     f"{self.where(request)}: awaiting your approval")
            self.sync_restore()
            return JSONResponse(deepcopy(self.rollback_state), headers={"Cache-Control": "no-store"})

    def why_needed(self, candidate: dict[str, Any]) -> str:
        """Why an undo can't be proposed yet, in words."""
        labels = [self.connector.catalog.label(name) for name in candidate["needed_by"] if name != "mission"]
        parts = ([f"\"{'\", \"'.join(labels)}\" came after it and needs it, or hides it: undo that first"] if labels else [])
        if "mission" in candidate["needed_by"]:
            parts.append("the mission needs it now")
        return f"{candidate['reverses']} can't be undone yet: {'; '.join(parts)}."

    async def propose_rollback(self, proposed_by: str, key: str | None = None, *,
                               cleanup: bool = False) -> tuple[int, str | None]:
        """Build the proposal for one possible undo or repair, under review_lock; no model.

        The operator asks for it, or the watch does. Either way it only proposes: the undo or the
        repair runs after an exact approval. Returns (HTTP status, error or None).
        """
        if self.rollback_busy() or self.rollback_state["status"] in {"proposed", "running"}:
            return 409, "Another undo or repair is pending or running."
        candidate = next((item for item in self.restore_candidates()
                          if (key is None and not item.get("needed_by")) or item["key"] == key), None)
        if candidate is None:
            return 409, "Nothing matching can be undone or repaired now."
        if candidate.get("needed_by"):  # Z4a: a later control, or the mission, needs it
            return 409, self.why_needed(candidate)
        created = datetime.now(timezone.utc)
        common = {"mode": self.connector.id, "kind": candidate["kind"], "action": candidate["action"],
                  "target": candidate["target"], "run_id": candidate["run_id"], "origin": candidate["origin"],
                  "created_at": created.isoformat(), "expires_at": (created + timedelta(minutes=15)).isoformat(),
                  "approval_required": True, "proposed_by": proposed_by}
        executor = self.connector.executor(self.grants, deps.RuntimeJournal())
        if candidate["kind"] == "repair":
            proposal = {"rollback_id": "RPR-" + secrets.token_hex(6).upper(), **common,
                        "reverses": None, "failure_event_id": candidate["key"]}
            refusal = await executor.check_repair(proposal)
        else:
            proposal = {"rollback_id": "RBK-" + secrets.token_hex(6).upper(), **common,
                        "reverses": candidate["reverses"], "source_proposal_id": candidate["proposal_id"],
                        "control_event_id": candidate["key"], "cleanup": cleanup}
            refusal = await executor.check_rollback(proposal)
        noun = "Repair" if candidate["kind"] == "repair" else "Rollback"
        if refusal:
            self.rollback_state.update({"status": "denied", "proposal": None,
                                        "message": f"{noun} unavailable: {refusal}."})
            return 409, f"{noun} unavailable: {refusal}."
        try:
            self.audit_rollback(f"{self.connector.id}_repair_proposed" if candidate["kind"] == "repair"
                                else f"{self.connector.id}_rollback_proposed", proposal,
                                proposed_by=proposed_by)
        except (OSError, ValueError):
            return 503, f"{noun} request could not be recorded."
        self.rollback_state.update({"status": "proposed", "proposal": proposal, "result": None,
                                    "message": f"Approve the exact {proposal['action']} to {self.connector.wording.repair_goal}."
                                    if candidate["kind"] == "repair" else
                                    f"Approve the exact {proposal['action']} to undo {proposal['reverses']}."})
        what = (self.connector.wording.repair_what if candidate["kind"] == "repair" else
                f"the undo of {proposal['reverses']}" + (" (applied outside Bounded Response)"
                                                         if candidate["origin"] == "outside" else ""))
        self.incident("undo_proposed", f"{'Bounded Response' if proposed_by == 'agent' else 'the operator'} asked for "
                                       f"{what}: {proposal['action']}, awaiting approval", stage="undo_proposed",
                      open_as="restore", run_id=candidate["run_id"], title=f"Restore the system: {what}",
                      refs={"proposals": [proposal["rollback_id"]], "events": [candidate["key"]]})
        proposal["incident_id"] = self.incidents.current_id()  # FIX-16: its steps go to this incident
        self.notify_undo(proposal)  # FINAL-03
        self.sync_restore()
        return 200, None

    def note_restore_outcome(self, kind: str, result: dict[str, Any]) -> None:
        """Add an undo's or a repair's reported outcome to the open incident; a full restore closes it."""
        status = result["status"]
        if status == "restored":
            self.incident("restored", f"{kind} restored the system: {result.get('message', '')}", stage="restored")
            self.close_incident("restored", "the system is back to normal")
        else:
            self.incident(f"{kind}_{status}", f"{kind}: {status}: {result.get('message', '')}")

    async def run_rollback(self, grant: str, rollback: dict[str, Any]) -> None:
        try:
            self.held["rollback"] = {"grant": grant, "rollback": rollback}
            result = await self.call_control_tool("rollback_action", {
                "grant_id": grant, "proposal_id": rollback["rollback_id"], "target": rollback["target"]})
        except Exception:
            result = {"status": "failed", "message": "Rollback outcome unknown; inspect the system.",
                      "reason": "inconclusive_execution_error"}
        finally:
            self.held["rollback"] = None
            self.grants.clear()
        self.rollback_state.update({"status": result["status"], "message": result["message"], "result": result})
        self.record_finished("rollback", self.rollback_state, self.control_runs["rollback"])
        with self.undo_incident(rollback):
            self.note_restore_outcome("undo", result)
            self.history_undo_outcome(rollback, result["status"], result.get("reason"))
        self.notify_restore("undo", rollback, result["status"])  # FINAL-03
        if result["status"] in {"restored", "path_restored_mission_not_restored"}:
            # The path is restored: no longer in effect, on this target for a targeted control (Z4).
            record = self.agent_controls.get(rollback["reverses"]) or {}
            (record.get("targets") or {}).pop(rollback["target"], None)
            if not record.get("targets"):
                self.agent_controls.pop(rollback["reverses"], None)
            self.schedule_follow_up("undo", rollback["action"], rollback["target"], {}, result)  # Q27
        if result["status"] != "denied":
            # Undone, or in an unknown state: either way the record no longer describes the system.
            self.executions[:] = [record for record in self.executions
                                  if record["control_event_id"] != rollback.get("control_event_id")]
            self.investigation_state.update({"status": "stale_evidence",
                                       "message": "Rollback ended. Rerun Investigation."})
        self.persist_controls()
        self.sync_restore()

    async def run_repair(self, grant: str, repair: dict[str, Any]) -> None:
        try:
            self.held["repair"] = {"grant": grant, "repair": repair}
            result = await self.call_control_tool("restart_service", {
                "grant_id": grant, "proposal_id": repair["rollback_id"], "target": repair["target"]})
        except Exception:
            result = {"status": "failed", "message": "Repair outcome unknown; inspect the system.",
                      "reason": "inconclusive_execution_error"}
        finally:
            self.held["repair"] = None
            self.grants.clear()
        self.rollback_state.update({"status": result["status"], "message": result["message"], "result": result})
        self.record_finished("rollback", self.rollback_state, self.control_runs["rollback"])
        with self.undo_incident(repair):
            if result["status"] == "restored":
                self.incident_changed(repair["action"])  # DASH-12: before the restore closes its incident
            self.note_restore_outcome("repair", result)
        self.notify_restore("repair", repair, result["status"])  # FINAL-03
        if result["status"] != "denied":
            self.investigation_state.update({"status": "stale_evidence",
                                       "message": "Repair ended. Rerun Investigation."})
        self.sync_restore()

    async def rollback_review(self, request: Request) -> Any:
        """P2.6b: an exact operator approval issues a one-use rollback grant and runs it."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await self.read_body(request)
            if (type(data) is not dict or set(data) != {"rollback_id", "action", "target", "choice"}
                    or any(type(value) is not str for value in data.values())
                    or data["choice"] not in {"approve", "reject"}):
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Invalid rollback review."}, status_code=400)
        return await self.answer_rollback(data, self.source_of(request))

    async def answer_rollback(self, data: dict[str, Any], source: str) -> Any:
        """The operator's answer to the waiting undo or repair, from a route or from the queue of answers (DASH-11):
        taken now while another step runs, and run as soon as it ends."""
        async with self.review_lock:
            rollback = self.rollback_state["proposal"]
            matching = (rollback is not None and self.rollback_state["status"] == "proposed"
                        and all(data[key] == rollback[key] for key in ("rollback_id", "action", "target")))
            if matching and self.answer_busy("undo"):
                return self.queue_answer("undo", data["rollback_id"], data["choice"], data, source,
                                         f"{rollback['action']} -> {rollback['target']}")
            if not matching:
                return JSONResponse({"error": "No matching rollback proposal is pending."}, status_code=409)
            repair = rollback["kind"] == "repair"
            refusal = self.write_refusal() if data["choice"] == "approve" else None
            if refusal is not None:
                return JSONResponse({"error": refusal}, status_code=409)
            if data["choice"] == "reject":
                try:
                    self.audit_rollback(f"{self.connector.id}_repair_rejected" if repair
                                        else f"{self.connector.id}_rollback_rejected",
                                        rollback, grant_issued=False, source=source)
                except (OSError, ValueError):
                    return JSONResponse({"error": "Rollback review could not be recorded."}, status_code=503)
                self.rollback_state.update({"status": "rejected", "proposal": None,
                                            "message": "Operator rejected the repair. Nothing changed." if repair else
                                                  "Operator rejected the rollback. No control changed."})
                self.watch.quiet_since = self.watch.clock()  # the next one is proposed after the next quiet period (Z4a)
                self.watch.note("agent", f"operator rejected the repair; {self.connector.wording.repair_refused}" if repair else
                                f"operator rejected the undo; {rollback['reverses']} stays in effect")
                with self.undo_incident(rollback):
                    self.close_incident("repair_rejected" if repair else "undo_rejected",
                                        f"the operator rejected the repair; {self.connector.wording.repair_refused}"
                                        if repair else f"the operator kept {rollback['reverses']} in effect")
                self.sync_restore()
                return JSONResponse(deepcopy(self.rollback_state), headers={"Cache-Control": "no-store"})
            # The references Bounded Response's own control was checked against, or the current ones.
            record = next((item for item in self.executions
                           if item["control_event_id"] == rollback.get("control_event_id")), None)
            references = (record or {}).get("references") or self.connector.references()
            grant = (self.grants.issue_repair(rollback, references) if repair
                     else self.grants.issue_rollback(rollback, references))
            if grant is None:
                self.rollback_state.update({"status": "denied", "proposal": None,
                                            "message": "Rollback proposal expired or policy changed."})
                return JSONResponse({"error": "Rollback proposal expired or policy changed."}, status_code=409)
            try:
                self.audit_rollback(f"{self.connector.id}_rollback_approved", rollback, grant_issued=True,
                                    grant_expires_at=self.grants.expiry(grant), source=source)
            except (OSError, ValueError):
                self.grants.clear()
                return JSONResponse({"error": "Rollback review could not be recorded."}, status_code=503)
            self.rollback_state.update({"status": "running", "result": None,
                                        "message": f"Exact {rollback['action']} approved; the Execution agent is applying it."})
            with self.undo_incident(rollback):
                if not repair:
                    self.history_undo_approved(rollback, source)
                self.incident("undo_approved", f"the operator approved {rollback['action']}; the Execution agent is "
                                               "applying and verifying it", stage="approved",
                              refs={"proposals": [rollback["rollback_id"]]}, source=source)
            self.control_runs["rollback"] += 1
            self.watch.mark_resync()
            self.watch.note("agent", f"operator approved {'the repair' if repair else 'the undo'} "
                                     f"{rollback['action']}; the Execution agent started")
            self.app.state.rollback_task = asyncio.create_task(
                (self.run_repair if repair else self.run_rollback)(grant, deepcopy(rollback)))
            self.sync_restore()
            return JSONResponse(deepcopy(self.rollback_state), status_code=202, headers={"Cache-Control": "no-store"})
