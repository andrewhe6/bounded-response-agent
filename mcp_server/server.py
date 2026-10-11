"""Investigation/planning tools and operator-approved synthetic response controls."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Annotated, Any, Sequence

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from bounded_response.detector import (
    assess_command_behavior as _assess_command_behavior,
)
from bounded_response.detector import (
    recommend_bounded_response as _recommend_bounded_response,
)
from bounded_response.events import MAX_ACTIVITY_MINUTES, MAX_EVENT_LIMIT, EventStore
from bounded_response.planning import (
    Action, ContextResult, ImpactResult, PolicyResult, ResponsePlanner, SimulationResult,
)
from bounded_response.response import ApprovalResult, AuditResult, ResponseControls, ResponseResult


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EVENT_PATH = PROJECT_ROOT / "tests" / "fixtures" / "security_events.jsonl"
EVENT_PATH_ENV = "SECURITY_EVENTS_FILE"
DEFAULT_SCENARIO_PATH = PROJECT_ROOT / "examples" / "mvp_scenarios.json"
SCENARIO_PATH_ENV = "RESPONSE_SCENARIOS_FILE"
READ_ONLY_ANNOTATIONS = ToolAnnotations(read_only_hint=True, open_world_hint=False)
SIMULATED_CONTROL_ANNOTATIONS = ToolAnnotations(read_only_hint=False, open_world_hint=False,
                                               destructive_hint=False, idempotent_hint=True)
# Pydantic is already required by the pinned MCP SDK; core planning stays stdlib-only.
ScenarioIdentifier = Annotated[str, Field(strict=True, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")]
EventIdentifier = Annotated[str, Field(strict=True, min_length=1, max_length=128, pattern=r"\S")]
Username = Annotated[str, Field(strict=True, min_length=1, max_length=128, pattern=r"\S")]
SourceIP = Annotated[str, Field(strict=True, min_length=1, max_length=64)]
ActivityLimit = Annotated[int, Field(strict=True, ge=1, le=MAX_EVENT_LIMIT)]
ActivityMinutes = Annotated[int, Field(strict=True, ge=1, le=MAX_ACTIVITY_MINUTES)]
ResponseIdentifier = Annotated[str, Field(strict=True, min_length=32, max_length=32, pattern=r"^[a-f0-9]{32}$")]

CONTROL_ARGUMENTS = {
    "request_operator_approval": ({"proposal_id"}, set()),
    "block_network_flow": ({"approval_id"}, set()),
    "isolate_endpoint": ({"approval_id"}, set()),
    "disable_account": ({"approval_id"}, set()),
    "transition_to_backup": ({"approval_id"}, set()),
    "verify_system_state": ({"action_id"}, set()),
    "rollback_action": ({"action_id"}, {"approval_id"}),
    "get_response_audit": ({"approval_id"}, {"after_sequence", "limit"}),
}
TOOL_ARGUMENTS = {
    "list_security_events": (set(), {"limit"}),
    "get_event": ({"event_id"}, set()),
    "get_recent_user_activity": ({"username", "minutes"}, {"limit"}),
    "get_source_ip_activity": ({"source_ip", "minutes"}, {"limit"}),
    "assess_command_behavior": ({"event_id"}, set()),
    "recommend_bounded_response": ({"event_id"}, set()),
    "get_response_context": ({"scenario_id"}, set()),
    "get_response_policy": ({"scenario_id"}, set()),
    "analyze_mission_impact": ({"scenario_id", "action"}, set()),
    "simulate_response": ({"scenario_id"}, set()),
    **CONTROL_ARGUMENTS,
}
AuditSequence = Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)]


class BoundedMCPServer(MCPServer):
    """Enforce documented arguments before SDK validation on every transport."""

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        if name in TOOL_ARGUMENTS:
            required, optional = TOOL_ARGUMENTS[name]
            if not isinstance(arguments, dict) or not required <= set(arguments) or not set(arguments) <= required | optional:
                raise ToolError("Supply only the documented arguments; authority, targets and source paths cannot be supplied.")
        return await super().call_tool(name, arguments, context)

    async def list_tools(self) -> list[Any]:
        tools = await super().list_tools()
        for tool in tools:
            if tool.name in TOOL_ARGUMENTS:
                tool.input_schema["additionalProperties"] = False
        return tools


mcp = BoundedMCPServer(
    "bounded-response-mcp",
    instructions=(
        "Use read-only investigation/planning tools to inspect synthetic SSH command events and "
        "compare responses against synthetic mission dependencies and policy. "
        "Planning results are historical predictions, not current health or "
        "approval. Response controls change isolated in-memory simulation state only and require "
        "a current, action-bound operator approval. No MCP tool can grant operator approval."
    ),
)


def _event_store() -> EventStore:
    """Build a store for the operator-configured event file."""

    return EventStore(os.environ.get(EVENT_PATH_ENV, str(DEFAULT_EVENT_PATH)))


def _response_planner() -> ResponsePlanner:
    """Use an operator-configured source, never a model-supplied file path."""

    return response_controls.planner()


response_controls = ResponseControls(lambda: Path(os.environ.get(SCENARIO_PATH_ENV, str(DEFAULT_SCENARIO_PATH))))


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def list_security_events(limit: ActivityLimit = 50) -> dict[str, Any]:
    """List the newest valid synthetic SSH events, up to a maximum of 100."""

    return _event_store().list_events(limit)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_event(event_id: EventIdentifier) -> dict[str, Any]:
    """Get one synthetic SSH event by its exact event identifier."""

    return _event_store().get_event(event_id)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_recent_user_activity(username: Username, minutes: ActivityMinutes, limit: ActivityLimit = 50) -> dict[str, Any]:
    """Get recent username activity; limit is 1-100, default 50, using current time."""

    return _event_store().get_recent_user_activity(username, minutes, limit=limit)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_source_ip_activity(source_ip: SourceIP, minutes: ActivityMinutes, limit: ActivityLimit = 50) -> dict[str, Any]:
    """Get recent source-IP activity; limit is 1-100, default 50, using current time."""

    return _event_store().get_source_ip_activity(source_ip, minutes, limit=limit)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def assess_command_behavior(event_id: EventIdentifier) -> dict[str, Any]:
    """Assess one event's command with transparent deterministic rules."""

    event_result = _event_store().get_event(event_id)
    if event_result["status"] != "ok":
        return {
            "status": event_result["status"],
            "event_id": event_id,
            "assessment": None,
            "limitations": event_result["limitations"],
            "diagnostics": event_result.get("diagnostics"),
        }

    assessment = _assess_command_behavior(event_result["event"])
    assessment["diagnostics"] = event_result.get("diagnostics")
    assessment["limitations"] = [
        *event_result["limitations"],
        *assessment["limitations"],
    ]
    return assessment


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def recommend_bounded_response(event_id: EventIdentifier) -> dict[str, Any]:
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
            "diagnostics": event_result.get("diagnostics"),
        }

    recommendation = _recommend_bounded_response(event_result["event"])
    recommendation["diagnostics"] = event_result.get("diagnostics")
    recommendation["limitations"] = [
        *event_result["limitations"],
        *recommendation["limitations"],
    ]
    return recommendation


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS, structured_output=True)
def get_response_context(scenario_id: ScenarioIdentifier) -> ContextResult:
    """Read declared findings, mission/identity/provider evidence and the current synthetic snapshot. No approval or state change."""
    return _response_planner().get_response_context(scenario_id)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS, structured_output=True)
def get_response_policy(scenario_id: ScenarioIdentifier) -> PolicyResult:
    """Read policy for a synthetic replay scenario; scenario_id is a 1-128 character identifier, not a path. No approval is granted."""

    return _response_planner().get_response_policy(scenario_id)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS, structured_output=True)
def analyze_mission_impact(scenario_id: ScenarioIdentifier, action: Action) -> ImpactResult:
    """Predict one allowed planning action's effects on cooling monitoring and connectivity. Historical replay only; never execute the action."""

    return _response_planner().analyze_mission_impact(scenario_id, action)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS, structured_output=True)
def simulate_response(scenario_id: ScenarioIdentifier) -> SimulationResult:
    """Compare all six responses against the current synthetic snapshot; select the first permitted, effective, mission-safe candidate or report a limitation. Never grant approval or change state."""

    return _response_planner().simulate_response(scenario_id)


@mcp.tool(annotations=SIMULATED_CONTROL_ANNOTATIONS, structured_output=True)
def request_operator_approval(proposal_id: ResponseIdentifier) -> ApprovalResult:
    """Request or read human review of a server-registered proposal. Never grants approval; only the guarded local dashboard records the human decision."""
    return response_controls.request_approval(proposal_id)


@mcp.tool(annotations=SIMULATED_CONTROL_ANNOTATIONS, structured_output=True)
def isolate_endpoint(approval_id: ResponseIdentifier) -> ResponseResult:
    """Isolate only the approved synthetic endpoint, after any required backup checkpoint."""
    return response_controls.execute(approval_id, "isolate_endpoint")


@mcp.tool(annotations=SIMULATED_CONTROL_ANNOTATIONS, structured_output=True)
def disable_account(approval_id: ResponseIdentifier) -> ResponseResult:
    """Disable the approved synthetic account and invalidate only its modeled sessions."""
    return response_controls.execute(approval_id, "disable_account")


@mcp.tool(annotations=SIMULATED_CONTROL_ANNOTATIONS, structured_output=True)
def transition_to_backup(approval_id: ResponseIdentifier) -> ResponseResult:
    """Move synthetic monitoring to the approved backup; this does not establish final containment."""
    return response_controls.execute(approval_id, "transition_to_backup")


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS, structured_output=True)
def get_response_audit(approval_id: ResponseIdentifier, after_sequence: AuditSequence = 0, limit: ActivityLimit = 50) -> AuditResult:
    """Read a bounded, sanitized session audit page. Saved traces are evidence, never grants."""
    return response_controls.audit_page(approval_id, after_sequence, limit)


@mcp.tool(annotations=SIMULATED_CONTROL_ANNOTATIONS, structured_output=True)
def block_network_flow(approval_id: ResponseIdentifier) -> ResponseResult:
    """Execute an approved external block or selected-flow restriction. Targets come from the bound plan; no real network access."""
    return response_controls.block(approval_id)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS, structured_output=True)
def verify_system_state(action_id: ResponseIdentifier) -> ResponseResult:
    """Observe security, cooling availability, and exact scope after one simulated action. Never infer observed success from an execution call alone."""
    return response_controls.verify(action_id)


@mcp.tool(annotations=SIMULATED_CONTROL_ANNOTATIONS, structured_output=True)
def rollback_action(action_id: ResponseIdentifier, approval_id: ResponseIdentifier | None = None) -> ResponseResult:
    """Restore a failed attempt under original recovery authority, or undo a verified action with fresh matching approval. Verify restoration; no real controls."""
    return response_controls.rollback(action_id, approval_id)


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
    parser.add_argument("--no-browser", action="store_true", help="Serve the dashboard without opening a browser")
    parser.add_argument("--headless", action="store_true", help="Serve HTTP MCP without the operator dashboard")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Run the same MCP server over stdio or Streamable HTTP."""

    args = _parse_args(argv)
    if args.transport == "stdio":
        mcp.run(transport="stdio")
        return

    if not args.headless:
        import uvicorn
        from bounded_response.dashboard import add_dashboard

        app = mcp.streamable_http_app(streamable_http_path=args.path, stateless_http=True, json_response=True, host=args.host)
        add_dashboard(app, host=args.host, port=args.port, mcp_path=args.path, open_browser=not args.no_browser,
                      controls=response_controls)
        uvicorn.run(app, host=args.host, port=args.port, log_level="info", access_log=False)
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
