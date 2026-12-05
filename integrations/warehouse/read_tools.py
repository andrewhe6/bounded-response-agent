"""Read-only warehouse MCP tools, each bound to one server-held evidence capture.

A capture ID names one `WarehouseEvidence` snapshot that trusted server code took: its run ID,
fixed window, event sequence and digest. Every tool here answers only for that capture and
returns `stale_evidence` once the lab or the reviewed reference has moved on. The tools hold no
control client and no credential, and nothing here can change the lab.
"""

from __future__ import annotations

import asyncio
import secrets
from collections import OrderedDict
from types import SimpleNamespace
from typing import Annotated, Any

from mcp.types import ToolAnnotations
from pydantic import Field

from integrations.warehouse.reference import REFERENCE_PATH, WarehouseReferenceStore
from product.runtime_store import RuntimeJournal
from integrations.warehouse.adapter import validate_controls, validate_state
from integrations.warehouse.response import analysis, mission_dependencies

WAREHOUSE_REFERENCE_PATH = REFERENCE_PATH
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
CaptureId = Annotated[str, Field(pattern=r"^WHC-[A-F0-9]{16}$")]
Minutes = Annotated[int, Field(strict=True, ge=1, le=60)]
Limit = Annotated[int, Field(strict=True, ge=1, le=100)]
AuditLimit = Annotated[int, Field(strict=True, ge=1, le=50)]
ReferenceId = Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[A-Z0-9-]+$")]
ActionName = Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[a-z_]+$")]
MAX_CAPTURES = 8
REPORTS_SCANNED = 100

# The Investigation and Response tool names, and the MCP tool that answers each for a capture.
TOOL_MAP = {
    "get_it_environment": "get_warehouse_environment",
    "get_it_recent_events": "get_warehouse_events",
    "get_reference_catalog": "get_warehouse_reference_catalog",
    "get_reference_asset": "get_warehouse_reference_asset",
    "get_reference_baseline": "get_warehouse_reference_baseline",
    "get_behavior_guide": "get_warehouse_behavior_guide",
    "get_response_policy": "get_response_policy",
    "analyze_mission_impact": "analyze_mission_impact",
    "simulate_response": "simulate_response",
}


def journal() -> RuntimeJournal:
    """The runtime journal the read tools answer from; tests point it at a temporary folder."""
    return RuntimeJournal()


class CaptureRegistry:
    """The server's recent warehouse captures. Only trusted code registers one."""

    def __init__(self, limit: int = MAX_CAPTURES) -> None:
        self._limit = limit
        self._captures: OrderedDict[str, Any] = OrderedDict()

    def register(self, evidence: Any) -> str:
        if getattr(evidence, "mode", None) != "warehouse":
            raise ValueError("Only a warehouse capture can be registered.")
        for known, existing in self._captures.items():
            if existing is evidence:  # a retry reuses the capture's ID
                self._captures.move_to_end(known)
                return known
        capture_id = "WHC-" + secrets.token_hex(8).upper()
        self._captures[capture_id] = evidence
        while len(self._captures) > self._limit:
            self._captures.popitem(last=False)
        return capture_id

    def get(self, capture_id: Any) -> Any | None:
        return self._captures.get(capture_id) if type(capture_id) is str else None

    def discard(self, capture_id: Any) -> None:
        if type(capture_id) is str:
            self._captures.pop(capture_id, None)

    def clear(self) -> None:
        self._captures.clear()


captures = CaptureRegistry()
NOT_FOUND = {"status": "not_found", "limitations": ["Unknown or expired warehouse capture. Rerun Investigation."]}


async def _read(registry: CaptureRegistry, capture_id: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
    evidence = registry.get(capture_id)
    if evidence is None:
        return dict(NOT_FOUND)
    try:
        return (await evidence.call_tool(name, args)).structured_content
    except (ValueError, OSError, KeyError, TypeError) as error:
        # A refused or unavailable read is an honest limitation, never partial evidence.
        reason = str(error) if isinstance(error, ValueError) else "Warehouse evidence is unavailable."
        return {"status": "invalid_request" if isinstance(error, ValueError) else "unavailable",
                "limitations": [reason[:240]]}


def response_policy(policy_id: str, capture_id: str | None = None,
                    registry: CaptureRegistry = captures) -> dict[str, Any]:
    """`get_response_policy`.

    With a capture ID it answers from that capture's reviewed warehouse reference. Without one
    it answers from the reviewed warehouse reference on disk.
    """
    if capture_id:
        evidence = registry.get(capture_id)
        return dict(NOT_FOUND) if evidence is None else evidence.references.lookup("response_policies", policy_id)
    return WarehouseReferenceStore(WAREHOUSE_REFERENCE_PATH).lookup("response_policies", policy_id)


def register_policy_tool(mcp: Any, registry: CaptureRegistry = captures) -> None:
    """Add `get_response_policy`: the reviewed policy by ID, from a capture or from disk."""

    @mcp.tool(annotations=READ_ONLY)
    def get_response_policy(policy_id: ReferenceId, capture_id: Annotated[str, Field(
            pattern=r"^(WHC-[A-F0-9]{16})?$")] = "") -> dict[str, Any]:
        """Read planning guidance; this grants no action approval or authority.

        Without a capture ID it reads the reviewed warehouse policy by its ID. With one it reads
        that warehouse capture's reviewed policy.
        """
        return response_policy(policy_id, capture_id or None, registry)


def register_tools(mcp: Any, registry: CaptureRegistry = captures) -> None:
    """Add the capture-bound read tools to the MCP server. All are read-only."""

    @mcp.tool(annotations=READ_ONLY)
    async def get_warehouse_capture(capture_id: CaptureId) -> dict[str, Any]:
        """Describe one warehouse capture: its run, fixed window, sequence and digest."""
        evidence = registry.get(capture_id)
        if evidence is None:
            return dict(NOT_FOUND)
        try:
            current = await evidence.is_current()
        except (ValueError, OSError, KeyError, TypeError):
            current = False
        return {"status": "ok" if current else "stale_evidence", "capture_id": capture_id,
                "mode": "warehouse", "run_id": evidence.run_id, "evidence_digest": evidence.digest(),
                "window_minutes": evidence.minutes, "window_end": evidence.end.isoformat(),
                "event_sequence": str(evidence.data["latest_sequence"]),
                "reference_sha256": evidence.catalog["sha256"],
                "limitations": [] if current else ["The lab or the reviewed reference changed after this capture."]}

    @mcp.tool(annotations=READ_ONLY)
    async def get_warehouse_events(capture_id: CaptureId, minutes: Minutes = 5, limit: Limit = 50) -> dict[str, Any]:
        """Read one capture's events in a window that ends at the capture's fixed end."""
        return await _read(registry, capture_id, "get_it_recent_events", {"minutes": minutes, "limit": limit})

    @mcp.tool(annotations=READ_ONLY)
    async def get_warehouse_environment(capture_id: CaptureId) -> dict[str, Any]:
        """Read one capture's mission health and control state."""
        return await _read(registry, capture_id, "get_it_environment", {})

    @mcp.tool(annotations=READ_ONLY)
    async def get_warehouse_reference_catalog(capture_id: CaptureId) -> dict[str, Any]:
        """List the reviewed warehouse reference IDs, version and source digest."""
        return await _read(registry, capture_id, "get_reference_catalog", {})

    @mcp.tool(annotations=READ_ONLY)
    async def get_warehouse_reference_asset(capture_id: CaptureId, asset_id: ReferenceId) -> dict[str, Any]:
        """Read one warehouse asset and its stated dependencies."""
        return await _read(registry, capture_id, "get_reference_asset", {"asset_id": asset_id})

    @mcp.tool(annotations=READ_ONLY)
    async def get_warehouse_reference_baseline(capture_id: CaptureId, baseline_id: ReferenceId) -> dict[str, Any]:
        """Read one warehouse activity baseline; deviation is not proof of intent."""
        return await _read(registry, capture_id, "get_reference_baseline", {"baseline_id": baseline_id})

    @mcp.tool(annotations=READ_ONLY)
    async def get_warehouse_behavior_guide(capture_id: CaptureId, guide_id: ReferenceId) -> dict[str, Any]:
        """Read warehouse investigation signals, benign explanations and evidence needs."""
        return await _read(registry, capture_id, "get_behavior_guide", {"guide_id": guide_id})

    # The description's read and analysis tools (C7a).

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
        for report in reports:  # newest first
            if (report.get("mode") == "warehouse" and report.get("evidence_digest") == digest
                    and report.get("run_id") == evidence.run_id):
                return {"status": "ok", "capture_id": capture_id, "report": report,
                        "limitations": ["An Investigation report is a claim to check against the raw evidence, "
                                        "not authority or proof of intent."]}
        return {"status": "not_found", "capture_id": capture_id,
                "limitations": ["No accepted Investigation report matches this capture's evidence."]}

    @mcp.tool(annotations=READ_ONLY)
    async def get_mission_dependencies(capture_id: CaptureId) -> dict[str, Any]:
        """Read the reviewed mission-dependency records for one capture, with the reference digest."""
        evidence = registry.get(capture_id)
        if evidence is None:
            return dict(NOT_FOUND)
        catalog = evidence.references.catalog()
        if catalog.get("status") != "ok" or catalog.get("sha256") != evidence.catalog["sha256"]:
            return {"status": "stale_evidence", "capture_id": capture_id,
                    "limitations": ["The reviewed reference changed after this capture."]}
        records = mission_dependencies(evidence.references)
        return {"status": "ok" if records else "not_found", "capture_id": capture_id,
                "reference_version": catalog["version"], "reference_sha256": catalog["sha256"],
                "dependencies": records,
                "limitations": [] if records else ["The reviewed reference has no mission-dependency records."]}

    @mcp.tool(annotations=READ_ONLY)
    async def verify_system_state(capture_id: CaptureId) -> dict[str, Any]:
        """Read health, rules and controls afresh, bound to the capture's run, with completeness flags."""
        evidence = registry.get(capture_id)
        if evidence is None:
            return dict(NOT_FOUND)
        return await fresh_state(evidence, capture_id)

    @mcp.tool(annotations=READ_ONLY)
    async def analyze_mission_impact(capture_id: CaptureId, action: ActionName) -> dict[str, Any]:
        """Analyze one action's effect on each mission dependency, from the capture's state. Changes nothing."""
        return _analysis(registry, capture_id, "analyze_mission_impact", action)

    @mcp.tool(annotations=READ_ONLY)
    async def simulate_response(capture_id: CaptureId, action: ActionName) -> dict[str, Any]:
        """Predict the controls, probes and mission requirement after one action. Changes nothing."""
        return _analysis(registry, capture_id, "simulate_response", action)

    @mcp.tool(annotations=READ_ONLY)
    async def get_audit_log(limit: AuditLimit = 20) -> dict[str, Any]:
        """Read the newest audit entries, newest first. Grants are never recorded in them."""
        try:
            entries = journal().tail("audit", limit)
        except (OSError, ValueError):
            return {"status": "unavailable", "entries": [], "limitations": ["The audit journal is unavailable."]}
        return {"status": "ok", "returned": len(entries), "entries": entries,
                "limitations": ["Newest entries first, from at most the journal's last 256 KiB."]}


def _analysis(registry: CaptureRegistry, capture_id: str, name: str, action: str) -> dict[str, Any]:
    evidence = registry.get(capture_id)
    if evidence is None:
        return dict(NOT_FOUND)
    try:
        return analysis(evidence, name, action)
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"status": "unavailable", "limitations": ["The capture's state cannot be analyzed."]}


async def fresh_state(evidence: Any, capture_id: str) -> dict[str, Any]:
    """`verify_system_state`: one fresh read of each state route, checked against the capture's run."""
    reads: dict[str, Any] = {}
    for part, path in (("health", "/health"), ("rules", "/rules"), ("controls", "/controls")):
        try:
            reads[part] = await asyncio.to_thread(evidence.reader, path)
        except (ValueError, OSError):
            reads[part] = None
    other_run = any(type(read) is dict and read.get("run_id") not in (None, evidence.run_id)
                    for read in reads.values())
    complete = {part: False for part in reads}
    try:
        validate_state(reads["health"], reads["rules"], evidence.run_id)
        complete["health"] = complete["rules"] = True
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    try:
        validate_controls(reads["controls"], evidence.run_id)
        complete["controls"] = True
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    limitations = [f"The {part} read was unavailable, malformed or from another run."
                   for part, ok in complete.items() if not ok]
    for part, ok in complete.items():
        if not ok:
            reads[part] = None
    telemetry = reads["health"]["telemetry"] if complete["health"] else None
    telemetry_complete = bool(telemetry and telemetry["healthy"] and telemetry["dropped_events"] == 0)
    if complete["health"] and not telemetry_complete:
        limitations.append("Telemetry is unhealthy or has dropped events.")
    if other_run:
        limitations.insert(0, "The lab is on another run than this capture; rerun Investigation.")
    return {"status": "stale_evidence" if other_run else "ok" if all(complete.values()) else "incomplete",
            "capture_id": capture_id, "run_id": evidence.run_id,
            "health": reads["health"], "rules": reads["rules"], "controls": reads["controls"],
            "complete": complete, "telemetry_complete": telemetry_complete,
            "changed_since_capture": {
                "health": complete["health"] and reads["health"] != evidence.health,
                "rules": complete["rules"] and reads["rules"] != evidence.rules,
                "controls": complete["controls"] and reads["controls"] != evidence.controls},
            "limitations": limitations}


class WarehouseMcpClient:
    """Investigation's or Response's view of one capture, read through real MCP tool calls.

    It offers the role's usual tool names and sends each call to the capture-bound MCP tool with
    the capture ID added. The digest, the captured data and the freshness check stay with the
    trusted capture object: they are not tools, and a model never sees them.
    """

    mode = "warehouse"

    @property
    def profile(self) -> Any:
        """What Investigation and Response need to know about the warehouse (integrations/warehouse/profile.py)."""
        return self.evidence.profile

    def __init__(self, session: Any, capture_id: str, registry: CaptureRegistry = captures) -> None:
        evidence = registry.get(capture_id)
        if evidence is None:
            raise ValueError("Unknown or expired warehouse capture.")
        self.session, self.capture_id, self.evidence = session, capture_id, evidence
        self.calls: list[str] = []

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
        return SimpleNamespace(tools=[
            SimpleNamespace(name=name, annotations=served[TOOL_MAP[name]].annotations)
            for name in TOOL_MAP if name in offered and TOOL_MAP[name] in served])

    async def call_tool(self, name: str, args: dict[str, Any]) -> Any:
        offered = {item.name for item in (await self.evidence.list_tools()).tools}
        if name not in TOOL_MAP or name not in offered:
            raise ValueError("Warehouse investigation tools only.")
        self.calls.append(TOOL_MAP[name])
        return await self.session.call_tool(TOOL_MAP[name], {"capture_id": self.capture_id, **args})
