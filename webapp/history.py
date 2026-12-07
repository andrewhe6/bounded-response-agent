"""The decision history's wiring (section U): each decision's record, its precedents, its cautions and the read API.

Every proposal that reaches the Policy Gate, and every recorded continued monitoring, gets one record in the
store, and each later step (the answer, the outcome, the follow-up's finding, an undo) settles it. Recording
never stops a step; but when a record can't be written, nothing runs automatically on it (the
automatic checks fail closed), because the next decision couldn't know of it.
"""

from __future__ import annotations

import base64
import json
import zlib
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from product import autonomy, decision_history, operators, redact, techniques
from product.detection.rules import lookup
from product.integration import served_system
from product.precedents import TOOL, views
from webapp import permanence
from webapp.state import Stage

NO_STORE = {"Cache-Control": "no-store"}
LISTED = 50  # decisions `/api/history` lists at most at once
# An action request's later states, as a decision's answer.
ANSWERS = {"approved": "approved", "rejected": decision_history.REJECTED}


class DecisionHistory(Stage):
    """`/api/history`; the records, precedents and cautions the stages use."""

    def init_history(self) -> None:
        self.history_problem: str | None = None  # why a record couldn't be kept, for the rest of this run
        self._suggested: tuple[Any, list[dict[str, Any]]] | None = None
        self._history_version = 0

    # ----- writing -----

    def history_lost(self, what: str) -> None:
        """A record couldn't be written: no automatic action until a restart, and the log says so once."""
        if self.history_problem is None:
            self.history_problem = what
            self.watch.note("warn", f"the decision history couldn't record {what}; nothing runs automatically until this "
                                    "instance is restarted")

    def not_own(self, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A capture's events without Bounded Response's own (its controls' events and the Execution agent's
        probes, which the watch left out after each write). Found in the demo's rehearsal: an undo's probe ran
        the flagged path once, and the history said the activity came back."""
        own = self.watch.skipped
        return [event for event in events if event.get("event_id") not in own]

    def flagged_in(self, evidence: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        """What Detection flags in a capture: the rules with their counts, the alert anomalies, and the
        flagged events."""
        if evidence is None:
            return [], [], []
        view = self.connector.baseline_view(self.watch.baseline())
        rules: dict[str, Any] = {}
        events: list[dict[str, Any]] = []
        for event in self.not_own(evidence.data.get("events") or []):
            match = self.connector.classify(event, view)
            if match is not None and match[1] == "alert":
                rules[match[0]] = rules.get(match[0], 0) + 1
                events.append(event)
        anomalies = [item for item in getattr(evidence, "anomalies", None) or () if type(item) is dict]
        return [{"rule": rule, "count": count} for rule, count in sorted(rules.items())], anomalies, events

    def techniques_in(self, flags: list[dict[str, Any]], anomalies: list[dict[str, Any]]) -> list[str]:
        """T2 (D50): the techniques the flags and anomalies are consistent with, from the reviewed lists."""
        found = techniques.tag_map(self.connector, self.watch.baseline())
        tagged = [tag for item in flags for tag in techniques.rule_tags(found, item["rule"])]
        tagged += [tag for item in anomalies for tag in techniques.clean(item.get("techniques"))]
        return list(dict.fromkeys(tagged))

    def record_decision(self, proposal: dict[str, Any], evidence: Any = None) -> bool:
        """One decision's record, before anything is decided on it; and whether a past control's unit came
        back, which this capture may show."""
        if not proposal.get("proposal_id"):
            return False
        try:
            evidence = evidence if evidence is not None else self.proposal_evidence
            flags, anomalies, flagged = self.flagged_in(evidence)
            now = datetime.now(timezone.utc)
            record = decision_history.record(
                proposal, system=served_system(self.connector), report=self.investigation_state.get("report"),
                # the incident its analysis answers, as its request names it (D69); continued monitoring has none
                incident_id=(proposal.get("incident_id") or getattr(self, "analysis_incident", None)
                             or self.incidents.current_id()), flags=flags, anomalies=anomalies,
                techniques=self.techniques_in(flags, anomalies), now=now)
            record["timing"] = self.incidents.timing_of(record["incident_id"]) if record["incident_id"] else None
            monitoring = proposal.get("action") == self.connector.catalog.MONITORING
            if monitoring:
                record["state"] = "monitoring"
            self.note_returned(proposal, evidence, flagged, now)
            if not self.store.save_decision(record):
                if self.store.available and self.store.decision(proposal["proposal_id"]) is not None:
                    return True  # it already has its record
                if self.store.available:
                    self.history_lost(f"the decision {proposal['proposal_id']}")
                return False
            self._history_version += 1
            if not (monitoring and proposal.get("selected_by") == "application"):
                self.keep_capture(proposal["proposal_id"], evidence)
            return True
        except Exception:  # noqa: BLE001 - recording describes a decision; it never stops one
            self.history_lost(f"the decision {proposal.get('proposal_id')}")
            return False

    def keep_capture(self, decision_id: str, evidence: Any) -> None:
        """The decision's capture, for a replay (U5), where its connector can give it."""
        export = getattr(evidence, "export", None)
        if callable(export):
            self.store.save_capture(decision_id, evidence.digest(), export())

    def note_returned(self, proposal: dict[str, Any], evidence: Any, flagged: list[dict[str, Any]],
                      now: datetime) -> None:
        """Whether the unit of an earlier verified control shows up again in this capture."""
        records = self.store.decisions(limit=200) or []
        comparison = proposal.get("observed_comparison") or {}
        own = self.watch.skipped  # Bounded Response's own events never show a unit coming back
        flows = [{**unit, "event_ids": [event_id for event_id in unit.get("event_ids") or [] if event_id not in own]}
                 for unit in decision_history.flows_of(comparison, flagged, self.connector.catalog, lookup)]
        for decision_id in decision_history.returned(records, decision_history.units_of(comparison),
                                                     (evidence.data.get("events") or []) if evidence is not None else [],
                                                     flows):
            self.settle_decision(decision_id, {"came_back": {"at": now.isoformat(), "seen_by": proposal["proposal_id"]}})

    def settle_decision(self, decision_id: Any, change: dict[str, Any], proposal: dict[str, Any] | None = None) -> None:
        """A decision's later step. One that counts against its option must be kept: a missing record is
        written first (from its proposal), and a write that fails stops automatic actions."""
        if type(decision_id) is not str or not self.store.available:
            return
        try:
            done = self.store.settle_decision(decision_id, change)
            if not done and proposal is not None and self.store.decision(decision_id) is None:
                self.record_decision(proposal)
                done = self.store.settle_decision(decision_id, change)
            if done:
                self._history_version += 1
            elif change.get("caution"):
                self.history_lost(f"the outcome of {decision_id}")
        except Exception:  # noqa: BLE001
            self.history_lost(f"the outcome of {decision_id}")

    def history_request(self, proposal: dict[str, Any], state: str, fields: dict[str, Any]) -> None:
        """An action request's new state (webapp/autonomy_wiring.py `note_request`), on its decision."""
        now = datetime.now(timezone.utc).isoformat()
        self.trend_request(proposal, state)  # USE-6
        change: dict[str, Any] = {"state": state}
        gate = proposal.get("gate") or {}
        if state in ("automatic", "approval", "denied", "recommendation") and gate.get("outcome"):
            change["gate"] = {"outcome": gate["outcome"], "reason": decision_history.text(gate.get("reason"), 240)}
        if state in ANSWERS:
            change["answer"] = {"choice": ANSWERS[state], "by": "person", "at": now,
                                "source": fields.get("source") or "dashboard",
                                "reason": decision_history.text(fields.get("reason"), 300)}
            if fields.get("operator") or operators.label():  # TRUST-1 (D77): who, with their role
                change["answer"]["operator"] = fields.get("operator") or operators.label()
        elif state in ("expired", "cleared"):
            change["ended"] = decision_history.text(fields.get("reason"), 240)
        if state == "rejected":
            change["caution"] = {"kind": decision_history.REJECTED, "at": now}
        self.settle_decision(proposal.get("proposal_id"), change, proposal)

    def trend_request(self, proposal: dict[str, Any], state: str) -> None:
        """USE-6: how a request ended, and its times, in the day's counts. A proposal judged by the Policy Gate (its
        request made, or denied, or saved as a recommendation) gives the time from its incident's flag; an answer, the
        time from the request."""
        if state in ("approval", "automatic", "denied", "recommendation"):
            decision_id = proposal.get("proposal_id")
            kept = self.store.decision(decision_id) if type(decision_id) is str else None
            timed = self.incidents.timing_of(kept["incident_id"]) if kept and kept.get("incident_id") else None
            self.count_time("to_proposal", (timed or {}).get("to_decision"))
        if state in ("denied", "recommendation", "approved", "rejected", "expired"):
            self.count_trend(f"ended:{state}")
        if state in ("approved", "rejected"):
            decision_id = proposal.get("proposal_id")
            kept = self.store.decision(decision_id) if type(decision_id) is str else None
            asked = decision_history.when((kept or {}).get("created_at"))
            if asked is not None:
                self.count_time("to_answer", (datetime.now(timezone.utc) - asked).total_seconds())

    def history_automatic(self, proposal: dict[str, Any], result: dict[str, Any]) -> None:
        """What the automatic checks said; an authorization is the decision's answer."""
        now = datetime.now(timezone.utc).isoformat()
        change: dict[str, Any] = {"automatic": {
            "authorized": result["authorized"], "reason": decision_history.text(result.get("reason"), 240),
            "failed": [item["check"] for item in result.get("checks") or [] if not item["passed"]]}}
        if result["authorized"]:
            change["answer"] = {"choice": "automatic", "by": "policy", "at": now, "source": None, "reason": None}
            self.count_trend("ended:automatic")  # USE-6
        self.settle_decision(proposal.get("proposal_id"), change, proposal)

    def history_outcome(self, proposal: dict[str, Any], status: str, result: dict[str, Any]) -> None:
        """What the Execution agent reported of the decision's control. One that a failed run left to
        reconcile stays pending: nothing else is sent before it is settled."""
        now = datetime.now(timezone.utc)
        reason = result.get("reason")
        if status == "verified":
            found = decision_history.VERIFIED
        elif status == "rolled_back":
            found = decision_history.ROLLED_BACK
        elif status == "denied":
            found = decision_history.NOT_SENT
        elif not result or str(reason).startswith("inconclusive"):
            found = decision_history.PENDING if self.reconcile_pending else decision_history.UNKNOWN
        else:
            found = decision_history.FAILED
        duration = proposal.get("duration_seconds")
        ends = result.get("expires_at") or ((now + timedelta(seconds=duration)).isoformat()
                                            if type(duration) is int and duration > 0 else None)
        change: dict[str, Any] = {"state": "applied" if found == decision_history.VERIFIED else "failed", "outcome": {
            "status": found, "reason": decision_history.text(reason, 120), "at": now.isoformat(), "ends_at": ends,
            "control_took_effect": result.get("control_took_effect"),
            "mission_requirements_met": result.get("mission_requirements_met"),
            "control_event_id": decision_history.text(result.get("control_event_id"), 40)}}
        if found in (decision_history.FAILED, decision_history.ROLLED_BACK, decision_history.UNKNOWN):
            change["caution"] = {"kind": found, "at": now.isoformat()}
        kept = self.store.decision(proposal["proposal_id"]) if proposal.get("proposal_id") else None
        if kept and kept.get("incident_id"):  # SPEED-1: the stage times up to the control's outcome
            change["timing"] = self.incidents.timing_of(kept["incident_id"])
        self.settle_decision(proposal.get("proposal_id"), change, proposal)

    def history_reconciled(self, operation: dict[str, Any], verdict: str) -> None:
        """What reconciliation found of an operation a stopped server left unsettled."""
        now = datetime.now(timezone.utc).isoformat()
        if operation.get("kind") == "control":
            found = {"applied": decision_history.APPLIED, "reversed": decision_history.ROLLED_BACK,
                     "unknown": decision_history.UNKNOWN}.get(verdict, decision_history.NOT_SENT)
            change: dict[str, Any] = {"outcome": {"status": found, "reason": "reconciled", "at": now, "ends_at": None}}
            if found in (decision_history.ROLLED_BACK, decision_history.UNKNOWN):
                change["caution"] = {"kind": found, "at": now}
            self.settle_decision(operation.get("subject_id"), change)
        elif operation.get("kind") == "rollback":
            decision = next((item for item in self.store.decisions(limit=200) or []
                             if (item.get("undo") or {}).get("rollback_id") == operation.get("subject_id")), None)
            if decision is not None:
                self.settle_decision(decision["decision_id"], {"undo": {
                    **decision["undo"], "status": "restored" if verdict == "applied" else verdict}})

    def history_follow_up(self, entry: dict[str, Any], finding: str, flagged: list[str]) -> None:
        """The follow-up's finding of a decision's control; activity that Detection still flags at its target
        is activity that came back."""
        if entry.get("kind") != "control":
            return
        now = datetime.now(timezone.utc).isoformat()
        if type(finding) is str and finding.replace("_", "").isalpha() and len(finding) <= 40:
            self.count_trend(f"follow_up:{finding}")  # USE-6
        change: dict[str, Any] = {"follow_up": {"finding": finding, "at": now}}
        if flagged:
            change["came_back"] = {"at": now, "seen_by": "follow_up"}
        self.settle_decision(entry.get("decision_id"), change)

    def history_undo_approved(self, rollback: dict[str, Any], source: str) -> None:
        """An approved undo, on the decision whose control it undoes. It counts against the option when it
        answers a side effect, or when the operator asked for it before Bounded Response proposed it; an
        undo made while disabling or detaching is cleanup, and doesn't."""
        decision = self.store.decision(rollback["source_proposal_id"]) if rollback.get("source_proposal_id") else None
        if decision is None:
            return
        now = datetime.now(timezone.utc).isoformat()
        asked, cleanup = rollback.get("proposed_by") == "operator", rollback.get("cleanup") is True
        early = asked and not cleanup and rollback.get("control_event_id") not in self.watch.offered
        kind = (decision_history.SIDE_EFFECT if (decision.get("follow_up") or {}).get("finding") == "side_effect" else
                decision_history.OPERATOR_UNDO if early else None)
        change: dict[str, Any] = {"undo": {"rollback_id": rollback["rollback_id"], "at": now, "source": source,
                                           "asked_by": "operator" if asked else "bounded_response",
                                           "early": early, "cleanup": cleanup, "status": "approved"}}
        if kind is not None:
            change["caution"] = {"kind": kind, "at": now}
        self.settle_decision(decision["decision_id"], change, {"proposal_id": decision["decision_id"]})

    def history_undo_outcome(self, rollback: dict[str, Any], status: str, reason: Any = None) -> None:
        decision = self.store.decision(rollback["source_proposal_id"]) if rollback.get("source_proposal_id") else None
        if decision is not None and (decision.get("undo") or {}).get("rollback_id") == rollback["rollback_id"]:
            self.settle_decision(decision["decision_id"], {"undo": {
                **decision["undo"], "status": "restored" if status in (
                    "restored", "path_restored_mission_not_restored") else status,
                # DASH-12: why an undo was refused, so the page can say when it no longer can be
                **({"reason": str(reason)[:60]} if reason and status not in ("restored",) else {})}})

    # ----- reading -----

    def history_policy(self, evidence: Any) -> dict[str, Any] | None:
        return self.connector.pinned_policy(evidence.references) if evidence is not None else None

    def history_check(self, proposal: dict[str, Any], policy: Any) -> dict[str, Any]:
        """What the automatic checks need of the history: whether this decision is on record, and whether
        its option is cautious on its unit now. Anything unreadable fails closed."""
        if self.history_problem is not None:
            return {"recorded": False, "problem": f"the decision history couldn't record {self.history_problem}"}
        records = self.store.decisions(action=proposal.get("action"))
        if records is None:
            if (self.store.history_check() or {}).get("status") == "broken":  # H4: an edit shows, and fails closed
                return {"recorded": False, "problem": "the decision history was edited outside Bounded Response; a "
                                                      "person must look (bounded-agent history --reseal)"}
            return {"recorded": False, "problem": "the decision history can't be read"}
        if not any(item.get("decision_id") == proposal.get("proposal_id") for item in records):
            return {"recorded": False, "problem": "this decision couldn't be recorded"}
        comparison = proposal.get("observed_comparison") or {}
        return {"recorded": True, "problem": None, "caution": decision_history.caution_for(
            records, action=proposal.get("action"), target=proposal.get("target"),
            units=decision_history.acts_on(comparison, proposal.get("action"), proposal.get("target")),
            now=datetime.now(timezone.utc), seconds=decision_history.caution_seconds(policy))}

    def precedents_view(self, comparison: dict[str, Any], evidence: Any) -> dict[str, Any] | None:
        records = self.store.decisions()
        if records is None:
            return None
        flags, anomalies, _ = self.flagged_in(evidence)
        return decision_history.view(records, {"observed_comparison": comparison}, flags=flags, anomalies=anomalies,
                                     policy=self.history_policy(evidence), now=datetime.now(timezone.utc))

    def precedents_reader(self, session: Any, evidence: Any) -> Any:
        """What a Response run reads of the history (product/response.py PRECEDENTS): trusted code's view of
        its comparison, and the bounded part of it, read through the read-only MCP tool."""
        async def read(comparison: dict[str, Any]) -> dict[str, Any] | None:
            shown = self.precedents_view(comparison, evidence)
            bounded = decision_history.for_model(shown) if shown else None
            if bounded is None:
                return None if shown is None else {"shown": shown, "read": None}
            reply = await session.call_tool(TOOL, {"precedents_id": views.add(bounded)})
            content = reply.structured_content
            if reply.is_error or type(content) is not dict or content.get("status") != "ok":
                raise ValueError("The precedents are unavailable.")
            return {"shown": shown, "read": content}
        return read

    @staticmethod
    def past_lines(proposal: dict[str, Any] | None) -> list[str]:
        """What came of a waiting option before, in words (U2)."""
        return decision_history.card_lines((proposal or {}).get("precedents"), (proposal or {}).get("action"),
                                           (proposal or {}).get("target"))

    def history_suggestions(self) -> list[dict[str, Any]]:
        """The policy changes a person could consider (U4), recomputed only when a decision changed."""
        try:
            policy = self.connector.pinned_policy(self.connector.references())
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            policy = None
        now = datetime.now(timezone.utc)
        key = (self._history_version, now.strftime("%Y-%m-%d %H"), str((policy or {}).get("autonomy")))
        if self._suggested is None or self._suggested[0] != key:
            self._suggested = (key, decision_history.suggestions(
                self.store.decisions() or [], catalog=self.connector.catalog, policy=policy,
                eligible=autonomy.eligible_actions(policy, self.connector.catalog), now=now))
        return deepcopy(self._suggested[1])

    def history_view(self) -> dict[str, Any]:
        """The history's state, in the overview."""
        return {"available": self.store.available and self.history_problem is None,
                "problem": self.history_problem or self.store.problem, "suggestions": self.history_suggestions()}

    def history_row(self, item: dict[str, Any], now: datetime) -> dict[str, Any]:
        return {**{key: item.get(key) for key in ("decision_id", "created_at", "incident_id", "action", "target", "state",
                                                  "selected_by", "caution", "acts_on")},
                "label": self.connector.catalog.label(item.get("action")),
                "result": decision_history.outcome_words(item, now), "came_back": decision_history.came_back(item, now),
                # DASH-12: a change with no undo, and one whose undo the system no longer allows
                "permanent": permanence.permanent(self.connector.catalog, item.get("action")),
                "undo_lost": permanence.undo_lost(item)}

    async def history_export(self, request: Request) -> Any:
        """D71 (DASH-6a): `history --export` as a download: every decision as one JSONL line, oldest first, the record's
        own fields only (decision_history.exported); `?captures=1` adds each kept capture, as `--captures` does."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        with_captures = request.query_params.get("captures") == "1"
        found = self.store.decisions() or []
        # REAL-1c (D78): an export of a real system's records goes out redacted, its captures too
        redacted = not self.standing().synthetic
        lines = []
        for item in reversed(found):
            text = decision_history.exported(item)
            kept = self.store.capture(item["decision_id"]) if with_captures else None
            if kept is not None:
                capture = redact.deep(kept.get("capture", kept)) if redacted else kept.get("capture", kept)
                packed = base64.b64encode(zlib.compress(json.dumps(capture).encode("utf-8"))).decode("ascii")
                text = json.dumps({**json.loads(text), "digest": kept.get("digest"), "capture_zlib_base64": packed},
                                  ensure_ascii=False, separators=(",", ":"))
            if redacted:
                text = json.dumps(redact.deep(json.loads(text)), ensure_ascii=False, separators=(",", ":"))
            lines.append(text)
        name = f"{served_system(self.connector).split('/')[-1]}-decisions{'-captures' if with_captures else ''}.jsonl"
        return Response("".join(line + "\n" for line in lines), media_type="application/x-ndjson",
                        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})

    async def history_list(self, request: Request) -> Any:
        """`?before=ID&action=NAME&limit=N`: the decisions, newest first."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        query = request.query_params
        try:
            limit = int(query.get("limit", LISTED))
            if not 1 <= limit <= LISTED:
                raise ValueError
        except ValueError:
            return JSONResponse({"error": f"limit is 1-{LISTED}."}, status_code=400)
        records = self.store.decisions()
        if records is None:
            return JSONResponse({"status": "unavailable", "decisions": [], "actions": [],
                                 "problem": self.store.problem or "The decision history can't be read."}, headers=NO_STORE)
        actions = sorted({str(item.get("action")) for item in records})
        chosen = [item for item in records if query.get("action") in (None, "", item.get("action"))]
        if query.get("before"):
            place = next((index for index, item in enumerate(chosen) if item["decision_id"] == query["before"]), None)
            chosen = chosen[place + 1:] if place is not None else []
        now = datetime.now(timezone.utc)
        return JSONResponse({"status": "ok", "total": len(records), "actions": [
            {"action": name, "label": self.connector.catalog.label(name)} for name in actions],
            "decisions": [self.history_row(item, now) for item in chosen[:limit]], "more": len(chosen) > limit},
            headers=NO_STORE)

    async def history_detail(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        found = self.store.decision(str(request.path_params.get("decision_id"))[:60])
        if found is None:
            return JSONResponse({"error": "No such decision."}, status_code=404)
        return JSONResponse({**found, **{key: value for key, value in self.history_row(
            found, datetime.now(timezone.utc)).items() if key in ("label", "result", "came_back")},
            "has_capture": self.store.capture(found["decision_id"]) is not None}, headers=NO_STORE)
