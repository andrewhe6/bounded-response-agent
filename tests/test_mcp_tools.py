"""Tests for the read-only MCP tool surface."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from mcp import Client

from mcp_server.server import (
    EVENT_PATH_ENV,
    assess_command_behavior,
    get_event,
    get_recent_user_activity,
    get_source_ip_activity,
    list_security_events,
    mcp,
    recommend_bounded_response,
)


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "security_events.jsonl"
EXPECTED_TOOLS = {
    "list_security_events",
    "get_event",
    "get_recent_user_activity",
    "get_source_ip_activity",
    "assess_command_behavior",
    "recommend_bounded_response",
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


def test_mcp_catalog_contains_only_expected_read_only_tools() -> None:
    async def inspect_catalog() -> None:
        async with Client(mcp) as client:
            tools = await client.list_tools()

        assert {tool.name for tool in tools.tools} == EXPECTED_TOOLS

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
