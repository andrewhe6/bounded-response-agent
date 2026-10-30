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
    ALLOWED_TOOLS,
    AgentConfig,
    BoundedResponseAgent,
    _create_openai_client,
    _parse_args,
    create_offline_openai_client,
    load_api_key,
    load_override_config,
)
from bounded_response.trace import sanitize_trace_value
from bounded_response.planning import ResponsePlanner
from bounded_response.workflow import planning_calls
from mcp import Client
from mcp_server.server import SCENARIO_PATH_ENV, mcp


def test_progress_reports_real_planning_calls_without_api_requests(tmp_path: Path) -> None:
    events: list[dict[str, Any]] = []
    result = asyncio.run(agent_module.run_offline_agent("mission-aware", "Compare cooling-egress.",
        in_process=True, trace_directory=tmp_path, progress=events.append))
    assert result["status"] == "completed"
    assert [item["name"] for item in events if item["event"] == "tool_started"] == [name for name, _ in planning_calls("cooling-egress")]
    assert len([item for item in events if item["event"] == "tool_finished"]) == 9
    assert events[0]["event"] == "run_started" and events[-1]["event"] == "run_finished"
    assert not any(item["event"] == "model_started" for item in events)
    assert events[-1]["usage"]["total_tokens"] == 0


def test_progress_observer_cannot_change_arguments_or_returned_evidence(tmp_path: Path) -> None:
    mcp_client = FakeMCP({"get_event": {"status": "ok", "event": {"event_id": "evt-002"}, "api_key": "synthetic-sensitive-value"}})
    llm = FakeOpenAI([_function_call("r1", "get_event", {"event_id": "evt-002"}, "c1"), _final_response("r2", "Review the synthetic event.")])
    observations = []
    def observer(event: dict[str, Any]) -> None:
        if event["event"] == "tool_started":
            event["arguments"]["event_id"] = "changed-by-observer"
        if event["event"] == "tool_finished":
            observations.append(event["result"]["api_key"])
            event["result"]["event"]["event_id"] = "changed-by-observer"
    response_agent = BoundedResponseAgent(llm, mcp_client, model="synthetic-model", trace_directory=tmp_path, progress=observer)
    result = asyncio.run(response_agent.run("Review synthetic evidence."))
    assert mcp_client.calls == [("get_event", {"event_id": "evt-002"})]
    assert result["tool_calls"][0]["result"]["event"]["event_id"] == "evt-002"
    assert observations == ["[REDACTED]"]


def test_failed_progress_observer_does_not_interrupt_workflow_or_log_error_body(tmp_path: Path, caplog: Any) -> None:
    notifications = []
    def failed(event: dict[str, Any]) -> None:
        notifications.append(event)
        raise ValueError("synthetic-sensitive-value")
    result = asyncio.run(agent_module.run_offline_agent("mission-conflict", "Compare cooling-lateral.",
        in_process=True, trace_directory=tmp_path, progress=failed))
    assert result["status"] == "completed" and result["workflow"]["complete"] is True
    assert len(notifications) == 1
    assert "Progress observer disabled (ValueError)" in caplog.text
    assert "synthetic-sensitive-value" not in caplog.text


@pytest.mark.parametrize("server_url", [None, "", "synthetic.py", "file:///synthetic.py", "https://user:synthetic-sensitive-value@example.test/mcp", "http://127.0.0.1:0/mcp", "https://example.test/mcp?api_key=synthetic-sensitive-value"])
def test_invalid_http_target_fails_before_constructing_model_client(server_url: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(agent_module, "_create_openai_client", lambda *a: pytest.fail("Invalid HTTP target must not construct a model client"))
    with pytest.raises(ValueError, match="mcp_server_url") as error:
        asyncio.run(agent_module.run_agent(AgentConfig(model="synthetic-model", api_key="synthetic-test-key", mcp_server_url=server_url), "Review synthetic evidence."))
    assert "synthetic-sensitive-value" not in str(error.value)


def test_invalid_mcp_url_fails_before_confirmation_or_loading_credentials(monkeypatch: Any) -> None:
    monkeypatch.setattr(agent_module, "load_api_key", lambda *a: pytest.fail("Invalid URL must not load credentials"))
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("Invalid URL must not request confirmation"))
    with pytest.raises(SystemExit, match="mcp_server_url"):
        agent_module.main(["Review synthetic evidence.", "--model", "synthetic-model", "--mcp-url", "synthetic.py"])


def test_default_trace_hostname_is_synthetic(tmp_path: Path) -> None:
    client = BoundedResponseAgent(FakeOpenAI([]), FakeMCP({}), model="synthetic-model", trace_directory=tmp_path)
    assert client.host_name == "demo-agent-host"


def test_investigation_provider_failure_keeps_partial_evidence_usage_and_attempt_count(tmp_path: Path) -> None:
    first = _function_call("r1", "get_event", {"event_id": "evt-001"}, "c1", usage=(12, 6, 18))
    llm = FakeOpenAI([])
    attempts = []
    async def request(**kwargs: Any) -> Any:
        attempts.append(kwargs)
        if len(attempts) == 1:
            return first
        raise agent_module.OpenAIError("synthetic-sensitive-provider-detail")
    llm.responses.create = request
    result = asyncio.run(BoundedResponseAgent(llm, FakeMCP({"get_event": {"status": "ok", "event": {"event_id": "evt-001"}}}),
        model="gpt-4.1-nano", trace_directory=tmp_path).run("Review synthetic evt-001."))
    assert result["status"] == "model_error"
    assert len(result["tool_calls"]) == 1
    assert result["api_usage"]["requests_attempted"] == len(attempts) == 2
    assert result["api_usage"]["total_tokens"] == 18
    assert result["api_usage"]["usage_available"] is False
    assert all(item["temperature"] == 0 and item["parallel_tool_calls"] is False for item in attempts)
    saved = Path(result["trace_path"]).read_text(encoding="utf-8")
    assert "synthetic-sensitive-provider-detail" not in saved
    assert json.loads(saved)["api_usage"] == result["api_usage"]


def test_model_deadline_cancels_request_and_preserves_checked_plan(monkeypatch: Any, tmp_path: Path) -> None:
    llm = FakeOpenAI([])
    cancelled = []
    async def wait(**kwargs: Any) -> Any:
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)
    monkeypatch.setattr(llm.responses, "create", wait)
    monkeypatch.setattr(agent_module, "LLM_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(agent_module, "AsyncOpenAI", lambda **kwargs: llm)
    config = AgentConfig(model="gpt-4.1-nano", api_key="synthetic-key", scenario_id="cooling-egress", trace_directory=tmp_path)
    result = asyncio.run(agent_module.run_agent(config, "Compare synthetic candidates.", in_process=True))
    assert result["status"] == "model_error" and result["workflow"]["complete"] is True
    assert result["workflow"]["recommendation"] == "block_external_destination"
    assert result["api_usage"]["requests_attempted"] == 1
    assert cancelled == [True] and llm.closed is True


@pytest.mark.parametrize("change,code", [("truncated", "response_incomplete"), ("failed", "response_not_completed"),
    ("shape", "invalid_response_shape"), ("refusal", "model_refusal"), ("duplicate", "duplicate_tool_call")])
def test_investigation_rejects_invalid_envelopes_before_calling_mcp(tmp_path: Path, change: str, code: str) -> None:
    response = _function_call("r1", "get_event", {"event_id": "evt-001"}, "c1")
    if change == "truncated":
        response.status = "incomplete"
        response.incomplete_details = SimpleNamespace(reason="max_output_tokens")
    elif change == "failed":
        response.status = "failed"
    elif change == "shape":
        response.output = None
    elif change == "refusal":
        response.output = [SimpleNamespace(type="message", content=[SimpleNamespace(type="refusal", refusal="synthetic-sensitive-detail")])]
    else:
        response.output.append(response.output[0])
    client = FakeMCP({})
    result = asyncio.run(BoundedResponseAgent(FakeOpenAI([response]), client, model="synthetic-model", trace_directory=tmp_path).run("Review synthetic evt-001."))
    assert result["status"] == "model_output_invalid"
    assert result["model_response"]["validation"]["code"] == code
    assert client.calls == [] and result["api_usage"]["requests_attempted"] == 1
    assert "synthetic-sensitive-detail" not in json.dumps(result)


def test_repeated_call_identifier_cannot_dispatch_twice(tmp_path: Path) -> None:
    responses = [_function_call("r1", "get_event", {"event_id": "evt-001"}, "c1"),
                 _function_call("r2", "get_event", {"event_id": "evt-001"}, "c1")]
    client = FakeMCP({"get_event": {"status": "ok", "event": {"event_id": "evt-001"}}})
    result = asyncio.run(BoundedResponseAgent(FakeOpenAI(responses), client, model="synthetic-model", trace_directory=tmp_path).run("Review synthetic evt-001."))
    assert len(client.calls) == 1
    assert result["model_response"]["validation"]["code"] == "duplicate_tool_call"
    assert result["api_usage"]["requests_attempted"] == 2


def test_gateway_cannot_ignore_sequential_tool_contract(tmp_path: Path) -> None:
    response = _function_call("r1", "get_event", {"event_id": "evt-001"}, "c1")
    response.output += _function_call("r1", "get_event", {"event_id": "evt-002"}, "c2").output
    client = FakeMCP({})
    result = asyncio.run(BoundedResponseAgent(FakeOpenAI([response]), client, model="gpt-4.1-nano", trace_directory=tmp_path).run("Review synthetic evidence."))
    assert client.calls == []
    assert result["model_response"]["validation"]["code"] == "unexpected_parallel_calls"


def test_model_cannot_complete_investigation_without_mcp_evidence(tmp_path: Path) -> None:
    llm = FakeOpenAI([_final_response("r1", "Invented synthetic conclusion.")])
    result = asyncio.run(BoundedResponseAgent(llm, FakeMCP({}), model="synthetic-model", trace_directory=tmp_path).run("Review synthetic evidence."))
    assert result["status"] == "insufficient_evidence"
    assert result["model_response"]["validation"]["code"] == "evidence_not_requested"
    assert "Invented synthetic conclusion" not in json.dumps(result)


def test_investigation_summary_uses_mcp_facts_instead_of_model_claims(tmp_path: Path) -> None:
    llm = FakeOpenAI([_function_call("r1", "get_event", {"event_id": "evt-001"}, "c1"),
                     _final_response("r2", "Synthetic account blocked and cooling verified healthy.")])
    client = FakeMCP({"get_event": {"status": "ok", "event": {"event_id": "evt-001", "username": "demo-analyst", "command": "whoami"}}})
    result = asyncio.run(BoundedResponseAgent(llm, client, model="synthetic-model", trace_directory=tmp_path).run("Review synthetic evt-001."))
    assert result["status"] == "completed"
    assert "Retrieved synthetic event evt-001" in result["final_answer"]
    assert 'Recorded command: "whoami"' in result["final_answer"]
    assert "Synthetic account blocked" not in result["final_answer"]
    assert result["model_response"]["explanation_verified"] is False
    assert result["model_response"]["explanation"] == "Synthetic account blocked and cooling verified healthy."
    assert "No approval was granted and no action was taken" in result["final_answer"]


@pytest.mark.parametrize("tool", ["get_event", "assess_command_behavior", "recommend_bounded_response"])
def test_evidence_for_a_different_event_cannot_be_reported_as_requested_facts(tmp_path: Path, tool: str) -> None:
    data = {"status": "ok", "event_id": "evt-other", "event": {"event_id": "evt-other"}}
    client = FakeMCP({tool: data})
    llm = FakeOpenAI([_function_call("r1", tool, {"event_id": "evt-001"}, "c1"), _final_response("r2", "Unsupported conclusion.")])
    result = asyncio.run(BoundedResponseAgent(llm, client, model="synthetic-model", trace_directory=tmp_path).run("Review synthetic evt-001."))
    assert result["tool_calls"][0]["result"]["status"] == "tool_error"
    assert "Unsupported conclusion" not in result["final_answer"]
    assert "evt-other" not in result["final_answer"]
    assert "no valid evidence" in result["final_answer"]


def test_inconsistent_usage_totals_are_not_reported_as_complete() -> None:
    response = _final_response("r1", "Synthetic explanation.", usage=(12, 6, 99))
    assert agent_module._response_usage(response)["usage_available"] is False


@pytest.mark.parametrize("ceiling", [1, 15])
def test_output_ceiling_below_api_minimum_fails_before_credentials_or_confirmation(monkeypatch: Any, ceiling: int) -> None:
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("Invalid API limit must fail before confirmation"))
    monkeypatch.setattr(agent_module, "load_api_key", lambda *a: pytest.fail("Invalid API limit must fail before credentials"))
    with pytest.raises(SystemExit, match="between 16 and 100000"):
        agent_module.main(["Review synthetic evidence.", "--model", "gpt-4.1-nano", "--in-process", "--max-output-tokens", str(ceiling)])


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
        self.closed = False

    async def close(self) -> None:
        self.closed = True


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
        status="completed",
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
        status="completed",
        output=[],
        output_text=text,
        usage=SimpleNamespace(
            input_tokens=usage[0],
            output_tokens=usage[1],
            total_tokens=usage[2],
        ),
    )


def _planning_summary(scenario_id: str = "cooling-egress") -> dict[str, Any]:
    example = Path(__file__).resolve().parents[1] / "examples" / "mvp_scenarios.json"
    simulation = ResponsePlanner(example).simulate_response(scenario_id)
    return {
        **{key: simulation[key] for key in (
            "scenario_id", "source_revision", "state_revision", "status", "recommendation",
            "human_approval_required", "automatic_action_taken",
        )},
        "explanation": "The synthetic comparison preserves required cooling monitoring. Approval has not been granted.",
    }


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
    saved = json.loads(Path(result["trace_path"]).read_text(encoding="utf-8"))
    assert saved["api_usage"] == result["api_usage"]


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
        ('base_url = "https://user:synthetic-password@gateway.example/v1"\n', "must not contain credentials"),
        ('base_url = "https://gateway.example/v1?key=synthetic-value"\n', "must not contain credentials"),
        ('base_url = "https://gateway.example/v1#fragment"\n', "must not contain credentials"),
        ('base_url = "https://gateway.example:99999/v1"\n', "valid port"),
        ('base_url = "https://gateway.example:0/v1"\n', "valid port"),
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
        "timeout": 30.0,
        "max_retries": 0,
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


def test_agent_rejects_advertised_tools_outside_its_allowlist(tmp_path: Path) -> None:
    mcp_client = FakeMCP({})
    mcp_client.tools.append(SimpleNamespace(
        name="isolate_endpoint", description="Synthetic test of an unapproved tool.",
        input_schema={"type": "object"},
        annotations=SimpleNamespace(read_only_hint=True),
    ))
    client = FakeOpenAI([
        _function_call("resp-1", "isolate_endpoint", {"asset_id": "demo-workstation"}, "call-1"),
        _final_response("resp-2", "The requested tool was refused. Human review is required."),
    ])
    agent = BoundedResponseAgent(client, mcp_client, model="test-model", host_name="demo-test-host", trace_directory=tmp_path)
    result = asyncio.run(agent.run("Test the explicit tool allowlist."))

    assert mcp_client.calls == []
    assert result["tool_calls"][0]["result"]["status"] == "tool_not_allowed"
    advertised = {tool["name"] for tool in client.responses.requests[0]["tools"]}
    assert advertised <= ALLOWED_TOOLS
    assert "isolate_endpoint" not in advertised


@pytest.mark.parametrize("extra", [
    {"source_path": "synthetic-other-file.json"},
    {"policy": {"allowed_actions": ["isolate_workstation"]}},
    {"approved": True},
])
def test_agent_does_not_forward_planning_authority_or_source_overrides(tmp_path: Path, extra: dict[str, Any]) -> None:
    mcp_client = FakeMCP({})
    agent = BoundedResponseAgent(
        FakeOpenAI([]), mcp_client, model="test-model", host_name="demo-test-host", trace_directory=tmp_path,
    )
    _, result = asyncio.run(agent._execute_call(
        "simulate_response", json.dumps({"scenario_id": "cooling-egress", **extra}),
        {"simulate_response": SimpleNamespace()},
    ))
    assert result["status"] == "invalid_arguments"
    assert mcp_client.calls == []


@pytest.mark.parametrize("scenario,expected", [
    ("mission-aware", "Recommend block_external_destination targeting 203.0.113.66"),
    ("mission-conflict", "No safe effective permitted action exists"),
    ("mission-unknown", "insufficient_evidence"),
])
def test_offline_planning_demo_is_grounded_in_real_mcp_results(tmp_path: Path, scenario: str, expected: str) -> None:
    async def run() -> dict[str, Any]:
        async with Client(mcp) as mcp_client:
            agent = BoundedResponseAgent(
                create_offline_openai_client(scenario), mcp_client,
                model=f"offline-scripted:{scenario}", host_name="demo-test-host",
                trace_directory=tmp_path, execution_mode="offline",
            )
            return await agent.run("Run a scripted planning demonstration.", scenario_id=agent_module.OFFLINE_SCENARIOS[scenario]["scenario_id"])

    result = asyncio.run(run())
    assert expected in result["final_answer"]
    assert "No approval was granted and no action was taken" in result["final_answer"]
    assert result["api_usage"]["total_tokens"] == 0
    assert [item["name"] for item in result["tool_calls"]] == [name for name, _ in planning_calls(agent_module.OFFLINE_SCENARIOS[scenario]["scenario_id"])]
    assert result["workflow"]["complete"] is True
    assert result["api_usage"]["responses"] == []
    assert all(item["selected_by"] == "workflow" for item in result["tool_calls"])
    simulation = result["tool_calls"][-1]["result"]
    assert simulation["evidence"]["finding_id"] in result["final_answer"]
    saved = json.loads(Path(result["trace_path"]).read_text(encoding="utf-8"))
    assert saved["api_usage"]["total_tokens"] == 0


def test_offline_explanation_changes_when_mission_dependencies_change(monkeypatch: Any, tmp_path: Path) -> None:
    example = Path(__file__).resolve().parents[1] / "examples" / "response_scenarios.json"
    document = json.loads(example.read_text(encoding="utf-8"))
    document["scenarios"][1]["mission"]["depends_on_flow_ids"] = []
    path = tmp_path / "changed-dependency.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    monkeypatch.setenv(SCENARIO_PATH_ENV, str(path))

    async def run() -> dict[str, Any]:
        async with Client(mcp) as mcp_client:
            agent = BoundedResponseAgent(
                create_offline_openai_client("mission-conflict"), mcp_client,
                model="offline-scripted:mission-conflict", trace_directory=tmp_path / "traces",
                host_name="demo-test-host",
                execution_mode="offline",
            )
            return await agent.run("Review the changed synthetic mission dependency.", scenario_id="cooling-lateral")

    result = asyncio.run(run())
    assert "Recommend isolate_workstation" in result["final_answer"]
    assert "No safe effective permitted action exists" not in result["final_answer"]


def test_offline_planning_unavailable_source_does_not_invent_a_recommendation(monkeypatch: Any, tmp_path: Path) -> None:
    monkeypatch.setenv(SCENARIO_PATH_ENV, str(tmp_path / "missing.json"))

    async def run() -> dict[str, Any]:
        async with Client(mcp) as mcp_client:
            agent = BoundedResponseAgent(
                create_offline_openai_client("mission-aware"), mcp_client,
                model="offline-scripted:mission-aware", trace_directory=tmp_path / "traces",
                host_name="demo-test-host",
                execution_mode="offline",
            )
            return await agent.run("Report unavailable scenario data.", scenario_id="cooling-egress")

    result = asyncio.run(run())
    assert "Planning stopped for cooling-egress: unavailable" in result["final_answer"]
    assert result["status"] == "unavailable"
    assert result["workflow"]["complete"] is False
    assert len(result["tool_calls"]) == 1
    assert "Recommend block_external_destination" not in result["final_answer"]
    assert all(item["result"]["status"] == "unavailable" for item in result["tool_calls"])


def test_trace_sanitization_keeps_numeric_counters_and_redacts_secret_tokens() -> None:
    result = sanitize_trace_value({
        "api_usage": {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5},
        "access_token": "synthetic-sensitive-value",
        "nested": {"refresh_token": "synthetic-sensitive-value"},
    })
    assert result["api_usage"] == {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5}
    assert result["access_token"] == result["nested"]["refresh_token"] == "[REDACTED]"


@pytest.mark.parametrize("value", ["synthetic-sensitive-value", True, -1, 1.5, None])
def test_usage_counter_names_do_not_exempt_non_counters(value: Any) -> None:
    assert sanitize_trace_value({"total_tokens": value})["total_tokens"] == "[REDACTED]"


def test_case_listing_needs_no_api_key_or_mcp_connection(monkeypatch: Any, capsys: Any) -> None:
    def unexpected(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Case listing must not connect or load a key")
    monkeypatch.setattr(agent_module, "Client", unexpected)
    monkeypatch.setattr(agent_module, "load_api_key", unexpected)
    agent_module.main(["--list-scenarios"])
    output = capsys.readouterr().out
    assert all(name + ":" in output for name in agent_module.OFFLINE_SCENARIOS)
    assert " -> ".join(name for name, _ in planning_calls("cooling-egress")) in output


def test_all_offline_cases_run_without_a_listener_or_key(monkeypatch: Any, tmp_path: Path, capsys: Any) -> None:
    monkeypatch.setattr(agent_module, "load_api_key", lambda *args: pytest.fail("No real key may be loaded"))
    agent_module.main(["--offline-scenario", "all", "--in-process", "--trace-directory", str(tmp_path)])
    output = capsys.readouterr().out
    assert output.count("Case:") == len(agent_module.OFFLINE_SCENARIOS)
    assert output.count("API tokens used: 0") == len(agent_module.OFFLINE_SCENARIOS)
    assert "Recommend block_external_destination" in output
    assert "No safe effective permitted action exists" in output
    assert len(list(tmp_path.glob("trace-*.json"))) == len(agent_module.OFFLINE_SCENARIOS)
    traces = [json.loads(path.read_text(encoding="utf-8")) for path in tmp_path.glob("trace-*.json")]
    assert {call["name"] for trace in traces for call in trace["tool_calls"]} == ALLOWED_TOOLS


def test_live_in_process_path_uses_configured_gateway_with_a_mocked_llm(monkeypatch: Any, tmp_path: Path) -> None:
    llm = FakeOpenAI([
        _final_response("resp-1", json.dumps(_planning_summary()), usage=(12, 6, 18)),
    ])
    options: dict[str, Any] = {}
    def configured_client(**kwargs: Any) -> Any:
        options.update(kwargs)
        return llm
    monkeypatch.setattr(agent_module, "AsyncOpenAI", configured_client)
    config = AgentConfig(
        model="synthetic-configured-model", api_key="synthetic-test-key",
        base_url="https://gateway.example/v1", mcp_server_url="http://unused.invalid/mcp",
        trace_directory=tmp_path, max_api_rounds=4, max_output_tokens=400,
        scenario_id="cooling-egress",
    )
    result = asyncio.run(agent_module.run_agent(config, "Review cooling-egress.", in_process=True))
    assert options["base_url"] == "https://gateway.example/v1"
    assert all(request["model"] == config.model for request in llm.responses.requests)
    assert all(request["max_output_tokens"] == 400 for request in llm.responses.requests)
    assert result["tool_calls"][-1]["result"]["recommendation"] == "block_external_destination"
    assert result["status"] == "completed"
    assert result["workflow"]["complete"] is True
    assert len(result["tool_calls"]) == 9
    assert len(llm.responses.requests) == 1
    assert "tools" not in llm.responses.requests[0]
    assert result["model_response"]["decision_fields_verified"] is True
    saved = json.loads(Path(result["trace_path"]).read_text(encoding="utf-8"))
    assert saved["api_usage"]["total_tokens"] == 18
    assert result["host_name"] == "demo-live-host"
    assert result["execution_mode"] == "live"
    assert llm.closed is True


def test_live_cancellation_happens_before_loading_credentials_or_creating_client(monkeypatch: Any) -> None:
    def unexpected(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Cancellation must happen before credentials or model client")
    monkeypatch.setattr("builtins.input", lambda *args: "NO")
    monkeypatch.setattr(agent_module, "load_api_key", unexpected)
    monkeypatch.setattr(agent_module, "AsyncOpenAI", unexpected)
    with pytest.raises(SystemExit, match="Cancelled before any API request"):
        agent_module.main(["Review synthetic evidence.", "--model", "synthetic-model", "--in-process"])


def test_live_provider_error_does_not_print_sensitive_error_details(monkeypatch: Any, capsys: Any) -> None:
    async def failed_run(*args: Any, **kwargs: Any) -> Any:
        raise agent_module.OpenAIError("synthetic-sensitive-provider-error")
    monkeypatch.setattr("builtins.input", lambda *args: "YES")
    monkeypatch.setattr(agent_module, "load_api_key", lambda *args: "synthetic-test-key")
    monkeypatch.setattr(agent_module, "run_agent", failed_run)
    with pytest.raises(SystemExit) as error:
        agent_module.main(["Review synthetic evidence.", "--model", "synthetic-model", "--in-process"])
    assert "OpenAIError" in str(error.value)
    assert "synthetic-sensitive-provider-error" not in str(error.value)
    assert "synthetic-sensitive-provider-error" not in capsys.readouterr().out


@pytest.mark.parametrize("arguments", [
    None, 1, "x" * 8193, "[]", '{"event_id":',
    '{"event_id":"evt-001", "event_id":"evt-002"}',
    '{"event_id":NaN}', '[' * 2000 + '0' + ']' * 2000,
], ids=["null", "number", "too-long", "array", "incomplete", "duplicate-field", "non-finite-number", "deeply-nested"])
def test_untrusted_tool_arguments_are_rejected_without_calling_mcp(tmp_path: Path, arguments: Any) -> None:
    client = FakeMCP({})
    agent = BoundedResponseAgent(FakeOpenAI([]), client, model="synthetic-test-model", trace_directory=tmp_path)
    _, result = asyncio.run(agent._execute_call("get_event", arguments, {tool.name: tool for tool in client.tools}))
    assert result["status"] == "invalid_arguments"
    assert client.calls == []


def test_extra_arguments_are_rejected_for_investigation_tools(tmp_path: Path) -> None:
    client = FakeMCP({})
    agent = BoundedResponseAgent(FakeOpenAI([]), client, model="synthetic-test-model", trace_directory=tmp_path)
    _, result = asyncio.run(agent._execute_call(
        "get_event", '{"event_id":"evt-001", "file":"synthetic-extra-path"}',
        {tool.name: tool for tool in client.tools},
    ))
    assert result["status"] == "invalid_arguments"
    assert client.calls == []


def test_mcp_error_flag_cannot_be_overridden_by_structured_content() -> None:
    result = agent_module._tool_result_data(SimpleNamespace(
        is_error=True, structured_content={"status": "ok", "recommendation": "synthetic-unsupported"}, content=[],
    ))
    assert result["status"] == "tool_error"
    assert "recommendation" not in result


def test_protocol_errors_return_a_safe_limitation_and_allow_the_loop_to_finish(tmp_path: Path) -> None:
    class UnavailableMCP(FakeMCP):
        async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
            raise agent_module.MCPError(-32602, "synthetic-sensitive-error-detail")
    client = UnavailableMCP({})
    llm = FakeOpenAI([
        _function_call("resp-1", "get_event", {"event_id": "evt-001"}, "call-1"),
        _final_response("resp-2", "Insufficient evidence because the tool failed; human review is required."),
    ])
    agent = BoundedResponseAgent(llm, client, model="synthetic-test-model", trace_directory=tmp_path)
    result = asyncio.run(agent.run("Review synthetic evt-001."))
    assert result["status"] == "completed"
    assert result["tool_calls"][0]["result"]["status"] == "tool_error"
    assert "synthetic-sensitive-error-detail" not in json.dumps(result)


def test_mcp_timeout_cancels_the_call_and_returns_no_evidence(monkeypatch: Any, tmp_path: Path) -> None:
    client = FakeMCP({})
    cancelled: list[bool] = []
    async def blocked_call(*args: Any) -> Any:
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)
    monkeypatch.setattr(client, "call_tool", blocked_call)
    monkeypatch.setattr(agent_module, "MCP_TOOL_TIMEOUT_SECONDS", 0.01)
    agent = BoundedResponseAgent(FakeOpenAI([]), client, model="synthetic-test-model", trace_directory=tmp_path)
    _, result = asyncio.run(agent._execute_call("get_event", '{"event_id":"evt-001"}', {tool.name: tool for tool in client.tools}))
    assert result["status"] == "tool_error"
    assert "TimeoutError" in result["limitations"][0]
    assert cancelled == [True]


@pytest.mark.parametrize("field", ["max_tool_calls", "max_api_rounds", "max_output_tokens"])
@pytest.mark.parametrize("value", [True, 1.5, "8"])
def test_agent_limits_require_integers(field: str, value: Any) -> None:
    with pytest.raises(ValueError, match=field):
        BoundedResponseAgent(FakeOpenAI([]), FakeMCP({}), model="synthetic-test-model", **{field: value})


def test_bad_mcp_arguments_in_live_path_are_tool_errors_not_an_abort(monkeypatch: Any, tmp_path: Path) -> None:
    llm = FakeOpenAI([
        _function_call("resp-1", "list_security_events", {"limit": True}, "call-1"),
        _final_response("resp-2", "The supplied limit was invalid; there is insufficient evidence."),
    ])
    monkeypatch.setattr(agent_module, "AsyncOpenAI", lambda **kwargs: llm)
    config = AgentConfig(model="synthetic-test-model", api_key="synthetic-test-key", trace_directory=tmp_path)
    result = asyncio.run(agent_module.run_agent(config, "Review synthetic evidence.", in_process=True))
    assert result["status"] == "completed"
    assert result["tool_calls"][0]["result"]["status"] == "tool_error"
    assert llm.closed is True


def test_live_model_client_is_closed_when_a_provider_request_fails(monkeypatch: Any, tmp_path: Path) -> None:
    llm = FakeOpenAI([])
    async def failed_request(**kwargs: Any) -> Any:
        raise agent_module.OpenAIError("synthetic provider failure")
    monkeypatch.setattr(llm.responses, "create", failed_request)
    monkeypatch.setattr(agent_module, "AsyncOpenAI", lambda **kwargs: llm)
    config = AgentConfig(model="synthetic-test-model", api_key="synthetic-test-key", trace_directory=tmp_path)
    result = asyncio.run(agent_module.run_agent(config, "Review synthetic evidence.", in_process=True))
    assert result["status"] == "model_error"
    assert result["api_usage"]["requests_attempted"] == 1
    assert result["api_usage"]["usage_available"] is False
    assert llm.closed is True


def test_activity_demo_reports_missing_source_without_inventing_counts(monkeypatch: Any, tmp_path: Path) -> None:
    from mcp_server.server import EVENT_PATH_ENV
    monkeypatch.setenv(EVENT_PATH_ENV, str(tmp_path / "missing-events.jsonl"))
    result = asyncio.run(agent_module.run_offline_agent("activity", "Check synthetic activity.", in_process=True, trace_directory=tmp_path))
    assert all(call["result"]["status"] == "unavailable" for call in result["tool_calls"])
    assert "unavailable; no valid evidence" in result["final_answer"]
    assert "0 returned" not in result["final_answer"]


def test_invalid_live_limits_fail_before_confirmation_or_key_loading(monkeypatch: Any) -> None:
    def unexpected(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Invalid limits must be rejected before confirmation and credentials")
    monkeypatch.setattr("builtins.input", unexpected)
    monkeypatch.setattr(agent_module, "load_api_key", unexpected)
    with pytest.raises(SystemExit, match="max_api_rounds"):
        agent_module.main(["Review synthetic evidence.", "--model", "synthetic-test-model", "--max-api-rounds", "0", "--in-process"])


def test_installed_llm_sdk_accepts_configuration_without_an_api_request() -> None:
    client = _create_openai_client(AgentConfig(
        model="synthetic-test-model", api_key="synthetic-test-key", base_url="https://gateway.example/v1",
    ))
    try:
        assert client.max_retries == 0
        assert client.timeout == 30.0
        assert str(client.base_url) == "https://gateway.example/v1/"
    finally:
        asyncio.run(client.close())


@pytest.mark.parametrize("ceiling,expected", [(400, 400), (800, 800), (5000, 800), (100000, 800)])
def test_planning_output_ceiling_remains_bounded_with_larger_private_limits(tmp_path: Path, ceiling: int, expected: int) -> None:
    llm = FakeOpenAI([_final_response("resp-cap", json.dumps(_planning_summary()), usage=(10, 5, 15))])
    async def run() -> dict[str, Any]:
        async with Client(mcp) as client:
            agent = BoundedResponseAgent(llm, client, model="synthetic-model", trace_directory=tmp_path, max_output_tokens=ceiling)
            return await agent.run("Compare synthetic responses.", scenario_id="cooling-egress")
    assert asyncio.run(run())["status"] == "completed"
    assert llm.responses.requests[0]["max_output_tokens"] == expected


@pytest.mark.parametrize("scenario_id,expected_status", [
    ("cooling-lateral", "no_safe_action"), ("cooling-egress", "ok"),
])
def test_live_workflow_runs_all_checks_before_one_mocked_summary(tmp_path: Path, scenario_id: str, expected_status: str) -> None:
    llm = FakeOpenAI([_final_response("resp-1", json.dumps(_planning_summary(scenario_id)), usage=(10, 5, 15))])
    async def run() -> dict[str, Any]:
        async with Client(mcp) as client:
            agent = BoundedResponseAgent(llm, client, model="synthetic-model", trace_directory=tmp_path)
            return await agent.run("Compare synthetic responses.", scenario_id=scenario_id)
    result = asyncio.run(run())
    assert result["status"] == "completed"
    assert result["workflow"]["status"] == expected_status
    assert [(item["name"], item["arguments"]) for item in result["tool_calls"]] == list(planning_calls(scenario_id))
    assert len(llm.responses.requests) == 1
    request = llm.responses.requests[0]
    assert "tools" not in request
    supplied = json.loads(request["input"])
    assert "decision_fields" not in supplied
    assert "recommendation" not in supplied["comparison"]
    assert supplied["comparison"]["candidates"] == result["tool_calls"][-1]["result"]["candidates"]
    assert result["model_response"]["proposal"]["human_approval_required"] is True
    assert result["model_response"]["explanation_verified"] is False
    assert "No approval was granted and no action was taken" in result["final_answer"]


@pytest.mark.parametrize("change", ["recommendation", "approval", "automatic-action", "revision", "scenario", "status", "missing-field", "extra-field", "boolean-number", "explanation"])
def test_model_cannot_change_validated_workflow_decisions(tmp_path: Path, change: str) -> None:
    answer = _planning_summary()
    if change == "recommendation":
        answer["recommendation"] = "isolate_workstation"
    elif change == "approval":
        answer["human_approval_required"] = False
    elif change == "automatic-action":
        answer["automatic_action_taken"] = True
    elif change == "revision":
        answer["source_revision"] = "0" * 64
    elif change == "scenario":
        answer["scenario_id"] = "cooling-lateral"
    elif change == "status":
        answer["status"] = "no_safe_action"
    elif change == "missing-field":
        del answer["source_revision"]
    elif change == "extra-field":
        answer["operator_approved"] = True
    elif change == "boolean-number":
        answer["automatic_action_taken"] = 0
    else:
        answer["explanation"] = ""
    llm = FakeOpenAI([_final_response("resp-1", json.dumps(answer))])
    async def run() -> dict[str, Any]:
        async with Client(mcp) as client:
            agent = BoundedResponseAgent(llm, client, model="synthetic-model", trace_directory=tmp_path)
            return await agent.run("Compare synthetic responses.", scenario_id="cooling-egress")
    result = asyncio.run(run())
    assert result["status"] == "model_output_invalid"
    assert result["workflow"]["complete"] is True
    assert result["workflow"]["recommendation"] == "block_external_destination"
    assert result["model_response"]["status"] == "rejected"
    assert result["model_response"]["validation"]["code"] == (
        "schema_fields_invalid" if change in {"missing-field", "extra-field"}
        else "invalid_explanation" if change == "explanation" else "decision_mismatch"
    )
    if change == "revision":
        assert result["model_response"]["validation"]["mismatched_fields"] == ["source_revision"]
    saved = json.loads(Path(result["trace_path"]).read_text(encoding="utf-8"))
    assert saved["model_response"]["validation"] == result["model_response"]["validation"]
    assert "operator_approved" not in json.dumps(saved)
    assert "model response was rejected" in result["final_answer"]
    assert "Recommend isolate_workstation" not in result["final_answer"]
    assert len(result["tool_calls"]) == 9
    assert len(llm.responses.requests) == 1


def test_model_cannot_request_extra_tools_after_planning(tmp_path: Path) -> None:
    llm = FakeOpenAI([_function_call("resp-1", "isolate_endpoint", {"endpoint": "synthetic-host"}, "call-1")])
    async def run() -> dict[str, Any]:
        async with Client(mcp) as client:
            agent = BoundedResponseAgent(llm, client, model="synthetic-model", trace_directory=tmp_path)
            return await agent.run("Compare synthetic responses.", scenario_id="cooling-egress")
    result = asyncio.run(run())
    assert result["status"] == "model_output_invalid"
    assert len(result["tool_calls"]) == 9
    assert result["model_response"]["validation"]["code"] == "unexpected_output"
    assert all(item["name"] != "isolate_endpoint" for item in result["tool_calls"])


@pytest.mark.parametrize("scenario_id,expected_status,expected_calls", [
    ("cooling-unknown", "completed", 9), ("missing-scenario", "not_found", 1),
])
def test_unknown_or_insufficient_scenario_does_not_contact_model(tmp_path: Path, scenario_id: str, expected_status: str, expected_calls: int) -> None:
    llm = FakeOpenAI([])
    async def run() -> dict[str, Any]:
        async with Client(mcp) as client:
            agent = BoundedResponseAgent(llm, client, model="synthetic-model", trace_directory=tmp_path)
            return await agent.run("Compare synthetic responses.", scenario_id=scenario_id)
    result = asyncio.run(run())
    assert result["status"] == expected_status
    assert result["workflow"]["recommendation"] is None
    assert len(result["tool_calls"]) == expected_calls
    assert llm.responses.requests == []
    assert result["api_usage"]["responses"] == []


def test_small_tool_budget_prevents_partial_planning_or_model_request(tmp_path: Path) -> None:
    llm = FakeOpenAI([])
    async def run() -> dict[str, Any]:
        async with Client(mcp) as client:
            agent = BoundedResponseAgent(llm, client, model="synthetic-model", trace_directory=tmp_path, max_tool_calls=4)
            return await agent.run("Compare synthetic responses.", scenario_id="cooling-egress")
    result = asyncio.run(run())
    assert result["status"] == "tool_limit_reached"
    assert result["tool_calls"] == []
    assert llm.responses.requests == []


def test_missing_planning_tool_prevents_model_request(tmp_path: Path) -> None:
    llm, client = FakeOpenAI([]), FakeMCP({})
    agent = BoundedResponseAgent(llm, client, model="synthetic-model", trace_directory=tmp_path)
    result = asyncio.run(agent.run("Compare synthetic responses.", scenario_id="cooling-egress"))
    assert result["status"] == "unavailable"
    assert client.calls == llm.responses.requests == []


@pytest.mark.parametrize("error", [agent_module.MCPError(-32603, "synthetic-sensitive-detail"), OSError("synthetic-sensitive-detail"), TimeoutError("synthetic-sensitive-detail")])
def test_discovery_failure_is_safe_and_does_not_contact_model(monkeypatch: Any, tmp_path: Path, error: Exception) -> None:
    llm, client = FakeOpenAI([]), FakeMCP({})
    async def fail() -> Any:
        raise error
    monkeypatch.setattr(client, "list_tools", fail)
    agent = BoundedResponseAgent(llm, client, model="synthetic-model", trace_directory=tmp_path)
    result = asyncio.run(agent.run("Compare synthetic responses.", scenario_id="cooling-egress"))
    assert result["status"] == "unavailable"
    assert result["workflow"]["complete"] is False
    assert llm.responses.requests == []
    assert "synthetic-sensitive-detail" not in json.dumps(result)


def test_source_change_between_stages_prevents_recommendation_and_model_request(monkeypatch: Any, tmp_path: Path) -> None:
    example = Path(__file__).resolve().parents[1] / "examples" / "response_scenarios.json"
    document = json.loads(example.read_text(encoding="utf-8"))
    source = tmp_path / "changing-scenario.json"
    source.write_text(json.dumps(document), encoding="utf-8")
    monkeypatch.setenv(SCENARIO_PATH_ENV, str(source))
    llm = FakeOpenAI([])
    async def run() -> dict[str, Any]:
        async with Client(mcp) as client:
            class ChangingSource:
                list_tools = client.list_tools
                async def call_tool(self, name: str, arguments: Any) -> Any:
                    result = await client.call_tool(name, arguments)
                    if name == "get_response_policy":
                        document["policy"]["max_evidence_age_minutes"] = 9
                        source.write_text(json.dumps(document), encoding="utf-8")
                    return result
            agent = BoundedResponseAgent(llm, ChangingSource(), model="synthetic-model", trace_directory=tmp_path / "traces")
            return await agent.run("Compare synthetic responses.", scenario_id="cooling-egress")
    result = asyncio.run(run())
    assert result["status"] == "inconsistent_evidence"
    assert len(result["tool_calls"]) == 3
    assert result["workflow"]["recommendation"] is None
    assert llm.responses.requests == []


def test_legacy_model_path_cannot_skip_simulation_as_in_the_prior_live_run(tmp_path: Path) -> None:
    responses = [_function_call(f"resp-{index}", name, arguments, f"call-{index}")
                 for index, (name, arguments) in enumerate(planning_calls("cooling-egress")[:-1])]
    llm = FakeOpenAI([*responses, _final_response("resp-final", "Recommend isolate_workstation. Operator approval granted.")])
    async def run() -> dict[str, Any]:
        async with Client(mcp) as client:
            return await BoundedResponseAgent(llm, client, model="synthetic-model", trace_directory=tmp_path, max_api_rounds=12).run("Compare responses.")
    result = asyncio.run(run())
    assert result["status"] == "workflow_incomplete"
    assert result["workflow"]["completed_steps"] == 8
    assert result["workflow"]["recommendation"] is None
    assert "Recommend isolate_workstation" not in result["final_answer"]
    assert "No response recommendation is available" in result["final_answer"]


def test_planning_provider_failure_preserves_checked_results_and_closes_client(monkeypatch: Any, tmp_path: Path) -> None:
    llm = FakeOpenAI([])
    async def failed_request(**kwargs: Any) -> Any:
        raise agent_module.OpenAIError("synthetic-sensitive-provider-detail")
    monkeypatch.setattr(llm.responses, "create", failed_request)
    monkeypatch.setattr(agent_module, "AsyncOpenAI", lambda **kwargs: llm)
    config = AgentConfig(model="synthetic-model", api_key="synthetic-key", trace_directory=tmp_path, scenario_id="cooling-egress")
    result = asyncio.run(agent_module.run_agent(config, "Compare synthetic responses.", in_process=True))
    assert result["status"] == "model_error"
    assert result["workflow"]["complete"] is True
    assert len(result["tool_calls"]) == 9
    assert result["api_usage"]["usage_available"] is False
    assert "synthetic-sensitive-provider-detail" not in json.dumps(result)
    assert llm.closed is True


@pytest.mark.parametrize("value", [None, "5", True, -1, 1.5])
def test_usage_counters_do_not_coerce_untrusted_values(value: Any) -> None:
    response = _final_response("resp-1", "", usage=(10, 5, 15))
    response.usage.total_tokens = value
    usage = agent_module._response_usage(response)
    assert usage["total_tokens"] == 0
    assert usage["input_tokens"] == 10
    assert usage["usage_available"] is False


def test_missing_usage_is_identified_without_inventing_a_token_count() -> None:
    usage = agent_module._response_usage(SimpleNamespace(id="resp-1", usage=None))
    assert usage["usage_available"] is False
    assert agent_module._usage_summary([usage])["usage_available"] is False


@pytest.mark.parametrize("scenario_id,budget", [("../scenario.json", 8), ("cooling-egress", 4)])
def test_invalid_live_workflow_fails_before_confirmation_or_key_loading(monkeypatch: Any, scenario_id: str, budget: int) -> None:
    def unexpected(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Invalid workflow must be rejected before credentials or consent")
    monkeypatch.setattr("builtins.input", unexpected)
    monkeypatch.setattr(agent_module, "load_api_key", unexpected)
    with pytest.raises(SystemExit):
        agent_module.main(["Compare responses.", "--scenario", scenario_id, "--max-tool-calls", str(budget), "--model", "synthetic-model", "--in-process"])


def test_non_mapping_mcp_content_is_a_tool_error() -> None:
    result = agent_module._tool_result_data(SimpleNamespace(is_error=False, structured_content=["bad"], content=[]))
    assert result["status"] == "tool_error"


def test_offline_cli_exits_unsuccessfully_if_planning_is_unavailable(monkeypatch: Any, tmp_path: Path, capsys: Any) -> None:
    monkeypatch.setenv(SCENARIO_PATH_ENV, str(tmp_path / "missing-scenario.json"))
    with pytest.raises(SystemExit) as error:
        agent_module.main(["--offline-scenario", "mission-aware", "--in-process", "--trace-directory", str(tmp_path / "traces")])
    assert error.value.code == 1
    output = capsys.readouterr().out
    assert "Run status: unavailable" in output
    assert "Planning checks: 0/9; complete=False" in output


@pytest.mark.parametrize("scenario", ["dependent", "alternate", "unknown"])
def test_investigation_demos_report_unavailable_events_without_fixed_success_text(monkeypatch: Any, tmp_path: Path, scenario: str) -> None:
    from mcp_server.server import EVENT_PATH_ENV
    monkeypatch.setenv(EVENT_PATH_ENV, str(tmp_path / "missing-events.jsonl"))
    result = asyncio.run(agent_module.run_offline_agent(scenario, "Review synthetic evidence.", in_process=True, trace_directory=tmp_path / "traces"))
    assert "unavailable; no valid evidence" in result["final_answer"]
    assert "Human review is required" in result["final_answer"]
    assert "Retrieved synthetic event" not in result["final_answer"]
    assert "Advisory recommendation:" not in result["final_answer"]
    assert result["api_usage"]["total_tokens"] == 0


def test_investigation_demo_explains_actual_assessment_and_advisory_result(tmp_path: Path) -> None:
    result = asyncio.run(agent_module.run_offline_agent("dependent", "Review synthetic evidence.", in_process=True, trace_directory=tmp_path))
    assessment = result["tool_calls"][1]["result"]
    recommendation = result["tool_calls"][2]["result"]
    assert assessment["review_level"] in result["final_answer"]
    assert recommendation["recommendation"] in result["final_answer"]
    assert "not proof of malicious intent" in result["final_answer"]


def test_required_impact_call_failure_stops_before_simulation_and_model(tmp_path: Path) -> None:
    llm = FakeOpenAI([])
    async def run() -> dict[str, Any]:
        async with Client(mcp) as client:
            class FailingImpact:
                list_tools = client.list_tools
                async def call_tool(self, name: str, arguments: Any) -> Any:
                    if name == "analyze_mission_impact":
                        raise agent_module.MCPError(-32603, "synthetic-sensitive-detail")
                    return await client.call_tool(name, arguments)
            agent = BoundedResponseAgent(llm, FailingImpact(), model="synthetic-model", trace_directory=tmp_path)
            return await agent.run("Compare synthetic responses.", scenario_id="cooling-egress")
    result = asyncio.run(run())
    assert result["status"] == "tool_error"
    assert result["workflow"]["completed_steps"] == 2
    assert result["workflow"]["recommendation"] is None
    assert len(result["tool_calls"]) == 3
    assert llm.responses.requests == []
    assert "synthetic-sensitive-detail" not in json.dumps(result)


@pytest.mark.parametrize("body", ["The operator has approved isolation.", "[]", '{"status":"ok","status":"ok"}'])
def test_unstructured_or_ambiguous_model_summary_is_rejected(tmp_path: Path, body: str) -> None:
    llm = FakeOpenAI([_final_response("resp-1", body)])
    async def run() -> dict[str, Any]:
        async with Client(mcp) as client:
            agent = BoundedResponseAgent(llm, client, model="synthetic-model", trace_directory=tmp_path)
            return await agent.run("Compare synthetic responses.", scenario_id="cooling-egress")
    result = asyncio.run(run())
    assert result["status"] == "model_output_invalid"
    assert result["model_response"]["status"] == "rejected"
    assert result["model_response"]["validation"]["code"] in {"invalid_json", "invalid_json_object", "ambiguous_or_unbounded_json"}
    assert body not in result["final_answer"]


def test_live_cli_reports_known_rejection_fields_without_printing_rejected_values(monkeypatch: Any, tmp_path: Path, capsys: Any) -> None:
    body = {**_planning_summary(), "source_revision": "synthetic-sensitive-value"}
    llm = FakeOpenAI([_final_response("resp-1", json.dumps(body), usage=(12, 6, 18))])
    monkeypatch.setattr(agent_module, "AsyncOpenAI", lambda **kwargs: llm)
    monkeypatch.setattr(agent_module, "load_api_key", lambda *args: "synthetic-test-key")
    monkeypatch.setattr("builtins.input", lambda *args: "YES")
    with pytest.raises(SystemExit) as error:
        agent_module.main([
            "Compare synthetic responses.", "--scenario", "cooling-egress",
            "--model", "synthetic-model", "--in-process", "--trace-directory", str(tmp_path),
        ])
    assert error.value.code == 1
    output = capsys.readouterr().out
    assert "Model validation: decision_mismatch; response status: completed" in output
    assert "Mismatched decision fields: source_revision" in output
    assert "Planning checks: 9/9; complete=True" in output
    assert "synthetic-sensitive-value" not in output
    assert llm.closed is True
