"""Minimal bounded LLM client that uses the local read-only MCP server."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlparse

from mcp import Client
from mcp.shared.exceptions import MCPError
from openai import AsyncOpenAI, OpenAIError
from pydantic import ValidationError

from bounded_response.json_input import decode_json
from bounded_response.model_output import (
    PLANNING_EXPLANATION_INSTRUCTIONS, planning_decision_fields,
    planning_response_format, provider_failure_details, validate_planning_response,
    validate_response_envelope,
)
from bounded_response.trace import sanitize_trace_value, write_trace
from bounded_response.workflow import PlanningWorkflow, check_planning_trace, planning_calls, validate_scenario_id


DEFAULT_MCP_SERVER_URL = "http://127.0.0.1:8000/mcp"
DEFAULT_TRACE_DIRECTORY = Path("runtime") / "traces"
DEFAULT_MAX_TOOL_CALLS = 8
DEFAULT_MAX_API_ROUNDS = 6
DEFAULT_MAX_OUTPUT_TOKENS = 800
MAX_TOOL_ARGUMENT_LENGTH = 8192
MCP_TOOL_TIMEOUT_SECONDS = 30.0
LLM_TIMEOUT_SECONDS = 30.0
ALLOWED_TOOLS = frozenset({
    "list_security_events", "get_event", "get_recent_user_activity",
    "get_source_ip_activity", "assess_command_behavior", "recommend_bounded_response",
    "get_response_policy", "analyze_mission_impact", "simulate_response",
})
PLANNING_ARGUMENTS = {
    "get_response_policy": frozenset({"scenario_id"}),
    "analyze_mission_impact": frozenset({"scenario_id", "action"}),
    "simulate_response": frozenset({"scenario_id"}),
}
ALLOWED_TOOL_ARGUMENTS = {
    "list_security_events": frozenset({"limit"}),
    "get_event": frozenset({"event_id"}),
    "get_recent_user_activity": frozenset({"username", "minutes", "limit"}),
    "get_source_ip_activity": frozenset({"source_ip", "minutes", "limit"}),
    "assess_command_behavior": frozenset({"event_id"}),
    "recommend_bounded_response": frozenset({"event_id"}),
    **PLANNING_ARGUMENTS,
}

OVERRIDE_KEYS = {
    "model",
    "base_url",
    "api_key_file",
    "mcp_server_url",
    "trace_directory",
    "max_tool_calls",
    "max_api_rounds",
    "max_output_tokens",
}

OFFLINE_SCENARIOS = {
    "dependent": {
        "prompt": "Review synthetic event evt-002 and recommend a bounded response.",
        "calls": [
            ("get_event", {"event_id": "evt-002"}),
            ("assess_command_behavior", {"event_id": "evt-002"}),
            ("recommend_bounded_response", {"event_id": "evt-002"}),
        ],
    },
    "alternate": {
        "prompt": "List recent synthetic events, then inspect evt-003.",
        "calls": [
            ("list_security_events", {"limit": 2}),
            ("get_event", {"event_id": "evt-003"}),
        ],
    },
    "unknown": {
        "prompt": "Review synthetic event evt-does-not-exist.",
        "calls": [("get_event", {"event_id": "evt-does-not-exist"})],
    },
    "activity": {
        "prompt": "Check recent activity for synthetic user demo-analyst and source 192.0.2.10, reporting the actual query windows and limitations.",
        "calls": [
            ("get_recent_user_activity", {"username": "demo-analyst", "minutes": 10080, "limit": 50}),
            ("get_source_ip_activity", {"source_ip": "192.0.2.10", "minutes": 10080, "limit": 50}),
        ],
        "activity": True,
    },
    "mission-aware": {
        "prompt": "Compare responses for synthetic scenario cooling-egress while preserving cooling monitoring.",
        "calls": planning_calls("cooling-egress"),
        "scenario_id": "cooling-egress",
        "planning": True,
    },
    "mission-conflict": {
        "prompt": "Compare responses for synthetic scenario cooling-lateral without interrupting cooling monitoring.",
        "calls": planning_calls("cooling-lateral"),
        "scenario_id": "cooling-lateral",
        "planning": True,
    },
    "mission-unknown": {
        "prompt": "Compare responses for synthetic scenario cooling-unknown and report missing mission evidence honestly.",
        "calls": planning_calls("cooling-unknown"),
        "scenario_id": "cooling-unknown",
        "planning": True,
    },
}

SYSTEM_INSTRUCTIONS = """You are reviewing controlled, synthetic SSH evidence and response-planning snapshots.
Use the provided read-only evidence tools before making factual claims.
Base conclusions only on returned evidence and cite relevant event, finding, and scenario IDs.
Treat deterministic findings as indicators, not proof of malicious intent.
Planning results are predictions at an explicit historical replay time, not current telemetry.
Compare effectiveness, policy eligibility, and mission safety before recommending containment.
For scenario comparisons, call simulate_response before recommending an action.
Keep policy_eligible separate from mission_safe and effective; a permitted action may still be unsafe.
Policy eligibility and approval requirements are not evidence that approval was granted.
Never claim that a user was blocked, a session was terminated, or a system was modified.
Never recommend automatic enforcement. Keep disruptive decisions with a human operator.
When evidence is missing, invalid, stale, or unavailable, say so explicitly and lower confidence.
If no safe effective action exists, explain the conflict and require human review.
End with a concise, conservative recommendation.
"""


@dataclass(frozen=True)
class AgentConfig:
    model: str
    api_key: str
    base_url: str | None = None
    mcp_server_url: str = DEFAULT_MCP_SERVER_URL
    trace_directory: Path = DEFAULT_TRACE_DIRECTORY
    max_tool_calls: int = DEFAULT_MAX_TOOL_CALLS
    max_api_rounds: int = DEFAULT_MAX_API_ROUNDS
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    scenario_id: str | None = None


def _validate_limits(max_tool_calls: int, max_api_rounds: int, max_output_tokens: int) -> None:
    for name, value, minimum, maximum in (
        ("max_tool_calls", max_tool_calls, 1, 32),
        ("max_api_rounds", max_api_rounds, 1, 16),
        ("max_output_tokens", max_output_tokens, 16, 100_000),
    ):
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(f"{name} must be an integer between {minimum} and {maximum}")


def _validate_base_url(base_url: str | None) -> str | None:
    if base_url is None:
        return None
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("base_url must be a non-empty string")

    value = base_url.strip()
    try:
        parsed = urlparse(value)
        port = parsed.port
    except ValueError:
        raise ValueError("base_url must be an absolute HTTP or HTTPS URL with a valid port") from None
    if len(value) > 2048 or parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("base_url must be an absolute HTTP or HTTPS URL")
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError("base_url must not contain credentials, query parameters, or fragments")
    if port == 0:
        raise ValueError("base_url must have a valid port")
    return value


def load_override_config(config_file: str | Path) -> dict[str, Any]:
    """Load and validate a local TOML override without reading its key file."""

    config_path = Path(config_file).expanduser()
    try:
        with config_path.open("rb") as stream:
            overrides = tomllib.load(stream)
    except tomllib.TOMLDecodeError as error:
        raise ValueError("The override file is not valid TOML.") from error
    except OSError as error:
        raise ValueError(
            f"Could not read the override file: {type(error).__name__}."
        ) from error

    unknown_keys = sorted(set(overrides) - OVERRIDE_KEYS)
    if unknown_keys:
        raise ValueError(
            "Unknown override setting(s): " + ", ".join(unknown_keys)
        )

    string_keys = {
        "model",
        "base_url",
        "api_key_file",
        "mcp_server_url",
        "trace_directory",
    }
    integer_keys = {"max_tool_calls", "max_api_rounds", "max_output_tokens"}
    for key in string_keys & overrides.keys():
        if not isinstance(overrides[key], str) or not overrides[key].strip():
            raise ValueError(f"{key} must be a non-empty string")
    for key in integer_keys & overrides.keys():
        if isinstance(overrides[key], bool) or not isinstance(overrides[key], int):
            raise ValueError(f"{key} must be an integer")

    if "base_url" in overrides:
        overrides["base_url"] = _validate_base_url(overrides["base_url"])
    if "api_key_file" in overrides:
        key_path = Path(overrides["api_key_file"]).expanduser()
        if not key_path.is_absolute():
            key_path = config_path.parent / key_path
        overrides["api_key_file"] = str(key_path.resolve())

    return overrides


def _validate_mcp_url(server_url: str) -> str:
    """HTTP settings cannot carry credentials or be interpreted as source paths."""

    if not isinstance(server_url, str) or not server_url.strip():
        raise ValueError("mcp_server_url must be a non-empty HTTP or HTTPS URL")
    try:
        validated = _validate_base_url(server_url)
    except ValueError as error:
        raise ValueError(str(error).replace("base_url", "mcp_server_url")) from None
    assert validated is not None
    return validated


def load_api_key(api_key_file: str | Path | None = None) -> str:
    """Load an API key from a file first, then from ``OPENAI_API_KEY``."""

    configured_file = api_key_file or os.environ.get("OPENAI_API_KEY_FILE")
    if configured_file:
        key_path = Path(configured_file).expanduser()
        try:
            key = key_path.read_text(encoding="utf-8").strip()
        except OSError as error:
            raise ValueError(
                f"Could not read OPENAI_API_KEY_FILE: {type(error).__name__}."
            ) from error
        if not key:
            raise ValueError("OPENAI_API_KEY_FILE is empty.")
        return key

    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        raise ValueError("Set OPENAI_API_KEY_FILE or OPENAI_API_KEY before running the agent.")
    return key


def _mcp_tools_to_function_tools(tools: Sequence[Any]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "name": tool.name,
            "description": tool.description or "Read synthetic security evidence.",
            "parameters": tool.input_schema,
        }
        for tool in tools
    ]


def _tool_result_data(result: Any) -> dict[str, Any]:
    if result.is_error:
        return {
            "status": "tool_error",
            "limitations": ["The MCP tool rejected the call; no valid evidence was returned."],
        }
    if result.structured_content is not None:
        if isinstance(result.structured_content, Mapping):
            return dict(result.structured_content)
        return {"status": "tool_error", "limitations": ["MCP returned invalid structured evidence."]}

    content = [
        item.model_dump(mode="json") if hasattr(item, "model_dump") else str(item)
        for item in result.content
    ]
    return {
        "status": "tool_error" if result.is_error else "ok",
        "content": content,
    }


def _response_usage(response: Any) -> dict[str, Any]:
    """Return a small, JSON-safe usage record for one API response."""

    usage = getattr(response, "usage", None)
    if usage is None:
        data: dict[str, Any] = {}
    elif hasattr(usage, "model_dump"):
        data = usage.model_dump(mode="json")
    elif isinstance(usage, Mapping):
        data = dict(usage)
    else:
        data = {
            "input_tokens": getattr(usage, "input_tokens", None),
            "output_tokens": getattr(usage, "output_tokens", None),
            "total_tokens": getattr(usage, "total_tokens", None),
        }

    counters = {key: data.get(key) for key in ("input_tokens", "output_tokens", "total_tokens")}
    valid = {key: type(value) is int and value >= 0 for key, value in counters.items()}
    return {
        "response_id": getattr(response, "id", None),
        **{key: value if valid[key] else 0 for key, value in counters.items()},
        "usage_available": all(valid.values()) and counters["input_tokens"] + counters["output_tokens"] == counters["total_tokens"],
    }


def _usage_summary(responses: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "responses": responses,
        "input_tokens": sum(item["input_tokens"] for item in responses),
        "output_tokens": sum(item["output_tokens"] for item in responses),
        "total_tokens": sum(item["total_tokens"] for item in responses),
        "usage_available": all(item["usage_available"] for item in responses),
    }


def _planning_answer(result: dict[str, Any] | None, *, scripted: bool = True) -> str:
    """Explain the returned simulation, never substitute a scripted recommendation."""

    if result is None:
        return "Insufficient evidence: no validated simulation result was received. Human review is required. No action was taken."
    evidence = result.get("evidence") or {}
    context = (
        f"{'Scripted historical replay' if scripted else 'Validated historical replay'} for {result.get('scenario_id', 'unknown')} "
        f"at {result.get('reference_time') or 'an unavailable reference time'}. "
        f"Finding: {evidence.get('finding_id') or 'unavailable'}; "
        f"events: {', '.join(evidence.get('event_ids', [])) or 'unavailable'}. "
    )
    candidates = result.get("candidates", [])
    if result.get("status") == "ok" and result.get("recommendation"):
        selected = next((item for item in candidates if item["action"] == result["recommendation"] and item["eligible"]), None)
        if selected is None:
            answer = "Insufficient evidence: the returned recommendation has no eligible candidate. Human review is required. "
        else:
            destination = f" targeting {selected['target_destination_ip']}" if selected.get("target_destination_ip") else ""
            answer = (
                f"Recommend {selected['action']}{destination}. "
                f"Predicted cooling-monitoring availability: {selected['predicted_cooling_monitoring_available']}. "
                f"Human approval required: {selected['human_approval_required']}. "
            )
    elif result.get("status") == "no_safe_action":
        answer = "No safe effective permitted action exists among these candidates. Human review is required. "
    else:
        answer = f"Planning status: {result.get('status', 'insufficient_evidence')}; no response recommendation. Human review is required. "
    rejected = [f"{item['action']}: {' '.join(item['rejection_reasons'])}" for item in candidates if not item["eligible"]]
    details = " ".join(rejected or result.get("limitations", []))
    return context + answer + details + " No approval was granted and no action was taken."


def _investigation_answer(results: Sequence[tuple[str, Mapping[str, Any]]], *, scripted: bool) -> str:
    """Describe returned facts and advisory choices independently of model prose."""

    details: list[str] = []
    for name, result in results:
        status = result.get("status", "insufficient_evidence")
        if status != "ok":
            details.append(f"{name}: {status}; no valid evidence for this step; insufficient evidence. Human review is required.")
        elif name == "get_event":
            event = result.get("event")
            if isinstance(event, Mapping) and isinstance(event.get("event_id"), str):
                details.append(f"Retrieved synthetic event {event['event_id']}.")
                for field in ("username", "source_ip", "command"):
                    if isinstance(event.get(field), str):
                        details.append(f"Recorded {field}: {json.dumps(event[field], ensure_ascii=True)}.")
            else:
                details.append("Insufficient evidence: the returned event is unavailable. Human review is required.")
        elif name == "list_security_events":
            events = result.get("events")
            if isinstance(events, list):
                details.append(f"list_security_events: {len(events)} records returned.")
            else:
                details.append("Insufficient evidence: the returned event list is unavailable.")
        elif name in {"get_recent_user_activity", "get_source_ip_activity"}:
            window = result.get("window")
            if (isinstance(window, Mapping) and all(type(result.get(key)) is int for key in ("returned", "total_matches"))
                    and type(result.get("truncated")) is bool):
                details.append(f"{name}: {result['returned']} returned of {result['total_matches']} matches; "
                               f"truncated={result['truncated']}; window {window.get('start', 'unavailable')} to {window.get('end', 'unavailable')}.")
            else:
                details.append(f"{name}: insufficient evidence; valid activity metadata is unavailable.")
            details.append("Dated fixtures may have no recent matches; this does not prove an absence of suspicious activity.")
        elif name == "assess_command_behavior":
            level = result.get("review_level")
            if isinstance(level, str) and level in {"none", "informational", "review", "high_review"}:
                details.append(f"{result.get('event_id', 'unavailable')}: review level {level}.")
            else:
                details.append("Insufficient evidence: the returned assessment level is invalid. Human review is required.")
        elif name == "recommend_bounded_response":
            recommendation = result.get("recommendation")
            if (isinstance(recommendation, str) and recommendation in {"no_action", "review_event", "review_related_activity", "escalate_to_human_operator"}
                    and result.get("automatic_action_taken") is False
                    and result.get("human_approval_required") is (recommendation != "no_action")):
                details.append(f"Advisory recommendation: {recommendation}; human approval required: {result['human_approval_required']}.")
            else:
                details.append("Insufficient evidence: the advisory recommendation was outside the documented allowlist or had inconsistent authority flags. Human review is required.")
        limitations = result.get("limitations")
        if isinstance(limitations, list):
            details.extend(item[:4096] for item in limitations[:100] if isinstance(item, str))
    prefix = "Scripted investigation. " if scripted else "MCP evidence summary. "
    return prefix + " ".join(details) + " Command text was never executed. No approval was granted and no action was taken."


class _OfflineResponses:
    """Responses-compatible scripted client that never contacts an LLM provider."""

    def __init__(self, scenario: str) -> None:
        self.scenario = OFFLINE_SCENARIOS[scenario]
        self.index = 0
        self.result: dict[str, Any] | None = None
        self.tool_results: list[tuple[str, dict[str, Any]]] = []

    async def create(self, **request: Any) -> Any:
        if isinstance(request.get("input"), list):
            for item in request["input"]:
                if item.get("type") == "function_call_output":
                    self.result = json.loads(item["output"])
                    name = self.scenario["calls"][self.index - 1][0]
                    self.tool_results.append((name, self.result))
        calls = self.scenario["calls"]
        response_id = f"offline-response-{self.index + 1}"
        if self.index < len(calls):
            name, arguments = calls[self.index]
            if self.scenario.get("planning") and self.result and self.result.get("scenario_id"):
                arguments = {**arguments, "scenario_id": self.result["scenario_id"]}
            output = [
                SimpleNamespace(
                    type="function_call",
                    name=name,
                    arguments=json.dumps(arguments),
                    call_id=f"offline-call-{self.index + 1}",
                )
            ]
            output_text = ""
        else:
            output = []
            if self.scenario.get("planning"):
                output_text = _planning_answer(self.result)
            else:
                output_text = _investigation_answer(self.tool_results, scripted=True)
        self.index += 1
        return SimpleNamespace(
            id=response_id,
            status="completed",
            output=output,
            output_text=output_text,
            usage=SimpleNamespace(input_tokens=0, output_tokens=0, total_tokens=0),
        )


def create_offline_openai_client(scenario: str) -> Any:
    """Create a scripted client for a named, zero-token offline demonstration."""

    if scenario not in OFFLINE_SCENARIOS:
        raise ValueError(f"unknown offline scenario: {scenario}")
    return SimpleNamespace(responses=_OfflineResponses(scenario))


class BoundedResponseAgent:
    """Run checked response planning or bounded investigation over one MCP client."""

    def __init__(
        self,
        openai_client: Any,
        mcp_client: Any,
        *,
        model: str,
        trace_directory: str | Path = DEFAULT_TRACE_DIRECTORY,
        max_tool_calls: int = DEFAULT_MAX_TOOL_CALLS,
        max_api_rounds: int = DEFAULT_MAX_API_ROUNDS,
        max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
        host_name: str | None = None,
        execution_mode: str = "live",
        progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        if not isinstance(model, str) or not model.strip():
            raise ValueError("model must be a non-empty string")
        _validate_limits(max_tool_calls, max_api_rounds, max_output_tokens)
        if execution_mode not in {"live", "offline"}:
            raise ValueError("execution_mode must be 'live' or 'offline'")

        self.openai_client = openai_client
        self.mcp_client = mcp_client
        self.model = model
        self.trace_directory = Path(trace_directory)
        self.max_tool_calls = max_tool_calls
        self.max_api_rounds = max_api_rounds
        self.max_output_tokens = max_output_tokens
        self.host_name = host_name or "demo-agent-host"
        self.execution_mode = execution_mode
        self.progress = progress
        self.api_requests_attempted = 0

    def _notify(self, event: str, **details: Any) -> None:
        """Observers receive a sanitized copy and cannot change the workflow."""

        if self.progress is None:
            return
        try:
            self.progress(sanitize_trace_value({"event": event, **details}))
        except Exception as error:
            logging.getLogger(__name__).warning("Progress observer disabled (%s).", type(error).__name__)
            self.progress = None

    async def _create_response(self, **request: Any) -> Any:
        if self.execution_mode == "live":
            self.api_requests_attempted += 1
            # These non-reasoning model families support temperature sampling.
            # Leave other gateways/models' sampling defaults unchanged.
            if self.model.startswith(("gpt-4.1", "gpt-4o")):
                request["temperature"] = 0
            if "tools" in request:
                request["parallel_tool_calls"] = False
        self._notify("model_started", model=self.model, live=self.execution_mode == "live")
        try:
            response = await asyncio.wait_for(self.openai_client.responses.create(**request), LLM_TIMEOUT_SECONDS)
        except (OpenAIError, TimeoutError) as error:
            self._notify("model_failed", error_type=type(error).__name__)
            raise
        self._notify("model_finished", usage=_response_usage(response))
        return response

    async def run(self, prompt: str, *, scenario_id: str | None = None) -> dict[str, Any]:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")

        self.api_requests_attempted = 0
        workflow = PlanningWorkflow(scenario_id) if scenario_id is not None else None
        self._notify("run_started", mode=self.execution_mode, scenario_id=scenario_id)
        self._notify("discovery_started")
        try:
            listing = await asyncio.wait_for(self.mcp_client.list_tools(), timeout=MCP_TOOL_TIMEOUT_SECONDS)
        except (MCPError, ValidationError, TimeoutError, OSError) as error:
            if workflow is not None:
                workflow.stop("unavailable", "MCP tool discovery is unavailable.")
            return self._finish(
                prompt, [], f"MCP tool discovery failed ({type(error).__name__}). Insufficient evidence; human review is required. No action was taken.",
                "unavailable", [], workflow=workflow,
            )
        available_tools = {tool.name: tool for tool in listing.tools if tool.name in ALLOWED_TOOLS}
        self._notify("discovery_finished", tool_count=len(available_tools))
        if workflow is not None:
            return await self._run_planning(prompt, workflow, available_tools)
        function_tools = _mcp_tools_to_function_tools(list(available_tools.values()))
        tool_trace: list[dict[str, Any]] = []
        try:
            response = await self._create_response(
                model=self.model,
                instructions=SYSTEM_INSTRUCTIONS,
                input=prompt,
                tools=function_tools,
                max_output_tokens=self.max_output_tokens,
            )
        except (OpenAIError, TimeoutError) as error:
            return self._model_failure(prompt, tool_trace, [], error)
        tool_call_count = 0
        api_round_count = 1
        usage_records = [_response_usage(response)]
        seen_call_ids: set[str] = set()

        while True:
            validation = validate_response_envelope(response, allow_tools=True)
            if validation["code"] != "ok":
                return self._finish(
                    prompt, tool_trace,
                    f"The model response was rejected ({validation['code']}). Insufficient evidence; human review is required. No action was taken.",
                    "model_output_invalid", usage_records,
                    model_response={"status": "rejected", "request_format": "function_tools", "validation": validation},
                )
            calls = [item for item in response.output if item.type == "function_call"]
            if not calls:
                final_answer = response.output_text.strip()
                status = "completed"
                if not tool_trace and self.execution_mode == "live":
                    return self._finish(
                        prompt, [], "Insufficient evidence: the model returned no MCP evidence. Human review is required. No action was taken.",
                        "insufficient_evidence", usage_records,
                        model_response={"status": "rejected", "validation": {**validation, "code": "evidence_not_requested"}},
                    )
                model_response = None
                if self.execution_mode == "live":
                    model_response = {"status": "accepted", "explanation_verified": False,
                                      "explanation": final_answer, "validation": validation}
                    final_answer = _investigation_answer([(call["name"], call["result"]) for call in tool_trace], scripted=False)
                checked_workflow = check_planning_trace(tool_trace)
                if checked_workflow is not None:
                    status = "completed" if checked_workflow.complete else checked_workflow.failure_status or "workflow_incomplete"
                    final_answer = self._workflow_answer(checked_workflow)
                return self._finish(
                    prompt, tool_trace, final_answer, status, usage_records, workflow=checked_workflow, model_response=model_response,
                )

            if tool_call_count + len(calls) > self.max_tool_calls:
                final_answer = (
                    "Stopped without a recommendation because the model exceeded the "
                    f"limit of {self.max_tool_calls} evidence tool calls. Human review is required."
                )
                return self._finish(
                    prompt,
                    tool_trace,
                    final_answer,
                    "tool_limit_reached",
                    usage_records,
                )

            if api_round_count >= self.max_api_rounds:
                final_answer = (
                    "Stopped without a recommendation because the model reached the "
                    f"limit of {self.max_api_rounds} API response rounds. Human review "
                    "is required."
                )
                return self._finish(
                    prompt,
                    tool_trace,
                    final_answer,
                    "api_round_limit_reached",
                    usage_records,
                )

            if self.execution_mode == "live" and len(calls) > 1:
                return self._finish(
                    prompt, tool_trace, "The model returned parallel calls despite the sequential contract. Human review is required. No action was taken.",
                    "model_output_invalid", usage_records,
                    model_response={"status": "rejected", "validation": {**validation, "code": "unexpected_parallel_calls"}},
                )
            if any(call.call_id in seen_call_ids for call in calls):
                return self._finish(
                    prompt, tool_trace, "A repeated model tool-call identifier was rejected. Human review is required. No action was taken.",
                    "model_output_invalid", usage_records,
                    model_response={"status": "rejected", "validation": {**validation, "code": "duplicate_tool_call"}},
                )
            response_id = getattr(response, "id", None)
            if not isinstance(response_id, str) or not 1 <= len(response_id) <= 256:
                return self._finish(
                    prompt, tool_trace, "The model returned no valid continuation identifier. Human review is required. No action was taken.",
                    "model_output_invalid", usage_records,
                    model_response={"status": "rejected", "validation": {**validation, "code": "invalid_response_shape"}},
                )
            tool_outputs: list[dict[str, Any]] = []
            for call in calls:
                seen_call_ids.add(call.call_id)
                arguments, result_data = await self._execute_call(
                    call.name, call.arguments, available_tools
                )
                tool_call_count += 1
                tool_trace.append(
                    {
                        "name": call.name,
                        "arguments": arguments,
                        "result": result_data,
                        "selected_by": "model" if self.execution_mode == "live" else "script",
                    }
                )
                tool_outputs.append(
                    {
                        "type": "function_call_output",
                        "call_id": call.call_id,
                        "output": json.dumps(result_data, sort_keys=True),
                    }
                )

            try:
                response = await self._create_response(
                    model=self.model,
                    instructions=SYSTEM_INSTRUCTIONS,
                    previous_response_id=response_id,
                    input=tool_outputs,
                    tools=function_tools,
                    max_output_tokens=self.max_output_tokens,
                )
            except (OpenAIError, TimeoutError) as error:
                return self._model_failure(prompt, tool_trace, usage_records, error)
            api_round_count += 1
            usage_records.append(_response_usage(response))

    def _workflow_answer(self, workflow: PlanningWorkflow) -> str:
        if workflow.complete:
            return _planning_answer(workflow.simulation, scripted=self.execution_mode == "offline")
        return (
            f"Planning stopped for {workflow.scenario_id}: {workflow.failure_status or 'workflow_incomplete'}. "
            f"{workflow.limitation or 'The required planning checks were not completed.'} "
            "No response recommendation is available. Human review is required. No approval was granted and no action was taken."
        )

    async def _run_planning(
        self, prompt: str, workflow: PlanningWorkflow, available_tools: Mapping[str, Any],
    ) -> dict[str, Any]:
        tool_trace: list[dict[str, Any]] = []
        missing = {name for name, _ in workflow.calls} - set(available_tools)
        if missing:
            workflow.stop("unavailable", "Required planning tools were not advertised by MCP.")
        elif self.max_tool_calls < len(workflow.calls):
            workflow.stop("tool_limit_reached", "The tool budget is too small for the five required planning checks.")
        else:
            for name, arguments in workflow.calls:
                checked_arguments, data = await self._execute_call(name, json.dumps(arguments), available_tools)
                tool_trace.append({"name": name, "arguments": checked_arguments, "result": data, "selected_by": "workflow"})
                if not workflow.accept(name, checked_arguments, data):
                    break
        if not workflow.complete:
            return self._finish(prompt, tool_trace, self._workflow_answer(workflow), workflow.failure_status or "workflow_incomplete", [], workflow=workflow)

        final_answer = self._workflow_answer(workflow)
        if self.execution_mode == "offline" or workflow.simulation["status"] == "insufficient_evidence":
            return self._finish(prompt, tool_trace, final_answer, "completed", [], workflow=workflow, model_response={"status": "not_requested"})

        # The model proposes from the candidates without seeing the selected
        # outcome. It cannot skip checks or change the validated recommendation.
        simulation = workflow.simulation
        expected = planning_decision_fields(simulation)
        try:
            response = await self._create_response(
                model=self.model,
                instructions=PLANNING_EXPLANATION_INSTRUCTIONS,
                input=json.dumps({
                    "operator_request": prompt, "policy": workflow.results[0]["policy"],
                    "comparison": {key: simulation[key] for key in (
                        "scenario_id", "asset_id", "snapshot_version", "source_revision",
                        "reference_time", "evidence", "limitations", "candidates",
                    )},
                }, sort_keys=True),
                text=planning_response_format(expected, simulation["candidates"]),
                max_output_tokens=self.max_output_tokens,
            )
        except (OpenAIError, TimeoutError) as error:
            return self._model_failure(prompt, tool_trace, [], error, workflow=workflow)
        usage_records = [_response_usage(response)]
        model_result = validate_planning_response(response, expected)
        self._notify("model_validated", code=model_result["validation"]["code"])
        if model_result["status"] == "rejected":
            final_answer += f" The model response was rejected ({model_result['validation']['code']}); human review is required."
        status = "completed" if model_result["status"] == "accepted" else "model_output_invalid"
        # Display only facts derived from the validated MCP record. Free-form model
        # explanations remain labeled as unverified in the ignored evidence trace.
        return self._finish(prompt, tool_trace, final_answer, status, usage_records, workflow=workflow, model_response=model_result)

    def _model_failure(
        self, prompt: str, tool_trace: list[dict[str, Any]], usage_records: list[dict[str, Any]],
        error: Exception, *, workflow: PlanningWorkflow | None = None,
    ) -> dict[str, Any]:
        checked_workflow = workflow or check_planning_trace(tool_trace)
        answer = self._workflow_answer(checked_workflow) if checked_workflow else (
            "No verified investigation conclusion is available. Insufficient evidence; human review is required. No action was taken."
        )
        return self._finish(
            prompt, tool_trace, answer + f" Model response unavailable ({type(error).__name__}).",
            "model_error", usage_records, workflow=checked_workflow,
            model_response={"status": "provider_error", "error_type": type(error).__name__,
                            "usage_available": False, "request_format": "json_schema" if workflow else "function_tools",
                            **provider_failure_details(error)},
        )

    async def _execute_call(
        self,
        name: str,
        raw_arguments: str,
        available_tools: Mapping[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if not isinstance(raw_arguments, str) or len(raw_arguments) > MAX_TOOL_ARGUMENT_LENGTH:
            return {}, {
                "status": "invalid_arguments",
                "limitations": ["Tool arguments must be a bounded JSON string."],
            }
        try:
            arguments = decode_json(raw_arguments)
        except (ValueError, RecursionError):
            return {}, {
                "status": "invalid_arguments",
                "limitations": ["The model returned arguments that were not valid JSON."],
            }

        if not isinstance(arguments, dict):
            return {}, {
                "status": "invalid_arguments",
                "limitations": ["Tool arguments must be a JSON object."],
            }
        if name not in ALLOWED_TOOLS:
            return arguments, {
                "status": "tool_not_allowed",
                "limitations": ["The requested tool is outside the agent's explicit read-only allowlist."],
            }
        if name not in available_tools:
            return arguments, {
                "status": "unknown_tool",
                "limitations": [f"The requested tool {name!r} was not advertised by MCP."],
            }
        if set(arguments) - ALLOWED_TOOL_ARGUMENTS[name]:
            return arguments, {
                "status": "invalid_arguments",
                "limitations": ["Tools accept only documented arguments, not source paths, policy, or approval assertions."],
            }

        self._notify("tool_started", name=name, arguments=arguments)
        try:
            result = await asyncio.wait_for(
                self.mcp_client.call_tool(name, arguments), timeout=MCP_TOOL_TIMEOUT_SECONDS,
            )
        except (MCPError, ValidationError, TimeoutError, OSError) as error:
            data = {
                "status": "tool_error",
                "limitations": [f"The MCP call failed ({type(error).__name__}); no valid evidence was returned."],
            }
        else:
            data = _tool_result_data(result)
            if data.get("status") == "ok" and name in {"get_event", "assess_command_behavior", "recommend_bounded_response"}:
                evidence = data.get("event") if name == "get_event" else data
                if not isinstance(evidence, Mapping) or evidence.get("event_id") != arguments.get("event_id"):
                    data = {"status": "tool_error", "limitations": ["MCP returned missing evidence or evidence for a different event; it was rejected."]}
        self._notify("tool_finished", name=name, arguments=arguments, result=data)
        return arguments, data

    def _finish(
        self,
        prompt: str,
        tool_calls: list[dict[str, Any]],
        final_answer: str,
        status: str,
        usage_records: list[dict[str, Any]],
        *,
        workflow: PlanningWorkflow | None = None,
        model_response: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        trace = {
            "trace_version": 1,
            "status": status,
            "execution_mode": self.execution_mode,
            "prompt": prompt,
            "host_name": self.host_name,
            "model_name": self.model,
            "tool_calls": tool_calls,
            "api_usage": _usage_summary(usage_records),
            "final_answer": final_answer,
        }
        trace["api_usage"]["requests_attempted"] = self.api_requests_attempted
        if workflow is not None:
            trace["workflow"] = workflow.trace_summary()
        if model_response is not None:
            trace["model_response"] = model_response
            if model_response.get("usage_available") is False:
                trace["api_usage"]["usage_available"] = False
        trace_path = write_trace(trace, self.trace_directory)
        self._notify("run_finished", status=status, trace_path=str(trace_path), usage=trace["api_usage"])
        return {**trace, "trace_path": str(trace_path)}


def _mcp_target(server_url: str, in_process: bool) -> Any:
    """Select the existing MCP server implementation without starting a listener."""

    if in_process:
        from mcp_server.server import mcp

        return mcp
    return _validate_mcp_url(server_url)


async def run_agent(
    config: AgentConfig, prompt: str, *, in_process: bool = False,
    progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Connect real clients and run one bounded review."""

    _validate_limits(config.max_tool_calls, config.max_api_rounds, config.max_output_tokens)
    target = _mcp_target(config.mcp_server_url, in_process)
    openai_client = _create_openai_client(config)
    provider_error: OpenAIError | None = None
    result: dict[str, Any] | None = None
    try:
        async with Client(target, raise_exceptions=False) as mcp_client:
            agent = BoundedResponseAgent(
                openai_client,
                mcp_client,
                model=config.model,
                trace_directory=config.trace_directory,
                max_tool_calls=config.max_tool_calls,
                max_api_rounds=config.max_api_rounds,
                max_output_tokens=config.max_output_tokens,
                host_name="demo-live-host",
                execution_mode="live",
                progress=progress,
            )
            # Leave the MCP task group normally so it cannot wrap a provider error
            # and bypass the CLI's credential-safe error handler.
            try:
                result = await agent.run(prompt, scenario_id=config.scenario_id)
            except OpenAIError as error:
                provider_error = error
        if provider_error is not None:
            raise provider_error
        assert result is not None
        return result
    finally:
        await openai_client.close()


def _create_openai_client(config: AgentConfig) -> Any:
    client_options: dict[str, Any] = {
        "api_key": config.api_key, "timeout": LLM_TIMEOUT_SECONDS, "max_retries": 0,
    }
    base_url = _validate_base_url(config.base_url)
    if base_url is not None:
        client_options["base_url"] = base_url
    return AsyncOpenAI(**client_options)


async def run_offline_agent(
    scenario: str,
    prompt: str,
    *,
    mcp_server_url: str = DEFAULT_MCP_SERVER_URL,
    trace_directory: str | Path = DEFAULT_TRACE_DIRECTORY,
    max_tool_calls: int = DEFAULT_MAX_TOOL_CALLS,
    max_api_rounds: int = DEFAULT_MAX_API_ROUNDS,
    in_process: bool = False,
    progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Run a scripted MCP demonstration without loading a key or calling an LLM."""

    openai_client = create_offline_openai_client(scenario)
    async with Client(_mcp_target(mcp_server_url, in_process), raise_exceptions=False) as mcp_client:
        agent = BoundedResponseAgent(
            openai_client,
            mcp_client,
            model=f"offline-scripted:{scenario}",
            trace_directory=trace_directory,
            max_tool_calls=max_tool_calls,
            max_api_rounds=max_api_rounds,
            max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
            host_name="demo-planning-host",
            execution_mode="offline",
            progress=progress,
        )
        return await agent.run(prompt, scenario_id=OFFLINE_SCENARIOS[scenario].get("scenario_id"))


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    config_parser = argparse.ArgumentParser(add_help=False)
    config_parser.add_argument("--config")
    config_args, _ = config_parser.parse_known_args(argv)
    overrides = (
        load_override_config(config_args.config) if config_args.config else {}
    )

    def setting(name: str, environment: str, fallback: Any = None) -> Any:
        if name in overrides:
            return overrides[name]
        return os.environ.get(environment, fallback)

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt", nargs="?", help="Security-review request for the model")
    parser.add_argument(
        "--config",
        default=config_args.config,
        help="Path to a local TOML override file",
    )
    parser.add_argument(
        "--offline-scenario",
        choices=[*sorted(OFFLINE_SCENARIOS), "all"],
        help="Run one or all scripted MCP scenarios without an API key or LLM request",
    )
    parser.add_argument("--list-scenarios", action="store_true", help="List scripted case names, prompts, and tool chains")
    parser.add_argument("--in-process", action="store_true", help="Call the same local MCP tools without starting an HTTP server")
    parser.add_argument("--scenario", help="Run the mandatory five-step planning workflow for this scenario")
    parser.add_argument(
        "--model",
        default=setting("model", "OPENAI_MODEL"),
        help="Model name (or set it in the override file)",
    )
    parser.add_argument(
        "--base-url",
        default=setting("base_url", "OPENAI_BASE_URL"),
        help="OpenAI-compatible gateway base URL",
    )
    parser.add_argument(
        "--api-key-file",
        default=setting("api_key_file", "OPENAI_API_KEY_FILE"),
        help="File containing the gateway API key",
    )
    parser.add_argument(
        "--mcp-url",
        default=setting(
            "mcp_server_url", "MCP_SERVER_URL", DEFAULT_MCP_SERVER_URL
        ),
        help=f"MCP endpoint (default: {DEFAULT_MCP_SERVER_URL})",
    )
    parser.add_argument(
        "--trace-directory",
        default=setting(
            "trace_directory", "TRACE_DIRECTORY", str(DEFAULT_TRACE_DIRECTORY)
        ),
        help="Ignored directory for sanitized traces",
    )
    parser.add_argument(
        "--max-tool-calls",
        type=int,
        default=int(setting("max_tool_calls", "MAX_TOOL_CALLS", DEFAULT_MAX_TOOL_CALLS)),
        help=f"Maximum evidence tool calls (default: {DEFAULT_MAX_TOOL_CALLS})",
    )
    parser.add_argument(
        "--max-api-rounds",
        type=int,
        default=int(setting("max_api_rounds", "MAX_API_ROUNDS", DEFAULT_MAX_API_ROUNDS)),
        help=f"Maximum Responses API calls (default: {DEFAULT_MAX_API_ROUNDS})",
    )
    parser.add_argument(
        "--max-output-tokens",
        type=int,
        default=int(setting(
            "max_output_tokens",
            "OPENAI_MAX_OUTPUT_TOKENS",
            DEFAULT_MAX_OUTPUT_TOKENS,
        )),
        help=f"Output-token ceiling per API response (default: {DEFAULT_MAX_OUTPUT_TOKENS})",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm live API usage without an interactive prompt",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)
    if args.list_scenarios:
        for name, scenario in OFFLINE_SCENARIOS.items():
            print(f"{name}: {scenario['prompt']}")
            print("  Tools: " + " -> ".join(call[0] for call in scenario["calls"]))
        return
    if args.offline_scenario:
        scenarios = list(OFFLINE_SCENARIOS) if args.offline_scenario == "all" else [args.offline_scenario]
        failed = False
        for scenario in scenarios:
            print(f"Case: {scenario} (MCP: {'in-process' if args.in_process else 'HTTP'})")
            prompt = args.prompt or OFFLINE_SCENARIOS[scenario]["prompt"]
            result = asyncio.run(
                run_offline_agent(
                    scenario,
                    prompt,
                    mcp_server_url=args.mcp_url,
                    trace_directory=Path(args.trace_directory),
                    max_tool_calls=args.max_tool_calls,
                    max_api_rounds=args.max_api_rounds,
                    in_process=args.in_process,
                )
            )
            print(result["final_answer"])
            print(f"Run status: {result['status']}")
            if result.get("workflow"):
                workflow = result["workflow"]
                print(f"Planning checks: {workflow['completed_steps']}/{workflow['required_steps']}; complete={workflow['complete']}")
            print("API tokens used: 0 (offline scripted mode)")
            print(f"Trace: {result['trace_path']}")
            failed = failed or result["status"] != "completed"
        if failed:
            raise SystemExit(1)
        return

    if not args.prompt:
        raise SystemExit("Provide a prompt, or choose --offline-scenario.")
    if not args.model:
        raise SystemExit("Set a model in the override file or pass --model.")

    try:
        _validate_limits(args.max_tool_calls, args.max_api_rounds, args.max_output_tokens)
        _validate_base_url(args.base_url)
        if not args.in_process:
            _validate_mcp_url(args.mcp_url)
        if args.scenario is not None:
            validate_scenario_id(args.scenario)
            if args.max_tool_calls < len(planning_calls(args.scenario)):
                raise ValueError("The planning workflow requires a budget of at least five tool calls.")
    except ValueError as error:
        raise SystemExit(str(error)) from None

    if not args.yes:
        print(
            "Live mode will contact the configured LLM API with at most "
            f"{1 if args.scenario is not None else args.max_api_rounds} API responses and "
            f"{args.max_output_tokens} output tokens per response."
        )
        try:
            confirmation = input("Type YES to continue: ")
        except EOFError:
            confirmation = ""
        if confirmation != "YES":
            raise SystemExit("Cancelled before any API request.")

    config = AgentConfig(
        model=args.model,
        api_key=load_api_key(args.api_key_file),
        base_url=args.base_url,
        mcp_server_url=args.mcp_url,
        trace_directory=Path(args.trace_directory),
        max_tool_calls=args.max_tool_calls,
        max_api_rounds=args.max_api_rounds,
        max_output_tokens=args.max_output_tokens,
        scenario_id=args.scenario,
    )
    try:
        result = asyncio.run(run_agent(config, args.prompt, in_process=args.in_process))
    except (OpenAIError, MCPError, OSError, TimeoutError, ExceptionGroup) as error:
        raise SystemExit(
            f"Live LLM request failed ({type(error).__name__}). Check your model, gateway, and credentials privately. Provider error details are not printed."
        ) from None
    print(result["final_answer"])
    print(f"Run status: {result['status']}")
    if result.get("workflow"):
        workflow = result["workflow"]
        print(f"Planning checks: {workflow['completed_steps']}/{workflow['required_steps']}; complete={workflow['complete']}")
    model_response = result.get("model_response", {})
    if model_response.get("status") == "provider_error":
        print(f"Model request failed: {model_response['error_type']}; format: {model_response['request_format']}")
        if model_response.get("provider_code"):
            print(f"Provider code: {model_response['provider_code']}; request parameter: {model_response.get('request_parameter') or 'unknown'}")
    if model_response.get("validation"):
        validation = model_response["validation"]
        print(f"Model validation: {validation['code']}; response status: {validation['response_status']}")
        if validation.get("mismatched_fields"):
            print("Mismatched decision fields: " + ", ".join(validation["mismatched_fields"]))
        if validation.get("missing_fields"):
            print("Missing response fields: " + ", ".join(validation["missing_fields"]))
        if validation.get("incomplete_reason"):
            print(f"Incomplete response reason: {validation['incomplete_reason']}")
    if model_response.get("proposal_verified"):
        proposal = model_response["proposal"]
        print(f"Validated LLM proposal: {proposal['recommendation'] or proposal['status']}; human approval required: {proposal['human_approval_required']}")
    usage = result["api_usage"]
    print(f"Real API requests attempted: {usage['requests_attempted']}")
    if usage["usage_available"]:
        print(f"API responses received: {len(usage['responses'])}; API tokens used: {usage['total_tokens']}")
    else:
        print(f"API usage counters unavailable or incomplete; known tokens: {usage['total_tokens']}")
    print(f"Trace: {result['trace_path']}")
    if result["status"] not in {"completed"}:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
