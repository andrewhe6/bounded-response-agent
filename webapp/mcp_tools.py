"""The MCP server: capture-bound read tools, approval requests and grant-bound control tools."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from integrations.warehouse import read_tools as warehouse_mcp
from integrations.warehouse import control_tools as warehouse_mcp_control

mcp = MCPServer(
    "bounded-response-warehouse",
    instructions="Read warehouse lab evidence through capture-bound tools. A control tool changes the lab "
                 "only with a server-held one-use grant for an exact approved proposal.",
)
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
ReferenceId = Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[A-Z0-9-]+$")]


@mcp.tool(annotations=READ_ONLY)
def get_response_policy(policy_id: ReferenceId, capture_id: Annotated[str, Field(
        pattern=r"^(WHC-[A-F0-9]{16})?$")] = "") -> dict[str, Any]:
    """Read planning guidance; this grants no action approval or authority.

    Without a capture ID it reads the reviewed warehouse policy by its ID. With one it reads
    that warehouse capture's reviewed policy.
    """

    return warehouse_mcp.response_policy(policy_id, capture_id or None)


# Read-only warehouse evidence tools, each bound to a server-held capture ID (P2.3a).
warehouse_mcp.register_tools(mcp)
# Warehouse approval requests (C6a) and control tools (C7b). Never offered to Monitor or Decision.
warehouse_mcp_control.register_tools(mcp)
