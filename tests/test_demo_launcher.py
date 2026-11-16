"""M5: the launcher, offline. Fake Docker, processes and browser; nothing starts and nothing private
is read or written."""

import importlib.util
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import integration_settings

REPO = Path(__file__).resolve().parents[1]
TOKEN = "console-token-never-printed-5c1e"
RUN = "a" * 24


def load_launcher():
    spec = importlib.util.spec_from_file_location("demo_launcher", REPO / "tools" / "demo.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    demo = load_launcher()
    conf, lab = tmp_path / "conf", tmp_path / "lab" / "warehouse"
    lab.mkdir(parents=True)
    (lab / "compose.yaml").write_text("name: warehouse-demo\nservices: {}\n", encoding="utf-8")
    monkeypatch.setattr(demo, "CONFIG", conf)
    monkeypatch.setattr(demo, "RUNTIME", tmp_path / "runtime")
    monkeypatch.setattr(demo, "PID_FILE", tmp_path / "runtime" / "dashboard.json")
    monkeypatch.setattr(demo, "LOG_FILE", tmp_path / "runtime" / "dashboard.log")
    settings = conf / "integrations.toml"
    monkeypatch.setattr(integration_settings, "INTEGRATIONS_PATH", settings)
    commands, opened, started = [], [], []

    def run(command, *, cwd=None, timeout=600, capture=False):
        commands.append((command, cwd))
        if command[:3] == ["docker", "compose", "up"]:
            state.lab_running = True
        out = json.dumps({"console": f"http://127.0.0.1:8767/#token={TOKEN}"}) if "console" in command else ""
        return subprocess.CompletedProcess(command, 0, stdout=out, stderr="")

    class Process:
        def __init__(self, command, **options):
            started.append((command, options))
            self.pid = 4242

    state = SimpleNamespace(dashboard=False, run=RUN, lab_running=False)
    monkeypatch.setattr(demo, "run", run)
    monkeypatch.setattr(demo.subprocess, "Popen", Process)
    monkeypatch.setattr(demo.webbrowser, "open", opened.append)
    monkeypatch.setattr(demo.shutil, "which", lambda name: "docker")
    monkeypatch.setattr(demo, "answers", lambda url, host=None: state.dashboard or bool(started))
    monkeypatch.setattr(demo, "lab_run", lambda url: state.run if state.lab_running else None)
    monkeypatch.setattr(demo, "wait", lambda condition, seconds: bool(condition()))
    return SimpleNamespace(demo=demo, conf=conf, lab=lab, settings=settings, commands=commands, opened=opened,
                           started=started, state=state)


def write_settings(env):
    env.conf.mkdir(exist_ok=True)
    env.settings.write_text(f"[warehouse]\nlab_dir = '{env.lab}'\ncontract = \"{integration_settings.SUPPORTED_CONTRACT}\"\n",
                            encoding="utf-8")


def test_setup_copies_the_templates_only_where_none_exists(launcher, capsys, monkeypatch):
    monkeypatch.setattr(launcher.demo, "venv_python", lambda: REPO / "server.py")  # an existing file
    launcher.conf.mkdir()
    (launcher.conf / "overrides.toml").write_text("mine", encoding="utf-8")
    assert launcher.demo.main(["setup"]) == 0
    assert (launcher.conf / "integrations.toml").read_text(encoding="utf-8") == (
        REPO / "config" / "integrations.example.toml").read_text(encoding="utf-8")
    assert (launcher.conf / "overrides.toml").read_text(encoding="utf-8") == "mine"
    output = capsys.readouterr().out
    assert "never overwritten" in output and "edit it now" in output
    ran = [command for command, _ in launcher.commands]
    assert any("requirements.txt" in part for command in ran for part in command)
    assert ran[-1][-2:] == [str(REPO / "tools" / "check_setup.py"), "--no-lab"]


def test_up_starts_the_lab_then_the_dashboard_and_opens_both(launcher, capsys):
    write_settings(launcher)
    assert launcher.demo.main(["up", "--port", "8010"]) == 0
    lab_commands = [command for command, cwd in launcher.commands if cwd == launcher.lab]
    assert lab_commands[0][:4] == ["docker", "compose", "up", "-d"] and "--build" in lab_commands[0]
    assert lab_commands[1][2:] == ["exec", "-T", "orders", "python", "demo.py", "console"]
    (command, options), = launcher.started
    assert command[1:] == [str(REPO / "server.py"), "--port", "8010"]
    assert options["stdin"] == subprocess.DEVNULL
    assert json.loads(launcher.demo.PID_FILE.read_text()) == {"pid": 4242, "port": 8010}
    assert launcher.opened == ["http://127.0.0.1:8010/", f"http://127.0.0.1:8767/#token={TOKEN}"]
    output = capsys.readouterr().out
    assert TOKEN not in output and "Opened the dashboard and the lab console." in output
    # Only the lab's own read of its console link: no attack, scenario, reset or fault.
    assert not any(word in part for command in lab_commands for part in command
                   for word in ("attack", "scenario", "reset", "fault"))


def test_up_reuses_a_running_dashboard_and_stops_when_the_lab_has_no_run(launcher):
    write_settings(launcher)
    launcher.demo.RUNTIME.mkdir()
    launcher.demo.PID_FILE.write_text(json.dumps({"pid": 1, "port": 8000}))
    launcher.state.dashboard = launcher.state.lab_running = True
    assert launcher.demo.main(["up", "--no-browser"]) == 0
    # A running lab is left alone: rebuilding it would start a new lab run mid-demo.
    assert not any(command[:3] == ["docker", "compose", "up"] for command, _ in launcher.commands)
    assert launcher.started == [] and launcher.opened == []
    launcher.state.run = None
    assert launcher.demo.main(["up"]) == 1


def test_down_stops_only_the_dashboard_it_started_then_the_lab(launcher, monkeypatch):
    write_settings(launcher)
    assert launcher.demo.main(["down"]) == 0  # nothing recorded: no process is touched
    assert not any(command[0] == "taskkill" for command, _ in launcher.commands)
    launcher.demo.RUNTIME.mkdir()
    launcher.demo.PID_FILE.write_text(json.dumps({"pid": 4242, "port": 8000}))
    calls = iter([True, False])
    monkeypatch.setattr(launcher.demo, "answers", lambda url, host=None: next(calls, False))
    killed = []
    monkeypatch.setattr(launcher.demo.os, "kill", lambda pid, sig: killed.append(pid))
    assert launcher.demo.main(["down", "--volumes"]) == 0
    stops = [command for command, _ in launcher.commands if command[0] == "taskkill"]
    assert (stops and stops[0][:3] == ["taskkill", "/PID", "4242"]) or killed == [4242]
    assert not launcher.demo.PID_FILE.exists()
    assert launcher.commands[-1][0] == ["docker", "compose", "down", "--volumes"]


def test_a_missing_lab_folder_says_how_to_fix_it(launcher):
    with pytest.raises(SystemExit, match="lab_dir"):
        launcher.demo.main(["status"])
    write_settings(launcher)
    (launcher.lab / "compose.yaml").unlink()
    with pytest.raises(SystemExit, match="compose.yaml"):
        launcher.demo.main(["up"])
    with pytest.raises(SystemExit):
        launcher.demo.main(["up", "--port", "80"])
