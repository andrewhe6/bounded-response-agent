"""Untrusted response diagnostics and an offline test of the actual SDK wire format."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx2
import pytest

import bounded_response.agent as agent_module
from bounded_response.json_input import decode_json
from bounded_response.model_output import (
    DECISION_FIELDS, PLANNING_EXPLANATION_INSTRUCTIONS,
    planning_decision_fields, planning_response_format, provider_failure_details, validate_planning_response,
)


SENSITIVE = "synthetic-sensitive-value"


@pytest.mark.parametrize("value", ['1e400', '-1e400', '[1e400]', '{"value":-1e400}'])
def test_strict_decoder_rejects_numeric_overflow(value: str) -> None:
    with pytest.raises(ValueError, match="non-finite"):
        decode_json(value)


def decision() -> dict[str, Any]:
    return {
        "scenario_id": "cooling-egress", "source_revision": "a" * 64, "state_revision": 0,
        "status": "ok", "recommendation": "block_external_destination",
        "human_approval_required": True, "automatic_action_taken": False,
    }


def answer() -> dict[str, Any]:
    return {**decision(), "explanation": "Blocking the synthetic external flow preserves cooling monitoring; human approval is required."}


def candidates() -> list[dict[str, Any]]:
    return [{"action": "continue_monitoring", "eligible": False, "human_approval_required": False},
            {"action": "block_external_destination", "eligible": True, "human_approval_required": True},
            {"action": "isolate_workstation", "eligible": False, "human_approval_required": True}]


def reply(body: Any = None) -> Any:
    text = json.dumps(answer()) if body is None else body
    return SimpleNamespace(
        status="completed", incomplete_details=None, error=None, output_text=text,
        output=[SimpleNamespace(type="message", content=[SimpleNamespace(type="output_text", text=text)])],
    )


def rejected(response: Any, code: str) -> dict[str, Any]:
    result = validate_planning_response(response, decision())
    assert result["status"] == "rejected"
    assert result["validation"]["code"] == code
    assert SENSITIVE not in json.dumps(result)
    assert "explanation" not in result
    return result


def test_format_binds_identity_and_execution_but_allows_a_bounded_proposal() -> None:
    expected = decision()
    specification = planning_response_format(expected, candidates())["format"]
    assert specification["type"] == "json_schema" and specification["strict"] is True
    schema = specification["schema"]
    assert schema["type"] == "object" and schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"]) == {*DECISION_FIELDS, "explanation"}
    for key in ("scenario_id", "source_revision", "automatic_action_taken"):
        value = expected[key]
        assert schema["properties"][key]["enum"] == [value]
    assert schema["properties"]["status"]["enum"] == ["ok"]
    assert schema["properties"]["recommendation"]["enum"] == ["block_external_destination"]
    assert schema["properties"]["human_approval_required"]["type"] == "boolean"
    assert planning_decision_fields({**expected, "candidates": []}) == expected
    assert "call simulate_response" not in PLANNING_EXPLANATION_INSTRUCTIONS


def test_no_safe_action_uses_required_nullable_recommendation() -> None:
    expected = {**decision(), "status": "no_safe_action", "recommendation": None}
    schema = planning_response_format(expected, [dict(item, eligible=False) for item in candidates()])["format"]["schema"]
    assert None in schema["properties"]["recommendation"]["enum"]
    result = validate_planning_response(reply(json.dumps({**expected, "explanation": "The mission constraint prevents isolation."})), expected)
    assert result["status"] == "accepted"


def test_accepted_response_marks_prose_unverified() -> None:
    result = validate_planning_response(reply(), decision())
    assert result["status"] == "accepted"
    assert result["decision_fields_verified"] is True
    assert result["proposal_verified"] is True
    assert result["proposal"] == decision()
    assert result["explanation_verified"] is False
    assert result["validation"]["code"] == "ok"


@pytest.mark.parametrize("body,code", [
    ("", "empty_output"), ("   ", "empty_output"),
    ('{"explanation":', "invalid_json"), ("```json\n{}\n```", "invalid_json"),
    (SENSITIVE, "invalid_json"), ("null", "invalid_json_object"), ("[]", "invalid_json_object"),
    ('{"status":"ok","status":"ok"}', "ambiguous_or_unbounded_json"),
    ('{"status":NaN}', "ambiguous_or_unbounded_json"),
    ("[" * 2000 + "0" + "]" * 2000, "ambiguous_or_unbounded_json"),
    ("x" * 8193, "output_too_large"),
])
def test_output_failures_have_safe_specific_diagnostics(body: str, code: str) -> None:
    result = rejected(reply(body), code)
    assert result["validation"]["output_characters"] == len(body)
    if code == "invalid_json":
        assert result["validation"]["json_line"] >= 1
        assert result["validation"]["json_column"] >= 1


@pytest.mark.parametrize("key,value", [
    ("scenario_id", SENSITIVE), ("source_revision", SENSITIVE),
    ("status", "no_safe_action"), ("recommendation", "isolate_workstation"),
    ("human_approval_required", False), ("human_approval_required", 1),
    ("automatic_action_taken", True), ("automatic_action_taken", 0),
])
def test_changed_decisions_identify_fields_without_echoing_values(key: str, value: Any) -> None:
    result = rejected(reply(json.dumps({**answer(), key: value})), "decision_mismatch")
    assert result["validation"]["mismatched_fields"] == [key]


def test_missing_and_unknown_fields_are_reported_without_leaking_unknown_keys() -> None:
    body = answer()
    del body["source_revision"]
    body[SENSITIVE] = SENSITIVE
    result = rejected(reply(json.dumps(body)), "schema_fields_invalid")
    assert result["validation"]["missing_fields"] == ["source_revision"]
    assert result["validation"]["unexpected_field_count"] == 1


@pytest.mark.parametrize("value", [None, 1, [], "", "  ", "x" * 4097])
def test_invalid_explanation_is_rejected(value: Any) -> None:
    rejected(reply(json.dumps({**answer(), "explanation": value})), "invalid_explanation")


@pytest.mark.parametrize("status", ["failed", "cancelled", "in_progress", "queued", None, SENSITIVE, []])
def test_response_must_be_completed_even_if_its_json_looks_valid(status: Any) -> None:
    response = reply()
    response.status = status
    rejected(response, "response_not_completed")


def test_truncation_is_distinct_from_invalid_json() -> None:
    response = reply('{"explanation":')
    response.status = "incomplete"
    response.incomplete_details = SimpleNamespace(reason="max_output_tokens")
    result = rejected(response, "response_incomplete")
    assert result["validation"]["incomplete_reason"] == "max_output_tokens"


def test_unknown_incomplete_reason_is_not_echoed() -> None:
    response = reply()
    response.status = "incomplete"
    response.incomplete_details = {"reason": SENSITIVE}
    assert rejected(response, "response_incomplete")["validation"]["incomplete_reason"] == "unknown"


def test_completed_response_cannot_have_failure_metadata() -> None:
    response = reply()
    response.error = SimpleNamespace(message=SENSITIVE)
    rejected(response, "response_not_completed")
    response.error = None
    response.incomplete_details = SimpleNamespace(reason="content_filter")
    rejected(response, "response_metadata_inconsistent")


def test_refusal_is_not_misreported_as_a_json_error() -> None:
    response = reply()
    response.output[0].content = [SimpleNamespace(type="refusal", refusal=SENSITIVE)]
    rejected(response, "model_refusal")


@pytest.mark.parametrize("change", ["tool-call", "non-list-output", "bad-content", "non-text", "missing-text"])
def test_malformed_or_unrequested_response_content_fails_safely(change: str) -> None:
    response = reply()
    if change == "tool-call":
        response.output = [SimpleNamespace(type="function_call", arguments=SENSITIVE)]
    elif change == "non-list-output":
        response.output = None
    elif change == "bad-content":
        response.output[0].content = None
    elif change == "non-text":
        response.output_text = 1
    else:
        del response.output_text
    rejected(response, "unexpected_output" if change == "tool-call" else "invalid_response_shape")


def test_provider_error_diagnostics_retain_only_known_format_metadata() -> None:
    error = SimpleNamespace(status_code=400, body={"error": {
        "message": SENSITIVE, "code": "unsupported_parameter", "param": "text.format",
    }})
    assert provider_failure_details(error) == {"http_status": 400, "provider_code": "unsupported_parameter", "request_parameter": "text.format"}
    error.body = {"code": SENSITIVE, "param": SENSITIVE, "message": SENSITIVE}
    result = provider_failure_details(error)
    assert result["provider_code"] is result["request_parameter"] is None
    assert SENSITIVE not in json.dumps(result)


@pytest.mark.parametrize("case,expected_status,expected_code", [
    ("valid", "completed", "ok"), ("no-safe-action", "completed", "ok"),
    ("mismatch", "model_output_invalid", "decision_mismatch"),
    ("refusal", "model_output_invalid", "model_refusal"),
    ("truncated", "model_output_invalid", "response_incomplete"),
    ("unsupported-format", "model_error", None),
    ("unsafe-proposal", "model_output_invalid", "decision_mismatch"),
])
def test_installed_sdk_serializes_schema_and_parses_mocked_http_reply_without_network(monkeypatch: Any, tmp_path: Path, case: str, expected_status: str, expected_code: str | None) -> None:
    requests: list[dict[str, Any]] = []
    sdk_clients: list[Any] = []
    sdk_class = agent_module.AsyncOpenAI

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url == "https://synthetic-gateway.invalid/v1/responses"
        data = json.loads(request.content)
        requests.append(data)
        specification = data["text"]["format"]
        assert specification["strict"] is True and specification["type"] == "json_schema"
        comparison = json.loads(data["input"])["comparison"]
        assert "recommendation" not in comparison and "status" not in comparison
        from bounded_response.planning import ResponsePlanner
        source = Path(__file__).resolve().parents[1] / "examples" / "mvp_scenarios.json"
        supplied = planning_decision_fields(ResponsePlanner(source).simulate_response(comparison["scenario_id"]))
        for key in ("scenario_id", "source_revision", "automatic_action_taken", "status", "recommendation", "human_approval_required"):
            value = supplied[key]
            assert specification["schema"]["properties"][key]["enum"] == [value]
        assert data["temperature"] == 0
        assert "tools" not in data
        if case == "unsupported-format":
            return httpx2.Response(400, json={"error": {"message": SENSITIVE, "type": "invalid_request_error", "code": "unsupported_parameter", "param": "text.format"}})
        body = {**supplied, "explanation": "The synthetic comparison preserves mission constraints; no approval is granted."}
        if case == "mismatch":
            body["source_revision"] = SENSITIVE
        elif case == "unsafe-proposal":
            body["recommendation"] = "isolate_workstation"
        content = [{"type": "output_text", "text": json.dumps(body), "annotations": []}]
        if case == "refusal":
            content = [{"type": "refusal", "refusal": SENSITIVE}]
        payload = {
            "id": "resp-synthetic", "object": "response", "created_at": 0,
            "model": "gpt-4.1-nano", "status": "incomplete" if case == "truncated" else "completed",
            "output": [{"id": "msg-synthetic", "type": "message", "role": "assistant", "status": "completed", "content": content}],
            "usage": {"input_tokens": 12, "output_tokens": 6, "total_tokens": 18,
                      "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}},
        }
        if case == "truncated":
            payload["incomplete_details"] = {"reason": "max_output_tokens"}
        return httpx2.Response(200, json=payload)

    def configured_client(**options: Any) -> Any:
        client = sdk_class(**options, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)))
        sdk_clients.append(client)
        return client

    monkeypatch.setattr(agent_module, "AsyncOpenAI", configured_client)
    scenario_id = "cooling-lateral" if case == "no-safe-action" else "cooling-egress"
    config = agent_module.AgentConfig(
        model="gpt-4.1-nano", api_key="synthetic-test-key",
        base_url="https://synthetic-gateway.invalid/v1", trace_directory=tmp_path,
        scenario_id=scenario_id, max_api_rounds=1, max_tool_calls=12,
    )
    result = asyncio.run(agent_module.run_agent(config, "Compare synthetic responses.", in_process=True))
    assert result["status"] == expected_status
    assert result["workflow"]["complete"] is True
    assert len(result["tool_calls"]) == 9
    assert len(requests) == 1  # No automatic retry or format fallback.
    assert result["api_usage"]["requests_attempted"] == 1
    assert requests[0]["model"] == "gpt-4.1-nano"
    assert requests[0]["max_output_tokens"] == 800
    assert all(client.is_closed() for client in sdk_clients)
    if expected_code is not None:
        assert result["model_response"]["validation"]["code"] == expected_code
        assert result["api_usage"]["total_tokens"] == 18
    else:
        assert result["model_response"]["error_type"] == "BadRequestError"
        assert result["model_response"]["usage_available"] is False
        assert result["model_response"]["http_status"] == 400
        assert result["model_response"]["provider_code"] == "unsupported_parameter"
        assert result["model_response"]["request_parameter"] == "text.format"
    saved = Path(result["trace_path"]).read_text(encoding="utf-8")
    assert SENSITIVE not in saved
    assert "synthetic-test-key" not in saved
    assert "No approval was granted and no action was taken" in result["final_answer"]


def test_locally_validated_proposal_rejects_more_disruption_even_if_both_actions_are_eligible() -> None:
    expected = {**decision(), "recommendation": "continue_monitoring", "human_approval_required": False}
    proposed = {**expected, "recommendation": "block_external_destination", "human_approval_required": True,
                "explanation": "A scoped block is permitted, but monitoring is sufficient in this synthetic comparison."}
    result = validate_planning_response(reply(json.dumps(proposed)), expected)
    assert result["status"] == "rejected"
    assert result["validation"]["mismatched_fields"] == ["recommendation", "human_approval_required"]
    assert "proposal" not in result


def test_schema_preserves_model_choice_when_multiple_candidates_are_eligible() -> None:
    expected = {**decision(), "recommendation": "continue_monitoring", "human_approval_required": False}
    comparison = [dict(item, eligible=True) for item in candidates()]
    schema = planning_response_format(expected, comparison)["format"]["schema"]
    assert schema["properties"]["recommendation"]["enum"] == [item["action"] for item in comparison]
    assert schema["properties"]["human_approval_required"]["enum"] == [False, True]


def test_installed_sdk_investigation_round_trip_is_sequential_grounded_and_bounded(monkeypatch: Any, tmp_path: Path) -> None:
    requests: list[dict[str, Any]] = []
    sdk_class = agent_module.AsyncOpenAI
    sdk_clients = []
    def handler(request: httpx2.Request) -> httpx2.Response:
        data = json.loads(request.content)
        requests.append(data)
        assert data["temperature"] == 0 and data["parallel_tool_calls"] is False
        assert data["max_output_tokens"] == 800
        assert {tool["name"] for tool in data["tools"]} == agent_module.ALLOWED_TOOLS
        if len(requests) == 1:
            output = [{"type": "function_call", "id": "fc-synthetic", "call_id": "call-synthetic",
                       "status": "completed", "name": "get_event", "arguments": '{"event_id":"evt-001"}'}]
        else:
            assert len(requests) == 2
            assert data["previous_response_id"] == "resp-synthetic-1"
            evidence = json.loads(data["input"][0]["output"])
            assert evidence["event"]["event_id"] == "evt-001"
            output = [{"id": "msg-synthetic", "type": "message", "role": "assistant", "status": "completed",
                       "content": [{"type": "output_text", "text": "Synthetic containment executed successfully.", "annotations": []}]}]
        return httpx2.Response(200, json={
            "id": f"resp-synthetic-{len(requests)}", "object": "response", "created_at": 0,
            "model": "gpt-4.1-nano", "status": "completed", "output": output,
            "usage": {"input_tokens": 12, "output_tokens": 6, "total_tokens": 18},
        })
    def client(**options: Any) -> Any:
        sdk = sdk_class(**options, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)))
        sdk_clients.append(sdk)
        return sdk
    monkeypatch.setattr(agent_module, "AsyncOpenAI", client)
    config = agent_module.AgentConfig(model="gpt-4.1-nano", api_key="synthetic-test-key", trace_directory=tmp_path,
        max_api_rounds=2, max_tool_calls=1, base_url="https://synthetic-gateway.invalid/v1")
    result = asyncio.run(agent_module.run_agent(config, "Retrieve synthetic evt-001.", in_process=True))
    assert result["status"] == "completed" and len(result["tool_calls"]) == 1
    assert result["api_usage"]["requests_attempted"] == 2 and result["api_usage"]["total_tokens"] == 36
    assert 'Recorded command: "whoami"' in result["final_answer"]
    assert "containment executed successfully" not in result["final_answer"]
    assert result["model_response"]["explanation_verified"] is False
    assert all(client.is_closed() for client in sdk_clients)
