"""The common event format (revision 9, Q10a, D32): one record for every system's events.

Every connector's scan hands the watch its events in one shape: the agent contract's event, which a
contract system sends as it is and a coded connector's events share field for field.

- `event_id`: the system's ID for it; `timestamp`: when, in UTC ISO 8601;
- `event_type`: a short name; a standard type (`login`) has one shape whatever the system
  (`contract_kit.STANDARD_EVENTS`);
- `source_asset`: what reported it, inside its system; `outcome`: `observed`, `allowed`, `denied`,
  `failed` or `changed`; `detail`: flat fields of untrusted data.

The core adds `source_id`, `<system>/<source_asset>`: where the event came from among every system
an agent could be attached to. The Detection agent reads this record whatever the source, so one
rule reads every source alike. An event that isn't in this shape is never guessed at: the watch
leaves it out and says so.
"""

from __future__ import annotations

from typing import Any, Mapping

FIELDS = ("event_id", "timestamp", "event_type", "source_asset", "outcome", "detail")
OUTCOMES = frozenset({"observed", "allowed", "denied", "failed", "changed"})


def common(system: str, event: Any) -> dict[str, Any] | None:
    """`event` as the common record with its `source_id`, or None when it isn't one."""
    if (type(event) is not dict or any(key not in event for key in FIELDS) or type(event["detail"]) is not dict
            or event["outcome"] not in OUTCOMES
            or not all(type(event[key]) is str and 0 < len(event[key]) <= 80
                       for key in ("event_id", "timestamp", "event_type", "source_asset"))):
        return None
    return {**event, "source_id": f"{system}/{event['source_asset']}"}


def source_id(event: Mapping[str, Any]) -> str | None:
    value = event.get("source_id")
    return value if type(value) is str else None
