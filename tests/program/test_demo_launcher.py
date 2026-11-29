"""M5: the launcher, offline. Fake Docker, processes and browser; nothing starts and nothing private
is read or written."""

import importlib.util
import json
import socket
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from integrations.warehouse import settings as warehouse_settings
from integrations.warehouse import setup as warehouse_setup
from product import integration_settings, localhost

REPO = Path(__file__).resolve().parents[2]
TOKEN = "console-token-never-printed-5c1e"
RUN = "a" * 24


def load_launcher():
    spec = importlib.util.spec_from_file_location("demo_launcher", REPO / "dev" / "demo.py")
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
    monkeypatch.setattr(warehouse_setup, "LAB_FILE", tmp_path / "runtime" / "lab.json")
    monkeypatch.delenv("LAB_CONSOLE_PORT", raising=False)
    settings = conf / "integrations.toml"
    monkeypatch.setattr(integration_settings, "INTEGRATIONS_PATH", settings)
    commands, opened, started, envs = [], [], [], []

    def run(command, *, cwd=None, timeout=600, capture=False, env=None):
        commands.append((command, cwd))
        envs.append(env)
        if command[:3] == ["docker", "compose", "up"]:
            state.lab_running = True
            state.console_port = int(env["LAB_CONSOLE_PORT"])
        out = json.dumps({"console": f"http://127.0.0.1:{state.console_port}/#token={TOKEN}"}) if "console" in command else ""
        return subprocess.CompletedProcess(command, 0, stdout=out, stderr="")

    class Process:
        def __init__(self, command, **options):
            started.append((command, options))
            self.pid = 4242

    state = SimpleNamespace(dashboard=False, run=RUN, lab_running=False, console_port=8767, taken=set())
    monkeypatch.setattr(localhost, "port_free", lambda port: port not in state.taken)
    monkeypatch.setattr(localhost, "run", run)
    monkeypatch.setattr(demo.subprocess, "Popen", Process)
    monkeypatch.setattr(demo.webbrowser, "open", opened.append)
    monkeypatch.setattr(demo.shutil, "which", lambda name: "docker")
    monkeypatch.setattr(localhost, "answers", lambda url, host=None: state.dashboard or bool(started))
    monkeypatch.setattr(warehouse_setup, "lab_run", lambda url: state.run if state.lab_running else None)
    monkeypatch.setattr(localhost, "wait", lambda condition, seconds: bool(condition()))
    return SimpleNamespace(demo=demo, conf=conf, lab=lab, settings=settings, commands=commands, opened=opened,
                           started=started, state=state, envs=envs)


def write_settings(env):
    env.conf.mkdir(exist_ok=True)
    env.settings.write_text(f"[warehouse]\nlab_dir = '{env.lab}'\ncontract = \"{warehouse_settings.SUPPORTED_CONTRACT}\"\n",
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
    assert ran[-1][-2:] == [str(REPO / "dev" / "check_setup.py"), "--no-lab"]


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


def test_up_picks_a_free_console_port_when_8767_is_taken(launcher, capsys, monkeypatch):
    write_settings(launcher)
    launcher.state.taken = {8767, 8768}  # e.g. another program holds 8767
    assert launcher.demo.main(["up", "--no-browser"]) == 0
    (index, (command, _)), = [(i, item) for i, item in enumerate(launcher.commands) if item[0][:3] == ["docker", "compose", "up"]]
    assert launcher.envs[index]["LAB_CONSOLE_PORT"] == "8769"
    assert json.loads(warehouse_setup.LAB_FILE.read_text()) == {"console_port": 8769}
    assert "The lab console uses port 8769 (8767 is taken)." in capsys.readouterr().out
    assert launcher.demo.main(["status"]) == 0
    assert "console on port 8769" in capsys.readouterr().out
    assert launcher.demo.main(["down"]) == 0 and not warehouse_setup.LAB_FILE.exists()


def test_lab_console_port_overrides_the_choice_and_is_checked(launcher, capsys, monkeypatch):
    write_settings(launcher)
    monkeypatch.setenv("LAB_CONSOLE_PORT", "9001")
    assert launcher.demo.main(["up", "--no-browser"]) == 0
    assert [env["LAB_CONSOLE_PORT"] for env in launcher.envs if env] == ["9001"]
    launcher.state.lab_running = False
    launcher.state.taken = {9001}
    launcher.commands.clear()
    assert launcher.demo.main(["up", "--no-browser"]) == 1
    assert "unset LAB_CONSOLE_PORT" in capsys.readouterr().out
    assert launcher.commands == []  # refuse the exact, busy port before starting the lab
    monkeypatch.setenv("LAB_CONSOLE_PORT", "80")
    assert launcher.demo.main(["up", "--no-browser"]) == 1
    assert "LAB_CONSOLE_PORT must be a port number" in capsys.readouterr().out


def test_up_automatically_selects_both_ports_and_reuses_them(launcher, capsys):
    write_settings(launcher)
    launcher.state.taken = {8000, 8001, 8767, 8768}
    assert launcher.demo.main(["up"]) == 0
    assert launcher.started[0][0][-2:] == ["--port", "8002"]
    assert json.loads(launcher.demo.PID_FILE.read_text())["port"] == 8002
    assert json.loads(warehouse_setup.LAB_FILE.read_text())["console_port"] == 8769
    assert launcher.opened[0] == "http://127.0.0.1:8002/"
    assert launcher.opened[1] == f"http://127.0.0.1:8769/#token={TOKEN}"
    assert "8000 is unavailable" in capsys.readouterr().out
    launcher.state.taken.add(8002)
    assert launcher.demo.main(["up", "--no-browser"]) == 0
    assert len(launcher.started) == 1
    assert len([cmd for cmd, _ in launcher.commands if cmd[:3] == ["docker", "compose", "up"]]) == 1
    assert launcher.demo.main(["status"]) == 0
    output = capsys.readouterr().out
    assert "http://127.0.0.1:8002/" in output and "console on port 8769" in output


def test_explicit_dashboard_port_is_exact_and_busy_port_explains_automatic_choice(launcher, capsys):
    write_settings(launcher)
    launcher.state.taken = {8010}
    assert launcher.demo.main(["up", "--port", "8010", "--no-browser"]) == 1
    assert launcher.started == [] and launcher.opened == []
    assert not launcher.demo.PID_FILE.exists()
    assert "omit --port to choose a free one automatically" in capsys.readouterr().out


def test_a_non_http_listener_is_busy_and_the_os_can_choose_a_fallback(monkeypatch):
    demo = load_launcher()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        busy = listener.getsockname()[1]
        assert not localhost.port_free(busy)
        monkeypatch.setattr(demo, "DASHBOARD_PORTS", (busy,))
        port, _ = demo.choose_dashboard_port(None)
        assert port is not None and 1024 <= port <= 65535 and port != busy


@pytest.mark.parametrize("kind", ["dashboard", "console"])
def test_os_fallback_failure_stops_startup_cleanly(launcher, monkeypatch, capsys, kind):
    write_settings(launcher)
    launcher.state.lab_running = kind == "dashboard"
    monkeypatch.setattr(localhost, "port_free", lambda port: False)

    def unavailable(*args):
        raise OSError("no available socket")

    monkeypatch.setattr(localhost.socket, "socket", unavailable)
    assert launcher.demo.main(["up"]) == 1
    assert "no free loopback port is available" in capsys.readouterr().out
    assert launcher.started == [] and launcher.opened == []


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


def test_up_fresh_starts_the_instance_in_a_new_runtime_folder_and_status_names_it(launcher, capsys):
    write_settings(launcher)
    earlier = launcher.demo.RUNTIME / "runs"
    earlier.mkdir(parents=True)
    (earlier / "kept.txt").write_text("an earlier run", encoding="utf-8")
    assert launcher.demo.main(["up", "--fresh", "--no-browser", "--port", "8010"]) == 0
    (command, options), = launcher.started
    folder = Path(options["env"]["BRA_RUNTIME_DIR"])
    assert folder.parent == earlier and folder.is_dir() and list(folder.iterdir()) == []
    assert (earlier / "kept.txt").read_text(encoding="utf-8") == "an earlier run"  # nothing is deleted
    assert json.loads(launcher.demo.PID_FILE.read_text()) == {"pid": 4242, "port": 8010, "runtime": str(folder)}
    assert launcher.demo.main(["status"]) == 0
    assert f"Its runtime folder: {folder}" in capsys.readouterr().out
    # Each fresh start gets a folder of its own, even within the same second.
    launcher.demo.PID_FILE.unlink()
    launcher.started.clear()
    assert launcher.demo.main(["up", "--fresh", "--no-browser"]) == 0
    assert Path(launcher.started[0][1]["env"]["BRA_RUNTIME_DIR"]) != folder


def test_up_fresh_refuses_while_a_dashboard_runs(launcher, capsys):
    write_settings(launcher)
    launcher.demo.RUNTIME.mkdir()
    launcher.demo.PID_FILE.write_text(json.dumps({"pid": 1, "port": 8000}))
    launcher.state.dashboard = launcher.state.lab_running = True
    assert launcher.demo.main(["up", "--fresh"]) == 1
    assert "Stop it first" in capsys.readouterr().out
    assert launcher.started == [] and launcher.commands == [] and not (launcher.demo.RUNTIME / "runs").exists()


def test_down_stops_only_the_dashboard_it_started_then_the_lab(launcher, monkeypatch):
    write_settings(launcher)
    assert launcher.demo.main(["down"]) == 0  # nothing recorded: no process is touched
    assert not any(command[0] == "taskkill" for command, _ in launcher.commands)
    launcher.demo.RUNTIME.mkdir()
    launcher.demo.PID_FILE.write_text(json.dumps({"pid": 4242, "port": 8000}))
    calls = iter([True, False])
    monkeypatch.setattr(localhost, "answers", lambda url, host=None: next(calls, False))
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
