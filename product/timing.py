"""Stage times (SPEED-1): when each stage of an incident began and ended, and what they add up to.

Each incident keeps a bounded list of spans, one per stage it reached: the first flagged event to its flag, the
wait to settle, the Investigation agent and each of its model rounds and tool calls, the Response agent and each
of its rounds and corrections, the Policy Gate, the request or the automatic action, any wait behind another
stage, the write applied, its verification and the follow-up. A span only describes what the other parts did:
nothing here decides, and a span that can't be recorded never stops the stage itself.
"""

from __future__ import annotations

import statistics
from datetime import datetime, timezone
from typing import Any, Iterable

# The stages, in the loop's order, with the words the dashboard, the terminal and the history use.
STAGES: dict[str, str] = {
    "flagged": "first flagged event to its flag",
    "settled": "waiting for the activity to settle",
    "contained": "flag to the automatic action, before the analysis (contain first)",
    "investigation": "Investigation agent",
    "investigation_round": "Investigation model round",
    "investigation_tool": "Investigation tool call",
    "response_ready": "Response's input, worked out beside the Investigation agent",
    "response": "Response agent",
    "response_round": "Response model round",
    "response_tool": "Response tool call",
    "correction": "a reply refused, and corrected",
    "gate": "Policy Gate",
    "request": "approval requested",
    "automatic": "automatic checks",
    "waited": "waiting behind another stage",
    "applied": "control checked and sent",
    "verified": "control verified",
    "follow_up": "follow-up",
}
# The stages that hold others: a round or a tool call is part of its agent's span, never added to the total.
PARTS = {"investigation_round", "investigation_tool", "response_round", "response_tool", "correction"}
MAX_SPANS = 80   # per incident: an analysis of eight rounds a stage, a follow-up and a re-think fit
MAX_NOTE = 80


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _instant(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if type(value) is str:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    return None


def span(stage: str, began: Any, ended: Any = None, note: str = "") -> dict[str, Any] | None:
    """One span, bounded and checked; None for an unknown stage or a time that can't be read. A span with no end
    is a point (a request, say); one that ends before it began is cut to zero."""
    start = _instant(began)
    if stage not in STAGES or start is None:
        return None
    end = _instant(ended) if ended is not None else start
    if end is None:
        return None
    seconds = max(0.0, (end - start).total_seconds())
    return {"stage": stage, "began": start.isoformat(), "ended": end.isoformat(), "seconds": round(seconds, 3),
            "note": str(note)[:MAX_NOTE]}


def add(spans: list[dict[str, Any]], item: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The spans with one more, oldest first, bounded: past the bound, the oldest parts (a round, a tool call)
    give way first, so the stages themselves stay."""
    if item is None:
        return spans
    spans.append(item)
    while len(spans) > MAX_SPANS:
        index = next((number for number, entry in enumerate(spans) if entry.get("stage") in PARTS), 0)
        del spans[index]
    return spans


def summary(spans: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """What an incident's spans add up to: each stage's seconds (the sum of its spans), and from the first flag
    to the first proposal or automatic action, and to the first verified control. Empty with no span."""
    items = [entry for entry in spans if isinstance(entry, dict) and entry.get("stage") in STAGES]
    if not items:
        return {}
    stages: dict[str, float] = {}
    for entry in items:
        stages[entry["stage"]] = round(stages.get(entry["stage"], 0.0) + float(entry.get("seconds") or 0.0), 3)
    out: dict[str, Any] = {"stages": stages}
    flag = next((entry for entry in items if entry["stage"] == "flagged"), None)
    start = _instant(flag["ended"]) if flag else None
    if start is not None:
        for name, stops in (("to_decision", ("request", "automatic", "contained")), ("to_verified", ("verified",))):
            end = next((_instant(entry["ended"]) for entry in items if entry["stage"] in stops), None)
            if end is not None:
                out[name] = round(max(0.0, (end - start).total_seconds()), 3)
    return out


def words(seconds: Any) -> str:
    """Seconds as the page and the terminal say them: `0.4 s`, `12 s`, `2 min 05 s`."""
    if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or seconds < 0:
        return ""
    if seconds < 10:
        return f"{seconds:.1f} s"
    if seconds < 120:
        return f"{seconds:.0f} s"
    minutes, rest = divmod(int(round(seconds)), 60)
    return f"{minutes} min {rest:02d} s"


def lines(spans: Iterable[dict[str, Any]]) -> list[str]:
    """One line per stage, in the loop's order, with its seconds; a stage's parts are counted, not listed."""
    items = [entry for entry in spans if isinstance(entry, dict) and entry.get("stage") in STAGES]
    seen: dict[str, list[float]] = {}
    for entry in items:
        seen.setdefault(entry["stage"], []).append(float(entry.get("seconds") or 0.0))
    out = []
    for stage, label in STAGES.items():
        if stage not in seen or stage in PARTS:
            continue
        parts = {part: len(seen.get(part, [])) for part in PARTS if part.startswith(stage)}
        counted = ", ".join(f"{count} {part.split('_')[-1]}{'' if count == 1 else 's'}"
                            for part, count in sorted(parts.items()) if count)
        out.append(f"{label}: {words(sum(seen[stage]))}" + (f" ({counted})" if counted else ""))
    if seen.get("correction"):
        out.append(f"{STAGES['correction']}: {len(seen['correction'])}")
    total = summary(items)
    if "to_decision" in total:
        out.append(f"flag to a decision: {words(total['to_decision'])}")
    if "to_verified" in total:
        out.append(f"flag to a verified control: {words(total['to_verified'])}")
    return out


def distribution(values: Iterable[float]) -> dict[str, float]:
    """The median and the slowest of some seconds (dev/timing.py and its record)."""
    numbers = sorted(float(value) for value in values)
    if not numbers:
        return {}
    return {"median": round(statistics.median(numbers), 3), "slowest": round(numbers[-1], 3), "count": len(numbers)}
