"""Sign-in for a dashboard and the hub (TRUST-1, decision D77): one per process, on its own port.

With operators listed (`product/operators.py`), the page is served only once its viewer signs in: before that the
sign-in page takes its place, at the same address, with the same per-run token, CSP and Host and Origin checks.
`acting` says who a request acts for: a page's session, the terminal's own operator (the local API token is this
computer's user's), or the operator the hub names (only with the local API token), each with their role from the
list as it is now. A route that changes something names the role it needs, and the process refuses anyone with
less; the page only says so.
"""

from __future__ import annotations

import asyncio
import html
import json
from pathlib import Path

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from product import operators

STATIC = Path(__file__).resolve().parent / "static"
UNREADABLE = ("The list of operators (operators.json in the private folder) can't be read, so nobody is let in: "
              "fix it, or move it away to turn sign-in off.")
HEADERS = {"Cache-Control": "no-store"}


class SignIn:
    """One process's sign-in: the list, its sessions, its port's cookie, and the header its page's token goes in."""

    def __init__(self, port: int, token_header: str, roster: operators.Roster | None = None) -> None:
        self.port = port
        self.header = token_header
        self.roster = roster or operators.Roster()
        self.sessions = operators.Sessions(self.roster)

    def on(self) -> bool:
        """Whether sign-in is on; a list that can't be read raises ValueError (nobody is let in)."""
        return self.roster.on()

    def session(self, request: Request) -> operators.Operator | None:
        return self.sessions.operator(request.cookies.get(operators.cookie_name(self.port)))

    def page(self, token: str, title: str, headers: dict[str, str]) -> HTMLResponse:
        text = (STATIC / "signin.html").read_text(encoding="utf-8")
        for key, value in (("__TOKEN__", token), ("__HEADER__", self.header), ("__TITLE__", title)):
            text = text.replace(key, html.escape(value, quote=True))
        return HTMLResponse(text, headers=headers)

    @staticmethod
    def meta(operator: operators.Operator | None) -> str:
        """The page's operator line: the name and role, or nothing with sign-in off."""
        return html.escape(operator.label(), quote=True) if operator else ""

    def acting(self, request: Request, role: str) -> operators.Operator | None | Response:
        """Who this request acts for, or the refusal: None with sign-in off. The caller checked the token already."""
        source = request.headers.get("x-bounded-source")
        try:
            if not self.on():
                return None
            if source == "terminal":
                found, why = self.roster.local(), "The list of operators names no one for this computer: " \
                                                  "bounded-agent operator local <name>."
            elif source == "hub":
                name = request.headers.get("x-bounded-operator", "")
                found, why = (self.roster.get(name) if name else None), "The hub named no listed operator: sign in on the hub."
            else:
                found, why = self.session(request), "Sign in again: your session ended."
        except ValueError:
            return JSONResponse({"error": UNREADABLE}, status_code=503, headers=HEADERS)
        if found is None:
            return JSONResponse({"error": why, "signin": source not in ("terminal", "hub")}, status_code=401,
                                headers=HEADERS)
        if not found.may(role):
            return JSONResponse({"error": f"That needs the {role} role, and {found.label()} doesn't have it.",
                                 "role": found.role}, status_code=403, headers=HEADERS)
        return found

    async def sign_in(self, request: Request) -> Response:
        """POST /api/sign-in {name, password}: a session cookie, or why not. The caller checked the page's token."""
        try:
            if not self.on():
                return JSONResponse({"error": "No operators are listed, so sign-in is off."}, status_code=409,
                                    headers=HEADERS)
        except ValueError:
            return JSONResponse({"error": UNREADABLE}, status_code=503, headers=HEADERS)
        raw = b""
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > 1024:
                return JSONResponse({"error": "Request too large."}, status_code=413, headers=HEADERS)
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if (type(data) is not dict or set(data) != {"name", "password"}
                or any(type(data[key]) is not str for key in data)):
            return JSONResponse({"error": "Give a name and a password."}, status_code=400, headers=HEADERS)
        # scrypt takes a moment on purpose: off the event loop
        token, operator, waiting = await asyncio.to_thread(self.sessions.sign_in, data["name"].strip().lower(),
                                                           data["password"])
        if waiting:
            return JSONResponse({"error": f"Too many failed sign-ins: try again in {waiting} seconds."},
                                status_code=429, headers={**HEADERS, "Retry-After": str(waiting)})
        if token is None or operator is None:
            return JSONResponse({"error": "That name and password don't match a listed operator."}, status_code=401,
                                headers=HEADERS)
        return JSONResponse({"operator": operator.name, "role": operator.role}, status_code=200,
                            headers={**HEADERS, "Set-Cookie": operators.cookie(self.port, token)})

    def sign_out(self, request: Request) -> Response:
        self.sessions.sign_out(request.cookies.get(operators.cookie_name(self.port)))
        return JSONResponse({"signed_out": True}, headers={**HEADERS, "Set-Cookie": operators.cleared(self.port)})

    def me(self, request: Request) -> Response:
        try:
            on = self.on()
            found = self.session(request) if on else None
        except ValueError:
            return JSONResponse({"error": UNREADABLE}, status_code=503, headers=HEADERS)
        return JSONResponse({"signin": on, "operator": found.name if found else None,
                             "role": found.role if found else None}, headers=HEADERS)
