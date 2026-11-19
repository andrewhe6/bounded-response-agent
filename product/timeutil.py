"""Timestamps as every capture, proposal and grant spells them: ISO 8601 with a timezone."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def timestamp(value: Any) -> datetime:
    """Parse one timestamp; a missing timezone or a non-string is refused, never assumed."""
    if type(value) is not str:
        raise ValueError("Invalid timestamp.")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("A timestamp needs a timezone.")
    return parsed


def in_window(events: Iterable[dict[str, Any]], start: datetime, end: datetime) -> list[dict[str, Any]]:
    """The events whose timestamps fall from `start` through `end`, oldest first."""
    return [e for e in events if start <= timestamp(e["timestamp"]) <= end]
