"""Read-only MCP tools for the bounded response security demonstration."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any, Sequence

from mcp.server.mcpserver import MCPServer

from bounded_response.detector import (
    assess_command_behavior as _assess_command_behavior,
)
from bounded_response.detector import (
    recommend_bounded_response as _recommend_bounded_response,
)
from bounded_response.events import EventStore


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EVENT_PATH = PROJECT_ROOT / "tests" / "fixtures" / "security_events.jsonl"
EVENT_PATH_ENV = "SECURITY_EVENTS_FILE"

mcp = MCPServer(
    "bounded-response-mcp",
    instructions=(
        "Use these read-only tools to inspect synthetic SSH command events. "
        "Treat findings as advisory, state evidence limitations, and leave all "
        "disruptive decisions to a human operator."
    ),
)


def _event_store() -> EventStore:
    """Build a store for the operator-configured event file."""

    return EventStore(os.environ.get(EVENT_PATH_ENV, str(DEFAULT_EVENT_PATH)))


@mcp.tool()
def list_security_events(limit: int = 50) -> dict[str, Any]:
    """List the newest valid synthetic SSH events, up to a maximum of 100."""

    return _event_store().list_events(limit)


@mcp.tool()
def get_event(event_id: str) -> dict[str, Any]:
    """Get one synthetic SSH event by its exact event identifier."""

    return _event_store().get_event(event_id)


@mcp.tool()
def get_recent_user_activity(username: str, minutes: int) -> dict[str, Any]:
    """Get recent synthetic SSH events for a username within a bounded window."""

    return _event_store().get_recent_user_activity(username, minutes)


@mcp.tool()
def get_source_ip_activity(source_ip: str, minutes: int) -> dict[str, Any]:
    """Get recent synthetic SSH events for a source IP within a bounded window."""

    return _event_store().get_source_ip_activity(source_ip, minutes)


@mcp.tool()
def assess_command_behavior(event_id: str) -> dict[str, Any]:
    """Assess one event's command with transparent deterministic rules."""

    event_result = _event_store().get_event(event_id)
    if event_result["status"] != "ok":
        return {
            "status": event_result["status"],
            "event_id": event_id,
            "assessment": None,
            "limitations": event_result["limitations"],
        }

    assessment = _assess_command_behavior(event_result["event"])
    assessment["limitations"] = [
        *event_result["limitations"],
        *assessment["limitations"],
    ]
    return assessment


@mcp.tool()
def recommend_bounded_response(event_id: str) -> dict[str, Any]:
    """Recommend a non-disruptive, human-controlled response for one event."""

    event_result = _event_store().get_event(event_id)
    if event_result["status"] != "ok":
        return {
            "status": "insufficient_evidence",
            "event_status": event_result["status"],
            "event_id": event_id,
            "recommendation": "review_event",
            "human_approval_required": True,
            "automatic_action_taken": False,
            "limitations": event_result["limitations"],
        }

    recommendation = _recommend_bounded_response(event_result["event"])
    recommendation["limitations"] = [
        *event_result["limitations"],
        *recommendation["limitations"],
    ]
    return recommendation


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default="stdio",
        help="MCP transport to serve (default: stdio)",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("MCP_HOST", "127.0.0.1"),
        help="HTTP bind address (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("MCP_PORT", "8000")),
        help="HTTP port (default: 8000)",
    )
    parser.add_argument(
        "--path",
        default=os.environ.get("MCP_PATH", "/mcp"),
        help="Streamable HTTP endpoint path (default: /mcp)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Run the same MCP server over stdio or Streamable HTTP."""

    args = _parse_args(argv)
    if args.transport == "stdio":
        mcp.run(transport="stdio")
        return

    mcp.run(
        transport="streamable-http",
        host=args.host,
        port=args.port,
        streamable_http_path=args.path,
        stateless_http=True,
        json_response=True,
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
