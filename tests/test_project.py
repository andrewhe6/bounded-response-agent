"""Launcher behavior without installing packages or contacting a model provider."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import project


@pytest.fixture
def launcher(monkeypatch: Any, tmp_path: Path) -> tuple[Path, list[list[str]]]:
    monkeypatch.setattr(project, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(project, "DEFAULT_CONFIG_PATH", tmp_path / "private" / "overrides.toml")
    python = project._venv_python()
    python.parent.mkdir(parents=True)
    python.write_text("synthetic launcher fixture", encoding="utf-8")
    calls: list[list[str]] = []
    monkeypatch.setattr(project, "_run", lambda arguments: calls.append(list(arguments)) or 0)
    return tmp_path, calls


def test_setup_reuses_existing_environment_and_installs_pinned_requirements(launcher: Any) -> None:
    root, calls = launcher
    assert project.main(["setup"]) == 0
    assert all("venv" not in call for call in calls)
    assert calls[-1][-2:] == ["-r", str(root / "requirements.txt")]
    assert "--disable-pip-version-check" in calls[-1]


def test_first_setup_creates_environment_without_clearing_existing_files(monkeypatch: Any, tmp_path: Path) -> None:
    monkeypatch.setattr(project, "PROJECT_ROOT", tmp_path)
    calls: list[list[str]] = []
    monkeypatch.setattr(project, "_run", lambda command: calls.append(list(command)) or 0)
    assert project.main(["setup"]) == 0
    assert calls[0][-3:] == ["-m", "venv", str(tmp_path / ".venv")]
    assert "--clear" not in calls[0]


def test_setup_stops_after_environment_creation_failure(monkeypatch: Any, tmp_path: Path) -> None:
    monkeypatch.setattr(project, "PROJECT_ROOT", tmp_path)
    calls: list[list[str]] = []
    monkeypatch.setattr(project, "_run", lambda command: calls.append(list(command)) or 7)
    assert project.main(["setup"]) == 7
    assert len(calls) == 1


def test_setup_does_not_overwrite_incomplete_environment(monkeypatch: Any, tmp_path: Path, capsys: Any) -> None:
    monkeypatch.setattr(project, "PROJECT_ROOT", tmp_path)
    (tmp_path / ".venv").mkdir()
    calls: list[list[str]] = []
    monkeypatch.setattr(project, "_run", lambda command: calls.append(list(command)) or 0)
    assert project.main(["setup"]) == 1
    assert calls == []
    assert "will not be overwritten" in capsys.readouterr().err


def test_commands_explain_missing_setup_before_starting_any_child(monkeypatch: Any, tmp_path: Path, capsys: Any) -> None:
    monkeypatch.setattr(project, "PROJECT_ROOT", tmp_path)
    assert project.main(["demo"]) == 1
    assert "project.py setup" in capsys.readouterr().err


def test_demos_need_no_config_and_default_to_in_process_mcp(launcher: Any) -> None:
    _, calls = launcher
    assert project.main(["demo"]) == 0
    assert calls[-1][-3:] == ["--offline-scenario", "mission-aware", "--in-process"]
    assert "--config" not in calls[-1]
    assert project.main(["demo", "all"]) == 0
    assert "all" in calls[-1]


def test_no_command_runs_all_offline_cases(launcher: Any) -> None:
    _, calls = launcher
    assert project.main([]) == 0
    assert calls[-1][-3:] == ["--offline-scenario", "all", "--in-process"]
    assert "--config" not in calls[-1]


def test_case_listing_uses_agent_catalog(launcher: Any) -> None:
    _, calls = launcher
    assert project.main(["cases"]) == 0
    assert calls[-1][-1] == "--list-scenarios"


def test_check_command_uses_shared_readiness_without_confirming_or_running_a_model(launcher: Any) -> None:
    root, calls = launcher
    assert project.main(["check"]) == 0
    assert calls[-1][1:] == ["-m", "bounded_response.configuration"]
    config = project.DEFAULT_CONFIG_PATH
    config.parent.mkdir()
    config.write_text('model = "synthetic-model"\n', encoding="utf-8")
    assert project.main(["check"]) == 0
    assert calls[-1][-2:] == ["--config", str(config)]
    alternate = root / "private config.toml"
    assert project.main(["check", "--config", str(alternate)]) == 0
    assert calls[-1][-2:] == ["--config", str(alternate)]
    assert all("bounded_response.agent" not in command and "--yes" not in command for command in calls)


def test_http_demos_forward_endpoint_without_starting_a_server(launcher: Any) -> None:
    _, calls = launcher
    assert project.main(["demo", "mission-conflict", "--http", "--mcp-url", "http://127.0.0.1:8000/mcp"]) == 0
    assert "--in-process" not in calls[-1]
    assert calls[-1][-2:] == ["--mcp-url", "http://127.0.0.1:8000/mcp"]
    assert len(calls) == 1


def test_http_url_requires_http_mode() -> None:
    with pytest.raises(SystemExit) as error:
        project._parse_args(["demo", "--mcp-url", "http://127.0.0.1:8000/mcp"])
    assert error.value.code == 2


def test_test_runner_uses_unique_ignored_temp_dirs_and_forwards_pytest_args(launcher: Any) -> None:
    root, calls = launcher
    assert project.main(["test", "--", "-k", "stale or missing"]) == 0
    first = Path(calls[-1][calls[-1].index("--basetemp") + 1])
    assert first.parent == root / ".venv"
    assert calls[-1][-2:] == ["-k", "stale or missing"]
    assert project.main(["test", "tests/test_planning.py"]) == 0
    second = Path(calls[-1][calls[-1].index("--basetemp") + 1])
    assert first != second
    assert calls[-1][-1] == "tests/test_planning.py"


def test_live_command_reuses_private_config_and_keeps_confirmation(launcher: Any) -> None:
    _, calls = launcher
    config = project.DEFAULT_CONFIG_PATH
    config.parent.mkdir()
    config.write_text('model = "synthetic-test-model"\n', encoding="utf-8")
    assert project.main(["live", "Review synthetic event evt-002."]) == 0
    command = calls[-1]
    assert command[command.index("--config") + 1] == str(config)
    assert "--in-process" in command
    assert "--yes" not in command
    assert "--offline-scenario" not in command
    assert "--scenario" not in command  # A custom investigation request retains tool selection.


def test_default_live_command_selects_mandatory_planning_workflow(launcher: Any) -> None:
    _, calls = launcher
    assert project.main(["live"]) == 0
    command = calls[-1]
    assert command[command.index("--scenario") + 1] == "cooling-egress"
    assert any("Compare responses for synthetic scenario cooling-egress" in argument for argument in command)
    assert "--yes" not in command


def test_explicit_live_scenario_binds_custom_request_to_the_workflow(launcher: Any) -> None:
    _, calls = launcher
    assert project.main(["live", "--scenario", "cooling-lateral", "Explain the mission conflict."]) == 0
    command = calls[-1]
    assert command[command.index("--scenario") + 1] == "cooling-lateral"
    assert "Explain the mission conflict." in command


def test_live_explicit_config_path_with_spaces_is_one_argument(launcher: Any) -> None:
    root, calls = launcher
    config = root / "private config.toml"
    config.write_text('model = "synthetic-test-model"\n', encoding="utf-8")
    assert project.main(["live", "--config", str(config), "--http"]) == 0
    command = calls[-1]
    assert command[command.index("--config") + 1] == str(config)
    assert "--in-process" not in command


def test_live_missing_explicit_config_is_an_error(launcher: Any) -> None:
    root, calls = launcher
    assert project.main(["live", "--config", str(root / "missing.toml")]) == 1
    assert calls == []


def test_server_command_binds_to_loopback_and_supports_existing_stdio(launcher: Any) -> None:
    _, calls = launcher
    assert project.main(["serve"]) == 0
    command = calls[-1]
    assert command[-7:] == ["streamable-http", "--host", "127.0.0.1", "--port", "8000", "--path", "/mcp"]
    assert project.main(["serve", "--stdio"]) == 0
    assert calls[-1][-1] == "stdio"


def test_child_commands_use_project_root_and_preserve_failure_codes(monkeypatch: Any, tmp_path: Path) -> None:
    monkeypatch.setattr(project, "PROJECT_ROOT", tmp_path)
    captured: dict[str, Any] = {}
    def fake_run(arguments: Any, **kwargs: Any) -> Any:
        captured.update(arguments=arguments, **kwargs)
        return SimpleNamespace(returncode=9)
    monkeypatch.setattr(project.subprocess, "run", fake_run)
    assert project._run(["python", "argument with spaces"]) == 9
    assert captured["cwd"] == tmp_path
    assert captured["arguments"] == ["python", "argument with spaces"]
    assert "shell" not in captured


def test_server_optional_browser_and_headless_flags(launcher: Any) -> None:
    _, calls = launcher
    assert project.main(["serve", "--no-browser"]) == 0
    assert calls[-1][-1] == "--no-browser"
    assert project.main(["serve", "--headless"]) == 0
    assert calls[-1][-1] == "--headless"


@pytest.mark.parametrize("option", ["--no-browser", "--headless"])
def test_stdio_rejects_http_only_options(option: str) -> None:
    with pytest.raises(SystemExit):
        project._parse_args(["serve", "--stdio", option])
