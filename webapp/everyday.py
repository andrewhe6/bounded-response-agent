"""Everyday use's routes (the USE area): flags marked expected and the baseline additions they suggest (USE-5, D76).

`POST /api/expected` with `{"event_id", "reason"}` marks one flag of the run's evidence as expected: kept in the store on
the decision history's chain and in the audit journal, with who and from where. It changes nothing else: the flag stays
in the history and in every count, and no option, rank, tier, check, grant or analysis changes. `GET /api/expected`
lists the marks and what they suggest: for each rule and each exact flow, client or account its marked flags share, an
exception the reviewed baseline could add, with the flags in the window it would have left out; one that would cover a
protected target is refused. Only `bounded-agent review` pins one (D27).

`GET /api/trends?days=N` (USE-6) shows, over days, the counts trusted code adds as things happen
(product/trends.py): flags by rule and anomalies by series, how requests ended, the times from a flag to a proposal and
from a request to its answer, the follow-ups' findings, the model's calls and tokens, and the flags marked expected.
"""

from __future__ import annotations

import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from product import expected
from webapp import deps
from webapp.state import Stage

NO_STORE = {"Cache-Control": "no-store"}
VIEW_SECONDS = 15  # the overview's view of the suggestions is worked out at most this often


class Everyday(Stage):
    """USE-5's and USE-6's routes, and the overview's view of them."""

    # ----- each day's counts (USE-6) -----

    def count_trend(self, key: str, amount: int = 1) -> None:
        """One more of `key` in today's counts; a count that can't be written changes nothing else."""
        try:
            self.store.count_day(key, amount)
        except Exception:  # noqa: BLE001 - counting never stops what it counts
            pass

    def count_model_use(self, calls: int, tokens: int) -> None:
        """A model call and its tokens, as the analysis's budget charged them."""
        self.count_trend("model:calls", calls)
        self.count_trend("model:tokens", tokens)

    def count_time(self, name: str, seconds: Any) -> None:
        """A time for the day's average: its milliseconds and one more of it."""
        if type(seconds) in (int, float) and seconds >= 0:
            self.count_trend(f"time:{name}:ms", int(round(seconds * 1000)))
            self.count_trend(f"time:{name}:n", 1)

    def trends_view(self, days: int = 7) -> dict[str, Any]:
        """USE-6: the trends over `days` days, from the day's counts only."""
        from product import trends
        today = datetime.now(timezone.utc).date()
        listed = trends.days_of(today, days)
        daily = self.store.daily(listed[0]) if self.store.available else None
        if daily is None:
            return {"available": False, "why": "The day's counts can't be read: the store is unavailable."}
        settings = self.watch.settings
        return {"available": True, **trends.view(daily, today=today, days=days,
                                                 hourly_cap=settings.model_calls_per_hour,
                                                 day_budget=(settings.model_calls_per_day,
                                                             settings.model_tokens_per_day))}

    async def trends_route(self, request: Request) -> Any:
        """`GET /api/trends?days=N` (1 to 90, 7 by default): what `bounded-agent trends` and the hub show."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        raw = request.query_params.get("days", "7")
        if not raw.isdigit() or not 1 <= int(raw) <= 90:
            return JSONResponse({"error": "days is a whole number from 1 to 90."}, status_code=400)
        return JSONResponse(self.trends_view(int(raw)), headers=NO_STORE)

    # ----- flags marked expected (USE-5) -----

    def flagged_in_window(self) -> list[tuple[dict[str, Any], str]]:
        """The run's flagged events within the analysis window, each with its rule, as the Evidence view classifies
        them (an event Bounded Response's own control wrote is never a flag)."""
        watch = self.watch
        since = watch.clock() - timedelta(minutes=watch.settings.window_minutes)
        view = self.connector.baseline_view(watch.baseline())
        found = []
        for event in list(watch.last_events)[-1024:]:
            if event.get("event_id") in watch.skipped:
                continue
            try:
                if datetime.fromisoformat(str(event.get("timestamp"))) < since:
                    continue
            except ValueError:
                continue
            match = self.connector.classify(event, view)
            if match and match[1] == "alert":
                found.append((event, match[0]))
        return found

    def protected_targets(self) -> dict[str, list[str]]:
        policy = self.connector.pinned_policy(self.connector.references())
        limits = policy.get("limits") if type(policy) is dict else None
        protected = (limits or {}).get("protected") if type(limits) is dict else None
        return {str(kind): [str(item) for item in values] for kind, values in (protected or {}).items()
                if type(values) is list}

    def expected_view(self, *, fresh: bool = False) -> dict[str, Any]:
        """The marks, newest first, and the baseline additions they suggest; worked out at most every few seconds."""
        cached = getattr(self, "_expected_view", None)
        if not fresh and cached is not None and time.monotonic() - cached[0] < VIEW_SECONDS:
            return cached[1]
        marks = self.store.marks() if self.store.available else None
        if marks is None:
            view: dict[str, Any] = {"available": False, "marks": [], "suggestions": [],
                                    "why": "The marks can't be read: the store is unavailable, or its chain is broken."}
        else:
            try:
                flagged = self.flagged_in_window()
            except (KeyError, TypeError, ValueError, AttributeError):
                flagged = []
            view = {"available": True, "marks": marks[:50], "why": None,
                    "suggestions": expected.suggestions(marks, flagged, protected=self.protected_targets(),
                                                        window_minutes=self.watch.settings.window_minutes)}
        self._expected_view = (time.monotonic(), view)
        return view

    async def expected_list(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        return JSONResponse(self.expected_view(fresh=True), headers=NO_STORE)

    async def expected_mark(self, request: Request) -> Any:
        """Mark one flag of the run's evidence as expected. It changes nothing else."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await self.read_body(request, 2048)
            if type(data) is not dict or set(data) - {"event_id", "reason"} or type(data.get("event_id")) is not str \
                    or not expected.EVENT_ID.fullmatch(data["event_id"]):
                raise ValueError("Send {\"event_id\": ..., \"reason\": ...}: a flagged event's ID and why it is normal.")
            reason = expected.clean_reason(data.get("reason"))
        except (ValueError, TypeError, UnicodeError) as error:
            return JSONResponse({"error": str(error)[:300] or "Invalid mark."}, status_code=400)
        found = next(((event, rule) for event, rule in self.flagged_in_window() if event.get("event_id") == data["event_id"]),
                     None)
        if found is None:
            return JSONResponse({"error": f"{data['event_id']} isn't a flag in the run's evidence within the analysis "
                                          "window: only one there can be marked."}, status_code=409)
        event, rule = found
        if any(item.get("event_id") == data["event_id"] and item.get("rule") == rule
               and item.get("fields") == expected.fields_of(event) for item in self.store.marks() or []):
            return JSONResponse({"error": f"{data['event_id']} is already marked expected: a flag counts once."},
                                status_code=409)
        incident = next((item["incident_id"] for item in self.incidents.list(50)
                         if data["event_id"] in ((item.get("refs") or {}).get("events") or [])), None)
        record = expected.mark(event, rule, reason=reason, source=self.source_of(request), incident_id=incident,
                               now=datetime.now(timezone.utc))
        if not self.store.save_mark(record):
            return JSONResponse({"error": "The mark couldn't be kept: the store is unavailable."}, status_code=503)
        self.count_trend(f"marked:{rule}")  # USE-6
        deps.RuntimeJournal().append("audit", {
            "audit_id": "AUD-" + secrets.token_hex(6).upper(), "created_at": record["created_at"],
            "event_type": "flag_marked_expected", "subject_id": record["mark_id"],
            "details": f"{record['event_id']} ({rule}) marked expected from the {record['source']}: {reason}"[:400]})
        self.watch.note("info", f"{record['event_id']} ({rule}) marked expected from the {record['source']}; it changes "
                                "nothing by itself")
        return JSONResponse({"mark": record, **self.expected_view(fresh=True),
                             "message": "Marked as expected. It changes nothing by itself: a suggested baseline addition "
                                        "counts only once a person reviews and pins it."}, headers=NO_STORE)
