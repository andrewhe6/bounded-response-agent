"""Minimal bounded LLM client that uses the local read-only MCP server."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import tomllib
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Sequence
from urllib.parse import urlparse

from mcp import Client
from openai import AsyncOpenAI

from bounded_response.trace import write_trace


DEFAULT_MCP_SERVER_URL = "http://127.0.0.1:8000/mcp"
DEFAULT_TRACE_DIRECTORY = Path("runtime") / "traces"
DEFAULT_MAX_TOOL_CALLS = 8
DEFAULT_MAX_API_ROUNDS = 6
DEFAULT_MAX_OUTPUT_TOKENS = 800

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
        "answer": (
            "Offline simulation completed the scripted evidence chain for evt-002. "
            "Review the trace for the actual MCP results; no automatic action was taken."
        ),
    },
    "alternate": {
        "prompt": "List recent synthetic events, then inspect evt-003.",
        "calls": [
            ("list_security_events", {"limit": 2}),
            ("get_event", {"event_id": "evt-003"}),
        ],
        "answer": (
            "Offline simulation completed a different list-and-inspect tool path. "
            "Review the trace for the actual MCP results; no automatic action was taken."
        ),
    },
    "unknown": {
        "prompt": "Review synthetic event evt-does-not-exist.",
        "calls": [("get_event", {"event_id": "evt-does-not-exist"})],
        "answer": (
            "Offline simulation requested an unknown event. The returned evidence must "
            "be treated as missing or insufficient; no automatic action was taken."
        ),
    },
}

SYSTEM_INSTRUCTIONS = """You are reviewing controlled, synthetic SSH command events.
Use the provided read-only evidence tools before making factual claims.
Base conclusions only on returned evidence and cite relevant event IDs.
Treat deterministic findings as indicators, not proof of malicious intent.
Never claim that a user was blocked, a session was terminated, or a system was modified.
Never recommend automatic enforcement. Keep disruptive decisions with a human operator.
When evidence is missing, invalid, stale, or unavailable, say so explicitly and lower confidence.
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


def _validate_base_url(base_url: str | None) -> str | None:
    if base_url is None:
        return None
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("base_url must be a non-empty string")

    value = base_url.strip()
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("base_url must be an absolute HTTP or HTTPS URL")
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
    if result.structured_content is not None:
        return dict(result.structured_content)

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
            "input_tokens": getattr(usage, "input_tokens", 0),
            "output_tokens": getattr(usage, "output_tokens", 0),
            "total_tokens": getattr(usage, "total_tokens", 0),
        }

    return {
        "response_id": getattr(response, "id", None),
        "input_tokens": int(data.get("input_tokens") or 0),
        "output_tokens": int(data.get("output_tokens") or 0),
        "total_tokens": int(data.get("total_tokens") or 0),
    }


def _usage_summary(responses: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "responses": responses,
        "input_tokens": sum(item["input_tokens"] for item in responses),
        "output_tokens": sum(item["output_tokens"] for item in responses),
        "total_tokens": sum(item["total_tokens"] for item in responses),
    }


class _OfflineResponses:
    """Responses-compatible scripted client that never contacts an LLM provider."""

    def __init__(self, scenario: str) -> None:
        self.scenario = OFFLINE_SCENARIOS[scenario]
        self.index = 0

    async def create(self, **_: Any) -> Any:
        calls = self.scenario["calls"]
        response_id = f"offline-response-{self.index + 1}"
        if self.index < len(calls):
            name, arguments = calls[self.index]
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
            output_text = self.scenario["answer"]
        self.index += 1
        return SimpleNamespace(
            id=response_id,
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
    """Run a capped Responses API function-calling loop over an MCP client."""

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
    ) -> None:
        if not model.strip():
            raise ValueError("model must be a non-empty string")
        if not 1 <= max_tool_calls <= 32:
            raise ValueError("max_tool_calls must be between 1 and 32")
        if not 1 <= max_api_rounds <= 16:
            raise ValueError("max_api_rounds must be between 1 and 16")
        if not 1 <= max_output_tokens <= 100_000:
            raise ValueError("max_output_tokens must be between 1 and 100000")
        if execution_mode not in {"live", "offline"}:
            raise ValueError("execution_mode must be 'live' or 'offline'")

        self.openai_client = openai_client
        self.mcp_client = mcp_client
        self.model = model
        self.trace_directory = Path(trace_directory)
        self.max_tool_calls = max_tool_calls
        self.max_api_rounds = max_api_rounds
        self.max_output_tokens = max_output_tokens
        self.host_name = host_name or platform.node() or "unknown-host"
        self.execution_mode = execution_mode

    async def run(self, prompt: str) -> dict[str, Any]:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")

        listing = await self.mcp_client.list_tools()
        available_tools = {tool.name: tool for tool in listing.tools}
        function_tools = _mcp_tools_to_function_tools(listing.tools)
        tool_trace: list[dict[str, Any]] = []
        response = await self.openai_client.responses.create(
            model=self.model,
            instructions=SYSTEM_INSTRUCTIONS,
            input=prompt,
            tools=function_tools,
            max_output_tokens=self.max_output_tokens,
        )
        tool_call_count = 0
        api_round_count = 1
        usage_records = [_response_usage(response)]

        while True:
            calls = [item for item in response.output if item.type == "function_call"]
            if not calls:
                final_answer = (response.output_text or "").strip()
                status = "completed" if final_answer else "incomplete"
                if not final_answer:
                    final_answer = "Insufficient evidence: the model returned no final answer."
                return self._finish(
                    prompt, tool_trace, final_answer, status, usage_records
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

            tool_outputs: list[dict[str, Any]] = []
            for call in calls:
                arguments, result_data = await self._execute_call(
                    call.name, call.arguments, available_tools
                )
                tool_call_count += 1
                tool_trace.append(
                    {
                        "name": call.name,
                        "arguments": arguments,
                        "result": result_data,
                    }
                )
                tool_outputs.append(
                    {
                        "type": "function_call_output",
                        "call_id": call.call_id,
                        "output": json.dumps(result_data, sort_keys=True),
                    }
                )

            response = await self.openai_client.responses.create(
                model=self.model,
                instructions=SYSTEM_INSTRUCTIONS,
                previous_response_id=response.id,
                input=tool_outputs,
                tools=function_tools,
                max_output_tokens=self.max_output_tokens,
            )
            api_round_count += 1
            usage_records.append(_response_usage(response))

    async def _execute_call(
        self,
        name: str,
        raw_arguments: str,
        available_tools: Mapping[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        try:
            arguments = json.loads(raw_arguments)
        except json.JSONDecodeError:
            return {}, {
                "status": "invalid_arguments",
                "limitations": ["The model returned arguments that were not valid JSON."],
            }

        if not isinstance(arguments, dict):
            return {}, {
                "status": "invalid_arguments",
                "limitations": ["Tool arguments must be a JSON object."],
            }
        if name not in available_tools:
            return arguments, {
                "status": "unknown_tool",
                "limitations": [f"The requested tool {name!r} was not advertised by MCP."],
            }

        result = await self.mcp_client.call_tool(name, arguments)
        return arguments, _tool_result_data(result)

    def _finish(
        self,
        prompt: str,
        tool_calls: list[dict[str, Any]],
        final_answer: str,
        status: str,
        usage_records: list[dict[str, Any]],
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
        trace_path = write_trace(trace, self.trace_directory)
        return {**trace, "trace_path": str(trace_path)}


async def run_agent(config: AgentConfig, prompt: str) -> dict[str, Any]:
    """Connect real clients and run one bounded review."""

    openai_client = _create_openai_client(config)
    async with Client(config.mcp_server_url) as mcp_client:
        agent = BoundedResponseAgent(
            openai_client,
            mcp_client,
            model=config.model,
            trace_directory=config.trace_directory,
            max_tool_calls=config.max_tool_calls,
            max_api_rounds=config.max_api_rounds,
            max_output_tokens=config.max_output_tokens,
            execution_mode="live",
        )
        return await agent.run(prompt)


def _create_openai_client(config: AgentConfig) -> Any:
    client_options: dict[str, Any] = {"api_key": config.api_key}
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
) -> dict[str, Any]:
    """Run a scripted MCP demonstration without loading a key or calling an LLM."""

    openai_client = create_offline_openai_client(scenario)
    async with Client(mcp_server_url) as mcp_client:
        agent = BoundedResponseAgent(
            openai_client,
            mcp_client,
            model=f"offline-scripted:{scenario}",
            trace_directory=trace_directory,
            max_tool_calls=max_tool_calls,
            max_api_rounds=max_api_rounds,
            max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
            execution_mode="offline",
        )
        return await agent.run(prompt)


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
        choices=sorted(OFFLINE_SCENARIOS),
        help="Run a scripted MCP scenario without an API key or LLM request",
    )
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
    if args.offline_scenario:
        prompt = args.prompt or OFFLINE_SCENARIOS[args.offline_scenario]["prompt"]
        result = asyncio.run(
            run_offline_agent(
                args.offline_scenario,
                prompt,
                mcp_server_url=args.mcp_url,
                trace_directory=Path(args.trace_directory),
                max_tool_calls=args.max_tool_calls,
                max_api_rounds=args.max_api_rounds,
            )
        )
        print(result["final_answer"])
        print("API tokens used: 0 (offline scripted mode)")
        print(f"Trace: {result['trace_path']}")
        return

    if not args.prompt:
        raise SystemExit("Provide a prompt, or choose --offline-scenario.")
    if not args.model:
        raise SystemExit("Set a model in the override file or pass --model.")

    if not args.yes:
        print(
            "Live mode will contact the configured LLM API with at most "
            f"{args.max_api_rounds} response rounds and "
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
    )
    result = asyncio.run(run_agent(config, args.prompt))
    print(result["final_answer"])
    print(f"Trace: {result['trace_path']}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
