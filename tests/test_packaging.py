"""Headless and packaging (N8, decision D17): the configuration folder, the always-on scan, the
`bra` command and pyproject.toml. Nothing here reads the developer's private settings or a real lab."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from starlette.testclient import TestClient

import product
import server
from product import cli, integration_settings, paths

REPO = Path(__file__).resolve().parents[1]


def test_the_configuration_folder_follows_bra_config_dir(tmp_path, monkeypatch):
    monkeypatch.delenv(paths.ENV, raising=False)
    assert paths.config_dir() == Path.home() / ".bounded-response-conf"
    assert paths.config_hint() == "~/.bounded-response-conf"
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    assert paths.config_dir() == tmp_path / "conf"
    assert paths.config_hint() == f"BRA_CONFIG_DIR ({tmp_path / 'conf'})"
    # A fresh interpreter takes both private files from the folder the variable names.
    shown = subprocess.run(
        [sys.executable, "-c", "from product import integration_settings, monitor; "
                               "print(integration_settings.INTEGRATIONS_PATH); print(monitor.CONFIG_PATH)"],
        cwd=REPO, capture_output=True, text=True, timeout=60,
        env={**__import__("os").environ, paths.ENV: str(tmp_path / "conf")})
    assert shown.returncode == 0, shown.stderr
    assert shown.stdout.splitlines() == [str(tmp_path / "conf" / "integrations.toml"),
                                         str(tmp_path / "conf" / "overrides.toml")]


def test_analyze_headless_is_a_strict_switch_that_defaults_off(tmp_path):
    path = tmp_path / "integrations.toml"
    path.write_text('[warehouse]\ncontract = "3"\n', encoding="utf-8")
    assert integration_settings.load_watch_settings(path).analyze_headless is False
    path.write_text('[warehouse]\ncontract = "3"\n[watch]\nanalyze_headless = true\n', encoding="utf-8")
    assert integration_settings.load_watch_settings(path).analyze_headless is True
    for bad in ('"yes"', "1", "0"):
        path.write_text(f'[warehouse]\ncontract = "3"\n[watch]\nanalyze_headless = {bad}\n', encoding="utf-8")
        with pytest.raises(ValueError, match="analyze_headless must be true or false"):
            integration_settings.load_watch_settings(path)
    example = REPO / "config" / "integrations.example.toml"
    assert integration_settings.load_watch_settings(example).analyze_headless is False
    assert integration_settings.load_detection_settings(example) == integration_settings.DetectionSettings()


def test_the_server_starts_its_watch_and_stops_it_with_its_lease(real_watch_loop):
    app = server.create_app()  # watch_loop on, as `bra serve` runs it

    def unreachable(path):
        raise OSError("no lab in this test")
    app.state.watch.reader = unreachable  # the loop must never reach a real lab from a test
    with TestClient(app, base_url="http://127.0.0.1:8000"):
        task = app.state.watch_task
        assert task is not None and not task.done()  # scanning before any dashboard polled
        assert app.state.dashboard.lease.view()["held"] is True
    assert task.cancelled() or task.done()
    assert app.state.dashboard.lease.view()["held"] is False  # released at shutdown


def test_bra_prints_its_version_and_runs_the_checker_and_the_server(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(paths.ENV, raising=False)
    monkeypatch.delenv(paths.RUNTIME_ENV, raising=False)
    assert cli.main(["version"]) == 0
    assert capsys.readouterr().out.splitlines() == [f"bounded-response-agent {product.__version__}",
                                                    "configuration folder: ~/.bounded-response-conf",
                                                    "runtime folder: runtime/"]
    checker = tmp_path / "check_setup.py"
    checker.write_text("def main(argv):\n    print('checked', argv)\n    return 3\n", encoding="utf-8")
    monkeypatch.setattr(cli, "CHECKER", checker)
    assert cli.main(["check", "--no-lab"]) == 3 and capsys.readouterr().out == "checked ['--no-lab']\n"
    monkeypatch.setattr(cli, "CHECKER", tmp_path / "missing.py")
    assert cli.main(["check"]) == 2 and "runs from a clone" in capsys.readouterr().err
    served = []
    monkeypatch.setattr(server, "main", lambda argv: served.append(argv))
    assert cli.main(["serve", "--port", "8123"]) == 0 and served == [["--port", "8123"]]
    with pytest.raises(SystemExit):
        cli.main(["unknown"])
    assert cli.CHECKER != REPO / "tools" / "check_setup.py" and (REPO / "tools" / "check_setup.py").is_file()


def test_pyproject_matches_the_pins_and_names_the_command():
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["version"] == product.__version__ == "3.0.0"
    assert project["requires-python"] == ">=3.14"
    assert project["scripts"] == {"bra": "product.cli:main"}
    pins = [line.strip() for line in (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")]
    assert sorted(project["dependencies"] + project["optional-dependencies"]["test"]) == sorted(pins)


def test_the_checker_keeps_the_configuration_folder_out_of_every_repository(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("check_setup", REPO / "tools" / "check_setup.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    outside = tmp_path / "conf"
    monkeypatch.setattr(integration_settings, "INTEGRATIONS_PATH", outside / "integrations.toml")
    assert checker.check_config_dir().status == "FAIL"  # missing
    outside.mkdir()
    assert checker.check_config_dir().status == "OK"
    clone = tmp_path / "clone"
    (clone / ".git").mkdir(parents=True)
    (clone / "conf").mkdir()
    monkeypatch.setattr(integration_settings, "INTEGRATIONS_PATH", clone / "conf" / "integrations.toml")
    result = checker.check_config_dir()
    assert result.status == "FAIL" and "inside a git repository" in result.detail and "BRA_CONFIG_DIR" in result.fix
