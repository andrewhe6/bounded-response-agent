"""A re-think after a rejection (CODE-4, from product/response.py; D41, D65): what the Response agent is shown of
the rejected options, and the picks trusted code refuses."""

from __future__ import annotations

from typing import Any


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
