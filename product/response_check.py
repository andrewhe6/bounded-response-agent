"""The check of a Response agent's reply (CODE-4, from product/response.py): every field within its limits, every
citation in the evidence, and an own option's steps and recommendations within what the system declares."""

from __future__ import annotations

import re
from typing import Any

from product.model_calls import MAX_MODEL_JSON_BYTES, _json_object
from product import option_kinds, techniques
from product.response_shape import (ANOMALY_ID_RE, captured_anomalies, FIELDS, LEAVES_OPEN_MAX, MAX_QUESTIONS,
                                    MAX_RECOMMENDATIONS, MAX_STEPS, MAX_STOPS_CITED, MISSION_IMPACT_MAX_CHARS,
                                    OPERATION, OPTION_TEXT_MAX, OPTIONAL_FIELDS, QUESTION_MAX, RATIONALE_KEYS,
                                    SETTLED_MAX, STOPS_MAX, WHEN, WHY_MAX_CHARS, WHY_THIS_MAX)
from product.response_options import written


def _target_ok(catalog: Any, action: str, target: str) -> bool:
    check = getattr(catalog, "target_ok", None)
    return check(action, target) if check is not None else target == catalog.REGISTRY[action].target


def _core_values(proposal: dict[str, Any], values: dict[str, Any], duration: Any, policy: Any) -> None:
    """OPT-5: a core option takes no target and no parameters; watch closer and a wait take a duration within the
    pinned policy's limits (its usual one when left out); gathering evidence and escalation take none."""
    if values or proposal["target"] != "":
        raise ResponsePolicyError(f"{proposal['action']} takes no target or parameters.")
    proposal["parameters"] = {}
    bounds = option_kinds.limits(policy, proposal["action"]) or {}
    if "max_seconds" not in bounds:
        if duration is not None:
            raise ResponsePolicyError(f"{proposal['action']} takes no duration.")
        proposal["duration_seconds"] = None
    elif duration is None:
        proposal["duration_seconds"] = bounds["default_seconds"]
    elif type(duration) is not int or not 60 <= duration <= bounds["max_seconds"]:
        raise ResponsePolicyError(f"{proposal['action']} lasts 60 to {bounds['max_seconds']} seconds.")


def _targeting(proposal: dict[str, Any], candidate: dict[str, Any], profile: Any, policy: Any = None) -> None:
    """A targeted action's target is one the evidence names for it (Q11), and its parameters and
    duration are its own, or its usual ones when left out; an action with an exact target takes
    neither. The policy gate judges the values after (product/gate.py)."""
    given, duration = proposal["parameters"], proposal["duration_seconds"]
    if (type(given) is not list or len(given) > 4
            or any(type(item) is not dict or set(item) != {"name", "value"} or type(item["name"]) is not str
                   or type(item["value"]) is not int for item in given)
            or len({item["name"] for item in given}) != len(given)):
        raise ValueError("Response parameters must be a list of distinct {name, value} integers.")
    values = {item["name"]: item["value"] for item in given}
    if option_kinds.core(proposal["action"]):
        _core_values(proposal, values, duration, policy)
        return
    targeting = getattr(profile.catalog.REGISTRY[proposal["action"]], "targeting", None)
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
    if option_kinds.changes_nothing(proposal["action"], profile.catalog) or not 1 <= len(steps) <= MAX_STEPS:
        raise ResponsePolicyError(f"An own option is 1 to {MAX_STEPS} steps of control, the first the proposal itself.")
    candidates = {item["action"]: item for item in comparison["candidates"]}
    checked = []
    for index, step in enumerate(steps):
        if (type(step) is not dict or set(step) != {"operation", "target", "parameters", "duration_seconds", "when",
                                                     "within_seconds"}
                or type(step["operation"]) is not str or type(step["target"]) is not str or step["when"] not in WHEN):
            raise ValueError("A Response step names its operation, target, parameters, duration, when and within.")
        operation, entry = step["operation"], profile.catalog.forward(step["operation"])
        if entry is None or getattr(entry, "repair", False) or option_kinds.changes_nothing(operation, profile.catalog):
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
                       excused: frozenset[str] | set[str] = frozenset(), core: Any = (),
                       unavailable: Any = None) -> dict[str, Any]:
    """A reply checked, field by field. `core` names the core's own options the pinned policy offers on this comparison
    (OPT-1), and `unavailable` those the incident can't take now, with why (OPT-5: evidence already gathered once)."""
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
    names, system = (*profile.actions, *(name for name in core if name not in profile.actions)), profile.mode
    action = proposal["action"]
    if type(action) is not str or action not in names or action not in policy["allowed_actions"]:
        raise ResponsePolicyError("The recommended action is not policy-allowed.")
    if option_kinds.core(action):
        # OPT-5: an observe option or escalation changes nothing in the system and never needs approval; the incident
        # may not take it again (evidence is gathered once)
        if action in (policy.get("approval_required_for") or []) or not option_kinds.policy_ok(policy):
            raise ResponsePolicyError("The core options lack their limits in policy.")
        if (unavailable or {}).get(action):
            raise ResponsePolicyError(f"{action} isn't available now: {unavailable[action]}")
    else:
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
    _targeting(proposal, candidate, profile, policy)
    if type(target) is not str or not (option_kinds.core(action) or _target_ok(profile.catalog, action, target)):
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
    if type(questions) is list and len(questions) > MAX_QUESTIONS:
        # FINAL-05 (found live in FIX's and OPT's runs): a reply refused only for listing more than eight open questions
        # lost the model's pick to trusted code's. Its first eight are kept, the rest dropped, and the trace and the
        # decision's record say how many; every other check of the reply holds as it is.
        proposal["questions_dropped"] = len(questions) - MAX_QUESTIONS
        proposal["open_questions"] = questions = questions[:MAX_QUESTIONS]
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
            or not set(profile.actions) - {action} - set(excused) <= compared <= set(names) - {action}):
        raise ResponseComparisonError("The proposal did not compare the other allowed actions: list each other "
                                      f"allowed action once in other_options, each with what it would stop and why "
                                      f"not ({OPTION_TEXT_MAX} characters each): "
                                      f"{', '.join(sorted(set(profile.actions) - {action}))}.")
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
