"""Sanitized trace output for assignment evidence."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from uuid import uuid4


_SENSITIVE_KEY_PARTS = ("api_key", "authorization", "password", "secret", "token")
_USAGE_COUNTER_KEYS = {"input_tokens", "output_tokens", "total_tokens"}


def sanitize_trace_value(value: Any) -> Any:
    """Return JSON-safe trace data with common secret-bearing fields redacted."""

    if isinstance(value, Mapping):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            normalized_key = key_text.lower().replace("-", "_")
            if normalized_key in _USAGE_COUNTER_KEYS and isinstance(item, int) and not isinstance(item, bool) and item >= 0:
                sanitized[key_text] = item
            elif any(part in normalized_key for part in _SENSITIVE_KEY_PARTS):
                sanitized[key_text] = "[REDACTED]"
            else:
                sanitized[key_text] = sanitize_trace_value(item)
        return sanitized

    if isinstance(value, (list, tuple)):
        return [sanitize_trace_value(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def write_trace(trace: Mapping[str, Any], directory: str | Path) -> Path:
    """Write one sanitized trace to an ignored runtime directory."""

    trace_directory = Path(directory)
    trace_directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    trace_path = trace_directory / f"trace-{timestamp}-{uuid4().hex[:8]}.json"
    trace_path.write_text(
        json.dumps(sanitize_trace_value(trace), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return trace_path
