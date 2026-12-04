"""Contain first (decision D73, task SPEED-5): a reviewed rule's flag, contained as soon as it is raised.

For a flag of a rule that the pinned policy names (`autonomy.contain_first_rules`), the watch asks for this before
the activity settles. Trusted code captures the evidence, holds a record that says no model has assessed it
(product/contain.py), and takes its own pick from the comparison (D46) through the Response agent's run with no
model; the Policy Gate judges it, and only an action of a kind both the code registry and the pinned policy list as
eligible runs, under a policy grant, after every automatic check but the Investigation agent's assessment passes
(the rule's flag stands in for it). Never at a protected target; Approval only and Observe only prevent it; it
counts against the automatic budget and the decision history's caution. The flags stay with the watch, so the
analysis that follows (Investigation, then Response, and later the follow-up and the undo's offer) keeps it,
undoes it or proposes more. Anything else ends with nothing sent and no request left waiting.
"""

from __future__ import annotations

import inspect
import secrets
from datetime import datetime, timezone
from typing import Any

from mcp import Client

from product import autonomy, contain, response, timing
from product.approvals import approvals
from product.response import ResponseRunner
from webapp import deps
from webapp.state import Stage


class Contain(Stage):
    """The watch's contain-first hook."""

    def contain_rule(self, flags: list[dict[str, Any]]) -> str | None:
        """The first flag's rule that the pinned policy lets contain first, or None."""
        try:
            policy = self.connector.pinned_policy(self.connector.references())
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            return None
        named = autonomy.contain_rules(policy)
        return next((item["rule"] for item in flags if item.get("rule") in named), None)

    async def watch_contain(self, flags: list[dict[str, Any]]) -> bool:
        """True when trusted code's pick passed every check and the Execution agent started; False otherwise, with
        nothing sent and nothing left waiting (the analysis that follows answers the flags)."""
        rule = self.contain_rule(flags)
        if (rule is None or getattr(self, "paused", False) or self.autonomy_mode != autonomy.ON
                or self.stage_start_lock.locked() or self.approval_held() or self.write_refusal() is not None):
            return False
        async with self.stage_start_lock:
            if (self.analysis_running() or self.investigation_state["status"] == "running"
                    or self.response_state["status"] == "running" or self.executor_state["status"] == "running"
                    or self.rollback_state["status"] == "running"):
                return False
            with self.deciding_incident(self.incidents.current_id(), "trusted code's contain first"):
                return await self.contain_now(rule, flags)

    async def contain_now(self, rule: str, flags: list[dict[str, Any]]) -> bool:
        flagged_at = min((item["at"] for item in flags if item.get("at")), default=None)
        try:
            settings = deps.load_settings()  # the run's bounds only: no model is called
            minutes = self.watch.settings.window_minutes
            anomalies = self.watch.detector.evidence(self.watch.scanner.run_id or "")
            capture = self.connector.capture
            carried = ({"carried": self.carried()} if "carried" in inspect.signature(capture).parameters else {})
            evidence = await capture(minutes, anomalies=anomalies, **carried)
        except (ValueError, OSError, KeyError, TypeError):
            return False
        self.park_waiting()  # a request waiting on the card goes to the inbox, as before an analysis
        ids = [item["id"] for item in flags if not str(item["id"]).startswith("ANOM-")]
        self.incident("contain_first", f"contain first: the reviewed rule {rule} flagged it; trusted code picks, "
                                       "before any model", run_id=evidence.run_id, open_as="activity",
                      title=f"Flagged: rule {rule}", refs={"events": ids[:12], "rules": [rule]})
        self.analysis_incident = self.incidents.current_id()
        try:
            async with Client(self.mcp) as mcp_client:
                report = await contain.trusted_report(self.connector.evidence_client(mcp_client, evidence),
                                                      run_id=evidence.run_id, minutes=minutes, rule=rule, flagged=ids)
                if report is None:
                    return self.contain_declined(rule, "the capture couldn't bind the flag")
                # Response's view of the same capture, as for an analysis (Q16): the same events and digest
                rcapture = self.connector.response_capture
                base = {"base": evidence} if "base" in inspect.signature(rcapture).parameters else {}
                held = ({"carried": carried["carried"]}
                        if carried and "carried" in inspect.signature(rcapture).parameters else {})
                seen = await rcapture(report["window_minutes"], end=report["window_end"], anomalies=anomalies,
                                      **base, **held)
                if seen.digest() != report["evidence_digest"] or seen.run_id != report["run_id"]:
                    return self.contain_declined(rule, "the system changed while it was read")
                client = self.connector.evidence_client(mcp_client, seen)
                tokens = (response.CONTAIN_FIRST.set(rule), response.FLOW_REVIEW.set(self.flow_review(seen)),
                          response.PRECEDENTS.set(self.precedents_reader(mcp_client, seen)))
                try:
                    result = await ResponseRunner(None, client, settings).run(report=report,
                                                                               evidence_digest=seen.digest())
                finally:
                    response.PRECEDENTS.reset(tokens[2])
                    response.FLOW_REVIEW.reset(tokens[1])
                    response.CONTAIN_FIRST.reset(tokens[0])
        except Exception:  # noqa: BLE001 - nothing is sent; the analysis that follows answers the flags
            return self.contain_declined(rule, "trusted code couldn't work out its pick")
        proposal = result.get("fixed")
        policy = self.connector.pinned_policy(seen.references)
        if proposal is None:
            return self.contain_declined(rule, "trusted code found no eligible option that stops it"
                                         if result.get("status") == "contain_first" else str(result.get("message") or ""))
        if proposal["action"] not in autonomy.eligible_actions(policy, self.connector.catalog):
            return self.contain_declined(rule, f"trusted code's pick, {proposal['action']}, may not run automatically")
        proposal["contain_first"] = rule  # the Policy Gate and the automatic checks read it (D73)
        self.analysis_evidence, self.proposal_evidence = evidence, seen
        self.analysis_anomalies = anomalies
        self.investigation_state.update({"status": "completed", "mode": self.connector.id, "report": report,
                                         "message": "Contain first: no model has assessed it yet.", "trace": [],
                                         "api_rounds": 0, "model_tool_calls": 0, "model": None})
        self.response_state.update({"status": "completed", "proposal": proposal, "operator_choice": None,
                                    "trace": result.get("trace") or [], "api_rounds": 0, "model_tool_calls": 0,
                                    "message": "Contain first: trusted code's pick, before any model."})
        try:  # RUN-5: recorded first; a journal that can't be written (a full disk) contains nothing
            deps.RuntimeJournal().append("audit", {
                "audit_id": "AUD-" + secrets.token_hex(6).upper(), "created_at": datetime.now(timezone.utc).isoformat(),
                "event_type": "response_proposed", "subject_id": proposal["proposal_id"],
                "details": f"{proposal['action']} target={proposal['target'] or 'none'} report={report['report_id']} "
                           f"selected_by=application contain_first={rule}"})
        except (OSError, ValueError):
            self.response_state.update({"status": "unavailable", "proposal": None, "retryable": False,
                                        "message": "Contain first couldn't record its proposal, so nothing was sent."})
            return False
        approvals.offer(proposal, deps.RuntimeJournal())
        if not self.judge_proposal():
            return False  # denied or a recommendation: recorded and closed by the gate, never sent
        if await self.try_autonomy(contain_rule=rule):
            self.time_stage("contained", flagged_at or timing.now_utc(), timing.now_utc(),
                            f"{proposal['action']} by rule {rule}")
            return True
        self.note_request(proposal, "cleared", reason="contain first declined; the analysis that follows decides")
        self.clear_response("Contain first declined; the analysis that follows decides.")
        return False

    def contain_declined(self, rule: str, why: str) -> bool:
        words = f"contain first: nothing sent for rule {rule}: {why}; the analysis that follows decides"
        self.watch.note("agent", words)
        self.incident("contain_declined", words)
        return False
