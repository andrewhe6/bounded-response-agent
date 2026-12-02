"""The call ledger (CODE-4, from product/watch.py; D64): the model calls the analyses spent in the last hour, kept in
the store, which bound what the watch starts."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class CallLedger:
    """Model calls Bounded Response's analyses spent in the last hour: a record for the Model tab, not a cap.

    Each analysis keeps its own cap (decision 0002: 8 calls and 150,000 tokens). With a store, each
    spend is written to its model ledger, and a new ledger starts from the hour already recorded there.
    """

    def __init__(self, window: timedelta = timedelta(hours=1), *,
                 store: Any = None, now: datetime | None = None) -> None:
        self.window, self.store = window, store
        self.entries: deque[tuple[datetime, int]] = deque()
        if store is not None:
            self.entries.extend(store.calls_since((now or now_utc()) - window))

    def used(self, now: datetime) -> int:
        while self.entries and now - self.entries[0][0] >= self.window:
            self.entries.popleft()
        return sum(calls for _, calls in self.entries)

    def record(self, now: datetime, calls: int) -> None:
        if calls > 0:
            self.entries.append((now, calls))
            if self.store is not None:
                self.store.record_calls(now, calls)
