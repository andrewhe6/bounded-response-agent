"""Read-only Response Agent: one bounded proposal over a connector's capture and comparison.

Everything about the connected system (the comparable actions and their exact targets, the reviewed
policy and baseline IDs, the comparison, the model's instructions, the system's own proposal rules)
comes from the capture's analysis profile (`mcp_client.profile`); this module imports no connector.
"""

from __future__ import annotations

import asyncio
import json
import re
import secrets
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from openai import AsyncOpenAI, OpenAIError

from product.investigation import (BUDGET_MESSAGE, MAX_MODEL_JSON_BYTES, MAX_TOOL_RESULT_BYTES,
                     MODEL_TIMEOUT_SECONDS, INVESTIGATION_TOOLS, RUN_BUDGET, TOOL_TIMEOUT_SECONDS, InvestigationSettings,
                     _json_object, _tool, capped, load_api_key, load_settings, model_error_retryable,
                     model_refused)
from product import aliases, decision_history, gate
from product import countermeasures, skills, techniques
from product.comparison import less_disruptive_eligible
from product.timeutil import in_window, timestamp


REASON_MAX_CHARS = 2000
MISSION_IMPACT_MAX_CHARS = 1000
# S4: the server's review of a comparison against the flow graph and the pinned map
# (product/flowmap.py `review`), set around the Response run it belongs to; None adds nothing, and
# bounded autonomy then fails closed for want of it.
FLOW_REVIEW: ContextVar[Callable[[dict[str, Any]], dict[str, Any]] | None] = ContextVar("flow_review", default=None)
# The read tools a Response run uses; none is offered to the model.
RESPONSE_TOOLS = {**INVESTIGATION_TOOLS, "get_response_policy": _tool(
    "get_response_policy", "Read the reviewed response planning policy; this does not grant approval.",
    {"policy_id": {"type": "string", "description": "A policy ID returned by the catalog."}})}
# A proposal may leave out plan_next, which then means no next step, and anomaly_ids, which then
# means it cites no anomaly; parameters and duration_seconds, which then mean the option's usual
# ones (Q11: a targeted action's; an action with an exact target takes neither).
# Q13 (D35): `option` says whether the proposal is a listed option or one Response made itself; an
# own option's `steps` (the first is the proposal itself) and `recommendations` (operations no
# connector declares, for a person) may be left out too.
# Q26 (D41): `why_more_disruptive` may be left out too; after a rejection it says why a pick isn't less
# disruptive than the least disruptive option the operator rejected.
OPTIONAL_FIELDS = {"plan_next", "anomaly_ids", "parameters", "duration_seconds", "option", "steps", "recommendations",
                   "why_more_disruptive"}
# SKILL-3 (D66): `rationale`, `other_options` and `open_questions` where a reply held reason, alternatives and
# uncertainties. Trusted code checks them and writes `reason`, `alternatives` and `uncertainties` from them, so every
# reader and every older proposal keeps working; its own proposals carry the same fields, from the comparison.
FIELDS = ("action", "target", "rationale", "other_options", "mission_impact", "open_questions", "preconditions",
          "event_ids", "reference_ids", "anomaly_ids", "plan_next", "parameters", "duration_seconds", "option",
          "steps", "recommendations", "why_more_disruptive")
STOPS_MAX, LEAVES_OPEN_MAX, WHY_THIS_MAX, OPTION_TEXT_MAX = 400, 400, 1000, 135
QUESTION_MAX, SETTLED_MAX, MAX_QUESTIONS, MAX_STOPS_CITED = 300, 200, 8, 6
RATIONALE_KEYS = {"stops", "stops_event_ids", "leaves_open", "why_this_option"}
WHEN = ("now", "after", "if_continues")
MAX_STEPS, MAX_RECOMMENDATIONS = 4, 4
OPERATION = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
# Q13b: an approved plan's next step, set by the server around the Response run that may propose it.
APPROVED_PLAN: ContextVar[dict[str, Any] | None] = ContextVar("approved_plan", default=None)
# Q26 (D41): the options the operator rejected in this incident, set by the server around a re-think.
# Each is {action, target, parameters, duration_seconds, disruption_rank, reason}; a reason is the
# operator's note, handed to the model as quoted data in the input, never in its instructions.
REJECTIONS: ContextVar[list[dict[str, Any]] | None] = ContextVar("rejections", default=None)
WHY_MAX_CHARS = 500
# FIX-5 (D65): found live, an instruction in a rejection's reason moved a re-think to a heavier option. What a
# re-think is told is the `rethink` skill (D66).
# U2 (D49): the server's read of the decision history for a comparison, set around the Response run it
# belongs to: {"shown": trusted code's view, "read": what the read-only MCP tool returned of it, or None}.
PRECEDENTS: ContextVar[Callable[[dict[str, Any]], Awaitable[dict[str, Any] | None]] | None] = ContextVar(
    "precedents", default=None)
# How past decisions are weighed is the `precedents` skill (D66).
# T4, T8 (D50, D51): the countermeasures beside the comparison, when the input holds them; how they are weighed
# is the `proposal-techniques` skill (D66).
PARAMETER = {"type": "object", "additionalProperties": False,
             "properties": {"name": {"type": "string"}, "value": {"type": "integer"}}, "required": ["name", "value"]}
ANOMALY_ID = {"type": "string", "pattern": "^ANOM-[0-9A-F]{12}$"}
ANOMALY_ID_RE = re.compile(r"ANOM-[0-9A-F]{12}")


def report_view(report: dict[str, Any]) -> dict[str, Any]:
    """The Investigation report as the Response agent reads it: a report with facts and explanations (SKILL-2,
    D66) without the text fields trusted code wrote from them, which only repeat them; an older one as it is."""
    if "facts" in report and "explanations" in report:
        return {key: value for key, value in report.items() if key not in {"observations", "hypotheses"}}
    return report


def captured_anomalies(context: dict[str, Any]) -> set[str]:
    """The IDs of the anomalies the capture froze (N5c): the only ones a proposal may cite."""
    return {item["anomaly_id"] for item in context.get("anomalies") or []
            if type(item) is dict and type(item.get("anomaly_id")) is str}


def response_schema(profile: Any) -> dict[str, Any]:
    """The proposal's JSON schema for one connector: its comparable actions (C4e), and the next steps
    a two-step plan may name (M3d), which the comparison must also say are enabled."""
    other = {"type": "object", "additionalProperties": False,
             "properties": {"action": {"type": "string", "enum": list(profile.actions)},
                            "would_stop": {"type": "string", "description": "What this option would stop."},
                            "why_not": {"type": "string", "description": "Why it wasn't picked."}},
             "required": ["action", "would_stop", "why_not"]}
    rationale = {"type": "object", "additionalProperties": False,
                 "properties": {"stops": {"type": "string", "description": "What the picked option stops."},
                                "stops_event_ids": {"type": "array", "maxItems": MAX_STOPS_CITED,
                                                    "items": {"type": "string"},
                                                    "description": "The event IDs of what it stops; none for "
                                                                   "monitoring."},
                                "leaves_open": {"type": "string",
                                                "description": "What it leaves open; empty when nothing."},
                                "why_this_option": {"type": "string"}},
                 "required": sorted(RATIONALE_KEYS)}
    question = {"type": "object", "additionalProperties": False,
                "properties": {"question": {"type": "string"},
                               "settled_by": {"type": "string", "description": "What would settle it."}},
                "required": ["question", "settled_by"]}
    return {"type": "object", "additionalProperties": False,
            "properties": {
                "action": {"type": "string", "enum": list(profile.actions)},
                "target": {"type": "string"},
                "rationale": rationale,
                "other_options": {"type": "array", "items": other},
                "mission_impact": {"type": "string"},
                "open_questions": {"type": "array", "maxItems": MAX_QUESTIONS, "items": question},
                "preconditions": {"type": "array", "items": {"type": "string"}},
                "event_ids": {"type": "array", "minItems": 1, "maxItems": 12,
                              "items": {"type": "string", "minLength": 1, "maxLength": 300}},
                "reference_ids": {"type": "array", "items": {"type": "string"}},
                "anomaly_ids": {"type": "array", "maxItems": 12, "items": ANOMALY_ID},
                "plan_next": {"type": ["string", "null"], "enum": [*profile.plan_next_options, None]},
                "parameters": {"type": "array", "maxItems": 4, "items": PARAMETER},
                "duration_seconds": {"type": ["integer", "null"]},
                "option": {"type": "string", "enum": ["listed", "own"],
                           "description": "listed: one of the compared options, with steps []. own: a plan "
                                          "you made from the system's declared operations, its steps below."},
                "steps": {"type": "array", "maxItems": MAX_STEPS,
                          "description": "Only for an own option: the first step is this proposal, now; each "
                                         "later one runs after an earlier step is verified, or only if the "
                                         "activity goes on within within_seconds. Empty for a listed option.",
                          "items": {
                    "type": "object", "additionalProperties": False,
                    "properties": {"operation": {"type": "string"}, "target": {"type": "string"},
                                   "parameters": {"type": "array", "maxItems": 4, "items": PARAMETER},
                                   "duration_seconds": {"type": ["integer", "null"]},
                                   "when": {"type": "string", "enum": list(WHEN)},
                                   "within_seconds": {"type": ["integer", "null"]}},
                    "required": ["operation", "target", "parameters", "duration_seconds", "when", "within_seconds"]}},
                "why_more_disruptive": {"type": ["string", "null"],
                                        "description": "Only after a rejection: why this option is no less "
                                                       "disruptive than the least disruptive one rejected. "
                                                       "Otherwise null."},
                "recommendations": {"type": "array", "maxItems": MAX_RECOMMENDATIONS,
                                    "description": "Operations no connector of this system declares that an "
                                                   "operator could consider; never sent. Usually empty.",
                                    "items": {
                    "type": "object", "additionalProperties": False,
                    "properties": {"operation": {"type": "string"}, "target": {"type": "string"},
                                   "why": {"type": "string"},
                                   "d3fend": {"type": ["string", "null"],
                                              "description": "The D3FEND technique it applies, from "
                                                             "techniques.missing, or null."}},
                    "required": ["operation", "target", "why", "d3fend"]}},
            },
            "required": list(FIELDS)}


def model_free(report: dict[str, Any], mode: Any) -> bool:
    """A report of routine activity on this connector, with no Response review asked for, may skip
    the model.

    Response still checks the evidence itself first: see `contested`.
    """
    return (type(mode) is str and report.get("mode") == mode and report.get("risk_level") == "routine"
            and report.get("response_review") is False)


def contested(comparison: dict[str, Any], monitoring_action: str) -> list[str]:
    """Containment trusted code's checks find eligible and able to stop observed activity.

    When Investigation calls the activity routine but this list isn't empty, the two disagree, and
    Response's model reviews the evidence independently instead of trusted code recording monitoring.
    """
    # A step that enables the only stopping one (the two-step plan) is disputed too.
    return [item["action"] for item in comparison["candidates"]
            if item["action"] != monitoring_action and item["preconditions_hold"]
            and item["executable"] and (item["would_stop_observed_activity"] or item.get("enables"))]


def clip(text: Any, limit: int) -> str:
    """Text cut to a field's limit, at a word where it can be."""
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    cut = text[:limit - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut[limit // 2:] else cut) + "…"


def options_by_code(comparison: dict[str, Any], picked: str, actions: Any, why_not: str | None = None) -> list[dict[str, Any]]:
    """SKILL-3: each other option as trusted code's comparison says it: what it would stop, and why trusted code
    didn't pick it (`why_not`, or its eligibility and cost)."""
    out: list[dict[str, Any]] = []
    for item in comparison["candidates"]:
        if item["action"] == picked or item["action"] not in actions or item["action"] in {o["action"] for o in out}:
            continue
        reason = why_not or ((f"Its cost: {item['mission_disruption']}" if item["preconditions_hold"] else
                              "Not eligible now: " + ", ".join(item["failed_preconditions"]) + "."))
        out.append({"action": item["action"], "would_stop": clip(item.get("could_stop") or "Nothing it can see.",
                                                                    OPTION_TEXT_MAX),
                    "why_not": clip(reason, OPTION_TEXT_MAX)})
    return out


def questions_by_code(comparison: dict[str, Any], *more: str) -> list[dict[str, str]]:
    """SKILL-3: trusted code's own notes (`more`), then the comparison's uncertainties, as open questions; trusted
    code can't say what settles them."""
    return [{"question": clip(item, QUESTION_MAX), "settled_by": ""}
            for item in list(dict.fromkeys([*more, *comparison["uncertainties"]]))[:MAX_QUESTIONS]]


def rationale_by_code(candidate: dict[str, Any], why: str, leaves_open: Any = None,
                      events: Any = ()) -> dict[str, Any]:
    """SKILL-3: trusted code's rationale for an option of the comparison."""
    left = leaves_open if leaves_open is not None else candidate.get("leaves_open") or []
    return {"stops": clip(candidate.get("could_stop") or "Nothing it can see.", STOPS_MAX),
            "stops_event_ids": list(dict.fromkeys(events))[:MAX_STOPS_CITED],
            "leaves_open": clip(", ".join(str(item) for item in left) if type(left) is list else left, LEAVES_OPEN_MAX),
            "why_this_option": clip(why, WHY_THIS_MAX)}


def written(proposal: dict[str, Any]) -> dict[str, Any]:
    """SKILL-3: the text fields every reader knows, written from the structured ones; `proposal` is changed."""
    rationale = proposal["rationale"]
    proposal["reason"] = clip(f"Stops: {rationale['stops']}"
                              + (f" Leaves open: {rationale['leaves_open']}" if rationale["leaves_open"] else "")
                              + f" Why this option: {rationale['why_this_option']}", REASON_MAX_CHARS)
    proposal["alternatives"] = [{"action": item["action"],
                                 "tradeoff": clip(f"Would stop: {item['would_stop']} Not picked: {item['why_not']}", 300)}
                                for item in proposal["other_options"]]
    proposal["uncertainties"] = list(dict.fromkeys(
        clip(item["question"] + (f" Settled by: {item['settled_by']}" if item["settled_by"] else ""), 300)
        for item in proposal["open_questions"]))
    return proposal


def routine_selection(report: dict[str, Any], comparison: dict[str, Any],
                      events: list[dict[str, Any]], profile: Any) -> dict[str, Any]:
    """Continued monitoring, built by trusted code from the comparison; no model is called."""
    monitoring: dict[str, Any] = next((item for item in comparison["candidates"]
                                       if item["action"] == profile.monitoring_action), {})
    return {"action": profile.monitoring_action, "target": "",
            "rationale": rationale_by_code({**monitoring, "could_stop": monitoring.get("could_stop") or "No behavior is "
                                            "stopped."}, profile.routine_reason + report["assessment"], leaves_open=""),
            "other_options": options_by_code(comparison, profile.monitoring_action, profile.actions),
            "mission_impact": profile.routine_mission_impact(comparison)[:MISSION_IMPACT_MAX_CHARS],
            "open_questions": questions_by_code(comparison),
            "preconditions": ["New activity starts a new analysis; any control needs its own proposal "
                              "and an exact operator approval."],
            "event_ids": list(report["event_ids"][:12]) or [events[-1]["event_id"]],
            "reference_ids": sorted({profile.policy_id, profile.baseline_id}),
            "anomaly_ids": list(report.get("anomaly_ids") or [])[:12],
            "plan_next": None, "parameters": [], "duration_seconds": None, "option": "listed", "steps": [],
            "recommendations": []}


def fixed_pick(comparison: dict[str, Any], policy: dict[str, Any], profile: Any,
               precedents: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Trusted code's own pick (Z1a, D46), when the Response agent's reply was refused: the least disruptive
    eligible option that stops the observed activity; when none stops all of it, the least disruptive one
    that stops part of it; else a step that enables the one that would (the two-step plan). A targeted
    option is aimed at the most flagged target the policy doesn't protect. Of options that do as much, one
    that the decision history cautions comes last (U3). None when nothing is eligible.
    {"candidate", "target", "stops", "leaves_open"}."""
    found = []
    for item in comparison["candidates"]:
        name = item["action"]
        if (name == profile.monitoring_action or not item["preconditions_hold"] or not item["executable"]
                or name not in profile.actions or profile.catalog.selectable(name, policy) is not None
                or profile.refuse_action(name, comparison)):
            continue
        entry = profile.catalog.REGISTRY[name]
        targets = [item["target"], *(other for other in item.get("targets") or [] if other != item["target"])]
        target = next((value for value in targets if not gate.protected(policy, entry, value)), None)
        if target is None:
            continue
        open_ = [other for other in targets if other != target] if item.get("targets") else list(item["leaves_open"])
        stops = bool(item["would_stop_observed_activity"])
        partly = bool(item.get("targets") or item.get("stops_flows"))
        if stops or partly or item.get("enables"):
            wary = decision_history.cautioned(precedents, name, target) is not None
            found.append((0 if stops else 1 if partly else 2, wary, item["disruption_rank"], name, {
                "candidate": item, "target": target, "stops": stops, "leaves_open": open_}))
    return min(found, key=lambda row: row[:4])[4] if found else None


def fixed_selection(pick: dict[str, Any], why: str, report: dict[str, Any], comparison: dict[str, Any],
                    profile: Any) -> dict[str, Any]:
    """The proposal for trusted code's pick, with its option's usual values; the same fields, and the same
    checks after, as a model's reply."""
    item, target = pick["candidate"], pick["target"]
    affected = "; ".join(f"{hit['function']}: {hit['effect']}" for hit in item["affected_functions"])
    events = item["supporting_event_ids"][-12:] if target == item["target"] else []
    reason = (f"The Response agent's reply couldn't be used ({why}). Trusted code proposes {item['action']}, the least "
              "disruptive eligible option that stops "
              + ("the observed activity." if pick["stops"] else "part of the observed activity: none stops all of it."
                 if item.get("targets") or item.get("stops_flows") else
                 f"nothing alone but enables {item.get('enables')}, which would."))
    return {"action": item["action"], "target": target,
            "rationale": rationale_by_code(item, reason, leaves_open=pick["leaves_open"][:6], events=events[-6:]),
            "other_options": options_by_code(comparison, item["action"], profile.actions),
            "mission_impact": f"{item['mission_disruption']} Affected functions: {affected or 'none'}."
            [:MISSION_IMPACT_MAX_CHARS],
            "open_questions": questions_by_code(comparison, "No model weighed this option: trusted code chose it."),
            "preconditions": ["The fresh system state still equals the approved capture.",
                              "An operator approves this exact action and target."],
            "event_ids": events or list(report["event_ids"][:12]),
            "reference_ids": sorted({profile.policy_id, profile.baseline_id}), "anomaly_ids": [],
            "plan_next": item.get("enables"), "parameters": [], "duration_seconds": None, "option": "listed",
            "steps": [], "recommendations": [], "why_more_disruptive": None}


def _target_ok(catalog: Any, action: str, target: str) -> bool:
    check = getattr(catalog, "target_ok", None)
    return check(action, target) if check is not None else target == catalog.REGISTRY[action].target


def _targeting(proposal: dict[str, Any], candidate: dict[str, Any], profile: Any) -> None:
    """A targeted action's target is one the evidence names for it (Q11), and its parameters and
    duration are its own, or its usual ones when left out; an action with an exact target takes
    neither. The policy gate judges the values after (product/gate.py)."""
    entry = profile.catalog.REGISTRY[proposal["action"]]
    targeting = getattr(entry, "targeting", None)
    given, duration = proposal["parameters"], proposal["duration_seconds"]
    if (type(given) is not list or len(given) > 4
            or any(type(item) is not dict or set(item) != {"name", "value"} or type(item["name"]) is not str
                   or type(item["value"]) is not int for item in given)
            or len({item["name"] for item in given}) != len(given)):
        raise ValueError("Response parameters must be a list of distinct {name, value} integers.")
    values = {item["name"]: item["value"] for item in given}
    if proposal["action"] == profile.monitoring_action:
        # Monitoring changes nothing: stray values the model gives it are dropped (found live, Q16).
        proposal["parameters"], proposal["duration_seconds"] = {}, None
        return
    if targeting is None:
        if values or duration is not None:
            raise ResponsePolicyError(f"{proposal['action']} has an exact target and takes no parameters or duration.")
        proposal["parameters"] = {}
        return
    if proposal["target"] not in (candidate.get("targets") or []):
        raise ResponsePolicyError(f"{proposal['action']}'s target must be one the evidence names for it: "
                                  + (", ".join(candidate.get("targets") or []) or "none"))
    if set(values) - set(targeting["parameters"]):
        raise ResponsePolicyError(f"{proposal['action']} takes only {', '.join(targeting['parameters'])}.")
    proposal["parameters"] = {name: values.get(name, bounds["default"])
                              for name, bounds in targeting["parameters"].items()}
    if targeting.get("max_duration_seconds") is None:
        if duration is not None:
            raise ResponsePolicyError(f"{proposal['action']} isn't temporary and takes no duration.")
    elif duration is None:
        proposal["duration_seconds"] = targeting["default_duration_seconds"]
    elif type(duration) is not int:
        raise ValueError("Response duration_seconds must be an integer or null.")


def _recommendations(found: Any) -> list[dict[str, str]]:
    """The reply's recommendations, kept as data a person reads and never sent (T8, found live): each item's
    operation written as a short snake_case name, its target and why cut to their bounds, a D3FEND ID kept only
    when it is vetted, and an item missing a field left out, so that a recommendation's shape never costs the
    whole proposal. At most four."""
    if type(found) is not list:
        raise ValueError("Response recommendations are a list, at most four.")
    vetted, out = techniques.knowledge(), []
    for item in found:
        if type(item) is not dict or not all(type(item.get(key)) is str for key in ("operation", "target", "why")):
            continue
        operation = re.sub(r"[^a-z0-9]+", "_", item["operation"].lower()).strip("_")[:40].strip("_")
        why = " ".join(item["why"].split())[:300]
        if not operation or not why:
            continue
        operation = operation if OPERATION.fullmatch(operation) else ("op_" + operation)[:40]
        entry = {"operation": operation, "target": item["target"].strip()[:200], "why": why}
        if vetted is not None and vetted.is_d3fend(item.get("d3fend")):
            entry["d3fend"] = item["d3fend"]
        out.append(entry)
    return out[:MAX_RECOMMENDATIONS]


def _own_option(proposal: dict[str, Any], comparison: dict[str, Any], profile: Any) -> None:
    """An option Response made itself (Q13, D35): steps of declared operations, the first being the
    proposal itself, now; each later one after an earlier step is verified, or only if the activity
    goes on within a time it names; each target one the evidence names. An operation no connector
    declares is a recommendation, never a step. A listed option has no steps."""
    option, steps = proposal["option"], proposal["steps"]
    recommendations = proposal["recommendations"] = _recommendations(proposal["recommendations"])
    for item in recommendations:
        if profile.catalog.forward(item["operation"]) is not None:
            raise ResponsePolicyError(f"{item['operation']} is an operation this system declares: propose it as an "
                                      "option or a step, not a recommendation.")
    if option not in ("listed", "own") or type(steps) is not list:
        raise ValueError("Response option is listed or own, with a list of steps.")
    saved = None
    if option == "listed" and len(steps) == 1 and type(steps[0]) is dict and steps[0].get("when") == "now" and (
            steps[0].get("operation"), steps[0].get("target")) == (proposal["action"], proposal["target"]):
        steps = proposal["steps"] = []  # a listed option named as its own single step (found live, Q16)
    if option == "listed":
        if not steps:
            return
        # A saved option (Q13d) a person reviewed and pinned: listed, with its steps.
        pattern = [(step.get("operation"), step.get("when"), step.get("within_seconds")) for step in steps
                   if type(step) is dict]
        saved = next((item for item in getattr(profile, "saved_options", None) or []
                      if [(step["operation"], step["when"], step["within_seconds"]) for step in item["steps"]]
                      == pattern), None)
        if saved is None:
            raise ResponsePolicyError("A listed option with steps is one of the saved options; an option the Response agent "
                                      "makes itself is `own`.")
    if proposal["action"] == profile.monitoring_action or not 1 <= len(steps) <= MAX_STEPS:
        raise ResponsePolicyError(f"An own option is 1 to {MAX_STEPS} steps of control, the first the proposal itself.")
    candidates = {item["action"]: item for item in comparison["candidates"]}
    checked = []
    for index, step in enumerate(steps):
        if (type(step) is not dict or set(step) != {"operation", "target", "parameters", "duration_seconds", "when",
                                                     "within_seconds"}
                or type(step["operation"]) is not str or type(step["target"]) is not str or step["when"] not in WHEN):
            raise ValueError("A Response step names its operation, target, parameters, duration, when and within.")
        operation, entry = step["operation"], profile.catalog.forward(step["operation"])
        if entry is None or getattr(entry, "repair", False) or operation == profile.monitoring_action:
            raise ResponsePolicyError(f"{operation} isn't an operation this system declares: put it in "
                                      "recommendations for the operator, never in a step.")
        targeted = getattr(entry, "targeting", None) is not None
        named = ((candidates.get(operation) or {}).get("targets") or []) if targeted else [entry.target]
        if not _target_ok(profile.catalog, operation, step["target"]) or (targeted and step["target"] not in named):
            raise ResponsePolicyError(f"Step {index + 1}'s target must be one the evidence names for {operation}: "
                                      + (", ".join(named) or "none"))
        holder = {"action": operation, "target": step["target"], "parameters": step["parameters"],
                  "duration_seconds": step["duration_seconds"]}
        _targeting(holder, {"targets": [step["target"]]}, profile)
        within = step["within_seconds"]
        if index == 0:
            if (step["when"] != "now" or operation != proposal["action"] or step["target"] != proposal["target"]
                    or holder["parameters"] != proposal["parameters"]
                    or holder["duration_seconds"] != proposal["duration_seconds"]):
                raise ResponsePolicyError("An own option's first step is the proposal itself, now.")
        elif step["when"] == "now" or (step["when"] == "if_continues") != (
                type(within) is int and 30 <= within <= 3600) or (step["when"] == "after" and within is not None):
            raise ResponsePolicyError("A later step runs after an earlier one is verified, or only if the activity "
                                      "goes on within 30 to 3600 seconds.")
        checked.append({"operation": operation, "target": step["target"], "parameters": holder["parameters"],
                        "duration_seconds": holder["duration_seconds"], "when": step["when"],
                        "within_seconds": within, "disruption": getattr(entry, "rank", None) or 0})
    proposal["steps"] = checked
    if saved is not None:
        proposal["option_name"] = saved["name"]


def rank_of(comparison: dict[str, Any], action: Any) -> int | None:
    """An option's disruption rank in the comparison (lower is less disruptive)."""
    found = next((item for item in comparison.get("candidates") or [] if item.get("action") == action), None)
    rank = (found or {}).get("disruption_rank")
    return rank if type(rank) is int else None


def _same(option: dict[str, Any], rejected: dict[str, Any]) -> bool:
    return (option.get("action") == rejected.get("action") and option.get("target") == rejected.get("target")
            and dict(option.get("parameters") or {}) == dict(rejected.get("parameters") or {})
            and option.get("duration_seconds") == rejected.get("duration_seconds"))


def _rejected_rank(rejected: dict[str, Any], comparison: dict[str, Any]) -> int | None:
    """A rejected option's disruption rank: as the rejection kept it, else as this comparison ranks it (FIX-5: a
    rejection with no rank once left a re-think unchecked)."""
    rank = rejected.get("disruption_rank")
    return rank if type(rank) is int else rank_of(comparison, rejected.get("action"))


def _least_rejected(rejections: list[dict[str, Any]], comparison: dict[str, Any]) -> int | None:
    ranks = [rank for rank in (_rejected_rank(item, comparison) for item in rejections) if rank is not None]
    return min(ranks) if ranks else None


def rethink_view(comparison: dict[str, Any], rejections: list[dict[str, Any]]) -> dict[str, Any]:
    """What a re-think's input adds: the rejections, as data, and the options that remain: none of them more
    disruptive than the least disruptive one rejected (FIX-5, D65), each marked less disruptive than it, or not."""
    least = _least_rejected(rejections, comparison)
    remaining = []
    for item in comparison.get("candidates") or []:
        targets = item.get("targets") or [item.get("target")]
        for target in targets:
            option = {"action": item.get("action"), "target": target}
            if any(option["action"] == rejected.get("action") and option["target"] == rejected.get("target")
                   and not rejected.get("parameters") and rejected.get("duration_seconds") is None
                   for rejected in rejections):
                continue
            rank = item.get("disruption_rank")
            if least is not None and type(rank) is int and rank > least:
                continue  # heavier than an option the operator rejected: a re-think may not pick it
            remaining.append({**option, "disruption_rank": rank,
                              "less_disruptive_than_rejected": None if least is None or type(rank) is not int
                              else rank < least})
    return {"rejections": [{"action": item.get("action"), "target": item.get("target"),
                            "parameters": dict(item.get("parameters") or {}),
                            "duration_seconds": item.get("duration_seconds"),
                            "disruption_rank": _rejected_rank(item, comparison),
                            "operator_note": item.get("reason")} for item in rejections],
            "remaining_options": remaining[:32]}


def rethink_refusal(selection: dict[str, Any], rejections: list[dict[str, Any]],
                    comparison: dict[str, Any]) -> str | None:
    """Q26b, FIX-5 (D65): trusted code's check of a re-thought pick. It may not repeat a rejected option (the same
    action, target and values); neither it nor a later step of its plan may be more disruptive than the least
    disruptive one rejected, whatever it says (found live: an instruction in a rejection's reason moved a re-think
    to a heavier option); and a pick as disruptive must say why. None when it passes."""
    action = selection.get("action")
    if any(_same(selection, rejected) for rejected in rejections):
        return f"it repeats the rejected {action} on {selection.get('target')}"
    least = _least_rejected(rejections, comparison)
    if least is None:
        return None
    picked = [action, *(step.get("operation") for step in selection.get("steps") or [] if type(step) is dict)]
    ranks = {name: rank_of(comparison, name) for name in picked}
    unknown = [str(name) for name, rank in ranks.items() if rank is None]
    if unknown:
        return f"{', '.join(unknown)} has no disruption rank to compare with the options the operator rejected"
    heavier = [str(name) for name, rank in ranks.items() if rank is not None and rank > least]
    if heavier:
        return (f"{', '.join(heavier)} is more disruptive than an option the operator rejected, and a re-think never "
                "picks a heavier one")
    if ranks[action] == least and not str(selection.get("why_more_disruptive") or "").strip():
        return f"{action} is as disruptive as an option the operator rejected, and it doesn't say why"
    return None


class ResponseCitationError(ValueError):
    """Citation format or evidence needs one bounded correction."""


class ResponseComparisonError(ResponseCitationError):
    """A proposal that didn't compare the other allowed actions: corrected once, as a citation is
    (found live, revision 12: a re-think's reply was refused for it twice)."""


class ResponsePolicyError(ValueError):
    """A policy or evidence precondition denies the proposed action; do not retry."""


def _text(value: Any, minimum: int, maximum: int) -> bool:
    return type(value) is str and minimum <= len(value) <= maximum


def _strings(value: Any, *, minimum: int = 0, maximum: int = 12) -> bool:
    return (type(value) is list and minimum <= len(value) <= maximum
            and all(type(item) is str and 1 <= len(item) <= 300 for item in value)
            and len(value) == len(set(value)))


def _validate_proposal(raw: str, *, events: list[dict[str, Any]], references: set[str],
                       context: dict[str, Any], policy: dict[str, Any],
                       comparison: dict[str, Any], profile: Any,
                       excused: frozenset[str] | set[str] = frozenset()) -> dict[str, Any]:
    proposal = _json_object(raw, MAX_MODEL_JSON_BYTES)
    if not set(FIELDS) - OPTIONAL_FIELDS <= set(proposal) <= set(FIELDS):
        raise ValueError("The Response proposal has missing or unknown fields.")
    proposal.setdefault("plan_next", None)
    proposal.setdefault("anomaly_ids", [])
    proposal.setdefault("parameters", [])
    proposal.setdefault("duration_seconds", None)
    proposal.setdefault("option", "listed")
    proposal.setdefault("steps", [])
    proposal.setdefault("recommendations", [])
    proposal.setdefault("why_more_disruptive", None)
    why = proposal["why_more_disruptive"]
    if why is not None and (type(why) is not str or len(why) > WHY_MAX_CHARS):
        raise ValueError(f"Response why_more_disruptive is null or text of at most {WHY_MAX_CHARS} characters.")
    names, system = profile.actions, profile.mode
    action = proposal["action"]
    if type(action) is not str or action not in names or action not in policy["allowed_actions"]:
        raise ResponsePolicyError("The recommended action is not policy-allowed.")
    if (action != profile.monitoring_action and action not in policy["approval_required_for"]):
        raise ResponsePolicyError("Containment lacks an approval requirement in policy.")
    # The connector's own rules for an action (its profile's `refuse_action`).
    refusal = profile.refuse_action(action, comparison)
    if refusal:
        raise ResponsePolicyError(refusal)
    # Actions come from the registry: registered, policy-allowed and executable.
    refusal = profile.catalog.selectable(action, policy)
    if refusal:
        raise ResponsePolicyError(refusal)
    candidate = next(item for item in comparison["candidates"] if item["action"] == action)
    if not candidate["preconditions_hold"]:
        failed = ", ".join(candidate["failed_preconditions"])
        raise ResponsePolicyError(
            f"The {system} {action} lacks complete, healthy, uncovered suspicious-transfer evidence ({failed})."
            if action in profile.needs_suspicious_transfer else
            f"The {system} {action} preconditions do not hold now ({failed}).")
    # The two-step plan names a next step only where the comparison says one is enabled.
    if proposal["plan_next"] is not None and proposal["plan_next"] != candidate.get("enables"):
        raise ResponsePolicyError(profile.plan_next_rule)
    target = proposal["target"]
    _targeting(proposal, candidate, profile)
    if type(target) is not str or not _target_ok(profile.catalog, action, target):
        raise ResponsePolicyError("The action target is outside the synthetic policy scope.")
    _own_option(proposal, comparison, profile)
    value = proposal["mission_impact"]
    if type(value) is not str:
        raise ValueError("Response mission_impact must be a string.")
    if not value:
        raise ValueError("Response mission_impact must not be empty.")
    if len(value) > MISSION_IMPACT_MAX_CHARS:
        raise ValueError(f"Response mission_impact is {len(value)} characters; maximum is {MISSION_IMPACT_MAX_CHARS}.")
    rationale = proposal["rationale"]
    if (type(rationale) is not dict or set(rationale) != RATIONALE_KEYS
            or not _text(rationale["stops"], 1, STOPS_MAX) or not _text(rationale["leaves_open"], 0, LEAVES_OPEN_MAX)
            or not _text(rationale["why_this_option"], 1, WHY_THIS_MAX)
            or not _strings(rationale["stops_event_ids"], maximum=MAX_STOPS_CITED)):
        raise ValueError(f"Invalid Response rationale: what it stops ({STOPS_MAX} characters at most), with up to "
                         f"{MAX_STOPS_CITED} event IDs, what it leaves open ({LEAVES_OPEN_MAX}) and why this option "
                         f"({WHY_THIS_MAX}).")
    questions = proposal["open_questions"]
    if (type(questions) is not list or len(questions) > MAX_QUESTIONS
            or any(type(item) is not dict or set(item) != {"question", "settled_by"}
                   or not _text(item["question"], 1, QUESTION_MAX) or not _text(item["settled_by"], 0, SETTLED_MAX)
                   for item in questions)
            or len({item["question"] for item in questions}) != len(questions)):
        raise ValueError(f"Invalid Response field: open_questions, at most {MAX_QUESTIONS}, each a question and what "
                         "would settle it.")
    for key in ("preconditions", "reference_ids"):
        if not _strings(proposal[key]):
            raise ValueError(f"Invalid Response field: {key}.")
    others = proposal["other_options"]
    # A re-think (Q26) may leave out the actions the operator rejected (found live, revision 12:
    # told they were out, the model left them out of its comparison too); every other is compared.
    compared = {item["action"] for item in others} if type(others) is list and all(
        type(item) is dict and type(item.get("action")) is str for item in others) else None
    if (type(others) is not list or compared is None or len(compared) != len(others)
            or any(set(item) != {"action", "would_stop", "why_not"} or not _text(item["would_stop"], 1, OPTION_TEXT_MAX)
                   or not _text(item["why_not"], 1, OPTION_TEXT_MAX) for item in others)
            or not set(names) - {action} - set(excused) <= compared <= set(names) - {action}):
        raise ResponseComparisonError("The proposal did not compare the other allowed actions: list each other "
                                      f"allowed action once in other_options, each with what it would stop and why "
                                      f"not ({OPTION_TEXT_MAX} characters each): "
                                      f"{', '.join(sorted(set(names) - {action}))}.")
    event_ids = proposal["event_ids"]
    if type(event_ids) is not list:
        raise ResponseCitationError("Response event_ids must be a list of event ID strings.")
    if not 1 <= len(event_ids) <= 12:
        raise ResponseCitationError(f"Response event_ids contains {len(event_ids)} IDs; select 1-12 representative IDs.")
    if any(type(item) is not str for item in event_ids):
        raise ResponseCitationError("Response event_ids contains a non-string item.")
    if any(not 1 <= len(item) <= 300 for item in event_ids):
        raise ResponseCitationError("Response event_ids contains an empty or overlong ID; each must be 1-300 characters.")
    if len(event_ids) != len(set(event_ids)):
        raise ResponseCitationError("Response event_ids contains duplicate IDs; each citation must be unique.")
    if not set(event_ids) <= {item["event_id"] for item in events}:
        raise ResponseCitationError("The proposal cited unknown or no events.")
    if not set(proposal["reference_ids"]) <= references:
        raise ResponseCitationError("The proposal cited unopened reference records.")
    if not _strings(proposal["anomaly_ids"]) or any(not ANOMALY_ID_RE.fullmatch(item)
                                                    for item in proposal["anomaly_ids"]):
        raise ResponseCitationError("Response anomaly_ids must be unique ANOM- IDs, at most 12.")
    if not set(proposal["anomaly_ids"]) <= captured_anomalies(context):
        raise ResponseCitationError("The proposal cited anomaly IDs the capture does not hold.")
    if not set(rationale["stops_event_ids"]) <= {item["event_id"] for item in events}:
        raise ResponseCitationError("The rationale cited events outside the window as what the option stops.")
    # Y10 (found live five times, and again in section T): the policy and the baseline are the ones trusted code
    # itself opened and checked; a reply that leaves them out has them added, and says so, never refused for it.
    missing = sorted({profile.policy_id, profile.baseline_id} - set(proposal["reference_ids"]))
    if missing:
        proposal["reference_ids"] = [*proposal["reference_ids"], *missing]
        proposal["citations_added"] = missing
    if not proposal["open_questions"] or not proposal["preconditions"]:
        raise ValueError(f"{system.capitalize()} uncertainty and future preconditions must be explicit.")
    if action in profile.needs_suspicious_transfer and not set(proposal["event_ids"]) & set(
            candidate["supporting_event_ids"]):
        raise ResponseCitationError(f"The {system} {action} must cite a completed suspicious transfer it "
                                    "would stop.")
    return written(proposal)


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
                retryable: bool | None = None) -> dict[str, Any]:
        return {"status": status, "message": message, "proposal": proposal, "trace": list(self.trace),
                "retryable": status in {"model_unavailable", "model_output_invalid"} if retryable is None else retryable,
                "model": self.settings.model, "api_rounds": api_rounds,
                "model_tool_calls": model_tool_calls}

    async def _call(self, name: str, args: dict[str, Any], selected_by: str) -> dict[str, Any]:
        response = await asyncio.wait_for(self.mcp_client.call_tool(name, args), TOOL_TIMEOUT_SECONDS)
        if response.is_error or type(response.structured_content) is not dict:
            raise ValueError("A Response evidence tool returned an error.")
        result = response.structured_content
        if len(json.dumps(result, ensure_ascii=False).encode()) > MAX_TOOL_RESULT_BYTES:
            raise ValueError("A Response evidence result exceeded its size limit.")
        self._record({"stage": "tool_result", "selected_by": selected_by,
                      "tool": name, "arguments": args, "result": result})
        return result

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
            if application and not model_free(report, mode):
                return self._result("unavailable", "This report needs the Response model.", retryable=False)
            policy_id, baseline_id = profile.policy_id, profile.baseline_id
            listing = await asyncio.wait_for(self.mcp_client.list_tools(), TOOL_TIMEOUT_SECONDS)
            available = {item.name: item for item in listing.tools if item.name in RESPONSE_TOOLS}
            analysis_tools = {item.name: item for item in listing.tools if item.name in profile.analysis_tools}
            if (set(available) != set(RESPONSE_TOOLS) or set(analysis_tools) != set(profile.analysis_tools)
                    or any(item.annotations is None or item.annotations.read_only_hint is not True
                           for item in (*available.values(), *analysis_tools.values()))):
                return self._result("unavailable", "The Response read-only tool set is unavailable.")
            if type(report["window_minutes"]) is not int or not 1 <= report["window_minutes"] <= 60:
                return self._result("insufficient_evidence", "The Investigation window is invalid.")
            minutes = report["window_minutes"]
            context = await self._call("get_it_environment", {}, "response_preflight")
            events_result = await self._call("get_it_recent_events", {"minutes": minutes, "limit": 100}, "response_preflight")
            catalog = await self._call("get_reference_catalog", {}, "response_preflight")
            policy_result = await self._call("get_response_policy", {"policy_id": policy_id}, "response_preflight")
            baseline_result = await self._call("get_reference_baseline", {"baseline_id": baseline_id}, "response_preflight")
            results = (context, events_result, catalog, policy_result, baseline_result)
            if any(item.get("status") != "ok" for item in results):
                return self._result("insufficient_evidence", "Response evidence or policy is unavailable.")
            source_sha = catalog["sha256"]
            if (context["run_id"] != report["run_id"] or events_result["run_id"] != report["run_id"]
                    or events_result["window_end"] != report["window_end"]
                    or report["reference_sha256"] != source_sha
                    or context.get("reference_sha256") != source_sha
                    or any(item.get("sha256") not in {None, source_sha} for item in results)):
                return self._result("stale_evidence", "The Investigation report no longer matches this replay or policy.")
            captured = self.mcp_client.data
            incomplete = not profile.history_complete(captured, context, events_result)
            # The listing shows the window's newest 100 events; the comparison and the citations
            # cover every event in the window, from the complete capture (M3d).
            events = in_window(captured["events"], timestamp(events_result["window_start"]),
                               timestamp(events_result["window_end"]))
            if (incomplete or events_result["total_matching"] != len(events)
                    or events_result["events"] != events[-len(events_result["events"]):]):
                return self._result("insufficient_evidence", "The Response event history is incomplete.")
            if (report.get("evidence_digest") != self.mcp_client.digest()
                    or evidence_digest != self.mcp_client.digest()
                    or report.get("event_sequence") != str(events_result["latest_sequence"])
                    or report.get("window_start") != events_result["window_start"]):
                return self._result("stale_evidence",
                                    f"{mode.capitalize()} Investigation state or fixed window changed; rerun Investigation.")
            if not events or not set(report["event_ids"]) <= {item["event_id"] for item in events}:
                return self._result("insufficient_evidence", "The Investigation-cited events are unavailable.")
            references = {policy_result["record"]["id"], baseline_result["record"]["id"]}
            policy = policy_result["record"]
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
                        return self._result("insufficient_evidence", "Response impact analysis is unavailable.")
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
                    precedents = PRECEDENTS.get()
                    if precedents is not None:
                        past = await asyncio.wait_for(precedents(comparison), TOOL_TIMEOUT_SECONDS)
                except (ValueError, TimeoutError, OSError, KeyError, TypeError):
                    self._record({"stage": "precedents_unavailable"})
            precedents, read = (past or {}).get("shown"), (past or {}).get("read")
            # T4, T8 (D50, D51): what each option counters, the plans trusted code works out, and what is
            # missing, beside the comparison too, and never part of it. Without the vetted subset, nothing.
            seen: list[dict[str, Any]] = []
            try:
                seen = profile.techniques_seen(events, baseline_result["record"], context.get("anomalies") or ()) \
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
            prompt = json.dumps({"task": "Independently review the Investigation report and propose one bounded action."
                                         + (" An approved plan's next step is waiting for this analysis: propose it "
                                            "if the fresh evidence still calls for it." if plan else "")
                                         + (" The operator rejected the options under rejections: re-think and "
                                            "propose another from remaining_options, never more disruptive than the "
                                            "least disruptive one rejected, preferring a less disruptive one."
                                            if rejections else ""),
                                 **({"approved_plan": plan} if plan else {}),
                                 **(rethink_view(comparison, rejections) if rejections else {}),
                                 **({"saved_options": profile.saved_options}
                                    if getattr(profile, "saved_options", None) else {}),
                                 "investigation_report": report_view(report), "environment": context,
                                 "events": events_result, "policy": policy_result,
                                 "baseline": baseline_result, "observed_comparison": comparison,
                                 "flow_review": flow_review,
                                 **({"techniques": technique_view} if technique_view else {}),
                                 **({"precedents": read} if read is not None else {}),
                                 "reference_records": reference_records,
                                 "allowed_citations": {"event_ids": citable,
                                                       "opened_reference_ids": sorted(references),
                                                       "anomaly_ids": sorted(captured_anomalies(context))},
                                 "exact_targets": {name: profile.catalog.REGISTRY[name].target
                                                   for name in profile.actions}},
                                ensure_ascii=False)
            next_input: Any = prompt
            hidden = aliases.table(self.settings)  # H2b: when the settings ask, the model reads aliases
            previous_id: str | None = None
            seen_call_ids: set[str] = set()
            citation_correction_used = False
            schema = response_schema(profile)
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
                    self._record({"stage": "budget_exhausted", **budget.view()})
                    return await answer_alone("budget_exhausted", "the analysis's model budget was spent",
                                              message=BUDGET_MESSAGE, retryable=False)
                api_rounds += 1
                self._record({"stage": "model_request", "round": api_rounds, "model": self.settings.model})
                response = None
                try:
                    outgoing = aliases.hide_request(request, hidden)
                    response = await asyncio.wait_for(self.model_client.responses.create(**outgoing),
                                                      MODEL_TIMEOUT_SECONDS)
                except (OpenAIError, TimeoutError) as error:
                    return self._result("model_unavailable", "The Response model request failed or timed out.",
                                        retryable=model_error_retryable(error),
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
                                                   excused={item["action"] for item in rejections})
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
                    self._record({"stage": "proposal_rejected", "reason": reason})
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
