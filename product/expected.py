"""USE-5 (decision D76): flags an operator marked as expected, and the baseline additions they suggest.

A mark records a person's judgment that one flag was normal: the flagged event, its rule, the fields that name its
flow, client or account, why, who and from where. It changes nothing by itself: the flag stays in the history and in
every count, and no option, rank, tier, check, grant or analysis changes. Marks lead to suggestions: for each rule and
each exact set of fields its marked flags share, an exception the reviewed baseline could add (`except` on the rule,
product/detection/rules.py), with the flags in the window it would have left out. A suggestion that would cover a
protected target is refused, never shown as one to make. Only a person's review pins an exception (D27). Pure: it
reads what it is given and changes nothing.
"""

from __future__ import annotations

import ipaddress
import re
import secrets
from datetime import datetime
from typing import Any, Iterable, Mapping, Sequence

from product import operators
from product.decision_history import LABEL_WORDS, SECRET
from product.detection.rules import MAX_EXCEPT_FIELDS, lookup
from product.gate import is_protected

# The detail fields that name a flow, a client or an account in a system's events.
IDENTIFYING = ("address", "client", "client_ip", "ip", "user", "username", "account", "host", "process",
               "destination", "document", "path", "service", "table", "method")
EVENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$")
MARK_ID = re.compile(r"^EXP-[0-9A-F]{12}$")
MAX_REASON, MAX_MARKS = 300, 500
SOURCES = ("dashboard", "terminal", "hub")
MOSTLY = 0.5  # USE-6: a rule whose flags in a day are mostly marked expected is named


def clean_reason(value: Any) -> str:
    """A person's reason, as a mark keeps it: one line, at most 300 characters, and not empty."""
    if type(value) is not str:
        raise ValueError("Give a reason: why this flag is normal.")
    line = " ".join("".join(char if char.isprintable() else " " for char in value).split())[:MAX_REASON]
    if not line:
        raise ValueError("Give a reason: why this flag is normal.")
    return line


def _value(value: Any) -> bool:
    return (type(value) is str and 0 < len(value) <= 80 and not SECRET.search(value) and not LABEL_WORDS.search(value)) \
        or type(value) is int


def fields_of(event: Mapping[str, Any]) -> dict[str, Any]:
    """The fields that name an event's flow, client or account: its type, its source and its identifying details."""
    found = {path: lookup(event, path) for path in ("event_type", "source_asset")}
    found.update({f"detail.{key}": lookup(event, f"detail.{key}") for key in IDENTIFYING})
    return {path: value for path, value in found.items() if _value(value)}


def mark(event: Mapping[str, Any], rule: str, *, reason: str, source: str, incident_id: str | None,
         now: datetime) -> dict[str, Any]:
    """One mark: a flagged event a person called expected. `reason` is cleaned; the event's own text is never kept."""
    return {"mark_id": "EXP-" + secrets.token_hex(6).upper(), "created_at": now.isoformat(),
            "event_id": str(event.get("event_id"))[:80], "rule": str(rule)[:20],
            "incident_id": incident_id if type(incident_id) is str and len(incident_id) <= 40 else None,
            "fields": fields_of(event), "reason": clean_reason(reason),
            "source": source if source in SOURCES else "dashboard",
            **({"operator": operators.label()} if operators.label() else {})}  # TRUST-1 (D77)


def _protected(value: Any, protected: Mapping[str, Sequence[str]]) -> str | None:
    """The protected target `value` is, by the policy's lists (any type), or None."""
    if type(value) is not str:
        return None
    try:
        ipaddress.ip_address(value)
        kind = "ip_address"
    except ValueError:
        kind = "identifier"
    for patterns in protected.values():
        if is_protected(value, [str(item) for item in patterns or []], kind):  # FINAL-08: any spelling
            return value
    return None


def exception_matches(event: Mapping[str, Any], exception: Mapping[str, Any]) -> bool:
    return all(lookup(event, path) == value and type(lookup(event, path)) is type(value)
               for path, value in exception.items())


def suggestions(marks: Iterable[Mapping[str, Any]], flagged: Sequence[tuple[Mapping[str, Any], str]], *,
                protected: Mapping[str, Sequence[str]], window_minutes: int) -> list[dict[str, Any]]:
    """For each rule and each exact set of fields its marked flags share: the exception the baseline could add, the
    marks it rests on (`marks` newest first, as the store lists them), and the flags in the window it would have left
    out (`flagged`: each flagged event with its rule). One whose flags share more fields than an exception holds is
    refused rather than cut, so a suggestion never covers more than was marked. One with no identifying detail would quiet the whole rule, and one that names a protected target would
    hide activity at it: each is listed as refused, with why."""
    groups: dict[tuple[str, tuple[tuple[str, Any], ...]], list[Mapping[str, Any]]] = {}
    for item in marks:
        given = item.get("fields")
        fields: dict[str, Any] = given if type(given) is dict else {}
        key = (str(item.get("rule")), tuple(sorted((str(path), value) for path, value in fields.items())))
        groups.setdefault(key, []).append(item)
    found = []
    for (rule, pairs), marked in groups.items():
        exception = dict(pairs[:MAX_EXCEPT_FIELDS])
        named = [path for path in exception if path.startswith("detail.")]
        hit = next((found_value for found_value in (_protected(value, protected) for value in exception.values())
                    if found_value), None)
        left_out = [event.get("event_id") for event, flag_rule in flagged
                    if flag_rule == rule and exception_matches(event, exception)]
        refused = ("it names no client, account or flow, so it would quiet the whole rule" if not named
                   else f"it would cover a protected target ({hit})" if hit
                   else f"its flags share {len(pairs)} fields, more than an exception's {MAX_EXCEPT_FIELDS}: fewer would "
                        "cover flows no one marked" if len(pairs) > MAX_EXCEPT_FIELDS else None)
        found.append({"rule": rule, "except": exception, "marks": [item.get("mark_id") for item in marked][:10],
                      "reasons": [item.get("reason") for item in marked][:3], "left_out": len(left_out),
                      "left_out_ids": [str(value) for value in left_out][:20], "window_minutes": window_minutes,
                      "refused": refused,
                      "change": None if refused else {"rule": rule, "except": [exception]}})
    return sorted(found, key=lambda item: (item["refused"] is not None, -len(item["marks"]), item["rule"]))


def mostly_expected(flags_by_rule: Mapping[str, int], marks_by_rule: Mapping[str, int]) -> list[str]:
    """USE-6: the rules whose flags are mostly marked expected (at least two flags, more than half marked)."""
    return sorted(rule for rule, flags in flags_by_rule.items()
                  if flags >= 2 and marks_by_rule.get(rule, 0) / flags > MOSTLY)
