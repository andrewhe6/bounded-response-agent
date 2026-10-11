"""Exercise the production headless entry point over actual stdio, without an API."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys

from mcp import Client, StdioServerParameters

from bounded_response.agent import ALLOWED_TOOLS
from bounded_response.workflow import PlanningWorkflow


def test_stdio_discovery_planning_and_unapproved_control_are_read_only() -> None:
    root = Path(__file__).resolve().parents[1]
    events = root / "tests" / "fixtures" / "security_events.jsonl"
    scenarios = root / "examples" / "response_scenarios.json"
    originals = {path: path.read_bytes() for path in (events, scenarios)}
    target = StdioServerParameters(command=sys.executable,
        args=["-m", "mcp_server.server", "--transport", "stdio"], cwd=root,
        env={"SECURITY_EVENTS_FILE": str(events), "RESPONSE_SCENARIOS_FILE": str(scenarios)})

    async def exercise() -> None:
        async with Client(target, raise_exceptions=False) as client:
            catalog = await client.list_tools()
            assert {tool.name for tool in catalog.tools} == ALLOWED_TOOLS | {
                "block_network_flow", "verify_system_state", "rollback_action", "request_operator_approval",
                "isolate_endpoint", "disable_account", "transition_to_backup", "get_response_audit"}
            assert all(tool.input_schema["additionalProperties"] is False for tool in catalog.tools)
            extra = await client.call_tool("get_response_context", {"scenario_id": "cooling-egress", "source_path": "untrusted"})
            assert extra.is_error
            event = (await client.call_tool("get_event", {"event_id": "evt-002"})).structured_content
            assert event["status"] == "ok" and event["event"]["event_id"] == "evt-002"
            assert event["diagnostics"]["total"] == 0
            workflow = PlanningWorkflow("cooling-egress")
            for name, arguments in workflow.calls:
                reply = await client.call_tool(name, arguments)
                assert workflow.accept(name, arguments, reply.structured_content)
            assert workflow.complete
            assert workflow.simulation["recommendation"] == "block_external_destination"
            denied = (await client.call_tool("block_network_flow", {"approval_id": "a" * 32})).structured_content
            assert denied["status"] == "denied" and denied["simulation_only"] is True
            assert denied["state"]["threat_contained"] is False

    async def bounded() -> None:
        await asyncio.wait_for(exercise(), 20)
    asyncio.run(bounded())
    assert all(path.read_bytes() == before for path, before in originals.items())
