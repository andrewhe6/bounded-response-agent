"""Disabling an instance in place, and what it leaves in effect (Q21, decision D40).

`POST /api/agent/pause` with `{"paused": true}` disables the instance; `{"paused": false}` enables it. A
disabled instance scans nothing, starts no analysis, Mapper run or follow-up, and its grant authority
refuses every grant at issue and at consume, as in Observe only; disabling clears its held grants,
and the card's proposal and the inbox expire with that reason. The store keeps the setting,
so an instance restarted while disabled starts disabled. Enabling lets the watch go on from its stored
cursor; its first scan says how many events the system's retention lost meanwhile, if any.

`GET /api/controls` lists the controls this instance applied that are still in effect, from its own
records of verified controls checked against the system's latest scan, each with its action ID and,
when the system says so, when it ends: the terminal offers the undo of each lasting one before it
disables or detaches the instance. It changes nothing.
"""

from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse
from webapp.state import Stage

PAUSED = "paused"  # the store's setting
PAUSE_REFUSAL = "This instance is disabled: no scan, analysis or control runs until you enable it."
NO_STORE = {"Cache-Control": "no-store"}


class Pause(Stage):
    def init_pause(self) -> None:
        self.paused = self.store.get_setting(PAUSED, False) is True
        if self.paused:
            self.watch.set_enabled(False)
            self.watch.status, self.watch.message = "paused", PAUSE_REFUSAL
            self.watch.note("agent", "started disabled: nothing is scanned, analyzed or sent until you enable it")

    def pause_view(self) -> dict[str, Any]:
        return {"paused": self.paused, "message": PAUSE_REFUSAL if self.paused else "The instance runs."}

    def set_paused(self, paused: bool, source: str = "dashboard") -> bool:
        """Disable or enable; False when the setting couldn't be kept (the store is unavailable)."""
        if paused == self.paused:
            return True
        kept = self.store.set_setting(PAUSED, paused)
        where = "" if source == "dashboard" else f" from the {source}"
        self.paused = paused
        if paused:
            self.watch.set_enabled(False)
            self.watch.status, self.watch.message = "paused", PAUSE_REFUSAL
            self.watch.paused_at = self.watch.clock()  # what follows is read once enabled, never skipped
            self.drop_follow_ups("the instance is disabled")  # Q27a
            waiting = self.pending_response()
            if waiting is not None and self.response_state.get("operator_choice") is None:
                self.note_request(waiting, "expired", reason="paused")
            withdrawn = self.revoke_authority("the instance is disabled")
            self.watch.note("agent", f"disabled{where}: nothing is scanned, analyzed or sent until you enable it"
                            + (f"; withdrawn: {', '.join(withdrawn)}" if withdrawn else ""))
            self.notify("disabled", f"The instance was disabled{where}: nothing is scanned, analyzed or sent until "
                        "a person enables it.")  # FINAL-03
        else:
            self.watch.set_enabled(True)
            self.watch.resume_note = True  # its first scan says what retention lost meanwhile
            self.watch.note("agent", f"enabled{where}: the watch goes on from where it left off")
        return bool(kept)

    async def pause_toggle(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await self.read_body(request, 64)
            if type(data) is not dict or set(data) != {"paused"} or type(data["paused"]) is not bool:
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Supply exactly {\"paused\": true|false}."}, status_code=400)
        async with self.review_lock:
            kept = self.set_paused(data["paused"], self.source_of(request))
        return JSONResponse({**self.pause_view(), "kept": kept}, status_code=200 if kept else 503, headers=NO_STORE)

    def controls_view(self) -> list[dict[str, Any]]:
        """The controls this instance applied that are still in effect, with their action IDs."""
        scan = self.watch.last_scan or {}
        live = self.connector.live_executions(scan, self.executions) if scan else list(self.executions)
        applied = {item.get("proposal_id"): item for item in self.store.requests(("applied",), limit=200)}
        controls = scan.get("controls")
        held: dict[Any, Any] = controls if type(controls) is dict else {}
        found = []
        for record in live:
            entry = self.connector.catalog.forward(record.get("action"))
            request = applied.get(record.get("proposal_id")) or {}
            # A targeted control's record names what it may take; its request names the target it took.
            aimed = request.get("target") or record.get("target")
            listed = held.get(record.get("action"))
            state: dict[str, Any] = listed if type(listed) is dict else {}
            target = next((item for item in state.get("targets") or [] if item.get("target") == aimed), state)
            found.append({"action_id": request.get("action_id"), "proposal_id": record.get("proposal_id"),
                          "action": record.get("action"), "target": aimed,
                          "label": self.connector.catalog.label(record.get("action")),
                          "temporary": bool(getattr(entry, "temporary", False)),
                          "expires_at": target.get("expires_at") if type(target) is dict else None})
        return found

    async def controls_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        return JSONResponse({"controls": self.controls_view(), **self.pause_view()}, headers=NO_STORE)
