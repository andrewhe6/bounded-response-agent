"""P2.1a: the setup checker, offline. Synthetic settings in a temporary folder, a fake lab reader,
fake Docker and pip answers; nothing private is read and no key is printed."""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

from integrations.warehouse import settings as warehouse_settings
from integrations.warehouse import setup as warehouse_setup
from product import integration_settings, localhost, registry
from product import agent_store, investigation
from integrations.warehouse import adapter as warehouse_adapter
from warehouse_reads import DockerReads, LAB_PEERS

REPO = Path(__file__).resolve().parents[2]
KEY = "synthetic-key-never-printed-7f3a"


def load_checker():
    """A fresh copy of the checker, so its import-time hints follow this test's settings."""
    from bounded_agent import check_setup
    return importlib.reload(check_setup)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """A complete synthetic setup: both private files, a key, a lab folder, Docker and a lab."""
    checker = load_checker()
    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "llm_gateway_key.txt").write_text(KEY + "\n", encoding="utf-8")
    (conf / "overrides.toml").write_text(
        'model = "synthetic-model"\nbase_url = "https://gateway.example.test/v1"\n'
        'api_key_file = "llm_gateway_key.txt"\nmcp_server_url = "http://127.0.0.1:8000/mcp"\n'
        'trace_directory = ""\nmax_tool_calls = 8\nmax_api_rounds = 8\nmax_output_tokens = 4000\n', encoding="utf-8")
    lab = tmp_path / "lab" / "warehouse"
    lab.mkdir(parents=True)
    (lab / "compose.yaml").write_text("name: warehouse-demo\nservices: {}\n", encoding="utf-8")
    (conf / "integrations.toml").write_text(
        f"[warehouse]\nread_url = \"http://127.0.0.1:8765\"\nlab_dir = '{lab}'\n"
        f"contract = \"{warehouse_settings.SUPPORTED_CONTRACT}\"\n", encoding="utf-8")
    monkeypatch.setattr(investigation, "CONFIG_PATH", conf / "overrides.toml")
    monkeypatch.setattr(integration_settings, "INTEGRATIONS_PATH", conf / "integrations.toml")
    # The store's runtime folder is this test's, never the clone's runtime/ (whichever agent made it).
    monkeypatch.setattr(agent_store, "DEFAULT_PATH", tmp_path / "runtime" / "agent.sqlite3")
    reads = DockerReads("suspicious")
    monkeypatch.setattr(warehouse_adapter, "read_docker", reads)
    commands = []

    def run(command, *, cwd=None, timeout=600, capture=False, env=None):
        commands.append(command)
        output = {"info": "linux\n", "compose": "2.40.3\n"}.get(command[1] if command[0] == "docker" else "", "")
        return subprocess.CompletedProcess(command, 0, stdout=output, stderr="")
    monkeypatch.setattr(localhost, "run", run)
    monkeypatch.setattr(warehouse_setup.shutil, "which", lambda name: "docker" if name == "docker" else None)
    monkeypatch.setattr(localhost, "listening", lambda port: port in (8765, 8766))
    monkeypatch.setattr(checker, "PYTHON", sys.version_info[:2])
    monkeypatch.setattr(checker, "pinned_requirements", lambda: {})
    return checker, conf, reads, commands


def test_a_complete_setup_passes_without_printing_the_key(setup, capsys):
    checker, _, _, commands = setup
    assert checker.main([]) == 0
    output = capsys.readouterr().out
    assert "Setup OK." in output and "[FAIL]" not in output and KEY not in output
    for name in ("Python", "Requirements", "Model settings", "model calls per agent", "API key", "Connector: warehouse (Warehouse lab), "
                 "connector interface 2; [warehouse] is valid", "Lab settings", "Docker", "Lab:", "Port 8000",
                 "Ports 8765, 8766"):
        assert name in output, name
    assert "(not shown)" in output and "held by the running lab" in output
    # Only fixed, read-only commands run; no shell, nothing that changes the lab.
    assert [command[1:] for command in commands] == [
        ["-m", "pip", "check"], ["info", "--format", "{{.OSType}}"], ["compose", "version", "--short"]]


def test_missing_private_files_fail_with_a_fix(setup, capsys):
    checker, conf, _, _ = setup
    (conf / "overrides.toml").unlink()
    (conf / "integrations.toml").unlink()
    assert checker.main(["--no-lab"]) == 1
    output = capsys.readouterr().out
    # No model yet is allowed (Q7): Bounded Response watches and flags, and the checker says how to add one.
    assert "[WARN] Model settings: no model is set up" in output and "Fix: To add one: bounded-agent setup" in output
    assert "[FAIL] Lab settings: integrations.toml: lab_dir is not set" in output
    assert output.count("Fix:") >= 2 and "1 check(s) failed" in output
    # A file that is there but wrong still fails.
    (conf / "overrides.toml").write_text('model = "m"\n', encoding="utf-8")
    assert checker.main(["--no-lab"]) == 1
    assert "[FAIL] Model settings: overrides.toml: Investigation configuration has missing" in capsys.readouterr().out


def test_a_bad_key_file_fails_without_echoing_it(setup, capsys):
    checker, conf, _, _ = setup
    (conf / "llm_gateway_key.txt").write_text("two words " + KEY, encoding="utf-8")
    assert checker.main([]) == 1
    output = capsys.readouterr().out
    assert "[FAIL] API key: llm_gateway_key.txt: The configured API key file is invalid." in output
    assert KEY not in output and "two words" not in output


def test_a_local_servers_placeholder_passes_only_beside_a_local_server(setup, capsys):
    """FINAL-01: for a local server that needs no key, setup writes a placeholder in the key file. The check says
    so, and fails it beside a base URL off this computer, where a key is needed."""
    from bounded_agent.firstrun import NO_KEY

    checker, conf, _, _ = setup
    (conf / "llm_gateway_key.txt").write_text(NO_KEY + "\n", encoding="utf-8")
    remote = checker.check_model_settings()  # the fixture's gateway is https://gateway.example.test/v1
    assert [(item.status, item.name) for item in remote] == [("OK", "Model settings"), ("FAIL", "API key")]
    assert "isn't on this computer" in remote[1].detail and "Put the gateway key" in remote[1].fix
    overrides = conf / "overrides.toml"
    overrides.write_text(overrides.read_text(encoding="utf-8").replace("https://gateway.example.test/v1",
                                                                       "http://127.0.0.1:1234/v1"), encoding="utf-8")
    local = checker.check_model_settings()
    assert [(item.status, item.name) for item in local] == [("OK", "Model settings"), ("OK", "API key")]
    assert "on a local server on this computer" in local[0].detail and "needs none" in local[1].detail
    (conf / "llm_gateway_key.txt").write_text(KEY + "\n", encoding="utf-8")  # a local server that needs a key
    assert checker.check_model_settings()[1].detail == "llm_gateway_key.txt holds one key (not shown)"
    assert KEY not in capsys.readouterr().out


def test_a_lab_without_a_run_is_a_warning_and_a_down_lab_fails(setup, capsys, monkeypatch):
    checker, _, reads, _ = setup
    reads.ready.update(run_id=None, peers=dict.fromkeys(LAB_PEERS))
    assert checker.main([]) == 0
    output = capsys.readouterr().out
    assert "[WARN] Lab: no run" in output and "demo.py reset" in output
    assert warehouse_setup.check_lab()[1] is True  # the lab answered, so its ports are its own

    def down(path):
        try:
            raise OSError("refused")
        except OSError as error:
            raise ValueError("Warehouse read unavailable or malformed.") from error
    monkeypatch.setattr(warehouse_adapter, "read_docker", down)
    assert warehouse_setup.check_lab()[1] is False
    assert checker.main([]) == 1
    output = capsys.readouterr().out
    assert "[FAIL] Lab: unreachable" in output and "docker compose up -d --wait" in output
    assert "[FAIL] Ports 8765, 8766: 8765, 8766 in use, but the lab doesn't answer" in output
    # Before the lab is checked, busy lab ports are only a question.
    assert checker.main(["--no-lab"]) == 0
    assert "[WARN] Ports 8765, 8766" in capsys.readouterr().out


def test_an_old_lab_and_a_missing_docker_fail(setup, capsys, monkeypatch):
    checker, _, reads, _ = setup
    reads.ready["contract_version"] = "2.2.0"
    monkeypatch.setattr(warehouse_setup.shutil, "which", lambda name: None)
    assert checker.main([]) == 1
    output = capsys.readouterr().out
    assert "[FAIL] Lab: incompatible" in output and "3.0 or a later 3.x" in output
    assert "[FAIL] Docker: the docker CLI isn't on PATH" in output


def test_requirements_are_compared_with_the_pins(setup, monkeypatch):
    checker, *_ = setup
    monkeypatch.setattr(checker, "pinned_requirements", lambda: {"mcp": "0.0.1", "not-installed-package": "1.0"})
    result = checker.check_requirements()
    assert result.status == "FAIL" and "mcp" in result.detail and "not-installed-package is missing" in result.detail
    assert "pip install -r requirements.txt" in result.fix
    assert set(load_checker().pinned_requirements()) >= {"mcp", "openai", "starlette", "uvicorn", "pytest"}
    # Installed with pipx, the environment has no pip of its own: the pins alone are checked.
    import importlib.util
    monkeypatch.setattr(checker, "pinned_requirements", lambda: {"mcp": "2.2.0"})
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None if name == "pip" else object())
    assert checker.check_requirements() == checker.Result("OK", "Requirements", "1 pinned packages installed")


def test_the_watch_limits_are_checked_and_shown(setup, capsys):
    checker, conf, _, _ = setup
    path = conf / "integrations.toml"
    assert checker.main(["--no-lab"]) == 0
    # FINAL-02: the model budgets it keeps, the watch's hourly cap and every agent's for the UTC day
    assert ("[ OK ] Watch settings: scan every 2 s; undo proposed after 30 quiet s; analyses wait for an open "
            "dashboard; model calls: 60 an hour for the watch, and 100 calls and 1,000,000 tokens a UTC day for every "
            "agent") in capsys.readouterr().out
    # The retired hourly cap is ignored, with a hint to remove it.
    path.write_text(path.read_text(encoding="utf-8") + "[watch]\nhourly_model_calls = 2\nanalyze_headless = true\n"
                    "model_calls_per_day = 40\nmodel_tokens_per_day = 250000\n", encoding="utf-8")
    assert checker.main(["--no-lab"]) == 0
    assert ("[WARN] Watch settings: scan every 2 s; undo proposed after 30 quiet s; analyzes with no dashboard "
            "open (analyze_headless); model calls: 60 an hour for the watch, and 40 calls and 250,000 tokens a UTC day "
            "for every agent; [watch] hourly_model_calls is no longer used") in capsys.readouterr().out
    path.write_text(path.read_text(encoding="utf-8").replace("hourly_model_calls = 2", "scan_seconds = 99"),
                    encoding="utf-8")
    assert checker.main(["--no-lab"]) == 1
    output = capsys.readouterr().out
    assert "[FAIL] Watch settings: integrations.toml: [watch] scan_seconds" in output


def test_the_connector_the_settings_name_is_checked(setup, capsys):
    # O1b: an unknown connector is refused with the fix; a known one's table is validated by its
    # own setup hooks, and its own checks (none, for the kiosk) replace the lab's.
    checker, conf, _, _ = setup
    path = conf / "integrations.toml"
    path.write_text('[orders]\nurl = "x"\n', encoding="utf-8")
    assert checker.main(["--no-lab"]) == 1
    output = capsys.readouterr().out
    assert "[FAIL] Connector: Unknown connector: orders." in output and "bounded_response.connectors" in output
    registry.register("kiosk", "fake_connector:KioskConnector", "fake_connector:KioskSetup")
    try:
        path.write_text('[kiosk]\nrun_id = "k-1"\n', encoding="utf-8")
        assert checker.main(["--no-lab"]) == 0
        output = capsys.readouterr().out
        assert "[ OK ] Connector: kiosk (Kiosk (test system)), connector interface 2; [kiosk] is valid" in output
        assert "Lab settings" not in output and "Docker" not in output
        path.write_text("[kiosk]\nrun_id = 7\n", encoding="utf-8")
        assert checker.main(["--no-lab"]) == 1
        assert "[FAIL] Connector: kiosk (Kiosk (test system)), connector interface 2; integrations.toml: [kiosk] " \
               "run_id must be a short string." in capsys.readouterr().out
    finally:
        registry.unregister("kiosk")


@pytest.mark.parametrize("value,lab,taken,status", [
    (None, True, {8767}, "OK"), (None, True, set(), "WARN"), (None, False, set(), "OK"),
    (None, False, {8767}, "WARN"), (None, None, {8767}, "WARN"), ("8768", False, {8767}, "OK"),
    ("8768", False, {8768}, "FAIL"),
    ("8768", True, {8768}, "OK"), ("80", True, set(), "FAIL"), ("port", None, set(), "FAIL")])
def test_the_console_port_follows_lab_console_port(monkeypatch, value, lab, taken, status):
    # M5: the lab console's host port, 8767 unless LAB_CONSOLE_PORT names another. Without the
    # variable, a taken 8767 is only a warning: the launcher picks the next free port.
    monkeypatch.setattr(warehouse_setup, "LAB_FILE", Path("no-such-dir") / "lab.json")
    if value is None:
        monkeypatch.delenv("LAB_CONSOLE_PORT", raising=False)
    else:
        monkeypatch.setenv("LAB_CONSOLE_PORT", value)
    monkeypatch.setattr(localhost, "listening", lambda port: port in taken)
    result = warehouse_setup.check_console_port(lab)
    assert result.status == status, result
    if status == "FAIL" and taken:
        assert "LAB_CONSOLE_PORT" in result.fix


def test_the_console_port_the_launcher_chose_is_checked_while_the_lab_runs(monkeypatch, tmp_path):
    monkeypatch.delenv("LAB_CONSOLE_PORT", raising=False)
    monkeypatch.setattr(warehouse_setup, "LAB_FILE", tmp_path / "lab.json")
    (tmp_path / "lab.json").write_text('{"console_port": 8768}', encoding="utf-8")
    monkeypatch.setattr(localhost, "listening", lambda port: port in {8767, 8768})  # 8767: another program
    result = warehouse_setup.check_console_port(True)
    assert (result.status, result.name, result.detail) == ("OK", "Console port 8768", "held by the running lab")
    # With the lab stopped, the record is stale: 8767 is checked again.
    assert warehouse_setup.check_console_port(False).name == "Console port 8767"


def test_the_agent_store_is_checked_read_only(tmp_path):
    checker = load_checker()
    path = tmp_path / "runtime" / "agent.sqlite3"
    assert checker.check_store(path).status == "OK" and not path.exists()  # nothing is created
    from product import agent_store
    agent_store.AgentStore(path).close()
    before = path.read_bytes()
    result = checker.check_store(path)
    assert (result.status == "OK" and f"schema {agent_store.SCHEMA_VERSION}" in result.detail
            and path.read_bytes() == before)
    import sqlite3
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version = 99")
    assert checker.check_store(path).status == "FAIL"
    garbage = tmp_path / "other" / "agent.sqlite3"
    garbage.parent.mkdir()
    garbage.write_bytes(b"not a database")
    assert checker.check_store(garbage).status == "WARN"
