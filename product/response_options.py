"""The options trusted code writes itself (CODE-4, from product/response.py): its own pick when the Response
agent's reply can't be used (D46), a routine report's monitoring, and the words of each option as the comparison says
them (SKILL-3)."""

from __future__ import annotations

from typing import Any

from product import decision_history, gate
from product.response_shape import (LEAVES_OPEN_MAX, MAX_QUESTIONS, MAX_STOPS_CITED, MISSION_IMPACT_MAX_CHARS,
                                    OPTION_TEXT_MAX, QUESTION_MAX, REASON_MAX_CHARS, STOPS_MAX, WHY_THIS_MAX)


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
                or profile.refuse_action(name, comparison)
                or getattr(profile.catalog.REGISTRY.get(name), "permanent", None)  # never a change with no undo (D74)
                or getattr(profile.catalog.REGISTRY.get(name), "container", None) is not None):  # nor a container (D80)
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
