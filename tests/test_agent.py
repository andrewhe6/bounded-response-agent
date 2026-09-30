"""Offline tests for bounded model-selected MCP tool orchestration."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import bounded_response.agent as agent_module
from bounded_response.agent import (
    AgentConfig,
    BoundedResponseAgent,
    _create_openai_client,
    _parse_args,
    create_offline_openai_client,
    load_api_key,
    load_override_config,
)
from bounded_response.trace import sanitize_trace_value


class FakeResponses:
    def __init__(self, responses: list[Any]) -> None:
        self._responses = iter(responses)
        self.requests: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.requests.append(kwargs)
        return next(self._responses)


class FakeOpenAI:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = FakeResponses(responses)


class FakeMCP:
    def __init__(self, results: dict[str, dict[str, Any]]) -> None:
        self.results = results
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.tools = [
            SimpleNamespace(
                name="get_event",
                description="Get one event.",
                input_schema={
                    "type": "object",
                    "properties": {"event_id": {"type": "string"}},
                    "required": ["event_id"],
                },
            ),
            SimpleNamespace(
                name="assess_command_behavior",
                description="Assess one event.",
                input_schema={
                    "type": "object",
                    "properties": {"event_id": {"type": "string"}},
                    "required": ["event_id"],
                },
            ),
            SimpleNamespace(
                name="recommend_bounded_response",
                description="Recommend a bounded response.",
                input_schema={
                    "type": "object",
                    "properties": {"event_id": {"type": "string"}},
                    "required": ["event_id"],
                },
            ),
            SimpleNamespace(
                name="list_security_events",
                description="List synthetic events.",
                input_schema={
                    "type": "object",
                    "properties": {"limit": {"type": "integer"}},
                },
            ),
        ]

    async def list_tools(self) -> Any:
        return SimpleNamespace(tools=self.tools)

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        self.calls.append((name, arguments))
        return SimpleNamespace(
            structured_content=self.results[name], content=[], is_error=False
        )


def _function_call(
    response_id: str,
    name: str,
    arguments: dict[str, Any],
    call_id: str,
    *,
    usage: tuple[int, int, int] = (0, 0, 0),
) -> Any:
    return SimpleNamespace(
        id=response_id,
        output=[
            SimpleNamespace(
                type="function_call",
                name=name,
                arguments=json.dumps(arguments),
                call_id=call_id,
            )
        ],
        output_text="",
        usage=SimpleNamespace(
            input_tokens=usage[0],
            output_tokens=usage[1],
            total_tokens=usage[2],
        ),
    )


def _final_response(
    response_id: str,
    text: str,
    *,
    usage: tuple[int, int, int] = (0, 0, 0),
) -> Any:
    return SimpleNamespace(
        id=response_id,
        output=[],
        output_text=text,
        usage=SimpleNamespace(
            input_tokens=usage[0],
            output_tokens=usage[1],
            total_tokens=usage[2],
        ),
    )


def test_agent_executes_dependent_model_selected_calls(tmp_path: Path) -> None:
    openai_client = FakeOpenAI(
        [
            _function_call("resp-1", "get_event", {"event_id": "evt-002"}, "call-1"),
            _function_call(
                "resp-2",
                "assess_command_behavior",
                {"event_id": "evt-002"},
                "call-2",
            ),
            _final_response(
                "resp-3",
                "Event evt-002 needs human review; no automatic action was taken.",
            ),
        ]
    )
    mcp_client = FakeMCP(
        {
            "get_event": {"status": "ok", "event": {"event_id": "evt-002"}},
            "assess_command_behavior": {
                "status": "ok",
                "event_id": "evt-002",
                "review_level": "high_review",
            },
        }
    )
    agent = BoundedResponseAgent(
        openai_client,
        mcp_client,
        model="test-model",
        trace_directory=tmp_path,
        host_name="test-host",
    )

    result = asyncio.run(agent.run("Review evt-002."))

    assert mcp_client.calls == [
        ("get_event", {"event_id": "evt-002"}),
        ("assess_command_behavior", {"event_id": "evt-002"}),
    ]
    assert result["status"] == "completed"
    assert result["host_name"] == "test-host"
    assert result["model_name"] == "test-model"
    assert [call["name"] for call in result["tool_calls"]] == [
        "get_event",
        "assess_command_behavior",
    ]
    saved_trace = json.loads(Path(result["trace_path"]).read_text(encoding="utf-8"))
    assert saved_trace["final_answer"] == result["final_answer"]
    assert openai_client.responses.requests[1]["previous_response_id"] == "resp-1"
    assert openai_client.responses.requests[0]["max_output_tokens"] == 800


def test_agent_preserves_unknown_event_evidence(tmp_path: Path) -> None:
    openai_client = FakeOpenAI(
        [
            _function_call(
                "resp-1", "get_event", {"event_id": "evt-unknown"}, "call-1"
            ),
            _final_response(
                "resp-2",
                "Event evt-unknown was not found, so there is insufficient evidence.",
            ),
        ]
    )
    mcp_client = FakeMCP(
        {
            "get_event": {
                "status": "not_found",
                "event": None,
                "limitations": ["No matching event."],
            }
        }
    )
    agent = BoundedResponseAgent(
        openai_client,
        mcp_client,
        model="test-model",
        trace_directory=tmp_path,
    )

    result = asyncio.run(agent.run("Review evt-unknown."))

    assert result["tool_calls"][0]["result"]["status"] == "not_found"
    assert "insufficient evidence" in result["final_answer"]


def test_agent_stops_before_exceeding_tool_limit(tmp_path: Path) -> None:
    openai_client = FakeOpenAI(
        [
            _function_call("resp-1", "get_event", {"event_id": "evt-001"}, "call-1"),
            _function_call("resp-2", "get_event", {"event_id": "evt-002"}, "call-2"),
        ]
    )
    mcp_client = FakeMCP(
        {"get_event": {"status": "ok", "event": {"event_id": "evt-001"}}}
    )
    agent = BoundedResponseAgent(
        openai_client,
        mcp_client,
        model="test-model",
        trace_directory=tmp_path,
        max_tool_calls=1,
    )

    result = asyncio.run(agent.run("Keep looking forever."))

    assert result["status"] == "tool_limit_reached"
    assert len(mcp_client.calls) == 1
    assert "Human review is required" in result["final_answer"]


def test_agent_stops_before_exceeding_api_round_limit(tmp_path: Path) -> None:
    openai_client = FakeOpenAI(
        [_function_call("resp-1", "get_event", {"event_id": "evt-001"}, "call-1")]
    )
    mcp_client = FakeMCP(
        {"get_event": {"status": "ok", "event": {"event_id": "evt-001"}}}
    )
    agent = BoundedResponseAgent(
        openai_client,
        mcp_client,
        model="test-model",
        trace_directory=tmp_path,
        max_api_rounds=1,
    )

    result = asyncio.run(agent.run("Review one event."))

    assert result["status"] == "api_round_limit_reached"
    assert mcp_client.calls == []
    assert len(openai_client.responses.requests) == 1


def test_agent_aggregates_response_usage(tmp_path: Path) -> None:
    openai_client = FakeOpenAI(
        [
            _function_call(
                "resp-1",
                "get_event",
                {"event_id": "evt-001"},
                "call-1",
                usage=(10, 4, 14),
            ),
            _final_response("resp-2", "Review complete.", usage=(12, 6, 18)),
        ]
    )
    mcp_client = FakeMCP(
        {"get_event": {"status": "ok", "event": {"event_id": "evt-001"}}}
    )
    agent = BoundedResponseAgent(
        openai_client,
        mcp_client,
        model="test-model",
        trace_directory=tmp_path,
    )

    result = asyncio.run(agent.run("Review evt-001."))

    assert result["api_usage"]["input_tokens"] == 22
    assert result["api_usage"]["output_tokens"] == 10
    assert result["api_usage"]["total_tokens"] == 32
    assert len(result["api_usage"]["responses"]) == 2


def test_offline_scenario_uses_mcp_with_zero_api_tokens(tmp_path: Path) -> None:
    openai_client = create_offline_openai_client("dependent")
    mcp_client = FakeMCP(
        {
            "get_event": {"status": "ok", "event": {"event_id": "evt-002"}},
            "assess_command_behavior": {
                "status": "ok",
                "event_id": "evt-002",
                "review_level": "high_review",
            },
            "recommend_bounded_response": {
                "status": "ok",
                "event_id": "evt-002",
                "recommendation": "preserve_evidence_and_request_human_review",
            },
        }
    )
    agent = BoundedResponseAgent(
        openai_client,
        mcp_client,
        model="offline-scripted:dependent",
        trace_directory=tmp_path,
        execution_mode="offline",
    )

    result = asyncio.run(agent.run("Run the dependent offline scenario."))

    assert result["status"] == "completed"
    assert result["execution_mode"] == "offline"
    assert result["api_usage"]["total_tokens"] == 0
    assert [name for name, _ in mcp_client.calls] == [
        "get_event",
        "assess_command_behavior",
        "recommend_bounded_response",
    ]


@pytest.mark.parametrize(
    ("scenario", "results", "expected_calls"),
    [
        (
            "alternate",
            {
                "list_security_events": {"status": "ok", "events": []},
                "get_event": {"status": "ok", "event": {"event_id": "evt-003"}},
            },
            ["list_security_events", "get_event"],
        ),
        (
            "unknown",
            {
                "get_event": {
                    "status": "not_found",
                    "event": None,
                    "limitations": ["No matching event."],
                }
            },
            ["get_event"],
        ),
    ],
)
def test_additional_offline_scenarios(
    tmp_path: Path,
    scenario: str,
    results: dict[str, dict[str, Any]],
    expected_calls: list[str],
) -> None:
    agent = BoundedResponseAgent(
        create_offline_openai_client(scenario),
        FakeMCP(results),
        model=f"offline-scripted:{scenario}",
        trace_directory=tmp_path,
        execution_mode="offline",
    )

    result = asyncio.run(agent.run(f"Run the {scenario} scenario."))

    assert result["status"] == "completed"
    assert result["api_usage"]["total_tokens"] == 0
    assert [call["name"] for call in result["tool_calls"]] == expected_calls


def test_api_key_file_takes_precedence(monkeypatch: Any, tmp_path: Path) -> None:
    key_path = tmp_path / "openai-key.txt"
    key_path.write_text("file-key\n", encoding="utf-8")
    monkeypatch.setenv("OPENAI_API_KEY", "environment-key")

    assert load_api_key(key_path) == "file-key"


def test_missing_api_key_is_rejected(monkeypatch: Any) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY_FILE", raising=False)

    with pytest.raises(ValueError, match="OPENAI_API_KEY_FILE"):
        load_api_key()


def test_override_config_loads_values_and_resolves_relative_key_path(
    tmp_path: Path,
) -> None:
    config_directory = tmp_path / "private-config"
    config_directory.mkdir()
    config_path = config_directory / "overrides.toml"
    config_path.write_text(
        '\n'.join(
            [
                'model = "gpt-4.1-nano"',
                'base_url = "https://gateway.example/v1"',
                'api_key_file = "llm_gateway_key.txt"',
                'max_api_rounds = 3',
                '',
            ]
        ),
        encoding="utf-8",
    )

    overrides = load_override_config(config_path)

    assert overrides["model"] == "gpt-4.1-nano"
    assert overrides["base_url"] == "https://gateway.example/v1"
    assert overrides["api_key_file"] == str(
        (config_directory / "llm_gateway_key.txt").resolve()
    )
    assert overrides["max_api_rounds"] == 3


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        ('unexpected = "value"\n', "Unknown override setting"),
        ('base_url = "not-a-url"\n', "absolute HTTP or HTTPS URL"),
        ('max_api_rounds = "six"\n', "must be an integer"),
    ],
)
def test_override_config_rejects_invalid_settings(
    tmp_path: Path, contents: str, message: str
) -> None:
    config_path = tmp_path / "overrides.toml"
    config_path.write_text(contents, encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_override_config(config_path)


def test_config_values_are_defaults_but_cli_values_take_precedence(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "overrides.toml"
    config_path.write_text(
        '\n'.join(
            [
                'model = "config-model"',
                'base_url = "https://gateway.example/v1"',
                'max_api_rounds = 3',
                '',
            ]
        ),
        encoding="utf-8",
    )

    args = _parse_args(
        [
            "Review evt-002.",
            "--config",
            str(config_path),
            "--model",
            "command-line-model",
        ]
    )

    assert args.model == "command-line-model"
    assert args.base_url == "https://gateway.example/v1"
    assert args.max_api_rounds == 3


def test_gateway_base_url_is_passed_to_openai_client(monkeypatch: Any) -> None:
    captured_options: dict[str, Any] = {}
    sentinel_client = object()

    def fake_client(**options: Any) -> object:
        captured_options.update(options)
        return sentinel_client

    monkeypatch.setattr(agent_module, "AsyncOpenAI", fake_client)
    config = AgentConfig(
        model="gpt-4.1-nano",
        api_key="synthetic-test-key",
        base_url="https://gateway.example/v1",
    )

    result = _create_openai_client(config)

    assert result is sentinel_client
    assert captured_options == {
        "api_key": "synthetic-test-key",
        "base_url": "https://gateway.example/v1",
    }


def test_trace_sanitization_redacts_secret_fields() -> None:
    sanitized = sanitize_trace_value(
        {
            "prompt": "review event",
            "api_key": "should-not-appear",
            "nested": {"Authorization": "Bearer should-not-appear"},
        }
    )

    assert sanitized == {
        "prompt": "review event",
        "api_key": "[REDACTED]",
        "nested": {"Authorization": "[REDACTED]"},
    }
