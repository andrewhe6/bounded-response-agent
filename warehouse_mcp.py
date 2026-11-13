"""Read-only warehouse MCP tools, each bound to one server-held evidence capture.

A capture ID names one `WarehouseEvidence` snapshot that trusted server code took: its run ID,
fixed window, event sequence and digest. Every tool here answers only for that capture and
returns `stale_evidence` once the lab or the reviewed reference has moved on. The tools hold no
control client and no credential, and nothing here can change the lab.
"""

from __future__ import annotations

import secrets
from collections import OrderedDict
from types import SimpleNamespace
from typing import Annotated, Any

from mcp.types import ToolAnnotations
from pydantic import Field

from reference_store import REFERENCE_PATH, ReferenceStore

WAREHOUSE_REFERENCE_PATH = REFERENCE_PATH.with_name("warehouse_reference.json")
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
CaptureId = Annotated[str, Field(pattern=r"^WHC-[A-F0-9]{16}$")]
Minutes = Annotated[int, Field(strict=True, ge=1, le=60)]
Limit = Annotated[int, Field(strict=True, ge=1, le=100)]
ReferenceId = Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[A-Z0-9-]+$")]
MAX_CAPTURES = 8

# The Monitor and Decision tool names, and the MCP tool that answers each for a capture.
TOOL_MAP = {
    "get_it_environment": "get_warehouse_environment",
    "get_it_recent_events": "get_warehouse_events",
    "get_reference_catalog": "get_warehouse_reference_catalog",
    "get_reference_asset": "get_warehouse_reference_asset",
    "get_reference_baseline": "get_warehouse_reference_baseline",
    "get_behavior_guide": "get_warehouse_behavior_guide",
    "get_response_policy": "get_response_policy",
}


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
NOT_FOUND = {"status": "not_found", "limitations": ["Unknown or expired warehouse capture. Rerun Monitor."]}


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


def response_policy(default_references: Any, policy_id: str, capture_id: str | None = None,
                    registry: CaptureRegistry = captures) -> dict[str, Any]:
    """`get_response_policy` for both modes.

    With a capture ID it answers from that capture's reviewed warehouse reference. Without one
    it answers from the reporting reference, then from the reviewed warehouse reference.
    """
    if capture_id:
        evidence = registry.get(capture_id)
        return dict(NOT_FOUND) if evidence is None else evidence.references.lookup("response_policies", policy_id)
    result = default_references.lookup("response_policies", policy_id)
    if result.get("status") == "not_found":
        result = ReferenceStore(WAREHOUSE_REFERENCE_PATH).lookup("response_policies", policy_id)
    return result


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


class WarehouseMcpClient:
    """Monitor's or Decision's view of one capture, read through real MCP tool calls.

    It offers the role's usual tool names and sends each call to the capture-bound MCP tool with
    the capture ID added. The digest, the captured data and the freshness check stay with the
    trusted capture object: they are not tools, and a model never sees them.
    """

    mode = "warehouse"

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
