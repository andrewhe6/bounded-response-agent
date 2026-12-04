"""Trying again (CODE-4, from product/watch.py; Z1b, D46): flags a model that couldn't be reached keeps, tried again
after a growing pause until they leave the evidence window, an analysis answered badly tried once more, and what
the status says of the next try."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable

from product import skills
from product.model_calls import MAX_RETRY_AFTER
from product.watch_state import NO_SKILLS, PAUSES, RETRY_REFUSED, UNREACHABLE, UNREACHED
from product.watch_state import WatchState


class WatchRetries(WatchState):
    """Flags kept, and tried again, until they leave the evidence window."""

    def _keep(self, now: datetime, stopped: dict[str, Any] | None = None) -> None:
        """The model couldn't be reached, or its skills couldn't be used (D66): the flags its analysis covered wait
        again, after a growing pause."""
        self.kept_why = NO_SKILLS if skills.UNAVAILABLE in str((stopped or {}).get("message") or "") else UNREACHED
        held = {item["id"] for item in self.pending}
        self.pending[:0] = [item for item in self.handed if item["id"] not in held]
        self.handed = []
        if not self.pending:
            return
        pause = PAUSES[min(self.tries, len(PAUSES) - 1)]
        # RUN-6: a rate limit's provider may ask for a longer wait; it never makes the next try come sooner
        asked = (stopped or {}).get("retry_after")
        asked = asked if type(asked) is int and 0 < asked <= MAX_RETRY_AFTER else None
        if asked is not None and timedelta(seconds=asked) > pause:
            pause = timedelta(seconds=asked)
        self.tries += 1
        self.retry_at = now + pause
        line = (f"{self.kept_why}, so nothing is proposed: {len(self.pending)} flagged event(s) are kept and "
                f"tried again in {int(pause.total_seconds())} seconds (try {self.tries + 1})"
                + (f"; the model's provider asked to wait {asked} seconds" if asked is not None else ""))
        self.note("warn", line)
        if self.tries == 1:
            self._incident("analysis_kept", line)

    def _once_more(self, now: datetime) -> None:
        self._flag(f"retry-{now.isoformat()}")
        self.retry_at = now + RETRY_REFUSED
        self.note("warn", "the analysis did not finish; Bounded Response tries it once more in "
                          f"{int(RETRY_REFUSED.total_seconds())} seconds")

    def _give_up(self, count: int, why: str, now: datetime, what: str = "analysis") -> None:
        """These flags get no answer: one line says why, and that it isn't tried again by itself."""
        line = (f"{count} flagged event(s) got no {what} ({why}), and Bounded Response doesn't try them again by "
                "itself: start an analysis (Analyze now, or bounded-agent analyze) if you still need one")
        self.gave_up = {"count": count, "what": what, "why": why[:160], "at": now.isoformat()}
        self.note("warn", line)
        self._incident("not_analyzed", line)

    def _leave_window(self, now: datetime) -> None:
        """Flags that were tried without success and have left the evidence window: no analysis can see them."""
        if not self.tries and self.refusal is None:
            return
        window = timedelta(minutes=self.settings.window_minutes)
        gone = [item for item in self.pending
                if type(item.get("at")) is str and now - datetime.fromisoformat(item["at"]) >= window]
        if not gone:
            return
        self.pending = [item for item in self.pending if item not in gone]
        self._give_up(len(gone), "they left the evidence window while " + (
            self.kept_why.replace("can't be", "couldn't be") if self.tries else f"no analysis could start: {(self.refusal or '')[:100]}"), now)
        if not self.pending:
            self.tries, self.retry_at, self.refusal = 0, None, None

    def retry_view(self) -> dict[str, Any] | None:
        """The next try, as `status`, the hub and the dashboard say it; None when nothing waits for one."""
        if self.retry_at is None or not self.pending:
            return None
        return {"at": self.retry_at.isoformat(), "tries": self.tries, "kept": len(self.pending),
                "why": self.kept_why if self.tries else self.refusal or "the analysis did not finish"}

    def follow_up_failed(self, stopped: dict[str, Any]) -> None:
        """A follow-up that got no report (Z1b): Detection's check alone decided it, and the flags it covered
        wait for an analysis of their own."""
        self.analyzed = []
        if stopped.get("status") == UNREACHABLE:
            self._keep(self.clock(), stopped)
            return
        self.give_back(lambda item: True)
        if self.pending:
            self.retry_at = self.clock() + RETRY_REFUSED

    def give_back(self, which: Callable[[dict[str, Any]], bool]) -> None:
        """Flags a follow-up covered and did not answer wait for an analysis of their own."""
        held = {item["id"] for item in self.pending}
        back = [item for item in self.handed if item["id"] not in held and which(item)]
        self.pending[:0] = back
        self.handed, self.analyzed = [], []
        if back:
            self.note("agent", f"{len(back)} flagged event(s) the follow-up doesn't answer wait for an analysis of their own")
            self._incident("flagged", f"{len(back)} flagged event(s) wait for an analysis of their own", stage="detected",
                           open_as="activity", title="Flagged during a follow-up",
                           refs={"events": [item["id"] for item in back if item.get("event") is not None]})

    def _retry_text(self) -> str:
        view = self.retry_view()
        if not self.tries or view is None:
            return "Flagged activity can't be analyzed yet; retrying every 30 seconds"
        return (f"{self.kept_why[0].upper()}{self.kept_why[1:]}: {view['kept']} flagged event(s) are kept and tried again at "
                f"{view['at'][11:19]} UTC (try {self.tries + 1})")
