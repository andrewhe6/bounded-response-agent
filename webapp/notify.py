"""Notifications from one instance (FINAL-03, D60): what happened, told to a person who isn't watching.

The instance's notifier (product/notify.py) is built from its system's `[notify]` table when it starts. Each stage
that a person should hear of calls `notify` with Bounded Response's own words: a request that waits (an action's, an
undo's or a repair's), an automatic action that ran, a control or an undo that failed its verification, an escalation,
the instance disabled, and, on its way out, stopped. A broken record chain is noticed by the watch's own check of the
records (`check_records`), with or without a dashboard open. Nothing here answers, holds a grant or carries evidence:
a notification names an action by its catalog label and Bounded Response's identifiers only.

`GET /api/notify` shows the channels (their kind and host, what was sent, what failed); `POST /api/notify/test` sends
one test notification through each and answers with each channel's real outcome (`bounded-agent notify test`).
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from product import notify as notifications
from webapp import deps
from webapp.state import Stage

NO_STORE = {"Cache-Control": "no-store"}
RECORDS_EVERY = 300.0  # seconds between the watch's checks of the records' chains


class Notify(Stage):
    def init_notify(self) -> None:
        try:
            settings = deps.load_notify_settings()
        except ValueError:  # the connector's settings refused the same file first; this keeps the instance up
            settings = notifications.NotifySettings()
        self.notifier = deps.notifier(settings, self.system_name(), f"http://127.0.0.1:{self.port}/")
        self.notifier.start()
        self.records_checked_at: float | None = None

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
