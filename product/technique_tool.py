"""The read-only MCP tool every server has (section T, T3): one vetted technique and what counters it.

It reads only the pinned subset (product/techniques.py): no capture, no system, no store and no authority.
The Investigation and Response agents are offered no tool; trusted code reads the same answers up front.
"""

from __future__ import annotations

from typing import Annotated, Any

from mcp.types import ToolAnnotations
from pydantic import Field

from product.techniques import lookup

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
TechniqueId = Annotated[str, Field(pattern=r"^(T[0-9]{4}(\.[0-9]{3})?|D3-[A-Z]{1,10})$")]


def register_tools(mcp: Any) -> None:
    @mcp.tool(annotations=READ_ONLY)
    def get_technique(technique_id: TechniqueId) -> dict[str, Any]:
        """Read one vetted MITRE ATT&CK technique and the D3FEND techniques that counter it, or one D3FEND
        technique. Knowledge to weigh, never proof of intent or authority. Read-only."""
        return lookup(technique_id)
