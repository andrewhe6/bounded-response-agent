"""Warehouse approval and control tools on the MCP server. None is offered to Monitor or Decision.

`request_operator_approval` (C6a) records that the server's current warehouse proposal awaits an
operator, with one audit entry. It never creates, holds or returns a grant: only the dashboard's
Approve, handled by trusted server code, can lead to one.

The control tools (C7b) are the description's firewall, identity, endpoint-isolation, backup and
rollback capabilities. Each takes a one-use grant ID, a proposal ID and the exact target, and runs
the one matching deterministic Executor path. Only trusted server code calls them, through the
in-process MCP client, with the grant it holds; without the matching unspent grant a call is
`denied` and changes nothing.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from threading import Lock
from typing import Annotated, Any, Awaitable, Callable, Literal

from mcp.types import ToolAnnotations
from pydantic import Field

from integrations.warehouse import actions
from product.runtime_store import RuntimeJournal
from integrations.warehouse.adapter import timestamp

# Records a request; changes no control. Never offered to a model.
RECORDS = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True,
                          open_world_hint=False)
# Changes one synthetic lab control after an exact approval. Never offered to a model.
CONTROL = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False,
                          open_world_hint=False)
ProposalId = Annotated[str, Field(min_length=5, max_length=48, pattern=r"^DEC-[A-Z0-9-]+$")]
RollbackId = Annotated[str, Field(min_length=5, max_length=48, pattern=r"^RBK-[A-Z0-9-]+$")]
RepairId = Annotated[str, Field(min_length=5, max_length=48, pattern=r"^RPR-[A-Z0-9-]+$")]
GrantId = Annotated[str, Field(min_length=32, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]
Target = Annotated[str, Field(min_length=1, max_length=100)]
STATUSES = ("pending", "approved", "rejected", "expired", "not_found")

# Each executable forward action and the control tool that runs it, with the tool's fixed arguments.
CONTROL_TOOLS = {
    "block_one_destination": ("block_network_flow", {"scope": "destination"}),
    "restrict_network_flow": ("block_network_flow", {"scope": "flow"}),
    "disable_account": ("disable_account", {}),
    "isolate_workstation": ("isolate_endpoint", {}),
    "activate_backup": ("activate_backup_system", {}),
}
TOOL_NAMES = frozenset({name for name, _ in CONTROL_TOOLS.values()} | {"rollback_action", "restart_service"})


def denied(message: str = "No matching unspent approval exists; nothing changed.") -> dict[str, Any]:
    return {"status": "denied", "message": message, "reason": "denied_grant",
            "control_took_effect": None, "mission_requirements_met": None}


class ControlDesk:
    """Where the control tools hand a call to trusted server code.

    The server binds two handlers when it starts. Each checks the grant and the proposal it holds
    and runs the Executor; an unbound desk denies everything.
    """

    def __init__(self) -> None:
        self.execute: Callable[..., Awaitable[dict[str, Any]]] | None = None
        self.rollback: Callable[..., Awaitable[dict[str, Any]]] | None = None
        self.repair: Callable[..., Awaitable[dict[str, Any]]] | None = None

    def bind(self, *, execute, rollback, repair=None) -> None:
        self.execute, self.rollback, self.repair = execute, rollback, repair


desk = ControlDesk()


def tool_call(action: str, grant_id: str, proposal_id: str, target: str) -> tuple[str, dict[str, Any]]:
    """The control tool and arguments that run this approved forward action."""
    name, fixed = CONTROL_TOOLS[action]
    return name, {"grant_id": grant_id, "proposal_id": proposal_id, "target": target, **fixed}


async def _run_forward(action: str, grant_id: str, proposal_id: str, target: str) -> dict[str, Any]:
    entry = actions.forward(action)
    if desk.execute is None or entry is None or not entry.executable or target != entry.target:
        return denied()
    try:
        return await desk.execute(grant_id, proposal_id, action, target)
    except Exception:
        # Never relay transport or evidence error text.
        return {"status": "failed", "message": "Warehouse outcome unknown; inspect the lab.",
                "reason": "inconclusive_execution_error", "control_took_effect": None,
                "mission_requirements_met": None}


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
                self._current["status"] = {"approve": "approved", "policy": "authorized_by_policy"}.get(
                    choice, "rejected")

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
                                "dashboard, or bounded autonomy's deterministic checks for an eligible action, "
                                "lets trusted code issue a one-use grant."]}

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

    @mcp.tool(annotations=CONTROL)
    async def block_network_flow(grant_id: GrantId, proposal_id: ProposalId,
                                 scope: Literal["destination", "flow"], target: Target) -> dict[str, Any]:
        """Firewall control: block the archive destination, or restrict only the helper's flow to it."""
        action = "block_one_destination" if scope == "destination" else "restrict_network_flow"
        return await _run_forward(action, grant_id, proposal_id, target)

    @mcp.tool(annotations=CONTROL)
    async def disable_account(grant_id: GrantId, proposal_id: ProposalId, target: Target) -> dict[str, Any]:
        """Identity control: disable the suspected service account."""
        return await _run_forward("disable_account", grant_id, proposal_id, target)

    @mcp.tool(annotations=CONTROL)
    async def isolate_endpoint(grant_id: GrantId, proposal_id: ProposalId, target: Target) -> dict[str, Any]:
        """Endpoint isolation: disconnect the workstation (only once order intake is on the backup)."""
        return await _run_forward("isolate_workstation", grant_id, proposal_id, target)

    @mcp.tool(annotations=CONTROL)
    async def activate_backup_system(grant_id: GrantId, proposal_id: ProposalId, target: Target) -> dict[str, Any]:
        """Backup transition: move order intake to the backup station."""
        return await _run_forward("activate_backup", grant_id, proposal_id, target)

    @mcp.tool(annotations=CONTROL)
    async def restart_service(grant_id: GrantId, proposal_id: RepairId, target: Target) -> dict[str, Any]:
        """Repair: restart the failed order service (lab contract 2.2). Refused while it runs."""
        if desk.repair is None:
            return denied()
        try:
            return await desk.repair(grant_id, proposal_id, target)
        except Exception:
            return {"status": "failed", "message": "Repair outcome unknown; inspect the lab.",
                    "reason": "inconclusive_execution_error", "path_restored": None,
                    "mission_requirements_met": None}

    @mcp.tool(annotations=CONTROL)
    async def rollback_action(grant_id: GrantId, proposal_id: RollbackId, target: Target) -> dict[str, Any]:
        """Rollback: apply the registered reversal of a verified control in effect."""
        if desk.rollback is None:
            return denied()
        try:
            return await desk.rollback(grant_id, proposal_id, target)
        except Exception:
            return {"status": "failed", "message": "Rollback outcome unknown; inspect the lab.",
                    "reason": "inconclusive_execution_error", "path_restored": None,
                    "mission_requirements_met": None}
