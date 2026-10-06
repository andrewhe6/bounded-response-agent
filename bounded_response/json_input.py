"""Shared strict JSON decoding for synthetic sources and model arguments."""

from __future__ import annotations

import json
import math
from typing import Any


MAX_JSON_DEPTH = 32


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _invalid_constant(value: str) -> Any:
    raise ValueError("non-finite JSON number")


def decode_json(value: str) -> Any:
    """Reject ambiguous keys, non-finite numbers, and excessive nesting.

    Callers bound their input size and validate their own record schema. Syntax
    errors retain JSONDecodeError so event loading can recognize partial records.
    """

    result = json.loads(value, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    pending = [(result, 0)]
    while pending:
        item, depth = pending.pop()
        if depth > MAX_JSON_DEPTH:
            raise ValueError("JSON nesting exceeds 32 levels")
        if isinstance(item, float) and not math.isfinite(item):
            raise ValueError("non-finite JSON number")
        children = item.values() if isinstance(item, dict) else item if isinstance(item, list) else ()
        pending.extend((child, depth + 1) for child in children)
    return result
