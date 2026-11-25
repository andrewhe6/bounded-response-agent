"""The MCP server: the connector's capture-bound read tools, approval requests and grant-bound
control tools.

Each connector registers its own tools (`connector.register_tools`); a server is built once per
connector and system (the contract connector serves one named system of many) and shared by every
app over it. `mcp` is the configured connector's server, which `server.py` re-exports. Investigation,
Response and the Mapper agent (whose map-capture tools every server has) are offered read tools only; the
control tools are called by trusted server code, with a grant it holds.
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from product import mapper, precedents, registry, technique_tool
from product.integration import served_system

_servers: dict[str, MCPServer] = {}


def mcp_for(connector: Any) -> MCPServer:
    """The MCP server for this connector and the system it serves, built and its tools registered on
    first use. Its control tools check actions against that system's catalog."""
    key = served_system(connector)
    server = _servers.get(key)
    if server is None:
        server = MCPServer(
            f"bounded-response-{connector.id}",
            instructions=f"Read {connector.title} evidence through capture-bound tools. A control tool changes "
                         "the system only with a server-held one-use grant for an exact approved proposal.",
        )
        connector.register_tools(server)
        mapper.register_tools(server)  # S2: the Mapper agent's read-only tools, bound to a map capture
        precedents.register_tools(server)  # U2: the Response agent's read of a comparison's precedents
        technique_tool.register_tools(server)  # T3: a vetted technique and what counters it
        _servers[key] = server
    return server


def __getattr__(name: str) -> Any:
    """`mcp`: the configured connector's server, what `server.mcp` names and what tests open
    sessions on. It is built on first use, so importing the web app reads no settings (O1a)."""
    if name == "mcp":
        return mcp_for(registry.load())
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
