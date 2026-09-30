"""Read-only access to synthetic SSH command events stored as JSON Lines."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path
from typing import Any


MAX_EVENT_LIMIT = 100
MAX_ACTIVITY_MINUTES = 7 * 24 * 60
MAX_COMMAND_LENGTH = 4096

_REQUIRED_STRING_FIELDS = (
    "event_id",
    "timestamp",
    "username",
    "source_ip",
    "destination_ip",
    "command",
    "session_id",
    "event_type",
)
_REQUIRED_PORT_FIELDS = ("source_port", "destination_port")


def _parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a UTC offset")
    return parsed.astimezone(timezone.utc)


def _validate_event(candidate: Any) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(candidate, dict):
        return None, "record is not a JSON object"

    for field in _REQUIRED_STRING_FIELDS:
        value = candidate.get(field)
        if not isinstance(value, str) or not value.strip():
            return None, f"{field} must be a non-empty string"

    if len(candidate["event_id"]) > 128:
        return None, "event_id exceeds 128 characters"
    if len(candidate["username"]) > 128:
        return None, "username exceeds 128 characters"
    if len(candidate["command"]) > MAX_COMMAND_LENGTH:
        return None, f"command exceeds {MAX_COMMAND_LENGTH} characters"

    for field in _REQUIRED_PORT_FIELDS:
        value = candidate.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
            return None, f"{field} must be an integer from 1 through 65535"

    if candidate.get("synthetic") is not True:
        return None, "synthetic must be true for this demonstration"

    try:
        _parse_timestamp(candidate["timestamp"])
    except (TypeError, ValueError):
        return None, "timestamp must be a valid timezone-aware ISO 8601 value"

    event = dict(candidate)
    for field in ("source_ip", "destination_ip"):
        try:
            event[field] = str(ip_address(candidate[field]))
        except ValueError:
            return None, f"{field} must be a valid IP address"

    return event, None


def _valid_integer(value: Any, name: str, maximum: int) -> str | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return f"{name} must be an integer"
    if not 1 <= value <= maximum:
        return f"{name} must be between 1 and {maximum}"
    return None


class EventStore:
    """Query an append-only JSONL event file without modifying it."""

    def __init__(self, event_path: str | Path) -> None:
        self.event_path = Path(event_path)

    def _load(self) -> dict[str, Any]:
        try:
            with self.event_path.open("r", encoding="utf-8") as event_file:
                lines = event_file.readlines()
        except (OSError, UnicodeError) as error:
            return {
                "status": "unavailable",
                "events": [],
                "limitations": [
                    f"Event data could not be read from {self.event_path}: "
                    f"{type(error).__name__}."
                ],
            }

        events: list[dict[str, Any]] = []
        limitations: list[str] = []
        seen_event_ids: set[str] = set()

        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                continue

            try:
                candidate = json.loads(line)
            except json.JSONDecodeError:
                is_incomplete_final_line = line_number == len(lines) and not line.endswith(
                    ("\n", "\r")
                )
                if is_incomplete_final_line:
                    limitations.append(
                        f"Ignored an incomplete final JSONL record on line {line_number}."
                    )
                else:
                    limitations.append(f"Ignored malformed JSON on line {line_number}.")
                continue

            event, validation_error = _validate_event(candidate)
            if validation_error:
                limitations.append(
                    f"Ignored invalid event on line {line_number}: {validation_error}."
                )
                continue

            assert event is not None
            if event["event_id"] in seen_event_ids:
                limitations.append(
                    f"Ignored duplicate event_id on line {line_number}: "
                    f"{event['event_id']}."
                )
                continue

            seen_event_ids.add(event["event_id"])
            events.append(event)

        events.sort(key=lambda event: _parse_timestamp(event["timestamp"]), reverse=True)
        return {"status": "ok", "events": events, "limitations": limitations}

    def list_events(self, limit: int = 50) -> dict[str, Any]:
        """Return the newest valid events, bounded by ``MAX_EVENT_LIMIT``."""

        error = _valid_integer(limit, "limit", MAX_EVENT_LIMIT)
        if error:
            return {"status": "invalid_argument", "events": [], "limitations": [error]}

        loaded = self._load()
        events = loaded["events"][:limit]
        return {
            "status": loaded["status"],
            "events": events,
            "returned": len(events),
            "available_records": len(loaded["events"]),
            "limitations": loaded["limitations"],
        }

    def get_event(self, event_id: str) -> dict[str, Any]:
        """Return one event by its exact identifier."""

        if not isinstance(event_id, str) or not event_id.strip() or len(event_id) > 128:
            return {
                "status": "invalid_argument",
                "event": None,
                "limitations": ["event_id must be a non-empty string of at most 128 characters"],
            }

        loaded = self._load()
        if loaded["status"] == "unavailable":
            return {
                "status": "unavailable",
                "event": None,
                "limitations": loaded["limitations"],
            }

        for event in loaded["events"]:
            if event["event_id"] == event_id:
                return {
                    "status": "ok",
                    "event": event,
                    "limitations": loaded["limitations"],
                }

        return {
            "status": "not_found",
            "event": None,
            "limitations": [
                *loaded["limitations"],
                f"No event with event_id {event_id!r} was found.",
            ],
        }

    def get_recent_user_activity(
        self,
        username: str,
        minutes: int,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Return a user's events within a bounded UTC lookback window."""

        if not isinstance(username, str) or not username.strip() or len(username) > 128:
            return {
                "status": "invalid_argument",
                "events": [],
                "limitations": ["username must be a non-empty string of at most 128 characters"],
            }
        return self._recent_activity("username", username, minutes, now=now)

    def get_source_ip_activity(
        self,
        source_ip: str,
        minutes: int,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Return events for a source IP within a bounded UTC lookback window."""

        try:
            normalized_ip = str(ip_address(source_ip))
        except (TypeError, ValueError):
            return {
                "status": "invalid_argument",
                "events": [],
                "limitations": ["source_ip must be a valid IP address"],
            }
        return self._recent_activity("source_ip", normalized_ip, minutes, now=now)

    def _recent_activity(
        self,
        field: str,
        value: str,
        minutes: int,
        *,
        now: datetime | None,
    ) -> dict[str, Any]:
        error = _valid_integer(minutes, "minutes", MAX_ACTIVITY_MINUTES)
        if error:
            return {"status": "invalid_argument", "events": [], "limitations": [error]}

        reference_time = now or datetime.now(timezone.utc)
        if reference_time.tzinfo is None:
            return {
                "status": "invalid_argument",
                "events": [],
                "limitations": ["now must be timezone-aware when provided"],
            }
        reference_time = reference_time.astimezone(timezone.utc)
        cutoff = reference_time - timedelta(minutes=minutes)

        loaded = self._load()
        if loaded["status"] == "unavailable":
            return {
                "status": "unavailable",
                "events": [],
                "limitations": loaded["limitations"],
            }

        matches = [
            event
            for event in loaded["events"]
            if event[field] == value
            and cutoff <= _parse_timestamp(event["timestamp"]) <= reference_time
        ]
        return {
            "status": "ok",
            "events": matches,
            "returned": len(matches),
            "window": {
                "minutes": minutes,
                "start": cutoff.isoformat().replace("+00:00", "Z"),
                "end": reference_time.isoformat().replace("+00:00", "Z"),
            },
            "limitations": loaded["limitations"],
        }
