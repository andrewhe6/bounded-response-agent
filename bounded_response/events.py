"""Read-only access to synthetic SSH command events stored as JSON Lines."""

from __future__ import annotations

import json
from collections import Counter
from io import StringIO
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path
from typing import Any

from bounded_response.json_input import decode_json


MAX_EVENT_LIMIT = 100
MAX_ACTIVITY_MINUTES = 7 * 24 * 60
MAX_COMMAND_LENGTH = 4096
MAX_EVENT_FILE_BYTES = 8 * 1024 * 1024
MAX_EVENT_RECORD_LENGTH = 64 * 1024
MAX_DIAGNOSTIC_SAMPLES = 50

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
    except (TypeError, ValueError, OverflowError):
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
        limitations: list[str] = []
        counts: Counter[str] = Counter()

        def warn(kind: str, message: str) -> None:
            counts[kind] += 1
            if len(limitations) < MAX_DIAGNOSTIC_SAMPLES:
                limitations.append(message)

        def result(status: str, events: list[dict[str, Any]]) -> dict[str, Any]:
            total = counts.total()
            omitted = total - len(limitations)
            summary = [f"{omitted} additional source diagnostics omitted; inspect diagnostics.counts for complete totals."] if omitted else []
            return {"status": status, "events": events, "limitations": [*limitations, *summary],
                "diagnostics": {"total": total, "returned": len(limitations), "omitted": omitted,
                    "truncated": omitted > 0, "counts": dict(counts)}}

        try:
            with self.event_path.open("rb") as event_file:
                raw = event_file.read(MAX_EVENT_FILE_BYTES + 1)
            if len(raw) > MAX_EVENT_FILE_BYTES:
                warn("source_oversized", "Event source exceeds the 8 MiB limit; no complete results were returned.")
                return result("unavailable", [])
            lines = StringIO(raw.decode("utf-8"), newline=None).readlines()
        except (OSError, UnicodeError) as error:
            warn("source_unavailable", f"Event data could not be read from {self.event_path}: {type(error).__name__}.")
            return result("unavailable", [])

        events: list[dict[str, Any]] = []
        seen_event_ids: set[str] = set()

        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            if len(line) > MAX_EVENT_RECORD_LENGTH:
                warn("oversized_record", f"Ignored oversized event record on line {line_number}.")
                continue

            try:
                candidate = decode_json(line)
            except json.JSONDecodeError:
                is_incomplete_final_line = line_number == len(lines) and not line.endswith(
                    ("\n", "\r")
                )
                if is_incomplete_final_line:
                    warn("incomplete_final_record",
                        f"Ignored an incomplete final JSONL record on line {line_number}."
                    )
                else:
                    warn("malformed_json", f"Ignored malformed JSON on line {line_number}.")
                continue
            except (ValueError, RecursionError):
                warn("ambiguous_json", f"Ignored ambiguous or excessively nested JSON on line {line_number}.")
                continue

            event, validation_error = _validate_event(candidate)
            if validation_error:
                warn("invalid_record",
                    f"Ignored invalid event on line {line_number}: {validation_error}."
                )
                continue

            assert event is not None
            if event["event_id"] in seen_event_ids:
                warn("duplicate_event_id",
                    f"Ignored duplicate event_id on line {line_number}: "
                    f"{event['event_id']}."
                )
                continue

            seen_event_ids.add(event["event_id"])
            events.append(event)

        events.sort(key=lambda event: _parse_timestamp(event["timestamp"]), reverse=True)
        return result("ok", events)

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
            "diagnostics": loaded["diagnostics"],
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
                "diagnostics": loaded["diagnostics"],
            }

        for event in loaded["events"]:
            if event["event_id"] == event_id:
                return {
                    "status": "ok",
                    "event": event,
                    "limitations": loaded["limitations"],
                    "diagnostics": loaded["diagnostics"],
                }

        return {
            "status": "not_found",
            "event": None,
            "limitations": [
                *loaded["limitations"],
                f"No event with event_id {event_id!r} was found.",
            ],
            "diagnostics": loaded["diagnostics"],
        }

    def get_recent_user_activity(
        self,
        username: str,
        minutes: int,
        *,
        limit: int = 50,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Return a user's events within a bounded UTC lookback window."""

        if not isinstance(username, str) or not username.strip() or len(username) > 128:
            return {
                "status": "invalid_argument",
                "events": [],
                "limitations": ["username must be a non-empty string of at most 128 characters"],
            }
        return self._recent_activity("username", username, minutes, limit=limit, now=now)

    def get_source_ip_activity(
        self,
        source_ip: str,
        minutes: int,
        *,
        limit: int = 50,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Return events for a source IP within a bounded UTC lookback window."""

        if not isinstance(source_ip, str) or not source_ip or len(source_ip) > 64:
            return {
                "status": "invalid_argument", "events": [],
                "limitations": ["source_ip must be an IP address string of at most 64 characters"],
            }
        try:
            normalized_ip = str(ip_address(source_ip))
        except (TypeError, ValueError):
            return {
                "status": "invalid_argument",
                "events": [],
                "limitations": ["source_ip must be a valid IP address"],
            }
        return self._recent_activity("source_ip", normalized_ip, minutes, limit=limit, now=now)

    def _recent_activity(
        self,
        field: str,
        value: str,
        minutes: int,
        *,
        limit: int,
        now: datetime | None,
    ) -> dict[str, Any]:
        error = _valid_integer(minutes, "minutes", MAX_ACTIVITY_MINUTES) or _valid_integer(limit, "limit", MAX_EVENT_LIMIT)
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
                "diagnostics": loaded["diagnostics"],
            }

        matches = [
            event
            for event in loaded["events"]
            if event[field] == value
            and cutoff <= _parse_timestamp(event["timestamp"]) <= reference_time
        ]
        return {
            "status": "ok",
            "events": matches[:limit],
            "returned": min(len(matches), limit),
            "total_matches": len(matches),
            "truncated": len(matches) > limit,
            "window": {
                "minutes": minutes,
                "start": cutoff.isoformat().replace("+00:00", "Z"),
                "end": reference_time.isoformat().replace("+00:00", "Z"),
            },
            "limitations": loaded["limitations"],
            "diagnostics": loaded["diagnostics"],
        }
