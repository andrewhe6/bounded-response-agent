"""A model call's bounds, which every agent that uses a model keeps (CODE-4, from product/investigation.py): its
timeouts and sizes, an analysis's budget of calls and tokens, a system's budget for the day, the errors worth another
try, a refusal, a tool's schema, and a reply's JSON read strictly."""

from __future__ import annotations

import json
import math
import re
from contextvars import ContextVar
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, Any, Callable, Mapping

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
# FINAL-02 (D85, decision 0002's seventh amendment): one system's model budget for a UTC day, by default.
DAY_CALLS, DAY_TOKENS = 100, 1_000_000
DAY_SETTINGS = "[watch] model_calls_per_day and model_tokens_per_day"
RUN, DAY = "run", "day"  # which budget refused a call


def next_day(moment: datetime) -> datetime:
    """00:00 UTC after `moment`: when a spent day's budget frees."""
    day = moment.astimezone(timezone.utc).date() + timedelta(days=1)
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)


class DayBudget:
    """FINAL-02 (D85): the model calls and tokens one system's instance may spend in a UTC day, its Mapper,
    Investigation and Response agents together, whether the watch or a person asked.

    Today's spend starts from the day's counts in the store (USE-6's `model:calls` and `model:tokens`, which every call
    adds to), so a restart keeps it; each call is then counted here as it is spent. Every call reserves its estimate
    first, against its run's budget and then this one, and a call that would pass either of the day's limits is
    refused: no model is called until 00:00 UTC. While today's counts can't be read, every call is refused.
    """

    def __init__(self, calls: int = DAY_CALLS, tokens: int = DAY_TOKENS, *, store: Any = None,
                 clock: Callable[[], datetime] | None = None) -> None:
        self.call_limit, self.token_limit = calls, tokens
        self.store = store  # None: nothing persists, and the day starts from nothing
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.day: date | None = None  # the UTC day the counts below are of
        self.calls = self.tokens = 0  # spent that day
        self.held_calls = self.held_tokens = 0  # reserved by calls in flight

    def known(self) -> bool:
        """Whether today's counts are known, reading them from the store when the UTC day begins; False while they
        can't be read."""
        today = self.clock().astimezone(timezone.utc).date()
        if self.day == today:
            return True
        found: Mapping[str, Any] = {}
        if self.store is not None:
            try:
                counted = self.store.daily(today.isoformat())
            except Exception:  # noqa: BLE001 - counts that can't be read refuse every call
                counted = None
            if not isinstance(counted, Mapping):
                return False
            found = counted.get(today.isoformat()) or {}
        self.day = today
        self.calls, self.tokens = int(found.get("model:calls", 0)), int(found.get("model:tokens", 0))
        return True

    def _fits(self, estimate: int) -> bool:
        return (self.calls + self.held_calls + 1 <= self.call_limit
                and self.tokens + self.held_tokens + estimate <= self.token_limit)

    def reserve(self, estimate: int) -> bool:
        """Hold one call and its estimate, or refuse it: the day's limits, or counts that can't be read."""
        if not self.known() or not self._fits(estimate):
            return False
        self.held_calls += 1
        self.held_tokens += estimate
        return True

    def spend(self, tokens: int, held: int) -> None:
        """A reserved call was made: what it held is let go, and the call and its tokens are counted."""
        self.held_calls = max(0, self.held_calls - 1)
        self.held_tokens = max(0, self.held_tokens - held)
        if self.known():
            self.calls += 1
            self.tokens += max(0, tokens)

    def spent(self) -> bool:
        """Whether no model call may start: today's counts can't be read, or a run's first call wouldn't fit."""
        return not self.known() or not self._fits(FIRST_CALL_ESTIMATE)

    def _spent(self) -> str:
        return (f"today's model budget is spent ({self.calls} of {self.call_limit} calls, {self.tokens:,} of "
                f"{self.token_limit:,} tokens) until 00:00 UTC")

    def words(self) -> str:
        """Why no model is called, as a phrase: what is spent, when it frees, and the settings that raise it."""
        if not self.known():
            return "today's model use can't be read from the store, so no model is called until it can"
        return f"{self._spent()}; {DAY_SETTINGS} raise it"

    def message(self) -> str:
        """An agent's result when the day's budget refused its call."""
        if not self.known():
            return "Today's model use can't be read from the store, so it stopped before its next model call."
        spent = self._spent()
        return f"{spent[0].upper()}{spent[1:]}, so it stopped before its next model call; {DAY_SETTINGS} raise it."

    def view(self) -> dict[str, Any]:
        """Today's use against the limits, as the dashboard, `status`, `usage` and `check` show it."""
        known, now = self.known(), self.clock()
        return {"day": now.astimezone(timezone.utc).date().isoformat(), "known": known,
                "calls": self.calls if known else None, "call_limit": self.call_limit,
                "tokens": self.tokens if known else None, "token_limit": self.token_limit,
                "spent": self.spent(), "frees_at": next_day(now).isoformat(), "settings": DAY_SETTINGS}


def day_line(view: Mapping[str, Any] | None) -> str | None:
    """FINAL-02: today's model use in one line, the same in `status`, `usage` and `check`; None without a view."""
    if not isinstance(view, Mapping):
        return None
    if view.get("known") is False:
        return "today (UTC): the model use can't be read from the store, so no model is called until it can"
    tokens, limit = view.get("tokens"), view.get("token_limit")
    line = (f"today (UTC): {view.get('calls')} of {view.get('call_limit')} calls and "
            f"{f'{tokens:,}' if type(tokens) is int else tokens} of {f'{limit:,}' if type(limit) is int else limit} "
            "tokens")
    return line + (f"; spent until 00:00 UTC, and {DAY_SETTINGS} raise it" if view.get("spent") else "")


class RunBudget:
    """The model calls and tokens one analysis run may still spend.

    Before each call the runner reserves an estimate: 20,000 tokens for the run's first call, then
    `max_output_tokens` plus the previous call's input tokens. A call that would pass either cap is
    refused, and so is one the system's budget for the day (`day`, FINAL-02) refuses. After the call,
    the usage the API reports is recorded; a call without usage data (or one that failed) counts as
    25,000 tokens and is flagged as an accounting gap.
    """

    def __init__(self, calls: int = RUN_CALLS, tokens: int = RUN_TOKENS,
                 on_spend: Callable[[int, int], None] | None = None, day: DayBudget | None = None) -> None:
        self.call_limit, self.token_limit = calls, tokens
        self.on_spend = on_spend  # USE-6: each call's tokens, for the day's counts
        self.day = day  # FINAL-02: the system's budget for the UTC day, which each call is also reserved against
        self.held: list[int] = []  # each call in flight's reservation against the day
        self.refused: str | None = None  # which budget refused the last call it refused: RUN or DAY
        self.calls = self.tokens = self.gaps = 0
        self.cached = 0  # SPEED-3b: input tokens the provider's prompt cache served
        self.last_input: int | None = None

    def reserve(self, max_output_tokens: int) -> bool:
        estimate = (FIRST_CALL_ESTIMATE if self.calls == 0 else
                    max_output_tokens + (self.last_input if self.last_input is not None else FIRST_CALL_ESTIMATE))
        if self.calls + 1 > self.call_limit or self.tokens + estimate > self.token_limit:
            self.refused = RUN
            return False
        if self.day is not None:
            if not self.day.reserve(estimate):
                self.refused = DAY
                return False
            self.held.append(estimate)
        self.calls += 1
        return True

    def record(self, response: Any) -> None:
        before = self.tokens
        self._record(response)
        if self.day is not None:
            self.day.spend(self.tokens - before, self.held.pop(0) if self.held else 0)
        if self.on_spend is not None:
            try:
                self.on_spend(1, self.tokens - before)
            except Exception:  # noqa: BLE001 - counting never stops an analysis
                pass

    def message(self, own: str) -> str:
        """Why the last call was refused, as the agent's result says it: the day's budget, else `own`."""
        return self.day.message() if self.refused == DAY and self.day is not None else own

    def spent_words(self) -> str:
        """The refused call in a few words, for the trace and a follow-up's decision."""
        return "today's model budget was spent" if self.refused == DAY else "the analysis's model budget was spent"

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
