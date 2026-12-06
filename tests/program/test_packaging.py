"""Headless and packaging (N8, Q1; decisions D17, D26): the private folder, the always-on scan,
the `bounded-agent` command and pyproject.toml. Nothing here reads the developer's private settings
or a real lab."""

from __future__ import annotations

import io
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from starlette.testclient import TestClient

import product
import server
from bounded_agent import check_setup, cli
from product import integration_settings, paths

REPO = Path(__file__).resolve().parents[2]


def test_the_configuration_folder_follows_bra_config_dir(tmp_path, monkeypatch):
    monkeypatch.delenv(paths.ENV, raising=False)
    assert paths.config_dir() == Path.home() / ".bounded-response-conf"
    assert paths.config_hint() == "~/.bounded-response-conf"
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    assert paths.config_dir() == tmp_path / "conf"
    assert paths.config_hint() == f"BRA_CONFIG_DIR ({tmp_path / 'conf'})"
    # A fresh interpreter takes both private files from the folder the variable names.
    shown = subprocess.run(
        [sys.executable, "-c", "from product import integration_settings, investigation; "
                               "print(integration_settings.INTEGRATIONS_PATH); print(investigation.CONFIG_PATH)"],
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
    app = server.create_app()  # watch_loop on, as `bounded-agent serve` runs it

    def unreachable(path):
        raise OSError("no lab in this test")
    app.state.watch.reader = unreachable  # the loop must never reach a real lab from a test
    with TestClient(app, base_url="http://127.0.0.1:8000"):
        task = app.state.watch_task
        assert task is not None and not task.done()  # scanning before any dashboard polled
        assert app.state.dashboard.lease.view()["held"] is True
    assert task.cancelled() or task.done()
    assert app.state.dashboard.lease.view()["held"] is False  # released at shutdown


def test_the_command_prints_its_version_and_runs_the_checker_and_the_server(monkeypatch, capsys):
    monkeypatch.delenv(paths.ENV, raising=False)
    monkeypatch.delenv(paths.RUNTIME_ENV, raising=False)
    assert cli.main(["version"]) == 0
    from bounded_agent import lockfile, release_key
    assert capsys.readouterr().out.splitlines() == [f"bounded-response-agent {product.__version__}",
                                                    "private folder: ~/.bounded-response-conf",
                                                    "runtime folder: runtime/", lockfile.summary(),  # H3a
                                                    release_key.summary(product.__version__)]  # TRUST-2
    checked = []
    monkeypatch.setattr(check_setup, "main", lambda argv: checked.append(argv) or 3)
    assert cli.main(["check", "--no-lab"]) == 3 and cli.main(["check"]) == 3 and checked == [["--no-lab"], []]
    served = []
    monkeypatch.setattr(server, "main", lambda argv: served.append(argv))
    assert cli.main(["serve", "--port", "8123"]) == 0 and served == [["--port", "8123"]]
    with pytest.raises(SystemExit):
        cli.main(["unknown"])
    with pytest.raises(SystemExit):
        cli.main(["connect", "--read-url", "http://127.0.0.1:8775"])  # `bra connect` became `draft`
    # The clone keeps a script for the checker, which the launcher runs.
    assert (REPO / "dev" / "check_setup.py").is_file()


def test_each_line_is_written_as_it_is_printed_to_a_file_too(monkeypatch):
    """`bounded-agent follow ... > file` wrote nothing until it ended (found in section X). A name from
    the system's events that the file's encoding lacks (a Windows code page, say) doesn't stop it."""
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BufferedWriter(raw), encoding="cp1252"))
    cli.lines_as_they_come()
    print("flagged: a login as \u5c71 was refused")
    written = raw.getvalue().decode("cp1252").strip()
    monkeypatch.setattr(sys, "stdout", object())  # a stream that can't be changed is left as it is
    cli.lines_as_they_come()
    monkeypatch.undo()
    assert written == "flagged: a login as \\u5c71 was refused"


def test_pyproject_matches_the_pins_and_names_the_command():
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["version"] == product.__version__ == "5.0.0"
    assert project["requires-python"] == ">=3.14"
    # D26: the program is `bounded-agent`; `bra` was dropped in v4.0.0.
    assert project["scripts"] == {"bounded-agent": "bounded_agent.cli:main"}
    # The lock's constraint line (H3a) is no pin of its own.
    pins = [line.strip() for line in (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith(("#", "-c "))]
    assert sorted(project["dependencies"] + project["optional-dependencies"]["test"]) == sorted(pins)


def test_the_checker_keeps_the_configuration_folder_out_of_every_repository(tmp_path, monkeypatch):
    checker = check_setup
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
