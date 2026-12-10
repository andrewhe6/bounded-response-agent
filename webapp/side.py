"""Analyses side by side (task SPEED-4): separate activity, flagged while an analysis runs, gets an analysis of its own
beside it, in an incident of its own, up to `[watch] parallel_analyses` at once.

Each runs in a slot of its own (webapp/state.py `Slot`): its Investigation and Response states, its captures and its
model budget, every one within decision 0002's cap and all of them within the hourly cap (D64), which counts their
calls. Writes still go one at a time, under the writer lease and through the operations journal: an automatic action
of one waits for nothing and passes the same automatic checks, which refuse it while another control runs, and never
act on a target another running analysis proposes for (threat-model T58). A request it ends in joins the inbox, under
Your turn, as any other, unless the page's request already waits for that action and target: then its flags join that
one (`joins_the_page_request`). It never holds an approval up: an approval waits only for the primary analysis (FIX-10,
SPEED-4's boundary). When it can't finish (the model can't be reached, the system changed), its flags go back to the
watch, which analyzes them as before.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from product import incidents, investigation
from product.approvals import OWN
from product import watch as watch_loop
from webapp import deps
from webapp.state import SLOT, Slot, Stage

GIVE_BACK = {"unavailable", "model_unavailable", "stale_run", "stale_evidence", "budget_exhausted"}


class SideBySide(Stage):
    """The watch's hook for an analysis beside the running one."""

    def side_room(self) -> bool:
        """Whether another analysis may start beside the primary one now."""
        allowed = int(getattr(self.watch.settings, "parallel_analyses", 1) or 1)
        return (self.analysis_running() and 1 + len(self.side_running()) < allowed and not getattr(self, "paused", False)
                and not self.approval_held() and not self.stage_start_lock.locked())

    async def watch_start_side(self, flags: list[dict[str, Any]]) -> bool:
        """True when an analysis of these flags started beside the running one, in an incident of its own."""
        if not flags or not self.side_room():
            return False
        try:
            settings = deps.load_settings()
        except ValueError:
            return False
        rules = sorted({str(item.get("rule")) for item in flags if item.get("rule")})
        incident = self.incidents.open_side(kind="activity", title=f"Flagged beside the running analysis: rule "
                                                                    f"{', '.join(rules) or '?'}",
                                            run_id=self.watch.scanner.run_id)
        mode = self.connector.id
        slot = Slot({"status": "running", "mode": mode, "message": "Capturing evidence.", "trace": [], "report": None,
                     "retryable": False, "api_rounds": 0, "model_tool_calls": 0, "model": settings.model},
                    {"status": "idle", "mode": mode, "message": "The Response agent runs after the Investigation agent.",
                     "trace": [], "proposal": None, "operator_choice": None, "approval_request": None, "api_rounds": 0,
                     "model_tool_calls": 0, "model": settings.model}, side=True)
        slot.analysis_incident, slot.flags = incident["incident_id"], list(flags)
        # Kept before the capture's await: a sweep meanwhile must see the incident's analysis, never close it as answered
        self.side_slots[incident["incident_id"]] = slot
        token, active, own = SLOT.set(slot), incidents.ACTIVE.set(incident["incident_id"]), OWN.set(slot.desk)
        try:
            ids = [item["id"] for item in flags if not str(item["id"]).startswith("ANOM-")]
            self.incident("flagged", f"{len(flags)} flagged event(s) of separate activity, analyzed beside the running "
                                     "analysis", stage="detected", refs={"events": ids[:12], "rules": rules})
            minutes = self.watch.settings.window_minutes
            self.analysis_anomalies = self.watch.detector.evidence(self.watch.scanner.run_id or "")
            self.analysis_carried = self.carried()
            evidence = await self.connector.capture(minutes, anomalies=self.analysis_anomalies,
                                                    **self.takes_carried(self.connector.capture))
            self.analysis_evidence = evidence
            slot.budget = investigation.RunBudget(on_spend=self.count_model_use, day=self.watch.day_budget)
            budget, cap = investigation.RUN_BUDGET.set(slot.budget), investigation.ROUND_CAP.set(watch_loop.AUTO_ROUNDS)
            try:
                slot.task = asyncio.create_task(self.run_side(slot, evidence, minutes))
            finally:
                investigation.ROUND_CAP.reset(cap)
                investigation.RUN_BUDGET.reset(budget)
        except (ValueError, OSError, KeyError, TypeError):
            self.side_slots.pop(incident["incident_id"], None)
            self.close_incident("closed", "its evidence couldn't be captured; its flags wait for the next analysis")
            return False
        finally:
            OWN.reset(own)
            incidents.ACTIVE.reset(active)
            SLOT.reset(token)
        self.watch.note("agent", f"a second analysis started beside the running one, for {len(flags)} flagged "
                                 f"event(s) of separate activity, in {incident['incident_id']}")
        return True

    def side_view(self) -> list[dict[str, Any]]:
        """The analyses running beside the page's, for the overview: each one's incident and the agent at work."""
        view = []
        for slot in self.side_running():
            incident = self.incidents.side.get(slot.analysis_incident or "") or {}
            responding = slot.investigation_state.get("status") == "completed"
            state = slot.response_state if responding else slot.investigation_state
            view.append({"incident_id": slot.analysis_incident, "title": incident.get("title", ""),
                         "agent": "response" if responding else "investigation",
                         "message": str(state.get("message") or "")[:200]})
        return view

    def sweep_side(self) -> None:
        """A side incident with no analysis running, no request waiting and no control running is over: it closes,
        as its timeline says (contained once a control was verified, stood down once its request was rejected)."""
        waiting = {entry["proposal"].get("incident_id") for entry in self.inbox}
        if self.rollback_state["status"] in {"proposed", "running"}:  # FIX-16: a restore incident waits for its undo
            waiting.add((self.rollback_state.get("proposal") or {}).get("incident_id"))
        busy = self.executor_state["status"] in {"running", "ready"} or self.rollback_state["status"] == "running"
        for incident_id, incident in list(self.incidents.side.items()):
            slot = self.side_slots.get(incident_id)
            if (slot is not None and (slot.task is None or not slot.task.done())) or incident_id in waiting or busy:
                continue
            kinds = {entry.get("kind") for entry in (self.incidents.get(incident_id) or {}).get("timeline") or []}
            outcome = "contained" if "verified" in incident.get("stages", {}) else "stood_down" if "rejected" in kinds \
                else "closed"
            token = incidents.ACTIVE.set(incident_id)
            try:
                self.close_incident(outcome, "nothing of its undo or repair waits" if incident.get("kind") == "restore"
                                    else "the separate activity was answered; nothing of it waits")
            finally:
                incidents.ACTIVE.reset(token)

    async def run_side(self, slot: Slot, evidence: Any, minutes: int) -> None:
        """The analysis, in its own slot; a request it ends in joins the inbox; its calls count in the hourly cap."""
        ended = "unavailable"
        try:
            await self.run_analysis_worker(evidence.run_id, minutes, evidence)
            ended = self.investigation_state["status"] if self.investigation_state["status"] != "completed" \
                else self.response_state["status"]
            if self.waiting_now():
                self.park_waiting()  # its request waits under Your turn, with everything its approval needs
        except Exception:  # noqa: BLE001 - its flags go back to the watch, which says so
            ended = "unavailable"
        finally:
            calls = slot.budget.calls if slot.budget is not None else 0
            if calls:
                self.watch.ledger.record(datetime.now(timezone.utc), calls)
            if ended in GIVE_BACK:
                self.close_incident("closed", f"the analysis beside the running one ended {ended}; its flags wait for "
                                              "the next analysis")
            self.watch.side_finished(slot.flags, again=ended in GIVE_BACK)
            if slot.analysis_incident:
                self.side_slots.pop(slot.analysis_incident, None)
