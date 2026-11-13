"""Warehouse approval and control tools on the MCP server. None is offered to Monitor or Decision.

`request_operator_approval` (C6a) records that the server's current warehouse proposal awaits an
operator, with one audit entry. It never creates, holds or returns a grant: only the dashboard's
Approve, handled by trusted server code, can lead to one.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from threading import Lock
from typing import Annotated, Any

from mcp.types import ToolAnnotations
from pydantic import Field

from runtime_store import RuntimeJournal
from warehouse_adapter import timestamp

# Records a request; changes no control. Never offered to a model.
RECORDS = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True,
                          open_world_hint=False)
ProposalId = Annotated[str, Field(min_length=5, max_length=48, pattern=r"^DEC-[A-Z0-9-]+$")]
STATUSES = ("pending", "approved", "rejected", "expired", "not_found")


class ApprovalRequests:
    """The approval state of the server's one current warehouse proposal.

    Trusted server code offers each new proposal, with the journal its audit entries go to, and
    resolves it on the operator's choice. The MCP tool can only move an offered proposal to
    `pending`, once.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._current: dict[str, Any] | None = None
        self._journal: RuntimeJournal | None = None

    def offer(self, proposal: dict[str, Any], journal: RuntimeJournal) -> None:
        with self._lock:
            self._journal = journal
            self._current = {"proposal_id": proposal["proposal_id"], "action": proposal["action"],
                             "target": proposal["target"], "expires_at": proposal["expires_at"],
                             "status": None}

    def clear(self) -> None:
        with self._lock:
            self._current = None

    def resolve(self, proposal_id: str, choice: str) -> None:
        with self._lock:
            if self._current and self._current["proposal_id"] == proposal_id:
                self._current["status"] = "approved" if choice == "approve" else "rejected"

    def _view(self, current: dict[str, Any] | None, proposal_id: str) -> dict[str, Any]:
        if current is None or current["proposal_id"] != proposal_id:
            return {"status": "not_found", "proposal_id": proposal_id,
                    "limitations": ["No current warehouse proposal has this ID."]}
        status = current["status"] or "pending"
        if status == "pending" and datetime.now(timezone.utc) >= timestamp(current["expires_at"]):
            status = "expired"
        return {"status": status, "proposal_id": proposal_id, "action": current["action"],
                "target": current["target"], "expires_at": current["expires_at"],
                "limitations": ["An approval request grants nothing. Only an operator's exact approval in the "
                                "dashboard lets trusted code issue a one-use grant."]}

    def status(self, proposal_id: str) -> dict[str, Any]:
        with self._lock:
            return self._view(self._current, proposal_id)

    def request(self, proposal_id: str) -> dict[str, Any]:
        """Record a pending request for the current proposal: once, with one audit entry."""
        with self._lock:
            current = self._current
            view = self._view(current, proposal_id)
            if view["status"] != "pending" or current["status"] == "pending":
                return view
            try:
                self._journal.append("audit", {
                    "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "event_type": "warehouse_approval_requested", "subject_id": proposal_id,
                    "details": f"{current['action']} target={current['target'] or 'none'} "
                               f"expires={current['expires_at']}"})
            except (OSError, ValueError, AttributeError):
                return {"status": "unavailable", "proposal_id": proposal_id,
                        "limitations": ["The approval request could not be recorded."]}
            current["status"] = "pending"
            return view


approvals = ApprovalRequests()


def register_tools(mcp: Any) -> None:
    @mcp.tool(annotations=RECORDS)
    def request_operator_approval(proposal_id: ProposalId) -> dict[str, Any]:
        """Ask the operator to review the current warehouse proposal. This never grants anything."""
        return approvals.request(proposal_id)
