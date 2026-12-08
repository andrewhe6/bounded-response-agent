"""Read-only Response Agent: one bounded proposal over a connector's capture and comparison.

Everything about the connected system (the comparable actions and their exact targets, the reviewed
policy and baseline IDs, the comparison, the model's instructions, the system's own proposal rules)
comes from the capture's analysis profile (`mcp_client.profile`); this module imports no connector.

This module is the run: its model calls, its tools and its result. What a reply may hold is in
`response_shape.py`, the options trusted code writes itself in `response_options.py`, re-thinks in
`response_rethink.py`, and the check of a reply in `response_check.py` (CODE-4).
"""

from __future__ import annotations

import asyncio
import json
import time
import secrets
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from openai import AsyncOpenAI, OpenAIError

from product.investigation import (BUDGET_MESSAGE, MAX_TOOL_RESULT_BYTES,
                     MODEL_TIMEOUT_SECONDS, INVESTIGATION_TOOLS, RUN_BUDGET, TOOL_TIMEOUT_SECONDS, InvestigationSettings,
                     _tool, capped, load_api_key, load_settings, model_error_retryable,
                     model_retry_after,
                     model_refused)
from product import aliases
from product import carried, countermeasures, option_kinds, skills, techniques
from product.comparison import less_disruptive_eligible
from product.timeutil import in_window, timestamp
# The reply's shape, trusted code's own picks and words, re-thinks and the reply's check are each in a module of
# their own (CODE-4); what this module and its callers use of them is imported here, as before.
from product.response_shape import captured_anomalies, report_view, response_schema
from product.response_shape import FIELDS as FIELDS, OPTION_TEXT_MAX as OPTION_TEXT_MAX, RATIONALE_KEYS as RATIONALE_KEYS
from product.response_options import contested, fixed_pick, fixed_selection, model_free, routine_selection
from product.response_options import (clip as clip, options_by_code as options_by_code,
                                      questions_by_code as questions_by_code, rationale_by_code as rationale_by_code,
                                      written as written)
from product.response_rethink import rethink_refusal, rethink_view
from product.response_rethink import rank_of as rank_of
from product.response_check import ResponseCitationError, ResponsePolicyError, _validate_proposal
from product.response_check import _own_option as _own_option


# S4: the server's review of a comparison against the flow graph and the pinned map
# (product/flowmap.py `review`), set around the Response run it belongs to; None adds nothing, and
# bounded autonomy then fails closed for want of it.
FLOW_REVIEW: ContextVar[Callable[[dict[str, Any]], dict[str, Any]] | None] = ContextVar("flow_review", default=None)
# The read tools a Response run uses; none is offered to the model.
RESPONSE_TOOLS = {**INVESTIGATION_TOOLS, "get_response_policy": _tool(
    "get_response_policy", "Read the reviewed response planning policy; this does not grant approval.",
    {"policy_id": {"type": "string", "description": "A policy ID returned by the catalog."}})}
# Q13b: an approved plan's next step, set by the server around the Response run that may propose it.
APPROVED_PLAN: ContextVar[dict[str, Any] | None] = ContextVar("approved_plan", default=None)
# Q26 (D41): the options the operator rejected in this incident, set by the server around a re-think.
# Each is {action, target, parameters, duration_seconds, disruption_rank, reason}; a reason is the
# operator's note, handed to the model as quoted data in the input, never in its instructions.
REJECTIONS: ContextVar[list[dict[str, Any]] | None] = ContextVar("rejections", default=None)
# SPEED-3c: the Response agent's preflight, worked out while the Investigation agent ran (ResponseRunner.prepare), and
# the server's Policy Gate outcome for each option of a comparison.
PREPARED: ContextVar[dict[str, Any] | None] = ContextVar("prepared", default=None)
GATE_VIEW: ContextVar[Callable[[dict[str, Any]], dict[str, Any]] | None] = ContextVar("gate_view", default=None)
# D73 (SPEED-5): the reviewed rule whose flag contains first, set by the server around a run with no model: the run
# then gives trusted code's pick (D46) from the comparison, as `fixed`, for the automatic checks.
CONTAIN_FIRST: ContextVar[str | None] = ContextVar("contain_first", default=None)
# FIX-5 (D65): found live, an instruction in a rejection's reason moved a re-think to a heavier option. What a
# re-think is told is the `rethink` skill (D66).
# U2 (D49): the server's read of the decision history for a comparison, set around the Response run it
# belongs to: {"shown": trusted code's view, "read": what the read-only MCP tool returned of it, or None}.
PRECEDENTS: ContextVar[Callable[[dict[str, Any]], Awaitable[dict[str, Any] | None]] | None] = ContextVar(
    "precedents", default=None)
# OPT-5: the core options this incident can't take now, each with why (evidence is gathered once per incident), set
# by the server around the Response run; the model reads it as data, and trusted code refuses such a pick.
OBSERVE_UNAVAILABLE: ContextVar[dict[str, str] | None] = ContextVar("observe_unavailable", default=None)


class ResponseRunner:
    def __init__(self, model_client: Any, mcp_client: Any, settings: InvestigationSettings,
                 progress: Callable[[dict[str, Any]], None] | None = None) -> None:
        self.model_client = model_client
        self.mcp_client = mcp_client
        self.settings = settings
        self.progress = progress
        self.trace: list[dict[str, Any]] = []

    def _record(self, entry: dict[str, Any]) -> None:
        self.trace.append(entry)
        if self.progress:
            self.progress(entry)

    def _result(self, status: str, message: str, *, proposal: dict[str, Any] | None = None,
                api_rounds: int = 0, model_tool_calls: int = 0,
                retryable: bool | None = None, retry_after: int | None = None) -> dict[str, Any]:
        return {"status": status, "message": message, "proposal": proposal, "trace": list(self.trace),
                "retryable": status in {"model_unavailable", "model_output_invalid"} if retryable is None else retryable,
                "model": self.settings.model, "api_rounds": api_rounds,
                "model_tool_calls": model_tool_calls,
                **({"retry_after": retry_after} if retry_after is not None else {})}  # RUN-6: the provider's wait

    async def _call(self, name: str, args: dict[str, Any], selected_by: str) -> dict[str, Any]:
        began = time.monotonic()
        response = await asyncio.wait_for(self.mcp_client.call_tool(name, args), TOOL_TIMEOUT_SECONDS)
        if response.is_error or type(response.structured_content) is not dict:
            raise ValueError("A Response evidence tool returned an error.")
        result = response.structured_content
        if len(json.dumps(result, ensure_ascii=False).encode()) > MAX_TOOL_RESULT_BYTES:
            raise ValueError("A Response evidence result exceeded its size limit.")
        self._record({"stage": "tool_result", "selected_by": selected_by,
                      "tool": name, "arguments": args, "result": result,
                      "seconds": round(time.monotonic() - began, 3)})
        return result

    async def prepare(self, *, minutes: int) -> dict[str, Any]:
        """SPEED-3c: the Response agent's preflight on a capture, before the Investigation report exists: the reads, the
        comparison, the flow review, the precedents and the Policy Gate's outcome for each option. The run takes it as
        it is when its capture and window are the same; nothing in it depends on the report."""
        began = time.monotonic()
        mode = getattr(self.mcp_client, "mode", None)
        profile: Any = getattr(self.mcp_client, "profile", None)
        if type(mode) is not str or not mode or getattr(profile, "mode", None) != mode:
            return {"failed": self._result("unavailable", "The capture names no connector.")}
        try:
            bundle = await self._preflight(minutes, profile)
        except (ValueError, TimeoutError, OSError, KeyError, TypeError, AttributeError):
            return {"failed": self._result("unavailable", "Response evidence or tool discovery was unavailable.")}
        if "failed" not in bundle:
            bundle.update(minutes=minutes, mode=mode, digest=self.mcp_client.digest(), trace=list(self.trace),
                          seconds=round(time.monotonic() - began, 3))
        return bundle

    async def _preflight(self, minutes: int, profile: Any) -> dict[str, Any]:
        """What the Response agent reads and works out before its model round, none of it from the report: the reads,
        the complete window, the reviewed records, each option's impact and the comparison, the flow review, the
        precedents and the Policy Gate's outcome for each option. A problem comes back as {"failed": result}."""
        policy_id, baseline_id = profile.policy_id, profile.baseline_id
        listing = await asyncio.wait_for(self.mcp_client.list_tools(), TOOL_TIMEOUT_SECONDS)
        available = {item.name: item for item in listing.tools if item.name in RESPONSE_TOOLS}
        analysis_tools = {item.name: item for item in listing.tools if item.name in profile.analysis_tools}
        if (set(available) != set(RESPONSE_TOOLS) or set(analysis_tools) != set(profile.analysis_tools)
                or any(item.annotations is None or item.annotations.read_only_hint is not True
                       for item in (*available.values(), *analysis_tools.values()))):
            return {"failed": self._result("unavailable", "The Response read-only tool set is unavailable.")}
        context = await self._call("get_it_environment", {}, "response_preflight")
        events_result = await self._call("get_it_recent_events", {"minutes": minutes, "limit": 100}, "response_preflight")
        catalog = await self._call("get_reference_catalog", {}, "response_preflight")
        policy_result = await self._call("get_response_policy", {"policy_id": policy_id}, "response_preflight")
        baseline_result = await self._call("get_reference_baseline", {"baseline_id": baseline_id}, "response_preflight")
        results = (context, events_result, catalog, policy_result, baseline_result)
        if any(item.get("status") != "ok" for item in results):
            return {"failed": self._result("insufficient_evidence", "Response evidence or policy is unavailable.")}
        source_sha = catalog["sha256"]
        if any(item.get("sha256") not in {None, source_sha} for item in results):
            return {"failed": self._result("stale_evidence", "The Investigation report no longer matches this replay or "
                                                             "policy.")}
        captured = self.mcp_client.data
        incomplete = not profile.history_complete(captured, context, events_result)
        # The listing shows the window's newest 100 events; the comparison and the citations
        # cover every event in the window, from the complete capture (M3d).
        events = in_window(captured["events"], timestamp(events_result["window_start"]),
                           timestamp(events_result["window_end"]))
        if (incomplete or events_result["total_matching"] != len(events)
                or events_result["events"] != events[-len(events_result["events"]):]):
            return {"failed": self._result("insufficient_evidence", "The Response event history is incomplete.")}
        references = {policy_result["record"]["id"], baseline_result["record"]["id"]}
        # The assets and behavior guides come up front too, without a model round, so the
        # model can usually propose in its first call.
        reference_records = []
        for name, category, argument in (("get_reference_asset", "assets", "asset_id"),
                                         ("get_behavior_guide", "behavior_guides", "guide_id")):
            for identifier in (catalog.get("ids") or {}).get(category, [])[:20]:
                record = await self._call(name, {argument: identifier}, "response_preflight")
                if record.get("status") == "ok" and type(record.get("record")) is dict:
                    reference_records.append(record["record"])
                    references.add(record["record"]["id"])
        context["latest_sequence"] = events_result["latest_sequence"]
        # C7a: the impact analysis and simulation of every comparable action come through the
        # read-only MCP tools, recorded in the trace. No model round is used.
        analyses = {}
        for name in profile.actions:
            for tool in profile.analysis_tools:
                result = await self._call(tool, {"action": name}, "response_preflight")
                if result.get("status") not in {"ok", "limitation"} or result.get("action") != name:
                    return {"failed": self._result("insufficient_evidence", "Response impact analysis is unavailable.")}
                analyses[(tool, name)] = result
        comparison = profile.comparison(events, baseline_result["record"], context, analyses)
        # S4: the server's flow review names, for each option, the flows it may cut that no
        # reviewed baseline or pinned map covers. It sits beside the comparison, unchanged.
        review = FLOW_REVIEW.get()
        flow_review = review(comparison) if review is not None else None
        # U2: what came of similar decisions, beside the comparison too, and never part of it. Without
        # it the analysis goes on, and the automatic checks read the history themselves.
        past = None
        if PRECEDENTS.get() is not None:
            try:
                reader = PRECEDENTS.get()
                if reader is not None:
                    past = await asyncio.wait_for(reader(comparison), TOOL_TIMEOUT_SECONDS)
            except (ValueError, TimeoutError, OSError, KeyError, TypeError):
                self._record({"stage": "precedents_unavailable"})
        # SPEED-3c: the Policy Gate's outcome for each option, as the server judges it (product/gate.py); data for the
        # Response agent, never a decision: the proposal it makes is judged again.
        gate_view, gate_outcomes = GATE_VIEW.get(), None
        if gate_view is not None:
            try:
                gate_outcomes = gate_view(comparison)
            except (ValueError, TypeError, KeyError, AttributeError):
                gate_outcomes = None
        return {"context": context, "events_result": events_result, "catalog": catalog, "policy_result": policy_result,
                "baseline_result": baseline_result, "source_sha": source_sha, "events": events,
                "reference_records": reference_records, "references": sorted(references), "comparison": comparison,
                "flow_review": flow_review, "precedents": (past or {}).get("shown"), "read": (past or {}).get("read"),
                "gate_outcomes": gate_outcomes}

    async def run(self, *, report: dict[str, Any], evidence_digest: str) -> dict[str, Any]:
        api_rounds = 0
        model_tool_calls = 0
        try:
            # The capture names its connector (`mode`) and brings that system's analysis profile.
            mode = getattr(self.mcp_client, "mode", None)
            profile: Any = getattr(self.mcp_client, "profile", None)
            if (type(mode) is not str or not mode or report.get("mode") != mode
                    or getattr(profile, "mode", None) != mode):
                return self._result("stale_evidence", "Investigation and Response modes do not match.")
            # Without a model client, only a report that needs no Response review is handled.
            application = self.model_client is None
            contain = CONTAIN_FIRST.get()  # D73: a reviewed rule's flag contains first, with trusted code's pick
            if application and not model_free(report, mode) and contain is None:
                return self._result("unavailable", "This report needs the Response model.", retryable=False)
            if type(report["window_minutes"]) is not int or not 1 <= report["window_minutes"] <= 60:
                return self._result("insufficient_evidence", "The Investigation window is invalid.")
            minutes = report["window_minutes"]
            policy_id, baseline_id = profile.policy_id, profile.baseline_id
            # SPEED-3c: the preflight the server worked out while the Investigation agent ran, on the same capture
            # (its digest and window), is taken as it is, with its trace; otherwise it runs now.
            ready = PREPARED.get()
            if (type(ready) is dict and ready.get("minutes") == minutes and ready.get("mode") == mode
                    and ready.get("digest") == self.mcp_client.digest()):
                self.trace.extend(ready["trace"])  # its reads, kept in this run's trace as they were made
                self._record({"stage": "preflight_ready", "seconds": ready.get("seconds", 0.0)})
                bundle = ready
            else:
                bundle = await self._preflight(minutes, profile)
                if "failed" in bundle:
                    return bundle["failed"]
            context, events_result, catalog = bundle["context"], bundle["events_result"], bundle["catalog"]
            policy_result, baseline_result = bundle["policy_result"], bundle["baseline_result"]
            source_sha, events = bundle["source_sha"], bundle["events"]
            reference_records, references = bundle["reference_records"], set(bundle["references"])
            comparison, flow_review = bundle["comparison"], bundle["flow_review"]
            precedents, read, gate_outcomes = bundle["precedents"], bundle["read"], bundle.get("gate_outcomes")
            policy = policy_result["record"]
            if (context["run_id"] != report["run_id"] or events_result["run_id"] != report["run_id"]
                    or events_result["window_end"] != report["window_end"]
                    or report["reference_sha256"] != source_sha
                    or context.get("reference_sha256") != source_sha):
                return self._result("stale_evidence", "The Investigation report no longer matches this replay or policy.")
            if (report.get("evidence_digest") != self.mcp_client.digest()
                    or evidence_digest != self.mcp_client.digest()
                    or report.get("event_sequence") != str(events_result["latest_sequence"])
                    or report.get("window_start") != events_result["window_start"]):
                return self._result("stale_evidence",
                                    f"{mode.capitalize()} Investigation state or fixed window changed; rerun Investigation.")
            if not events or not set(report["event_ids"]) <= {item["event_id"] for item in events}:
                return self._result("insufficient_evidence", "The Investigation-cited events are unavailable.")
            # T4, T8 (D50, D51): what each option counters, the plans trusted code works out, and what is
            # missing, beside the comparison too, and never part of it. Without the vetted subset, nothing.
            seen: list[dict[str, Any]] = []
            try:
                # FIX-15: Bounded Response's own control and probe events are no activity
                activity = carried.activity(events, getattr(self.mcp_client, "carried", None))
                seen = profile.techniques_seen(activity, baseline_result["record"], context.get("anomalies") or ()) \
                    if getattr(profile, "techniques_seen", None) is not None else []
                technique_view = countermeasures.view(comparison, seen, report, profile, policy_result["record"])
            except (ValueError, TypeError, KeyError, AttributeError):
                technique_view = None
                self._record({"stage": "techniques_unavailable"})
            if read is not None:
                self._record({"stage": "tool_result", "selected_by": "response_preflight",
                              "tool": "get_decision_precedents", "arguments": {}, "result": read})
            # The policy is checked against the action registry.
            if (policy["id"] != policy_id or not profile.catalog.policy_covers(policy)
                    or baseline_result["record"]["id"] != baseline_id):
                return self._result("insufficient_evidence", "The response policy does not cover this demonstration.")

            async def finish(selection: dict[str, Any], fixed: dict[str, Any] | None = None) -> dict[str, Any]:
                """Recheck the evidence after the selection, then record the proposal. `fixed` marks trusted
                code's own pick (Z1a): why, and what it leaves open."""
                current = await self._call("get_it_recent_events", {"minutes": minutes, "limit": 100},
                                           "response_verification")
                latest = await self._call("get_reference_catalog", {}, "response_verification")
                latest_context = await self._call("get_it_environment", {}, "response_verification")
                latest_context["latest_sequence"] = current.get("latest_sequence")
                if (current != events_result or latest.get("sha256") != source_sha
                        or latest_context != context
                        or not await self.mcp_client.is_current()):
                    return self._result("stale_evidence", "Evidence changed during Response review.",
                                        api_rounds=api_rounds, model_tool_calls=model_tool_calls)
                created = datetime.now(timezone.utc)
                proposal = {"proposal_id": "DEC-" + secrets.token_hex(6).upper(),
                            # Q11a: the action request's ID, the operation ID the system will see.
                            "action_id": "OP-" + secrets.token_hex(6).upper(),
                            "created_at": created.isoformat(),
                            "expires_at": (created + timedelta(minutes=15)).isoformat(),
                            "report_id": report["report_id"], "run_id": report["run_id"],
                            "evidence_digest": evidence_digest,
                            "policy_sha256": source_sha, "policy_version": catalog["version"],
                            **selection, "observed_comparison": comparison, "flow_review": flow_review,
                            **({"techniques": technique_view} if technique_view is not None else {}),
                            **({"derived_plan": derived} if (derived := countermeasures.matching_plan(
                                technique_view, selection.get("steps") or [])) else {}),
                            **({"precedents": precedents} if precedents is not None else {}),
                            "checked_reference_ids": sorted({policy_id, baseline_id}),
                            # OPT-1: the option's kind, from the registry or the core, never from the model
                            "category": option_kinds.category(selection["action"], profile.catalog),
                            "approval_required": selection["action"] in policy["approval_required_for"],
                            "mode": mode, "proposal_only": True,
                            # A warning for the operator, not a rejection (C4e).
                            "less_disruptive_eligible": less_disruptive_eligible(comparison, selection["action"]),
                            "event_sequence": str(events_result["latest_sequence"]),
                            "window_start": events_result["window_start"],
                            "window_end": events_result["window_end"]}
                if application or fixed:
                    proposal["selected_by"] = "application"
                if fixed:
                    proposal["fixed_order"] = fixed
                    proposal["agent_note"] = (
                        f"The Response agent's reply couldn't be used ({fixed['why']}), so trusted code chose this, the "
                        "least disruptive eligible option that "
                        + ("stops the activity." if fixed["stops"] else "answers it at all.")
                        + (f" It leaves open: {', '.join(fixed['leaves_open'])}." if fixed["leaves_open"] else "")
                        + " It needs your approval.")
                if selection.get("citations_added"):  # Y10: what trusted code cited for the model, in the trace
                    self._record({"stage": "citations_added", "reference_ids": selection["citations_added"]})
                if selection.get("questions_dropped"):  # FINAL-05: the open questions past eight, dropped
                    self._record({"stage": "questions_dropped", "kept": len(selection["open_questions"]),
                                  "dropped": selection["questions_dropped"]})
                self._record({"stage": "fixed_order_proposal" if fixed else "proposal_accepted", "proposal_id": proposal["proposal_id"],
                              "action": proposal["action"], "target": proposal["target"],
                              **({"selected_by": "application"} if application or fixed else {})})
                return self._result("completed", "Monitoring recorded: the Investigation agent found nothing for the "
                                    "Response agent to review, so no model was called." if application else
                                    "The proposal is ready for your review.",
                                    proposal=proposal, api_rounds=api_rounds,
                                    model_tool_calls=model_tool_calls)

            async def answer_alone(status: str, why: str, *, message: str, retryable: bool | None = None) -> dict[str, Any]:
                """Z1a (D46): the Response agent's reply can't be used. The result says so, and `fixed` holds
                trusted code's own pick as a proposal, for the server to offer for a person's approval. A
                re-think has its own fixed order (webapp/review.py); with nothing eligible there is none."""
                failed = self._result(status, message, retryable=retryable, api_rounds=api_rounds,
                                      model_tool_calls=model_tool_calls)
                if REJECTIONS.get():
                    return failed
                pick = fixed_pick(comparison, policy, profile, precedents)
                if pick is None:
                    return {**failed, "message": f"{message} Trusted code found no eligible option to propose instead."}
                why = why[:240]
                try:
                    selection = _validate_proposal(
                        json.dumps(fixed_selection(pick, why, report, comparison, profile)), events=events,
                        references=references, context=context, policy=policy, comparison=comparison, profile=profile)
                except ValueError:
                    return failed
                self._record({"stage": "fixed_order", "reason": why, "action": selection["action"],
                              "target": selection["target"]})
                made = await finish(selection, {"why": why, "stops": pick["stops"],
                                                "leaves_open": pick["leaves_open"][:6]})
                return {**failed, "fixed": made["proposal"]} if made["status"] == "completed" else made

            if contain is not None:
                return await answer_alone("contain_first", f"the reviewed rule {contain} flagged it, and trusted code "
                                          "picked before any model (contain first, D73)",
                                          message="Contain first: trusted code's pick, before any model.",
                                          retryable=False)
            if application:
                disputed = contested(comparison, profile.monitoring_action)
                if disputed:
                    self._record({"stage": "model_needed", "contested": disputed})
                    return self._result("needs_model", "Trusted code's checks find an eligible control that "
                                        "would stop observed activity, so the Response agent's model must review it.",
                                        retryable=False)
                try:
                    selection = _validate_proposal(
                        json.dumps(routine_selection(report, comparison, events, profile)),
                        events=events, references=references, context=context,
                        policy=policy, comparison=comparison, profile=profile)
                except ValueError:
                    return self._result("unavailable", "Continued monitoring could not be recorded.",
                                        retryable=False)
                self._record({"stage": "model_skipped", "reason": "response_review is false"})
                return await finish(selection)
            # The model may cite any event in the window; it is shown the listed ones and the
            # suspicious transfers, which may be older than the listing's newest 100.
            citable = sorted({item["event_id"] for item in events_result["events"]}
                             | set(comparison["suspicious_request_ids"]))
            plan = APPROVED_PLAN.get()
            rejections = REJECTIONS.get() or []
            # OPT-1: the core's own options the pinned policy offers, and those this incident can't take now (OPT-5)
            core = option_kinds.offered(comparison, policy)
            unavailable = {name: why for name, why in (OBSERVE_UNAVAILABLE.get() or {}).items() if name in core}
            # SPEED-3b: what doesn't change between calls first (the reviewed policy, baseline and records, the exact
            # targets), in a fixed order, and this run's report and evidence last, so the prompt cache serves the prefix.
            prompt = json.dumps({"policy": policy_result, "baseline": baseline_result,
                                 "reference_records": reference_records,
                                 "exact_targets": {name: profile.catalog.REGISTRY[name].target
                                                   for name in profile.actions},
                                 **({"saved_options": profile.saved_options}
                                    if getattr(profile, "saved_options", None) else {}),
                                 "task": "Independently review the Investigation report and propose one bounded action."
                                         + (" Each option has a category: observe and escalate options change "
                                            "nothing in the system; a control or a repair does." if core else "")
                                         + (" An approved plan's next step is waiting for this analysis: propose it "
                                            "if the fresh evidence still calls for it." if plan else "")
                                         + (" The operator rejected the options under rejections: re-think and "
                                            "propose another from remaining_options, never more disruptive than the "
                                            "least disruptive one rejected, preferring a less disruptive one."
                                            if rejections else ""),
                                 **({"approved_plan": plan} if plan else {}),
                                 **({"options_unavailable_now": unavailable} if unavailable else {}),
                                 **(rethink_view(comparison, rejections) if rejections else {}),
                                 "investigation_report": report_view(report), "environment": context,
                                 "observed_comparison": comparison, "flow_review": flow_review,
                                 **({"gate_outcomes": gate_outcomes} if gate_outcomes else {}),
                                 **({"techniques": technique_view} if technique_view else {}),
                                 **({"precedents": read} if read is not None else {}),
                                 "allowed_citations": {"event_ids": citable,
                                                       "opened_reference_ids": sorted(references),
                                                       "anomaly_ids": sorted(captured_anomalies(context))},
                                 "events": events_result},
                                ensure_ascii=False)
            next_input: Any = prompt
            hidden = aliases.table(self.settings)  # H2b: when the settings ask, the model reads aliases
            previous_id: str | None = None
            seen_call_ids: set[str] = set()
            citation_correction_used = False
            schema = response_schema(profile, core)
            # D66: the skills trusted code picks for this call. Without them no model is called and, as when the
            # model can't be reached, nothing is proposed (D46).
            try:
                instructions, used = skills.instructions("response", profile.response_instructions, [
                    *(["rethink"] if rejections else []), *(["precedents"] if read is not None else []),
                    *(["techniques"] if technique_view and technique_view["techniques"] else [])],
                    # SKILL-5: a playbook for each tactic of what the reviewed rules tagged, never of a hypothesis
                    techniques.tactics(item["id"] for item in seen))
            except skills.SkillError as error:
                self._record({"stage": "skills_unavailable", "reason": str(error)[:200]})
                return self._result("model_unavailable", skills.unavailable("Response", error))
            self._record({"stage": "skills", "skills": used})
            while api_rounds < self.settings.max_api_rounds:
                # The prompt already holds every record a tool could return, so a model-selected read
                # would only cost a model call: no tool is offered.
                request: dict[str, Any] = {"model": self.settings.model, "instructions": instructions,
                    "input": next_input, "max_output_tokens": self.settings.max_output_tokens,
                    "text": {"format": {"type": "json_schema", "name": "response_proposal",
                                        "schema": schema, "strict": True}}}
                if previous_id is not None:
                    request["previous_response_id"] = previous_id
                if self.settings.model.startswith(("gpt-4.1", "gpt-4o")):
                    request["temperature"] = 0
                budget = RUN_BUDGET.get()
                if budget is not None and not budget.reserve(self.settings.max_output_tokens):
                    # FINAL-02: the analysis's own budget, or the system's for the day, which the result names
                    self._record({"stage": "budget_exhausted", **budget.view(), "budget": budget.refused})
                    return await answer_alone("budget_exhausted", budget.spent_words(),
                                              message=budget.message(BUDGET_MESSAGE), retryable=False)
                api_rounds += 1
                self._record({"stage": "model_request", "round": api_rounds, "model": self.settings.model})
                response = None
                asked = time.monotonic()
                try:
                    outgoing = aliases.hide_request(request, hidden)
                    response = await asyncio.wait_for(self.model_client.responses.create(**outgoing),
                                                      MODEL_TIMEOUT_SECONDS)
                    # SPEED-1: how long the round took, for the incident's stage times
                    self._record({"stage": "model_reply", "round": api_rounds,
                                  "seconds": round(time.monotonic() - asked, 3)})
                except (OpenAIError, TimeoutError) as error:
                    return self._result("model_unavailable", "The Response model request failed or timed out.",
                                        retryable=model_error_retryable(error), retry_after=model_retry_after(error),
                                        api_rounds=api_rounds, model_tool_calls=model_tool_calls)
                finally:
                    if budget is not None:
                        budget.record(response)
                if model_refused(response):
                    return await answer_alone("model_refused", "the model refused the review",
                                              message="The Response model refused the review.")
                if getattr(response, "status", None) != "completed":
                    return await answer_alone("model_output_invalid", "its reply was incomplete",
                                              message="The Response model response was incomplete.")
                calls = [item for item in response.output if getattr(item, "type", None) == "function_call"]
                if calls:
                    if len(calls) != 1 or model_tool_calls >= self.settings.max_tool_calls:
                        return await answer_alone("tool_limit_reached", "it asked for tools it wasn't offered",
                                                  message="The Response tool-call limit was reached.")
                    call = calls[0]
                    if (type(call.call_id) is not str or not call.call_id or call.call_id in seen_call_ids
                            or type(response.id) is not str or not response.id):
                        return await answer_alone("model_output_invalid", "it made an invalid tool call",
                                                  message="The Response model returned an invalid tool call.")
                    # No tool was offered, so any tool call is outside the Response role.
                    self._record({"stage": "tool_rejected", "tool": getattr(call, "name", "unknown")})
                    return await answer_alone("model_output_invalid", "it asked for a tool it wasn't offered",
                                              message="A Response tool call was rejected.")
                try:
                    selection = _validate_proposal(aliases.show(response.output_text, hidden), events=events,
                                                   references=references, context=context, policy=policy,
                                                   comparison=comparison, profile=profile,
                                                   excused={item["action"] for item in rejections}, core=core,
                                                   unavailable=unavailable)
                except ResponseCitationError as error:
                    reason = str(error)
                    can_retry = (not citation_correction_used and api_rounds < self.settings.max_api_rounds
                                 and type(response.id) is str and bool(response.id))
                    self._record({"stage": "proposal_rejected", "reason": reason, "retrying": can_retry})
                    if can_retry:
                        citation_correction_used = True
                        previous_id = response.id
                        next_input = json.dumps({
                            "task": "Return one complete proposal that corrects the error below. "
                                    "Cite only IDs actually received; do not invent evidence or change "
                                    "the action merely to satisfy citations. Select 1-12 unique, representative "
                                    "event ID strings; do not cite every repetitive event. Compare every other "
                                    "allowed action once under other_options.",
                            "error": reason,
                            "observed_event_ids": citable,
                            "opened_reference_ids": sorted(references),
                            "captured_anomaly_ids": sorted(captured_anomalies(context)),
                        }, ensure_ascii=False)
                        continue
                    return await answer_alone("model_output_invalid", reason.rstrip("."),
                                              message=f"Response proposal rejected: {reason}")
                except (ValueError, json.JSONDecodeError) as error:
                    reason = "Invalid JSON." if isinstance(error, json.JSONDecodeError) else str(error)
                    # SPEED-3d: a reply whose fields break their limits (an open question too long, say: found in
                    # the demo's rehearsals) gets the one correction a citation error gets, with the check's words;
                    # a reply the policy refuses never does, and the check itself is unchanged.
                    can_retry = (not isinstance(error, ResponsePolicyError) and not citation_correction_used
                                 and api_rounds < self.settings.max_api_rounds
                                 and type(response.id) is str and bool(response.id))
                    self._record({"stage": "proposal_rejected", "reason": reason, "retrying": can_retry})
                    if can_retry:
                        citation_correction_used = True
                        previous_id = response.id
                        next_input = json.dumps({
                            "task": "Return one complete proposal that corrects the error below and keeps every "
                                    "field within the limits it names. Keep the same action and target unless the "
                                    "error is about them; do not change the choice merely to satisfy a limit.",
                            "error": reason}, ensure_ascii=False)
                        continue
                    return await answer_alone("model_output_invalid", reason.rstrip("."),
                                              message=f"Response proposal rejected: {reason}",
                                              retryable=not isinstance(error, ResponsePolicyError))
                refused = rethink_refusal(selection, rejections, comparison) if rejections else None
                if refused:
                    self._record({"stage": "rethink_refused", "reason": refused})
                    return self._result("rethink_refused", f"The re-thought proposal was refused: {refused}.",
                                        api_rounds=api_rounds, model_tool_calls=model_tool_calls)
                return await finish(selection)
            return await answer_alone("api_round_limit_reached", "its model rounds ran out",
                                      message="The Response model-round limit was reached.")
        except (ValueError, TimeoutError, OSError, KeyError, TypeError, AttributeError):
            return self._result("unavailable", "Response evidence or tool discovery was unavailable.",
                                api_rounds=api_rounds, model_tool_calls=model_tool_calls)


async def run_live_response(mcp_client: Any, report: dict[str, Any], evidence_digest: str,
                            progress: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    settings = capped(load_settings())
    if model_free(report, getattr(mcp_client, "mode", None)):
        # Investigation found routine activity: unless trusted code's own checks disagree, no key is read
        # and no model is called. On a disagreement, the model run below rereads the evidence itself.
        result = await ResponseRunner(None, mcp_client, settings).run(
            report=report, evidence_digest=evidence_digest)
        if result["status"] != "needs_model":
            return result
    key = load_api_key(settings.api_key_file)
    async with AsyncOpenAI(api_key=key, base_url=settings.base_url, max_retries=0,
                           timeout=MODEL_TIMEOUT_SECONDS) as model_client:
        return await ResponseRunner(model_client, mcp_client, settings, progress).run(
            report=report, evidence_digest=evidence_digest)
