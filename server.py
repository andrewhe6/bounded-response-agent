"""Start the local dashboard and its MCP endpoint on loopback, for the configured connector.

The app itself lives in the `webapp` package; this module keeps the command line and re-exports
`create_app` and `mcp` for callers that import `server`.
"""

from __future__ import annotations

import argparse
from typing import Sequence

from webapp import create_app

__all__ = ["create_app", "main", "mcp"]


def __getattr__(name: str):
    """`mcp`, the configured connector's MCP server, built on first use (webapp/mcp_tools.py)."""
    if name == "mcp":
        import webapp
        return webapp.mcp
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000, help="Loopback HTTP port (default: 8000)")
    args = parser.parse_args(argv)
    try:
        app = create_app(port=args.port)
    except ValueError as error:  # e.g. settings that name no connector this build can run (O1)
        raise SystemExit(f"The dashboard can't start: {error} Run `bra check` for the fix.") from None
    import uvicorn
    print(f"{app.state.connector.title} dashboard: http://127.0.0.1:{args.port}")
    print(f"MCP endpoint: http://127.0.0.1:{args.port}/mcp")
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
