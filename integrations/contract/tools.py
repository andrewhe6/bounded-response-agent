"""The contract connector's MCP tools (O5c): read-only, each bound to one server-held capture.

A capture ID (`CTC-` and 16 hexadecimal digits) names one `ContractEvidence` that trusted server
code took. Every read tool answers only for it and says `stale_evidence` once the system or the
reviewed reference moved on. `ContractMcpClient` is Investigation's and Response's view: the role's
usual tool names, sent to these tools with the capture ID added. No tool here holds a control
client, a token or a grant.
"""

from __future__ import annotations

import secrets
from collections import OrderedDict
from types import SimpleNamespace
from typing import Annotated, Any

from mcp.types import ToolAnnotations
from pydantic import Field

from product.runtime_store import RuntimeJournal

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
CaptureId = Annotated[str, Field(pattern=r"^CTC-[A-F0-9]{16}$")]
Minutes = Annotated[int, Field(strict=True, ge=1, le=60)]
Limit = Annotated[int, Field(strict=True, ge=1, le=100)]
AuditLimit = Annotated[int, Field(strict=True, ge=1, le=50)]
ReferenceId = Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[A-Z0-9-]+$")]
ActionName = Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[a-z_]+$")]
MAX_CAPTURES = 8
REPORTS_SCANNED = 100
NOT_FOUND = {"status": "not_found", "limitations": ["Unknown or expired capture. Analyze again."]}

# The Investigation and Response tool names, and the MCP tool that answers each for a capture.
TOOL_MAP = {
    "get_it_environment": "get_system_environment",
    "get_it_recent_events": "get_system_events",
    "get_reference_catalog": "get_system_reference_catalog",
    "get_reference_asset": "get_system_reference_asset",
    "get_reference_baseline": "get_system_reference_baseline",
    "get_behavior_guide": "get_system_behavior_guide",
    "get_response_policy": "get_response_policy",
    "analyze_mission_impact": "analyze_mission_impact",
    "simulate_response": "simulate_response",
}


def journal() -> RuntimeJournal:
    return RuntimeJournal()


class CaptureRegistry:
    """The server's recent captures. Only trusted code registers one."""

    def __init__(self, limit: int = MAX_CAPTURES) -> None:
        self._limit = limit
        self._captures: OrderedDict[str, Any] = OrderedDict()

    def register(self, evidence: Any) -> str:
        if getattr(evidence, "mode", None) != "contract":
            raise ValueError("Only a contract capture can be registered.")
        for known, existing in self._captures.items():
            if existing is evidence:
                self._captures.move_to_end(known)
                return known
        capture_id = "CTC-" + secrets.token_hex(8).upper()
        self._captures[capture_id] = evidence
        while len(self._captures) > self._limit:
            self._captures.popitem(last=False)
        return capture_id

    def get(self, capture_id: Any) -> Any | None:
        return self._captures.get(capture_id) if type(capture_id) is str else None


captures = CaptureRegistry()


async def _read(registry: CaptureRegistry, capture_id: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
    evidence = registry.get(capture_id)
    if evidence is None:
        return dict(NOT_FOUND)
    try:
        return (await evidence.call_tool(name, args)).structured_content
    except (ValueError, OSError, KeyError, TypeError) as error:
        reason = str(error) if isinstance(error, ValueError) else "The system's evidence is unavailable."
        return {"status": "invalid_request" if isinstance(error, ValueError) else "unavailable",
                "limitations": [reason[:240]]}


def register_tools(mcp: Any, connector: Any, registry: CaptureRegistry = captures) -> None:
    """Add the capture-bound read tools and the reviewed policy tool. All are read-only."""
    title = connector.title

    @mcp.tool(annotations=READ_ONLY)
    def get_response_policy(policy_id: ReferenceId, capture_id: Annotated[str, Field(
            pattern=r"^(CTC-[A-F0-9]{16})?$")] = "") -> dict[str, Any]:
        """Read planning guidance; this grants no approval or authority. With a capture ID, that
        capture's reviewed policy; without one, the reviewed policy on disk."""
        if capture_id:
            evidence = registry.get(capture_id)
            return dict(NOT_FOUND) if evidence is None else evidence.references.lookup("response_policies", policy_id)
        return connector.references().lookup("response_policies", policy_id)

    @mcp.tool(annotations=READ_ONLY)
    async def get_system_capture(capture_id: CaptureId) -> dict[str, Any]:
        """Describe one capture: its run, fixed window, sequence and digest."""
        evidence = registry.get(capture_id)
        if evidence is None:
            return dict(NOT_FOUND)
        try:
            current = await evidence.is_current()
        except (ValueError, OSError, KeyError, TypeError):
            current = False
        return {"status": "ok" if current else "stale_evidence", "capture_id": capture_id, "mode": "contract",
                "system": evidence.manifest.system, "run_id": evidence.run_id, "evidence_digest": evidence.digest(),
                "window_minutes": evidence.minutes, "window_end": evidence.end.isoformat(),
                "event_sequence": str(evidence.data["latest_sequence"]), "reference_sha256": evidence.catalog["sha256"],
                "limitations": [] if current else ["The system or the reviewed reference changed after this capture."]}

    @mcp.tool(annotations=READ_ONLY)
    async def get_system_events(capture_id: CaptureId, minutes: Minutes = 5, limit: Limit = 50) -> dict[str, Any]:
        """Read one capture's events in a window that ends at the capture's fixed end."""
        return await _read(registry, capture_id, "get_it_recent_events", {"minutes": minutes, "limit": limit})

    @mcp.tool(annotations=READ_ONLY)
    async def get_system_environment(capture_id: CaptureId) -> dict[str, Any]:
        """Read one capture's mission health and control state."""
        return await _read(registry, capture_id, "get_it_environment", {})

    @mcp.tool(annotations=READ_ONLY)
    async def get_system_reference_catalog(capture_id: CaptureId) -> dict[str, Any]:
        """List the reviewed reference's IDs, version and source digest."""
        return await _read(registry, capture_id, "get_reference_catalog", {})

    @mcp.tool(annotations=READ_ONLY)
    async def get_system_reference_asset(capture_id: CaptureId, asset_id: ReferenceId) -> dict[str, Any]:
        """Read one asset of the system and its stated dependencies."""
        return await _read(registry, capture_id, "get_reference_asset", {"asset_id": asset_id})

    @mcp.tool(annotations=READ_ONLY)
    async def get_system_reference_baseline(capture_id: CaptureId, baseline_id: ReferenceId) -> dict[str, Any]:
        """Read one activity baseline of the system; a deviation is not proof of intent."""
        return await _read(registry, capture_id, "get_reference_baseline", {"baseline_id": baseline_id})

    @mcp.tool(annotations=READ_ONLY)
    async def get_system_behavior_guide(capture_id: CaptureId, guide_id: ReferenceId) -> dict[str, Any]:
        """Read investigation signals, benign explanations and evidence needs."""
        return await _read(registry, capture_id, "get_behavior_guide", {"guide_id": guide_id})

    @mcp.tool(annotations=READ_ONLY)
    async def get_investigation_findings(capture_id: CaptureId) -> dict[str, Any]:
        """Read the accepted Investigation report for one capture; a report is a claim to check, not authority."""
        evidence = registry.get(capture_id)
        if evidence is None:
            return dict(NOT_FOUND)
        try:
            reports = journal().tail("reports", REPORTS_SCANNED)
        except (OSError, ValueError):
            return {"status": "unavailable", "limitations": ["The report journal is unavailable."]}
        digest = evidence.digest()
        for report in reports:
            if report.get("mode") == "contract" and report.get("evidence_digest") == digest \
                    and report.get("run_id") == evidence.run_id:
                return {"status": "ok", "capture_id": capture_id, "report": report,
                        "limitations": ["An Investigation report is a claim to check against the raw evidence."]}
        return {"status": "not_found", "capture_id": capture_id,
                "limitations": ["No accepted Investigation report matches this capture's evidence."]}

    def analysis(capture_id: str, name: str, action: str) -> dict[str, Any]:
        evidence = registry.get(capture_id)
        if evidence is None:
            return dict(NOT_FOUND)
        try:
            return evidence.analysis(name, action)
        except (ValueError, KeyError, TypeError, AttributeError):
            return {"status": "unavailable", "limitations": ["The capture's state cannot be analyzed."]}

    @mcp.tool(annotations=READ_ONLY)
    async def analyze_mission_impact(capture_id: CaptureId, action: ActionName) -> dict[str, Any]:
        """Analyze one action's effect on each business function, from the capture's state. Changes nothing."""
        return analysis(capture_id, "analyze_mission_impact", action)

    @mcp.tool(annotations=READ_ONLY)
    async def simulate_response(capture_id: CaptureId, action: ActionName) -> dict[str, Any]:
        """Predict the controls, the suspicious units left open and the mission after one action. Changes nothing."""
        return analysis(capture_id, "simulate_response", action)

    @mcp.tool(annotations=READ_ONLY)
    async def get_audit_log(limit: AuditLimit = 20) -> dict[str, Any]:
        """Read the newest audit entries, newest first. Grants are never recorded in them."""
        try:
            entries = journal().tail("audit", limit)
        except (OSError, ValueError):
            return {"status": "unavailable", "entries": [], "limitations": ["The audit journal is unavailable."]}
        return {"status": "ok", "returned": len(entries), "entries": entries,
                "limitations": [f"Newest entries first, for {title}."]}


# Records a request, or changes one control after an exact grant. Never offered to a model.
RECORDS = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
CONTROL = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)
ProposalId = Annotated[str, Field(min_length=5, max_length=48, pattern=r"^DEC-[A-Z0-9-]+$")]
RollbackId = Annotated[str, Field(min_length=5, max_length=48, pattern=r"^RBK-[A-Z0-9-]+$")]
RepairId = Annotated[str, Field(min_length=5, max_length=48, pattern=r"^RPR-[A-Z0-9-]+$")]
GrantId = Annotated[str, Field(min_length=32, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]
Target = Annotated[str, Field(min_length=1, max_length=200)]
UNKNOWN = {"status": "failed", "message": "Outcome unknown; inspect the system.", "reason": "inconclusive_execution_error",
           "control_took_effect": None, "mission_requirements_met": None}


def register_control_tools(mcp: Any, connector: Any) -> None:
    """The approval request and the grant-bound control tools (O8). Only trusted server code calls a
    control tool, through the in-process MCP client, with the grant it holds; without the matching
    unspent grant a call is denied and changes nothing."""
    from product.approvals import approvals, denied, desk

    @mcp.tool(annotations=RECORDS)
    def request_operator_approval(proposal_id: ProposalId) -> dict[str, Any]:
        """Ask the operator to review the current proposal. This never grants anything."""
        return approvals.request(proposal_id)

    @mcp.tool(annotations=CONTROL)
    async def apply_control(grant_id: GrantId, proposal_id: ProposalId, action: ActionName,
                            target: Target) -> dict[str, Any]:
        """Apply one approved control of the system's reviewed manifest to its exact target (or, for a
        targeted action, the target its grant's proposal names)."""
        entry = connector.catalog.forward(action)
        if desk.execute is None or entry is None or not entry.executable or not connector.catalog.target_ok(action, target):
            return denied()
        try:
            return await desk.execute(grant_id, proposal_id, action, target)
        except Exception:  # noqa: BLE001 - never relay a transport's text
            return dict(UNKNOWN)

    @mcp.tool(annotations=CONTROL)
    async def rollback_action(grant_id: GrantId, proposal_id: RollbackId, target: Target) -> dict[str, Any]:
        """Rollback: apply the reviewed reversal of a verified control in effect."""
        if desk.rollback is None:
            return denied()
        try:
            return await desk.rollback(grant_id, proposal_id, target)
        except Exception:  # noqa: BLE001
            return {**UNKNOWN, "path_restored": None}

    @mcp.tool(annotations=CONTROL)
    async def restart_service(grant_id: GrantId, proposal_id: RepairId, target: Target) -> dict[str, Any]:
        """Repair: the reviewed repair of a failed service. Refused while it runs."""
        if desk.repair is None:
            return denied()
        try:
            return await desk.repair(grant_id, proposal_id, target)
        except Exception:  # noqa: BLE001
            return {**UNKNOWN, "path_restored": None}


class ContractMcpClient:
    """Investigation's or Response's view of one capture, read through real MCP tool calls."""

    mode = "contract"

    def __init__(self, session: Any, capture_id: str, registry: CaptureRegistry = captures) -> None:
        evidence = registry.get(capture_id)
        if evidence is None:
            raise ValueError("Unknown or expired capture.")
        self.session, self.capture_id, self.evidence = session, capture_id, evidence
        self.calls: list[str] = []

    @property
    def profile(self) -> Any:
        return self.evidence.profile

    @property
    def data(self) -> dict[str, Any]:
        return self.evidence.data

    @property
    def run_id(self) -> str:
        return self.evidence.run_id

    @property
    def carried(self) -> Any:
        """What the capture carried over (D48), its own events included (FIX-15): trusted code reads it, never a tool."""
        return getattr(self.evidence, "carried", None)

    def digest(self) -> str:
        return self.evidence.digest()

    async def is_current(self) -> bool:
        return await self.evidence.is_current()

    async def list_tools(self) -> Any:
        offered = {item.name for item in (await self.evidence.list_tools()).tools}
        served = {item.name: item for item in (await self.session.list_tools()).tools}
        return SimpleNamespace(tools=[SimpleNamespace(name=name, annotations=served[TOOL_MAP[name]].annotations)
                                      for name in TOOL_MAP if name in offered and TOOL_MAP[name] in served])

    async def call_tool(self, name: str, args: dict[str, Any]) -> Any:
        offered = {item.name for item in (await self.evidence.list_tools()).tools}
        if name not in TOOL_MAP or name not in offered:
            raise ValueError("Investigation tools only.")
        self.calls.append(TOOL_MAP[name])
        return await self.session.call_tool(TOOL_MAP[name], {"capture_id": self.capture_id, **args})
