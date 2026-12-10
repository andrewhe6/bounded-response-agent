"""Notifications from one instance (FINAL-03, D60): what happened, told to a person who isn't watching.

The instance's notifier (product/notify.py) is built from its system's `[notify]` table when it starts. Each stage
that a person should hear of calls `notify` with Bounded Response's own words: a request that waits (an action's, an
undo's or a repair's), an automatic action that ran, a control or an undo that failed its verification, an escalation,
the instance disabled, and, on its way out, stopped. A broken record chain is noticed by the watch's own check of the
records (`check_records`), with or without a dashboard open. Nothing here answers, holds a grant or carries evidence:
a notification names an action by its catalog label and Bounded Response's identifiers only.

`GET /api/notify` shows the channels (their kind and host, what was sent, what failed, each report's last); `POST
/api/notify/test` sends one test notification through each and answers with each channel's real outcome
(`bounded-agent notify <system> test`); `POST /api/notify/report` sends one report by hand, marked as a test, and leaves
the schedule as it was (`bounded-agent notify <system> report <kind>`).

The email channel's reports (`reports` in `[notify.email]`) go on a schedule this instance keeps in its store
(`notify_reports`): for each kind, the day after the last period it settled, and the tries of the one due. Before a
scan, at most every five minutes and only while this instance writes, a period that ended is built from the day's
counts, sent on a thread, and settled: sent, or given up after three tries, which the view says. A kind the settings
start to list begins with the period after the current one; a kind they no longer list is forgotten. After a time with
no instance running, only the latest period that ended is sent.
"""

from __future__ import annotations

import asyncio
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from product import notify as notifications
from webapp import deps
from webapp.state import Stage

NO_STORE = {"Cache-Control": "no-store"}
RECORDS_EVERY = 300.0  # seconds between the watch's checks of the records' chains
REPORTS_EVERY = 300.0  # seconds between the schedule's looks: a report goes within minutes of its period's end
REPORTS_KEY = "notify_reports"


class Notify(Stage):
    def init_notify(self) -> None:
        try:
            settings = deps.load_notify_settings()
        except ValueError:  # the connector's settings refused the same file first; this keeps the instance up
            settings = notifications.NotifySettings()
        self.notifier = deps.notifier(settings, self.system_name(), f"http://127.0.0.1:{self.port}/")
        self.notifier.start()
        self.records_checked_at: float | None = None
        self.reports_checked_at: float | None = None
        self.report_task: asyncio.Task[None] | None = None
        self.reports_settled: dict[str, str] = {}  # this run's settled periods, should the store refuse to keep one

    def notify(self, kind: str, words: str, *, incident_id: Any = None, key: Any = None) -> None:
        """Tell the channels; never stops the step that notifies."""
        try:
            self.notifier.notify(kind, words, incident_id=incident_id, key=key)
        except Exception:
            pass

    def action_words(self, action: Any) -> str:
        """An action as a notification names it: the catalog's label, never a target."""
        name = notifications.name(action)
        return notifications.plain(self.connector.catalog.label(name), 80) if name else "an action"

    def notify_request(self, proposal: dict[str, Any]) -> None:
        """A request waits for a person (its gate said approval, or it waits in the inbox): said once per request."""
        action_id = notifications.ident(proposal.get("action_id"))
        self.notify("request_waiting", f"{self.action_words(proposal.get('action'))} waits for a person's approval"
                    + (f" ({action_id})" if action_id else "") + ".",
                    incident_id=proposal.get("incident_id"), key=action_id or proposal.get("proposal_id"))

    def notify_undo(self, undo: dict[str, Any]) -> None:
        identifier = notifications.ident(undo.get("rollback_id"))
        what = ("A repair" if undo.get("kind") == "repair"
                else f"The undo of {self.action_words(undo.get('reverses'))}")
        self.notify("request_waiting", f"{what} waits for a person's approval"
                    + (f" ({identifier})" if identifier else "") + ".",
                    incident_id=undo.get("incident_id"), key=identifier)

    def notify_execution(self, proposal: dict[str, Any], status: str, automatic: bool) -> None:
        """An automatic action ran (whatever came of it), or a control failed its verification."""
        what, action_id = self.action_words(proposal.get("action")), notifications.ident(proposal.get("action_id"))
        named = f"{what}" + (f" ({action_id})" if action_id else "")
        outcome = {"verified": "verified", "rolled_back": "rolled back: it failed its verification",
                   "denied": "refused before anything was sent"}.get(status, "failed its verification")
        if automatic:
            self.notify("automatic_action", f"{named} ran automatically, within the pinned policy's limits: {outcome}.",
                        incident_id=proposal.get("incident_id"))
        if status not in {"verified", "denied"}:
            self.notify("verification_failed", f"{named}: {outcome}. See the incident on the dashboard.",
                        incident_id=proposal.get("incident_id"))

    def notify_restore(self, kind: str, undo: dict[str, Any], status: str) -> None:
        if status in {"restored", "path_restored_mission_not_restored", "denied"}:
            return
        identifier = notifications.ident(undo.get("rollback_id"))
        what = "A repair" if kind == "repair" else f"The undo of {self.action_words(undo.get('reverses'))}"
        self.notify("verification_failed", f"{what}" + (f" ({identifier})" if identifier else "")
                    + " failed its verification. See the incident on the dashboard.",
                    incident_id=undo.get("incident_id"))

    def check_records(self, *, now: float | None = None) -> None:
        """The watch's check of the journals' and the decision history's chains, at most every five minutes, with or
        without a dashboard open: a break is said once until it changes."""
        now = time.monotonic() if now is None else now
        if not self.notifier.on() or (self.records_checked_at is not None
                                      and now - self.records_checked_at < RECORDS_EVERY):
            return
        self.records_checked_at = now
        try:
            broken = list(self.records_view().get("broken") or [])
        except Exception:
            return
        if broken:
            names = sorted(item.split(" (")[0] for item in broken)
            self.notify("chain_broken", "The chain of " + ", ".join(names) + " is broken: something was edited "
                        "outside Bounded Response. Every action waits for a person until you look "
                        "(bounded-agent check).", key="|".join(names))

    # ----- the email channel's reports -----

    def report_due(self, *, now: float | None = None, today: date | None = None) -> None:
        """Before a scan, at most every five minutes, while this instance writes: send the reports whose period ended,
        one round at a time. A report never stops a scan."""
        try:
            now = time.monotonic() if now is None else now
            if ((self.reports_checked_at is not None and now - self.reports_checked_at < REPORTS_EVERY)
                    or (self.report_task is not None and not self.report_task.done())):
                return
            self.reports_checked_at = now
            if not self.store.available or not self.lease.hold():
                return
            due = self.reports_schedule(today or datetime.now(timezone.utc).date())
            if due:
                self.report_task = asyncio.get_running_loop().create_task(self.report_round(due))
        except Exception:  # noqa: BLE001 - a report never stops a scan
            pass

    def reports_kept(self) -> tuple[dict[str, str], dict[str, int]]:
        """The schedule the store keeps: each kind's cursor (the day after its last settled period) and its tries."""
        kept = self.store.get_setting(REPORTS_KEY, {})
        kept = kept if type(kept) is dict else {}
        cursors = {kind: day for kind, day in (kept.get("cursor") or {}).items()
                   if kind in notifications.REPORTS and type(day) is str}
        for kind, day in self.reports_settled.items():
            cursors[kind] = max(cursors.get(kind, day), day)
        tries = {kind: count for kind, count in (kept.get("tries") or {}).items() if type(count) is int}
        return cursors, tries

    def reports_schedule(self, today: date) -> list[tuple[str, date, date]]:
        """Enrol each kind the settings list (its first report is of the period after the current one), forget each
        they don't, and name the periods that are due: for each kind, only its latest that ended."""
        kinds = self.notifier.report_kinds()
        cursors, tries = self.reports_kept()
        cursors = {kind: day for kind, day in cursors.items() if kind in kinds}
        tries = {kind: count for kind, count in tries.items() if kind in cursors}
        due = []
        for kind in kinds:
            start, end = notifications.period(kind, today)
            if kind not in cursors:
                cursors[kind] = end.isoformat()
            elif cursors[kind] < end.isoformat():
                due.append((kind, start, end))
        kept = {"cursor": cursors, "tries": tries}
        if kept != self.store.get_setting(REPORTS_KEY, {}):
            self.store.set_setting(REPORTS_KEY, kept)
        return due

    async def report_round(self, due: list[tuple[str, date, date]]) -> None:
        """Build each due report on the loop, from the day's counts; send it on a thread; settle it on the loop."""
        for kind, start, end in due:
            daily = self.store.daily(start.isoformat())
            if daily is None:
                continue  # the counts can't be read now: the next look tries again
            subject, body = notifications.report_text(self.system_name(), self.notifier.link, kind, daily, start, end)
            status, _said = await asyncio.to_thread(self.notifier.send_report, kind, subject, body,
                                                    notifications.report_span(start, end))
            if status != "held":  # a report the hour held waits for the next look, with no try spent
                self.report_settle(kind, end, sent=status == "sent")

    def report_settle(self, kind: str, end: date, *, sent: bool) -> None:
        """A report went, or failed: once it went or failed three times, its period is settled."""
        cursors, tries = self.reports_kept()
        if sent or tries.get(kind, 0) + 1 >= notifications.MAX_TRIES:
            cursors[kind] = end.isoformat()
            tries.pop(kind, None)
            self.reports_settled[kind] = end.isoformat()
        else:
            tries[kind] = tries.get(kind, 0) + 1
        self.store.set_setting(REPORTS_KEY, {"cursor": cursors, "tries": tries})

    async def notify_report(self, request: Request) -> Any:
        """One report by hand, marked as a test: the latest period of its kind that ended, or with `current` today so
        far. The schedule is unchanged."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await self.read_body(request, 256)
            if (type(data) is not dict or set(data) - {"kind", "current"} or data.get("kind") not in notifications.REPORTS
                    or type(data.get("current", False)) is not bool or (data.get("current") and data["kind"] != "daily")):
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Name a report: daily, weekly or monthly; current is for a daily one only."},
                                status_code=400)
        if "email" not in self.notifier.channels:
            return JSONResponse({"error": "No email channel is set up: see the [notify] table."}, status_code=409)
        moment = datetime.now(timezone.utc)
        today = moment.date()
        start, end = ((today, today + timedelta(days=1)) if data.get("current")
                      else notifications.period(data["kind"], today))
        daily = self.store.daily(start.isoformat()) if self.store.available else None
        if daily is None:
            return JSONResponse({"error": "The day's counts can't be read: nothing was sent."}, status_code=503)
        subject, body = notifications.report_text(self.system_name(), self.notifier.link, data["kind"], daily, start,
                                                  end, test=True, snapshot=moment if data.get("current") else None)
        status, said = await asyncio.to_thread(self.notifier.send_report, data["kind"], subject, body,
                                               notifications.report_span(start, end), test=True)
        code = 200 if status == "sent" else 429 if status == "held" else 502
        return JSONResponse({"sent": status == "sent", "message": said, **({"error": said} if code != 200 else {})},
                            status_code=code, headers=NO_STORE)

    def end_notify(self) -> None:
        """The instance stops: say so, and send what is kept now."""
        notifier = getattr(self, "notifier", None)
        if notifier is None:
            return
        self.notify("stopped", "The instance stopped: nothing is watched or analyzed until it starts again.")
        try:
            notifier.stop()
        except Exception:
            pass

    async def notify_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        return JSONResponse(self.notifier.view(), headers=NO_STORE)

    async def notify_test(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await self.read_body(request, 64)
            if data not in ({}, None):
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Supply an empty body: {}."}, status_code=400)
        result = await asyncio.to_thread(self.notifier.test)
        status = 200 if result["sent"] else (409 if not self.notifier.on() else 502)
        reply = {**result, **self.notifier.view(), **({"error": result["message"]} if status != 200 else {})}
        return JSONResponse(reply, status_code=status, headers=NO_STORE)
