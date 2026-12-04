"""Approval requests and the control desk: how a proposal reaches the operator, and how an approved
control reaches trusted code. Neither ever creates, holds or returns a grant.

`approvals` keeps the server's one current proposal and its approval state; an analysis that runs beside the
page's (SPEED-4) keeps its own, which `OWN` names for the code it runs, so neither replaces the other's. Trusted server code
offers each new proposal, with the journal its audit entries go to, and resolves it on the
operator's choice; the connector's `request_operator_approval` MCP tool (C6a) can only move an
offered proposal to `pending`, once.

`desk` is where a connector's grant-bound control tools (C7b) hand a call to trusted server code.
The server binds its handlers when it starts; each checks the grant and the proposal it holds and
runs the connector's executor. An unbound desk denies everything.
"""

from __future__ import annotations

import secrets
from contextvars import ContextVar
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Awaitable, Callable, cast

from product.timeutil import timestamp

STATUSES = ("pending", "approved", "rejected", "expired", "not_found")


def denied(message: str = "No matching unspent approval exists; nothing changed.") -> dict[str, Any]:
    return {"status": "denied", "message": message, "reason": "denied_grant",
            "control_took_effect": None, "mission_requirements_met": None}


class ControlDesk:
    """Where the control tools hand a call to trusted server code."""

    def __init__(self) -> None:
        self.execute: Callable[..., Awaitable[dict[str, Any]]] | None = None
        self.rollback: Callable[..., Awaitable[dict[str, Any]]] | None = None
        self.repair: Callable[..., Awaitable[dict[str, Any]]] | None = None

    def bind(self, *, execute, rollback, repair=None) -> None:
        self.execute, self.rollback, self.repair = execute, rollback, repair


desk = ControlDesk()


class ApprovalRequests:
    """The approval state of the server's one current proposal."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._current: dict[str, Any] | None = None
        self._journal: Any = None

    def offer(self, proposal: dict[str, Any], journal: Any) -> None:
        with self._lock:
            self._journal = journal
            self._current = {"proposal_id": proposal["proposal_id"], "action": proposal["action"],
                             "target": proposal["target"], "expires_at": proposal["expires_at"],
                             "mode": proposal.get("mode") or "agent", "status": None}

    def clear(self) -> None:
        with self._lock:
            self._current = None

    def take(self) -> dict[str, Any] | None:
        """The current request, removed: a proposal parked in the inbox (Q12) takes it along."""
        with self._lock:
            current, self._current = self._current, None
            return current

    def restore(self, current: dict[str, Any] | None) -> None:
        """A parked proposal back in the slot brings its request back."""
        with self._lock:
            self._current = current

    def withdraw(self, reason: str) -> bool:
        """Expire the current request at once, saying why (N6: pending authority revoked). True if
        a request that could still be approved was withdrawn."""
        with self._lock:
            current = self._current
            if current is None or current["status"] not in (None, "pending"):
                return False
            current["status"], current["reason"] = "expired", reason[:200]
            return True

    def resolve(self, proposal_id: str, choice: str) -> None:
        with self._lock:
            if self._current and self._current["proposal_id"] == proposal_id:
                self._current["status"] = {"approve": "approved", "policy": "authorized_by_policy"}.get(
                    choice, "rejected")

    def _view(self, current: dict[str, Any] | None, proposal_id: str) -> dict[str, Any]:
        if current is None or current["proposal_id"] != proposal_id:
            return {"status": "not_found", "proposal_id": proposal_id,
                    "limitations": ["No current proposal has this ID."]}
        status = current["status"] or "pending"
        if status == "pending" and datetime.now(timezone.utc) >= timestamp(current["expires_at"]):
            status = "expired"
        return {"status": status, "proposal_id": proposal_id, "action": current["action"],
                "target": current["target"], "expires_at": current["expires_at"],
                "limitations": [*([f"Withdrawn: {current['reason']}."] if current.get("reason") else []),
                                "An approval request grants nothing. Only an operator's exact approval, or the "
                                "automatic checks for an eligible action, lets trusted code issue a one-use "
                                "grant."]}

    def status(self, proposal_id: str) -> dict[str, Any]:
        with self._lock:
            return self._view(self._current, proposal_id)

    def request(self, proposal_id: str) -> dict[str, Any]:
        """Record a pending request for the current proposal: once, with one audit entry."""
        with self._lock:
            current = self._current
            view = self._view(current, proposal_id)
            if current is None or view["status"] != "pending" or current["status"] == "pending":
                return view
            try:
                self._journal.append("audit", {
                    "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "event_type": f"{current['mode']}_approval_requested", "subject_id": proposal_id,
                    "details": f"{current['action']} target={current['target'] or 'none'} "
                               f"expires={current['expires_at']}"})
            except (OSError, ValueError, AttributeError):
                return {"status": "unavailable", "proposal_id": proposal_id,
                        "limitations": ["The approval request could not be recorded."]}
            current["status"] = "pending"
            return view


# SPEED-4: the approval requests of the analysis beside the page's that this code runs for; None for the server's.
OWN: ContextVar[ApprovalRequests | None] = ContextVar("own_approval_requests", default=None)


class _Current:
    """The server's approval requests, or, in an analysis beside the page's, that analysis's own."""

    def __init__(self) -> None:
        self.server = ApprovalRequests()

    def __getattr__(self, name: str) -> Any:
        return getattr(OWN.get() or self.server, name)


approvals = cast(ApprovalRequests, _Current())
