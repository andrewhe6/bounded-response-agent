"""The local web app: the dashboard's API and the MCP endpoint, on one loopback server.

The modules split the server's work by stage; each holds one class, and `routes.Dashboard`
combines them over the shared state in `state.State`:

- `mcp_tools`: the MCP server and its tools.
- `analysis`: evidence capture, the Investigation and Response workers, approval requests.
- `review`: the operator's review, an operator-chosen alternative, the answer to a rejection.
- `execution`: the Execution agent, through the grant-bound MCP control tools.
- `restore`: undo and repair proposals, their review and their runs.
- `watch_wiring`: what the automatic watch reads and asks for.
- `overview`: the read APIs for the dashboard: one snapshot, incidents, evidence.
- `routes`: authentication, the dashboard page and the route table.
- `deps`: what the app reaches outside itself, in one place so tests can replace it.
"""

from webapp.routes import create_app

__all__ = ["create_app", "mcp"]


def __getattr__(name: str):
    """`mcp`, the configured connector's MCP server, built on first use (webapp/mcp_tools.py)."""
    if name == "mcp":
        from webapp import mcp_tools
        return mcp_tools.mcp
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
