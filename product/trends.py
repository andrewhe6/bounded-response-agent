"""USE-6: the trends over days, from each day's counts in the store.

As things happen, trusted code adds to the day's counts (`daily_counts`, product/agent_store.py): a flag by its rule,
an anomaly by its series, a request by how it ended (automatic, approved, rejected, expired unanswered, a
recommendation, denied), the time from a flag to a proposal and from a request to its answer, a follow-up by its
finding, a flag marked expected by its rule, and the model's calls and tokens. RUN-1 prunes old records, never these
counts. This module turns them into one view the dashboard, the hub and `bounded-agent trends` all show, so the same
numbers read the same in every place. It reads counts only: no secret, no label, nothing of an event's text.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Mapping

from product import expected

MAX_DAYS, DEFAULT_DAYS = 90, 7
ENDINGS = ("automatic", "approved", "rejected", "expired", "recommendation", "denied")
ENDING_WORDS = {"automatic": "ran automatically", "approved": "approved", "rejected": "rejected",
                "expired": "expired unanswered", "recommendation": "a recommendation", "denied": "denied by the Policy Gate"}
TIMES = {"to_proposal": "flag to a proposal", "to_answer": "request to its answer"}


def days_of(today: date, days: int) -> list[str]:
    """The `days` days up to today, oldest first, as ISO days."""
    days = max(1, min(int(days), MAX_DAYS))
    return [(today - timedelta(days=offset)).isoformat() for offset in range(days - 1, -1, -1)]


def _series(daily: Mapping[str, Mapping[str, int]], days: list[str], prefix: str) -> dict[str, list[int]]:
    names = sorted({key[len(prefix):] for day in days for key in (daily.get(day) or {}) if key.startswith(prefix)})
    return {name: [int((daily.get(day) or {}).get(prefix + name, 0)) for day in days] for name in names}


def view(daily: Mapping[str, Mapping[str, int]], *, today: date, days: int = DEFAULT_DAYS,
         hourly_cap: int | None = None, day_budget: tuple[int, int] | None = None) -> dict[str, Any]:
    """The trends over the last `days` days: per day, and their totals. `day_budget` is the system's model budget
    for a UTC day, in calls and tokens (FINAL-02)."""
    listed = days_of(today, days)
    flags, anomalies = _series(daily, listed, "flag:"), _series(daily, listed, "anomaly:")
    marked = _series(daily, listed, "marked:")
    ended = {kind: [int((daily.get(day) or {}).get(f"ended:{kind}", 0)) for day in listed] for kind in ENDINGS}
    times: dict[str, list[float | None]] = {}
    for name in TIMES:
        row: list[float | None] = []
        for day in listed:
            counts = daily.get(day) or {}
            number, total = counts.get(f"time:{name}:n", 0), counts.get(f"time:{name}:ms", 0)
            row.append(round(total / number / 1000, 1) if number else None)
        times[name] = row
    calls = [int((daily.get(day) or {}).get("model:calls", 0)) for day in listed]
    tokens = [int((daily.get(day) or {}).get("model:tokens", 0)) for day in listed]
    budget = {"calls": day_budget[0], "tokens": day_budget[1]} if day_budget else None
    model: dict[str, Any] = {"calls": calls, "tokens": tokens, "daily_budget": budget,
             "note": (f"Each UTC day's model budget is {budget['calls']:,} calls and {budget['tokens']:,} tokens, "
                      "every agent's together; each analysis also has its own cap" if budget else
                      "No daily model budget is set: each analysis has its own cap")
                     + (f", and the watch starts none past {hourly_cap} calls in an hour." if hourly_cap else ".")}
    flag_totals = {rule: sum(values) for rule, values in flags.items()}
    marked_totals = {rule: sum(values) for rule, values in marked.items()}
    totals: dict[str, Any] = {
        "flags": flag_totals, "anomalies": {series: sum(values) for series, values in anomalies.items()},
        "marked": marked_totals, "ended": {kind: sum(values) for kind, values in ended.items()},
        "follow_ups": {finding: sum(values) for finding, values in _series(daily, listed, "follow_up:").items()},
        "times": {name: _average(daily, listed, name) for name in TIMES},
        "model": {"calls": sum(calls), "tokens": sum(tokens)}}
    return {"days": listed, "flags": flags, "anomalies": anomalies, "marked": marked, "ended": ended, "times": times,
            "follow_ups": _series(daily, listed, "follow_up:"), "model": model, "totals": totals,
            "mostly_expected": expected.mostly_expected(flag_totals, marked_totals)}


def _average(daily: Mapping[str, Mapping[str, int]], days: list[str], name: str) -> float | None:
    number = sum((daily.get(day) or {}).get(f"time:{name}:n", 0) for day in days)
    total = sum((daily.get(day) or {}).get(f"time:{name}:ms", 0) for day in days)
    return round(total / number / 1000, 1) if number else None


def lines(found: Mapping[str, Any]) -> list[str]:
    """The terminal's lines, totals first and then each day; the same numbers the page shows."""
    totals, listed = found["totals"], found["days"]
    out = [f"{len(listed)} day(s), {listed[0]} to {listed[-1]} (UTC)"]
    flags = ", ".join(f"{rule} {count}" for rule, count in sorted(totals["flags"].items())) or "none"
    out.append(f"flags by rule: {flags}")
    if totals["anomalies"]:
        out.append("anomalies by series: " + ", ".join(f"{name} {count}" for name, count in sorted(totals["anomalies"].items())))
    out.append("requests: " + ", ".join(f"{ENDING_WORDS[kind]} {totals['ended'][kind]}" for kind in ENDINGS))
    out.append("times: " + "; ".join(f"{words} {_seconds(totals['times'][name])}" for name, words in TIMES.items()))
    if totals["follow_ups"]:
        out.append("follow-ups: " + ", ".join(f"{name.replace('_', ' ')} {count}"
                                              for name, count in sorted(totals["follow_ups"].items())))
    out.append(f"model: {totals['model']['calls']} call(s), {totals['model']['tokens']} token(s). {found['model']['note']}")
    if totals["marked"]:
        out.append("marked expected: " + ", ".join(f"{rule} {count}" for rule, count in sorted(totals["marked"].items())))
    for rule in found["mostly_expected"]:
        out.append(f"rule {rule}: most of its flags are marked expected; consider its suggested exception "
                   "(bounded-agent suggestions)")
    for index, day in enumerate(listed):
        flagged = sum(values[index] for values in found["flags"].values())
        ended = sum(values[index] for values in found["ended"].values())
        out.append(f"  {day}: {flagged} flag(s), {ended} request(s) ended, {found['model']['calls'][index]} model call(s)")
    return out


def _seconds(value: Any) -> str:
    return "–" if value is None else f"{value} s on average"
