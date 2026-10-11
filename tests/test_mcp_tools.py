"""Tests for investigation/planning and bounded synthetic MCP controls."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from mcp import Client
import pytest

from mcp_server.server import (
    EVENT_PATH_ENV,
    SCENARIO_PATH_ENV,
    analyze_mission_impact,
    assess_command_behavior,
    get_event,
    get_recent_user_activity,
    get_source_ip_activity,
    list_security_events,
    mcp,
    recommend_bounded_response,
    simulate_response,
)


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "security_events.jsonl"
from bounded_response.planning import ACTIONS

EXPECTED_TOOLS = {
    "get_response_context", "request_operator_approval", "isolate_endpoint", "disable_account", "transition_to_backup", "get_response_audit",
    "list_security_events",
    "get_event",
    "get_recent_user_activity",
    "get_source_ip_activity",
    "assess_command_behavior",
    "recommend_bounded_response",
    "get_response_policy",
    "analyze_mission_impact",
    "simulate_response",
    "block_network_flow",
    "verify_system_state",
    "rollback_action",
}


def test_tool_wrappers_return_fixture_evidence(monkeypatch: Any) -> None:
    monkeypatch.setenv(EVENT_PATH_ENV, str(FIXTURE_PATH))

    listed = list_security_events(limit=2)
    event = get_event("evt-002")
    user_activity = get_recent_user_activity("demo-analyst", 10)
    source_activity = get_source_ip_activity("192.0.2.10", 10)

    assert listed["status"] == "ok"
    assert listed["returned"] == 2
    assert event["status"] == "ok"
    assert event["event"]["event_id"] == "evt-002"
    assert user_activity["status"] == "ok"
    assert source_activity["status"] == "ok"


def test_assessment_and_recommendation_are_grounded(monkeypatch: Any) -> None:
    monkeypatch.setenv(EVENT_PATH_ENV, str(FIXTURE_PATH))

    assessment = assess_command_behavior("evt-002")
    recommendation = recommend_bounded_response("evt-002")

    assert assessment["status"] == "ok"
    assert assessment["event_id"] == "evt-002"
    assert assessment["review_level"] == "high_review"
    assert recommendation["status"] == "ok"
    assert recommendation["recommendation"] == "escalate_to_human_operator"
    assert recommendation["human_approval_required"] is True
    assert recommendation["automatic_action_taken"] is False


def test_unknown_event_is_handled_without_inventing_evidence(monkeypatch: Any) -> None:
    monkeypatch.setenv(EVENT_PATH_ENV, str(FIXTURE_PATH))

    assessment = assess_command_behavior("evt-unknown")
    recommendation = recommend_bounded_response("evt-unknown")

    assert assessment["status"] == "not_found"
    assert assessment["assessment"] is None
    assert recommendation["status"] == "insufficient_evidence"
    assert recommendation["event_status"] == "not_found"
    assert recommendation["automatic_action_taken"] is False


def test_unavailable_event_file_is_reported(monkeypatch: Any, tmp_path: Path) -> None:
    monkeypatch.setenv(EVENT_PATH_ENV, str(tmp_path / "missing.jsonl"))

    listed = list_security_events()
    recommendation = recommend_bounded_response("evt-001")

    assert listed["status"] == "unavailable"
    assert listed["events"] == []
    assert recommendation["status"] == "insufficient_evidence"
    assert recommendation["event_status"] == "unavailable"
    assert recommendation["automatic_action_taken"] is False


def test_mcp_catalog_distinguishes_read_only_tools_from_synthetic_controls() -> None:
    async def inspect_catalog() -> None:
        async with Client(mcp) as client:
            tools = await client.list_tools()

        assert {tool.name for tool in tools.tools} == EXPECTED_TOOLS
        for tool in tools.tools:
            assert tool.annotations.read_only_hint is (tool.name not in {"block_network_flow", "rollback_action", "request_operator_approval", "isolate_endpoint", "disable_account", "transition_to_backup"})
        assert all(tool.annotations.open_world_hint is False for tool in tools.tools)

    asyncio.run(inspect_catalog())


def test_mcp_client_receives_structured_tool_result(monkeypatch: Any) -> None:
    monkeypatch.setenv(EVENT_PATH_ENV, str(FIXTURE_PATH))

    async def call_tool() -> None:
        async with Client(mcp) as client:
            result = await client.call_tool("get_event", {"event_id": "evt-003"})

        assert result.is_error is False
        assert result.structured_content is not None
        assert result.structured_content["status"] == "ok"
        assert result.structured_content["event"]["event_id"] == "evt-003"

    asyncio.run(call_tool())


def test_every_investigation_tool_bounds_source_diagnostics_over_mcp(monkeypatch: Any, tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    path.write_text("{}\n" * 5000 + FIXTURE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    original = path.read_bytes()
    monkeypatch.setenv(EVENT_PATH_ENV, str(path))
    calls = [
        ("list_security_events", {"limit": 1}), ("get_event", {"event_id": "evt-002"}),
        ("get_recent_user_activity", {"username": "demo-analyst", "minutes": 10, "limit": 1}),
        ("get_source_ip_activity", {"source_ip": "192.0.2.10", "minutes": 10, "limit": 1}),
        ("assess_command_behavior", {"event_id": "evt-002"}),
        ("recommend_bounded_response", {"event_id": "evt-002"}),
    ]
    async def inspect() -> None:
        async with Client(mcp) as client:
            for name, arguments in calls:
                reply = await client.call_tool(name, arguments)
                data = reply.structured_content
                assert data["diagnostics"]["total"] == 5000
                assert data["diagnostics"]["returned"] == 50
                assert data["diagnostics"]["omitted"] == 4950
                assert data["diagnostics"]["truncated"] is True
                assert len(data["limitations"]) <= 53
                assert len(json.dumps(data)) < 20_000
    asyncio.run(inspect())
    assert path.read_bytes() == original


def test_planning_tools_publish_typed_schemas_and_return_dependent_results() -> None:
    async def inspect_and_call() -> None:
        async with Client(mcp) as client:
            catalog = {tool.name: tool for tool in (await client.list_tools()).tools}
            for name in ("get_response_policy", "analyze_mission_impact", "simulate_response"):
                schema = catalog[name].output_schema
                assert schema is not None
                assert {"status", "evidence", "recommendation", "limitations", "reference_time"} <= set(schema["required"])
            action_schema = catalog["analyze_mission_impact"].input_schema["properties"]["action"]
            assert set(action_schema["enum"]) == set(ACTIONS)
            assert catalog["get_recent_user_activity"].input_schema["properties"]["limit"]["default"] == 50
            assert catalog["get_recent_user_activity"].input_schema["properties"]["limit"]["maximum"] == 100
            assert catalog["simulate_response"].input_schema["properties"]["scenario_id"]["maxLength"] == 128

            policy = (await client.call_tool("get_response_policy", {"scenario_id": "cooling-egress"})).structured_content
            scenario_id = policy["scenario_id"]
            impact = (await client.call_tool("analyze_mission_impact", {"scenario_id": scenario_id, "action": "isolate_workstation"})).structured_content
            simulation = (await client.call_tool("simulate_response", {"scenario_id": scenario_id})).structured_content

        assert policy["policy"]["approval_required_actions"] == ["block_external_destination", "isolate_workstation"]
        assert impact["candidate"]["mission_safe"] is False
        assert simulation["recommendation"] == "block_external_destination"
        assert simulation["source_revision"] == policy["source_revision"]
        assert simulation["automatic_action_taken"] is False

    asyncio.run(inspect_and_call())


@pytest.mark.parametrize("arguments", [
    {"scenario_id": "cooling-egress", "action": "unsupported_action"},
    {"scenario_id": True, "action": "isolate_workstation"},
])
def test_mcp_schema_rejects_invalid_planning_arguments(arguments: dict[str, Any]) -> None:
    async def call_invalid() -> None:
        async with Client(mcp, raise_exceptions=False) as client:
            result = await client.call_tool("analyze_mission_impact", arguments)
        assert result.is_error is True

    asyncio.run(call_invalid())


def test_planning_unknown_ids_paths_and_unavailable_source_are_honest(monkeypatch: Any, tmp_path: Path) -> None:
    assert simulate_response("unknown-scenario")["status"] == "not_found"
    assert simulate_response("../response_scenarios.json")["status"] == "invalid_argument"
    assert analyze_mission_impact("cooling-egress", "unsupported_action")["status"] == "invalid_argument"
    monkeypatch.setenv(SCENARIO_PATH_ENV, str(tmp_path / "missing.json"))
    result = simulate_response("cooling-egress")
    assert result["status"] == "unavailable"
    assert result["recommendation"] is None


@pytest.mark.parametrize("tool,arguments", [
    (get_recent_user_activity, {"username": "demo-analyst", "minutes": 10}),
    (get_source_ip_activity, {"source_ip": "192.0.2.10", "minutes": 10}),
])
def test_activity_tools_validate_optional_limits(tool: Any, arguments: dict[str, Any]) -> None:
    assert tool(**arguments, limit=101)["status"] == "invalid_argument"


@pytest.mark.parametrize("limit", [True, 0, 101])
def test_mcp_schema_rejects_invalid_activity_limits(limit: Any) -> None:
    async def call_invalid() -> None:
        async with Client(mcp, raise_exceptions=False) as client:
            result = await client.call_tool("get_recent_user_activity", {
                "username": "demo-analyst", "minutes": 10, "limit": limit,
            })
        assert result.is_error is True

    asyncio.run(call_invalid())


@pytest.mark.parametrize("name,arguments", [
    ("list_security_events", {"limit": True}),
    ("list_security_events", {"limit": "2"}),
    ("list_security_events", {"limit": 101}),
    ("get_event", {"event_id": True}),
    ("get_event", {"event_id": " "}),
    ("get_event", {"event_id": "x" * 129}),
    ("assess_command_behavior", {"event_id": "x" * 129}),
    ("recommend_bounded_response", {"event_id": " "}),
    ("get_recent_user_activity", {"username": "demo-analyst", "minutes": True}),
    ("get_recent_user_activity", {"username": "demo-analyst", "minutes": "10"}),
    ("get_recent_user_activity", {"username": " ", "minutes": 10}),
    ("get_recent_user_activity", {"username": "x" * 129, "minutes": 10}),
    ("get_source_ip_activity", {"source_ip": 1, "minutes": 10}),
    ("get_source_ip_activity", {"source_ip": "x" * 65, "minutes": 10}),
    ("get_source_ip_activity", {"source_ip": "192.0.2.10", "minutes": 10081}),
    ("simulate_response", {"scenario_id": "../example.json"}),
    ("get_response_policy", {"scenario_id": " "}),
])
def test_all_tools_publish_and_enforce_strict_bounded_inputs(name: str, arguments: dict[str, Any]) -> None:
    async def call_invalid() -> None:
        async with Client(mcp, raise_exceptions=False) as client:
            result = await client.call_tool(name, arguments)
        assert result.is_error is True
    asyncio.run(call_invalid())
