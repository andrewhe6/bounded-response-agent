"""Shared configuration and readiness checks never read credentials or call a provider."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bounded_response import configuration


@pytest.fixture
def settings_file(tmp_path: Path, monkeypatch: Any) -> Path:
    for variable in configuration.ENVIRONMENT.values():
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    key = tmp_path / "synthetic.key"
    key.write_text("synthetic-private-credential", encoding="utf-8")
    config = tmp_path / "overrides.toml"
    config.write_text('model = "synthetic-model"\napi_key_file = "synthetic.key"\nmax_tool_calls = 12\n', encoding="utf-8")
    return config


def test_shared_resolution_keeps_override_precedence_and_relative_key_path(settings_file: Path) -> None:
    values = configuration.resolve_defaults(settings_file, {"OPENAI_MODEL":"other-model", "MAX_TOOL_CALLS":"9",
        "OPENAI_MAX_OUTPUT_TOKENS":"400"})
    assert values["model"] == "synthetic-model" and values["max_tool_calls"] == 12
    assert values["max_output_tokens"] == 400
    assert Path(values["api_key_file"]) == settings_file.parent / "synthetic.key"


def test_readiness_and_check_command_do_not_open_key_or_load_sdk(settings_file: Path, monkeypatch: Any, capsys: Any) -> None:
    original = Path.open
    def guarded_open(path: Path, *args: Any, **kwargs: Any) -> Any:
        assert path.suffix != ".key", "Readiness must not open credentials"
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "open", guarded_open)
    assert configuration.main(["--config", str(settings_file)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["configured"] and not result["provider_verified"]
    assert result["required_tool_calls"] == 9
    assert result["settings_source"] == "Private overrides" and result["credential_source"] == "Key file"
    assert len(result["configuration_revision"]) == 64
    assert "synthetic-private-credential" not in json.dumps(result)
    assert str(settings_file.parent) not in json.dumps(result)


@pytest.mark.parametrize("setting", ['max_tool_calls = true', 'unknown = "value"', 'model = 42',
    'max_output_tokens = 15', 'base_url = "https://user:synthetic-secret@example.test/v1"'])
def test_malformed_settings_are_honestly_unready_without_echoing_private_data(settings_file: Path, setting: str) -> None:
    settings_file.write_text(setting, encoding="utf-8")
    result = configuration.live_readiness(settings_file)
    assert not result["configured"] and result["code"] == "invalid_settings"
    assert "synthetic-secret" not in json.dumps(result)


def test_environment_limit_error_reports_only_the_setting_name(monkeypatch: Any) -> None:
    monkeypatch.setenv("MAX_TOOL_CALLS", "synthetic-private-value")
    with pytest.raises(ValueError, match="max_tool_calls must be an integer") as caught:
        configuration.resolve_defaults()
    assert "synthetic-private-value" not in str(caught.value)


def test_revision_tracks_confirmation_settings_and_credential_availability(settings_file: Path) -> None:
    first = configuration.live_readiness(settings_file)
    original = settings_file.read_text(encoding="utf-8")
    settings_file.write_text(original.replace("synthetic-model", "replacement-model"), encoding="utf-8")
    second = configuration.live_readiness(settings_file)
    assert second["configuration_revision"] != first["configuration_revision"]
    key = settings_file.parent / "synthetic.key"
    key.write_text("synthetic-key-rotation-with-different-size", encoding="utf-8")
    assert configuration.live_readiness(settings_file)["configuration_revision"] != second["configuration_revision"]
    settings_file.write_text(original.replace("synthetic.key", "missing.key"), encoding="utf-8")
    assert not configuration.live_readiness(settings_file)["configured"]


def test_insufficient_budget_is_preserved_and_output_is_capped(settings_file: Path) -> None:
    settings_file.write_text('model = "synthetic-model"\napi_key_file = "synthetic.key"\nmax_tool_calls = 8\nmax_output_tokens = 1000\n', encoding="utf-8")
    original = settings_file.read_bytes()
    result = configuration.live_readiness(settings_file)
    assert not result["configured"] and result["code"] == "insufficient_tool_budget"
    assert result["max_tool_calls"] == 8 and result["required_tool_calls"] == 9
    assert result["max_output_tokens"] == 800 and settings_file.read_bytes() == original


def test_environment_credentials_allow_readiness_without_loading_their_value(monkeypatch: Any, settings_file: Path) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-private-environment-key")
    settings_file.write_text('model = "synthetic-model"\n', encoding="utf-8")
    result = configuration.live_readiness(settings_file)
    assert result["configured"] and result["credential_source"] == "OPENAI_API_KEY"
    assert "synthetic-private-environment-key" not in json.dumps(result)
