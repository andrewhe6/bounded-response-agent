"""Shared settings resolution and read-only live readiness; never loads a key."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import tomllib
from typing import Any, Mapping, Sequence
from urllib.parse import urlparse

DEFAULT_CONFIG_PATH = Path.home() / ".bounded-response-conf" / "overrides.toml"
DEFAULT_MCP_SERVER_URL = "http://127.0.0.1:8000/mcp"
DEFAULT_TRACE_DIRECTORY = Path("runtime") / "traces"
DEFAULT_MAX_TOOL_CALLS = 12
DEFAULT_MAX_API_ROUNDS = 6
DEFAULT_MAX_OUTPUT_TOKENS = 800
PLANNING_OUTPUT_CEILING = 800
OVERRIDE_KEYS = {"model", "base_url", "api_key_file", "mcp_server_url", "trace_directory",
    "max_tool_calls", "max_api_rounds", "max_output_tokens"}
ENVIRONMENT = {"model":"OPENAI_MODEL", "base_url":"OPENAI_BASE_URL", "api_key_file":"OPENAI_API_KEY_FILE",
    "mcp_server_url":"MCP_SERVER_URL", "trace_directory":"TRACE_DIRECTORY", "max_tool_calls":"MAX_TOOL_CALLS",
    "max_api_rounds":"MAX_API_ROUNDS", "max_output_tokens":"OPENAI_MAX_OUTPUT_TOKENS"}


def validate_limits(max_tool_calls: int, max_api_rounds: int, max_output_tokens: int) -> None:
    for name, value, minimum, maximum in (("max_tool_calls", max_tool_calls, 1, 32),
        ("max_api_rounds", max_api_rounds, 1, 16), ("max_output_tokens", max_output_tokens, 16, 100_000)):
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(f"{name} must be an integer between {minimum} and {maximum}")


def validate_base_url(base_url: str | None) -> str | None:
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
    config_path = Path(config_file).expanduser()
    try:
        with config_path.open("rb") as stream:
            overrides = tomllib.load(stream)
    except tomllib.TOMLDecodeError as error:
        raise ValueError("The override file is not valid TOML.") from error
    except OSError as error:
        raise ValueError(f"Could not read the override file: {type(error).__name__}.") from error
    unknown = sorted(set(overrides) - OVERRIDE_KEYS)
    if unknown:
        raise ValueError("Unknown override setting(s): " + ", ".join(unknown))
    for name in {"model", "base_url", "api_key_file", "mcp_server_url", "trace_directory"} & overrides.keys():
        if not isinstance(overrides[name], str) or not overrides[name].strip():
            raise ValueError(f"{name} must be a non-empty string")
    for name in {"max_tool_calls", "max_api_rounds", "max_output_tokens"} & overrides.keys():
        if type(overrides[name]) is not int:
            raise ValueError(f"{name} must be an integer")
    if "base_url" in overrides:
        overrides["base_url"] = validate_base_url(overrides["base_url"])
    if "api_key_file" in overrides:
        key_path = Path(overrides["api_key_file"]).expanduser()
        if not key_path.is_absolute():
            key_path = config_path.parent / key_path
        overrides["api_key_file"] = str(key_path.resolve())
    return overrides


def resolve_defaults(config_file: str | Path | None = None, environment: Mapping[str, str] | None = None) -> dict[str, Any]:
    environment = os.environ if environment is None else environment
    overrides = load_override_config(config_file) if config_file else {}
    defaults = {"model":None, "base_url":None, "api_key_file":None, "mcp_server_url":DEFAULT_MCP_SERVER_URL,
        "trace_directory":str(DEFAULT_TRACE_DIRECTORY), "max_tool_calls":DEFAULT_MAX_TOOL_CALLS,
        "max_api_rounds":DEFAULT_MAX_API_ROUNDS, "max_output_tokens":DEFAULT_MAX_OUTPUT_TOKENS}
    for name, variable in ENVIRONMENT.items():
        defaults[name] = overrides.get(name, environment.get(variable, defaults[name]))
    for name in ("max_tool_calls", "max_api_rounds", "max_output_tokens"):
        try:
            defaults[name] = int(defaults[name])
        except (ValueError, TypeError):
            raise ValueError(f"{name} must be an integer") from None
    return defaults


@dataclass(frozen=True)
class LiveSettings:
    model: str
    base_url: str | None
    api_key_file: str | None
    mcp_server_url: str
    trace_directory: str
    max_tool_calls: int
    max_api_rounds: int
    max_output_tokens: int
    config: str | None = None


class InsufficientPlanningBudget(ValueError):
    def __init__(self, args: Any, required: int) -> None:
        source = "Overrides loaded" if args.config else "Environment settings loaded"
        message = (f"{source}, but max_tool_calls is {args.max_tool_calls}. Planning requires at least {required}; "
            "12 is recommended. Update the setting, then click Reset System to reload.")
        super().__init__(message)
        self.configuration = {"configured":False, "model":args.model, "max_output_tokens":min(args.max_output_tokens, PLANNING_OUTPUT_CEILING),
            "max_tool_calls":args.max_tool_calls, "required_tool_calls":required, "code":"insufficient_tool_budget", "message":message}


def load_live_settings(config_file: str | Path | None = None) -> LiveSettings:
    from bounded_response.workflow import planning_calls
    values = resolve_defaults(config_file)
    validate_limits(values["max_tool_calls"], values["max_api_rounds"], values["max_output_tokens"])
    values["base_url"] = validate_base_url(values["base_url"])
    if not isinstance(values["model"], str) or not values["model"].strip():
        raise ValueError("A model is required; update your private model setting.")
    if not isinstance(values["trace_directory"], str) or not values["trace_directory"].strip():
        raise ValueError("trace_directory must be a non-empty string")
    values["config"] = str(config_file) if config_file else None
    values["max_api_rounds"] = 1
    values["max_output_tokens"] = min(values["max_output_tokens"], PLANNING_OUTPUT_CEILING)
    settings = LiveSettings(**values)
    required = len(planning_calls("cooling-egress"))
    if settings.max_tool_calls < required:
        raise InsufficientPlanningBudget(settings, required)
    return settings


def describe_live_settings(args: Any) -> dict[str, Any]:
    """Safe public metadata and a cost-confirmation revision; no credential text."""
    from bounded_response.workflow import planning_calls
    key_file = Path(args.api_key_file).expanduser() if args.api_key_file else None
    if key_file:
        exists = key_file.is_file()
        stamp = key_file.stat() if exists else None
        credential = {"path":str(key_file.resolve()), "present":exists,
            "modified":stamp.st_mtime_ns if stamp else None, "size":stamp.st_size if stamp else None}
    else:
        exists = bool(os.environ.get("OPENAI_API_KEY"))
        credential = {"environment_key_present":exists}
    settings = {"model":args.model, "base_url":args.base_url, "max_tool_calls":args.max_tool_calls,
        "max_output_tokens":args.max_output_tokens, "trace_directory":str(args.trace_directory),
        "config":str(getattr(args, "config", None)), "credential":credential}
    revision = sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
    return {"configured":exists, "model":args.model, "max_output_tokens":args.max_output_tokens,
        "max_tool_calls":args.max_tool_calls, "required_tool_calls":len(planning_calls("cooling-egress")),
        "configuration_revision":revision, "settings_source":"Private overrides" if getattr(args, "config", None) else "Environment / defaults",
        "credential_source":"Key file" if key_file else "OPENAI_API_KEY", "provider_verified":False,
        "message":"Settings loaded. Gateway access is checked only after a confirmed live request." if exists else "Set your private API key file or OPENAI_API_KEY."}


def live_readiness(config_file: str | Path | None = None) -> dict[str, Any]:
    try:
        return describe_live_settings(load_live_settings(config_file))
    except InsufficientPlanningBudget as error:
        return error.configuration
    except (ValueError, OSError):
        return {"configured":False, "model":None, "max_output_tokens":PLANNING_OUTPUT_CEILING, "code":"invalid_settings",
            "message":"Check private model/key settings, gateway URL, and limits. Planning needs at least 9 evidence calls; 12 is recommended."}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check live settings without loading credentials or contacting a provider.")
    parser.add_argument("--config", type=Path)
    options = parser.parse_args(argv)
    path = options.config or (DEFAULT_CONFIG_PATH if DEFAULT_CONFIG_PATH.is_file() else None)
    result = live_readiness(path)
    print(json.dumps(result, indent=2))
    return 0 if result["configured"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
