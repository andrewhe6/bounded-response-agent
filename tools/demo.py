"""Start and stop the whole demo with one command, on Windows, macOS or Linux (plan task M5).

Run it from the repository root with any Python 3.14:

    python tools/demo.py setup     # the virtual environment, its packages, and the private files
    python tools/demo.py up        # the lab, then the dashboard; opens both in the browser
    python tools/demo.py status    # what is running
    python tools/demo.py down      # stops the dashboard, then the lab (--volumes deletes its state)

`setup` never overwrites a private file: it copies a template only where none exists, and says
what to fill in. `up` starts the lab with `docker compose` from the `lab_dir` in
integrations.toml, then `server.py` in the background (its log and process ID in `runtime/`).
The dashboard prefers port 8000 and the lab console prefers 8767; busy ports are skipped
automatically. Use --port or LAB_CONSOLE_PORT to require an exact port. The chosen ports are
recorded in runtime/dashboard.json and runtime/lab.json. The console link carries that lab boot's
token: it is opened, never printed. No command calls a model, and none sends an operator action
(attack, scenario, fault) to the lab: those stay in the lab's console and CLI.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from product import paths  # noqa: E402 - the standard library only

RUNTIME = ROOT / "runtime"
PID_FILE, LOG_FILE = RUNTIME / "dashboard.json", RUNTIME / "dashboard.log"
LAB_FILE = RUNTIME / "lab.json"  # the console port the lab was started with
DASHBOARD_PORTS = tuple(range(8000, 8100))
CONSOLE_PORTS = (8767, *range(8768, 8800))  # the lab's default first, then the fallbacks
CONFIG = paths.config_dir()  # BRA_CONFIG_DIR, else ~/.bounded-response-conf
TEMPLATES = {"integrations.toml": ROOT / "config" / "integrations.example.toml",
             "overrides.toml": ROOT / "config" / "overrides.example.toml"}
LAB_WAIT, DASHBOARD_WAIT = 180, 60  # seconds
DETACHED = 0x00000008 | 0x00000200  # Windows: DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def say(text: str) -> None:
    print(text, flush=True)


def run(command: list[str], *, cwd: Path | None = None, timeout: float = 600,
        capture: bool = False, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """One fixed local command, never through a shell."""
    return subprocess.run(command, cwd=cwd, timeout=timeout, check=False, text=True,
                          capture_output=capture, env=env)


def venv_python() -> Path:
    folder = ROOT / ".venv"
    return folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def agent_python() -> str:
    """The virtual environment's Python when there is one, else this one."""
    return str(venv_python()) if venv_python().exists() else sys.executable


def lab_settings():
    """(lab folder, read URL) from integrations.toml; SystemExit with the fix when unusable."""
    from product import integration_settings

    try:
        settings = integration_settings.load_warehouse_settings()
    except ValueError as error:
        raise SystemExit(f"integrations.toml: {error} Run: python tools/demo.py setup") from None
    if settings.lab_dir is None or not (settings.lab_dir / "compose.yaml").is_file():
        raise SystemExit(f"Set lab_dir in integrations.toml in {paths.config_hint()} to the warehouse folder of a "
                         "bounded-response-docker clone (the folder with compose.yaml).")
    return settings.lab_dir, settings.read_url


def compose(lab_dir: Path, *args: str, capture: bool = False, timeout: float = 600,
            env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return run(["docker", "compose", *args], cwd=lab_dir, capture=capture, timeout=timeout, env=env)


def port_free(port: int) -> bool:
    """Nothing answers on this loopback port, and a listener could bind it."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return False
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def free_port(preferred: tuple[int, ...]) -> int | None:
    """Try the familiar ports first, then let the OS choose an available loopback port."""
    for port in preferred:
        if port_free(port):
            return port
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            return probe.getsockname()[1]
    except OSError:
        return None


def choose_dashboard_port(requested: int | None) -> tuple[int | None, str]:
    if requested is not None:
        if port_free(requested):
            return requested, "set by --port"
        return None, f"port {requested} is unavailable; omit --port to choose a free one automatically"
    port = free_port(DASHBOARD_PORTS)
    if port is None:
        return None, "no free loopback port is available"
    return port, "the default" if port == DASHBOARD_PORTS[0] else f"{DASHBOARD_PORTS[0]} is unavailable"


def choose_console_port() -> tuple[int | None, str]:
    """(port, how it was chosen) for the lab console; (None, why) when there is none to use."""
    value = os.environ.get("LAB_CONSOLE_PORT")
    if value is not None:
        if value.isdigit() and 1024 <= int(value) <= 65535:
            if port_free(int(value)):
                return int(value), "set by LAB_CONSOLE_PORT"
            return None, f"port {value} is unavailable; unset LAB_CONSOLE_PORT to choose a free one automatically"
        return None, "LAB_CONSOLE_PORT must be a port number from 1024 to 65535"
    port = free_port(CONSOLE_PORTS)
    if port is None:
        return None, "no free loopback port is available"
    return port, "the default" if port == CONSOLE_PORTS[0] else f"{CONSOLE_PORTS[0]} is taken"


def answers(url: str, host: str | None = None) -> bool:
    try:
        headers = {"Host": host} if host else {}
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=2) as response:
            return response.status == 200
    except (OSError, ValueError):
        return False


def lab_run(read_url: str) -> str | None:
    """The lab's run ID once the coordinator and every peer agree on one, else None."""
    try:
        with urllib.request.urlopen(read_url + "/ready", timeout=2) as response:
            ready = json.load(response)
    except (OSError, ValueError):
        return None
    run_id = ready.get("run_id") if type(ready) is dict else None
    peers = ready.get("peers") if type(ready) is dict else None
    return run_id if run_id and type(peers) is dict and set(peers.values()) == {run_id} else None


def wait(condition, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(1)
    return False


def dashboard_record() -> dict | None:
    try:
        record = json.loads(PID_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return record if type(record) is dict and type(record.get("pid")) is int and type(record.get("port")) is int else None


def shown(path: Path) -> str:
    """A path as the operator reads it: relative to the repository when it is inside it."""
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def dashboard_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/"


# ----- commands -----

def setup(_args) -> int:
    """The virtual environment, the pinned packages and the private files from their templates."""
    if sys.version_info[:2] != (3, 14):
        say(f"Python {sys.version_info.major}.{sys.version_info.minor} runs this; the agent needs 3.14.")
        return 1
    if not venv_python().exists():
        say("Creating the virtual environment in .venv ...")
        if run([sys.executable, "-m", "venv", str(ROOT / ".venv")]).returncode:
            return 1
    say("Installing the pinned packages ...")
    if run([str(venv_python()), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r",
            str(ROOT / "requirements.txt")]).returncode:
        return 1
    CONFIG.mkdir(parents=True, exist_ok=True)
    for name, template in TEMPLATES.items():
        target = CONFIG / name
        if target.exists():
            say(f"Kept your {target} (never overwritten).")
        else:
            shutil.copyfile(template, target)
            say(f"Created {target} from its template: edit it now.")
    say("Then: set lab_dir in integrations.toml to the lab's warehouse folder; in overrides.toml set the model, "
        "base_url and api_key_file of your OpenAI-compatible gateway, and put the key in that file.")
    say("Checking the setup (the lab isn't started yet) ...")
    return run([str(venv_python()), str(ROOT / "tools" / "check_setup.py"), "--no-lab"]).returncode


def up(args) -> int:
    lab_dir, read_url = lab_settings()
    if shutil.which("docker") is None:
        say("The docker CLI isn't on PATH: install or start Docker Desktop.")
        return 1
    if lab_run(read_url):
        # A lab that already runs is left alone: rebuilding it would recreate its containers and
        # start a new lab run in the middle of a demo.
        say("The lab is already running; it is left as it is.")
    else:
        console, why = choose_console_port()
        if console is None:
            say(f"No port for the lab console: {why}.")
            return 1
        if console != CONSOLE_PORTS[0]:
            say(f"The lab console uses port {console} ({why}).")
        say(f"Starting the lab in {lab_dir} (a first build takes a few minutes) ...")
        if compose(lab_dir, "up", "-d", "--build", "--wait", "--wait-timeout", str(LAB_WAIT),
                   timeout=LAB_WAIT + 600, env={**os.environ, "LAB_CONSOLE_PORT": str(console)}).returncode:
            say("The lab didn't start. Ports 8765 and 8766 must be free, and so must the console's "
                f"{console}; then run up again. See: docker compose ps")
            return 1
        RUNTIME.mkdir(exist_ok=True)
        LAB_FILE.write_text(json.dumps({"console_port": console}), encoding="utf-8")
    if not wait(lambda: lab_run(read_url), 60):
        say("The lab answers but has no run yet; check: docker compose ps")
        return 1
    say(f"Lab ready: run {lab_run(read_url)[:8]}...")
    record = dashboard_record()
    if record and answers(dashboard_url(record["port"]), f"127.0.0.1:{record['port']}"):
        say(f"The dashboard already runs at {dashboard_url(record['port'])}")
        port = record["port"]
    else:
        port, why = choose_dashboard_port(args.port)
        if port is None:
            say(f"No port for the dashboard: {why}.")
            return 1
        if port != DASHBOARD_PORTS[0]:
            say(f"The dashboard uses port {port} ({why}).")
        RUNTIME.mkdir(exist_ok=True)
        options = ({"creationflags": DETACHED} if os.name == "nt" else {"start_new_session": True})
        with LOG_FILE.open("ab") as log:
            process = subprocess.Popen([agent_python(), str(ROOT / "server.py"), "--port", str(port)], cwd=ROOT,
                                       stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **options)
        PID_FILE.write_text(json.dumps({"pid": process.pid, "port": port}), encoding="utf-8")
        if not wait(lambda: answers(dashboard_url(port), f"127.0.0.1:{port}"), DASHBOARD_WAIT):
            say(f"The dashboard didn't answer; see {shown(LOG_FILE)}")
            return 1
        say(f"Dashboard ready at {dashboard_url(port)} (log: {shown(LOG_FILE)})")
    if not args.no_browser:
        webbrowser.open(dashboard_url(port))
        link = console_link(lab_dir)
        if link:
            webbrowser.open(link)  # carries this lab boot's console token: opened, never printed
            say("Opened the dashboard and the lab console.")
        else:
            say("Opened the dashboard. For the lab console run, in the lab folder: "
                "docker compose exec orders python demo.py console")
    return 0


def console_link(lab_dir: Path) -> str | None:
    """The lab console's link for this boot, from the lab's own CLI inside its container."""
    result = compose(lab_dir, "exec", "-T", "orders", "python", "demo.py", "console", capture=True, timeout=60)
    try:
        link = json.loads(result.stdout)["console"] if result.returncode == 0 else None
    except (ValueError, KeyError, TypeError):
        return None
    return link if type(link) is str and link.startswith("http://127.0.0.1:") else None


def stop_dashboard() -> bool:
    """Stop the dashboard this launcher started, and only it: its port must still answer."""
    record = dashboard_record()
    if record is None:
        return False
    pid, port = record["pid"], record["port"]
    if answers(dashboard_url(port), f"127.0.0.1:{port}"):
        if os.name == "nt":
            run(["taskkill", "/PID", str(pid), "/T", "/F"], capture=True, timeout=30)
        else:
            import signal
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        wait(lambda: not answers(dashboard_url(port), f"127.0.0.1:{port}"), 15)
    PID_FILE.unlink(missing_ok=True)
    return True


def down(args) -> int:
    say("Dashboard stopped." if stop_dashboard() else "No dashboard started by this launcher is running.")
    lab_dir, _ = lab_settings()
    command = ["down", "--volumes"] if args.volumes else ["down"]
    result = compose(lab_dir, *command)
    say("Lab stopped" + (" and its state deleted." if args.volumes else ".") if result.returncode == 0
        else "docker compose down failed; see its output above.")
    if result.returncode == 0:
        LAB_FILE.unlink(missing_ok=True)
    return result.returncode


def recorded_console_port() -> int | None:
    """The console port `up` started the lab with, if it recorded one."""
    try:
        port = json.loads(LAB_FILE.read_text(encoding="utf-8")).get("console_port")
    except (OSError, ValueError, AttributeError):
        return None
    return port if type(port) is int and 1024 <= port <= 65535 else None


def status(_args) -> int:
    lab_dir, read_url = lab_settings()
    run_id = lab_run(read_url)
    console = recorded_console_port()
    say(f"Lab ({lab_dir}): " + (f"ready, run {run_id[:8]}..." if run_id else "not ready")
        + (f"; console on port {console}" if run_id and console else ""))
    record = dashboard_record()
    if record and answers(dashboard_url(record["port"]), f"127.0.0.1:{record['port']}"):
        say(f"Dashboard: running at {dashboard_url(record['port'])}")
    else:
        say("Dashboard: not running (start both with: python tools/demo.py up)")
    return 0 if run_id else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="the virtual environment, its packages and the private files")
    start = commands.add_parser("up", help="start the lab and the dashboard, and open both")
    start.add_argument("--port", type=int, help="require this dashboard port (default: choose a free port, preferring 8000)")
    start.add_argument("--no-browser", action="store_true", help="don't open the browser")
    stop = commands.add_parser("down", help="stop the dashboard and the lab")
    stop.add_argument("--volumes", action="store_true", help="also delete the lab's state")
    commands.add_parser("status", help="say what is running")
    args = parser.parse_args(argv)
    if getattr(args, "port", None) is not None and args.port not in range(1024, 65536):
        parser.error("--port must be 1024-65535")
    return {"setup": setup, "up": up, "down": down, "status": status}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
