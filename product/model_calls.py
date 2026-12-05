"""A model call's bounds, which every agent that uses a model keeps (CODE-4, from product/investigation.py): its
timeouts and sizes, an analysis's budget of calls and tokens, the errors worth another try, a refusal, a tool's
schema, and a reply's JSON read strictly."""

from __future__ import annotations

import json
import math
import re
from contextvars import ContextVar
from dataclasses import replace
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from product.investigation import InvestigationSettings


MAX_TOOL_RESULT_BYTES = 64 * 1024
# A reply's JSON; SKILL-2 and SKILL-3 (D66) raised it from 12 KiB for the structured fields' event IDs.
MAX_MODEL_JSON_BYTES = 16 * 1024
TOOL_TIMEOUT_SECONDS = 8
MODEL_TIMEOUT_SECONDS = 90


def model_error_retryable(error: Exception) -> bool:
    status = getattr(error, "status_code", None)
    return isinstance(error, TimeoutError) or status is None or status in {408, 409, 429} or status >= 500


MAX_RETRY_AFTER = 3600  # RUN-6: the longest wait a provider's rate limit may ask for, in seconds


def model_retry_after(error: Exception) -> int | None:
    """RUN-6: how long the provider asked to wait before the next call (`retry-after-ms`, or `retry-after` in seconds
    or as an HTTP date), in whole seconds from 1 to MAX_RETRY_AFTER; None when it said nothing this can read. It only
    ever lengthens the watch's pause: nothing it says makes a call come sooner."""
    headers = getattr(getattr(error, "response", None), "headers", None)
    if headers is None:
        return None
    try:
        given = headers.get("retry-after-ms")
        if given is not None:
            seconds = float(given) / 1000 if re.fullmatch(r"\d{1,9}(\.\d+)?", given.strip()) else -1.0
        else:
            given = headers.get("retry-after")
            if given is None:
                return None
            given = given.strip()
            if re.fullmatch(r"\d{1,9}(\.\d+)?", given):
                seconds = float(given)
            else:
                when = parsedate_to_datetime(given)
                when = when if when.tzinfo is not None else when.replace(tzinfo=timezone.utc)
                seconds = (when - datetime.now(timezone.utc)).total_seconds()
    except (AttributeError, TypeError, ValueError, IndexError, OverflowError):
        return None
    if not seconds >= 0:
        return None
    return max(1, min(MAX_RETRY_AFTER, math.ceil(seconds)))


def model_refused(response: Any) -> bool:
    return any(getattr(part, "type", None) == "refusal"
               for item in getattr(response, "output", [])
               for part in getattr(item, "content", []))


# A tighter per-stage round limit for the automatic watch (it sets this for its own analysis
# task only). None keeps the private folder's max_api_rounds.
ROUND_CAP: ContextVar[int | None] = ContextVar("round_cap", default=None)


def capped(settings: "InvestigationSettings") -> "InvestigationSettings":
    cap = ROUND_CAP.get()
    return settings if cap is None else replace(settings, max_api_rounds=min(settings.max_api_rounds, cap))


# Decision 0002's model budget for one analysis run, Investigation and Response together (plan task P2.4d).
RUN_CALLS, RUN_TOKENS = 8, 150_000
FIRST_CALL_ESTIMATE = 20_000  # 0002: the reservation for a run's first call
UNKNOWN_USAGE = 25_000        # 0002: a call without usage data counts this much, as an accounting gap
BUDGET_MESSAGE = ("The analysis reached its model budget (decision 0002: 8 calls and 150,000 tokens per "
                  "analysis), so it stopped without a proposal.")


class RunBudget:
    """The model calls and tokens one analysis run may still spend.

    Before each call the runner reserves an estimate: 20,000 tokens for the run's first call, then
    `max_output_tokens` plus the previous call's input tokens. A call that would pass either cap is
    refused. After the call, the usage the API reports is recorded; a call without usage data (or
    one that failed) counts as 25,000 tokens and is flagged as an accounting gap.
    """

    def __init__(self, calls: int = RUN_CALLS, tokens: int = RUN_TOKENS,
                 on_spend: Callable[[int, int], None] | None = None) -> None:
        self.call_limit, self.token_limit = calls, tokens
        self.on_spend = on_spend  # USE-6: each call's tokens, for the day's counts
        self.calls = self.tokens = self.gaps = 0
        self.cached = 0  # SPEED-3b: input tokens the provider's prompt cache served
        self.last_input: int | None = None

    def reserve(self, max_output_tokens: int) -> bool:
        estimate = (FIRST_CALL_ESTIMATE if self.calls == 0 else
                    max_output_tokens + (self.last_input if self.last_input is not None else FIRST_CALL_ESTIMATE))
        if self.calls + 1 > self.call_limit or self.tokens + estimate > self.token_limit:
            return False
        self.calls += 1
        return True

    def record(self, response: Any) -> None:
        before = self.tokens
        self._record(response)
        if self.on_spend is not None:
            try:
                self.on_spend(1, self.tokens - before)
            except Exception:  # noqa: BLE001 - counting never stops an analysis
                pass

    def _record(self, response: Any) -> None:
        usage = getattr(response, "usage", None)
        given, taken = getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None)
        if type(given) is int and given >= 0 and type(taken) is int and taken >= 0:
            self.tokens += given + taken
            self.last_input = given
            served = getattr(getattr(usage, "input_tokens_details", None), "cached_tokens", None)
            if type(served) is int and 0 <= served <= given:
                self.cached += served
        else:
            self.tokens += UNKNOWN_USAGE
            self.gaps += 1
            self.last_input = None

    def view(self) -> dict[str, int]:
        return {"calls": self.calls, "call_limit": self.call_limit, "tokens": self.tokens,
                "token_limit": self.token_limit, "accounting_gaps": self.gaps, "cached_tokens": self.cached}


# The budget of the analysis run this task belongs to; None outside an analysis.
RUN_BUDGET: ContextVar[RunBudget | None] = ContextVar("run_budget", default=None)


def _tool(name: str, description: str, properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "function", "name": name, "description": description, "strict": True,
            "parameters": {"type": "object", "properties": properties,
                           "required": list(properties), "additionalProperties": False}}


def _object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field.")
        result[key] = value
    return result


def _json_object(raw: str, maximum: int) -> dict[str, Any]:
    if type(raw) is not str or len(raw.encode("utf-8")) > maximum:
        raise ValueError("JSON input exceeds its limit.")
    result = json.loads(raw, object_pairs_hook=_object_pairs,
                        parse_constant=lambda _value: (_ for _ in ()).throw(ValueError("Non-finite JSON value.")))
    if type(result) is not dict:
        raise ValueError("Expected a JSON object.")
    return result
