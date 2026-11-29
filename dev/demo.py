"""Start and stop the whole demo with one command, on Windows, macOS or Linux (plan task M5).

Run it from the repository root with any Python 3.14:

    python dev/demo.py setup     # the virtual environment, its packages, and the private files
    python dev/demo.py up        # the connected system, then the dashboard; opens both in the browser
    python dev/demo.py up --fresh  # the same, its instance in a new runtime folder (runtime/runs/<time>)
    python dev/demo.py status    # what is running
    python dev/demo.py down      # stops the dashboard, then the system (--volumes deletes its state)

`setup` never overwrites a private file: it copies a template only where none exists, and says
what to fill in. `up` starts the system the private settings name through its connector's launcher
(O1c; for the warehouse lab, `docker compose` in the `lab_dir` of integrations.toml, its console
port chosen and recorded in runtime/lab.json), then `server.py` in the background (its log and
process ID in `runtime/`). The dashboard prefers port 8000; a busy port is skipped automatically,
and --port requires an exact one. The chosen port is recorded in runtime/dashboard.json. `up --fresh`
starts the instance with a store and journals of its own, in a new folder under runtime/runs/, so a
rehearsal's decisions (the decision history's 24-hour caution) don't carry into the next demo; nothing
is deleted, and the folder is recorded beside the port for `status`. A system's
console link may carry a per-boot token: it is opened, never printed. No command calls a model,
and none sends an operator action (attack, scenario, fault) to the system: those stay in the
system's own console and CLI.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from product import localhost, paths  # noqa: E402 - the standard library only

RUNTIME = paths.runtime_dir()  # BRA_RUNTIME_DIR, else the clone's runtime/ (O2a)
PID_FILE, LOG_FILE = RUNTIME / "dashboard.json", RUNTIME / "dashboard.log"
DASHBOARD_PORTS = tuple(range(8000, 8100))
CONFIG = paths.config_dir()  # BRA_CONFIG_DIR, else ~/.bounded-response-conf
TEMPLATES = {"integrations.toml": ROOT / "config" / "integrations.example.toml",
             "overrides.toml": ROOT / "config" / "overrides.example.toml"}
DASHBOARD_WAIT = 60  # seconds
DETACHED = 0x00000008 | 0x00000200  # Windows: DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def say(text: str) -> None:
    print(text, flush=True)


def venv_python() -> Path:
    folder = ROOT / ".venv"
    return folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def agent_python() -> str:
    """The virtual environment's Python when there is one, else this one."""
    return str(venv_python()) if venv_python().exists() else sys.executable


def system_launcher():
    """The configured connector's launcher (O1c); SystemExit with the fix when there is none to use."""
    from product import registry  # the standard library only, like the connector's setup hooks

    try:
        name = registry.configured_name()
        hooks = registry.setup(name)
        launcher = hooks.launcher() if hooks is not None else None
    except ValueError as error:
        raise SystemExit(str(error)) from None
    if launcher is None:
        raise SystemExit(f"The {name} connector has no launcher: start and stop that system with its own tools, "
                         "and the dashboard with: bounded-agent serve")
    return launcher


def choose_dashboard_port(requested: int | None) -> tuple[int | None, str]:
    if requested is not None:
        if localhost.port_free(requested):
            return requested, "set by --port"
        return None, f"port {requested} is unavailable; omit --port to choose a free one automatically"
    port = localhost.free_port(DASHBOARD_PORTS)
    if port is None:
        return None, "no free loopback port is available"
    return port, "the default" if port == DASHBOARD_PORTS[0] else f"{DASHBOARD_PORTS[0]} is unavailable"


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


def dashboard_answers(port: int) -> bool:
    return localhost.answers(dashboard_url(port), f"127.0.0.1:{port}")


# ----- commands -----

def setup(_args) -> int:
    """The virtual environment, the pinned packages and the private files from their templates."""
    if sys.version_info[:2] != (3, 14):
        say(f"Python {sys.version_info.major}.{sys.version_info.minor} runs this; Bounded Response needs 3.14.")
        return 1
    if not venv_python().exists():
        say("Creating the virtual environment in .venv ...")
        if localhost.run([sys.executable, "-m", "venv", str(ROOT / ".venv")]).returncode:
            return 1
    say("Installing the pinned packages ...")
    if localhost.run([str(venv_python()), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r",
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
    say("Then: fill in the connector table of integrations.toml (for the warehouse lab, lab_dir: the lab's "
        "warehouse folder); in overrides.toml set the model, base_url and api_key_file of your "
        "OpenAI-compatible gateway, and put the key in that file.")
    say("Checking the setup (the system isn't started yet) ...")
    return localhost.run([str(venv_python()), str(ROOT / "dev" / "check_setup.py"), "--no-lab"]).returncode


def fresh_runtime() -> Path:
    """A new, empty runtime folder for one demo run: runtime/runs/<UTC time>, never one that exists."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    for suffix in ("", *(f"-{n}" for n in range(2, 100))):
        folder = RUNTIME / "runs" / (stamp + suffix)
        try:
            folder.mkdir(parents=True)
        except FileExistsError:
            continue
        return folder
    raise SystemExit(f"No new runtime folder could be made in {shown(RUNTIME / 'runs')}.")


def up(args) -> int:
    record = dashboard_record()
    if args.fresh and record and dashboard_answers(record["port"]):
        say(f"The dashboard already runs at {dashboard_url(record['port'])} with its own runtime folder. "
            "Stop it first (python dev/demo.py down), then run up --fresh.")
        return 1
    launcher = system_launcher()
    if not launcher.start(say):
        return 1
    if record and dashboard_answers(record["port"]):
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
        entry = {"pid": 0, "port": port}
        if args.fresh:
            folder = fresh_runtime()
            options["env"] = {**os.environ, paths.RUNTIME_ENV: str(folder)}
            entry["runtime"] = str(folder)
            say(f"The instance starts with a new runtime folder: {shown(folder)}")
        with LOG_FILE.open("ab") as log:
            process = subprocess.Popen([agent_python(), str(ROOT / "server.py"), "--port", str(port)], cwd=ROOT,
                                       stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **options)
        entry["pid"] = process.pid
        PID_FILE.write_text(json.dumps(entry), encoding="utf-8")
        if not localhost.wait(lambda: dashboard_answers(port), DASHBOARD_WAIT):
            say(f"The dashboard didn't answer; see {shown(LOG_FILE)}")
            return 1
        say(f"Dashboard ready at {dashboard_url(port)} (log: {shown(LOG_FILE)})")
    if not args.no_browser:
        webbrowser.open(dashboard_url(port))
        link = launcher.console()
        if link:
            webbrowser.open(link)  # may carry this boot's console token: opened, never printed
            say(f"Opened the dashboard and {launcher.console_name}.")
        else:
            say(f"Opened the dashboard. {launcher.console_hint}")
    return 0


def stop_dashboard() -> bool:
    """Stop the dashboard this launcher started, and only it: its port must still answer."""
    record = dashboard_record()
    if record is None:
        return False
    pid, port = record["pid"], record["port"]
    if dashboard_answers(port):
        if os.name == "nt":
            localhost.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture=True, timeout=30)
        else:
            import signal
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        localhost.wait(lambda: not dashboard_answers(port), 15)
    PID_FILE.unlink(missing_ok=True)
    return True


def down(args) -> int:
    say("Dashboard stopped." if stop_dashboard() else "No dashboard started by this launcher is running.")
    return 0 if system_launcher().stop(volumes=args.volumes, say=say) else 1


def status(_args) -> int:
    ready, line = system_launcher().status()
    say(line)
    record = dashboard_record()
    if record and dashboard_answers(record["port"]):
        say(f"Dashboard: running at {dashboard_url(record['port'])}")
        if type(record.get("runtime")) is str:
            folder = shown(Path(record["runtime"]))
            say(f"Its runtime folder: {folder} (check it with: bounded-agent check --runtime-dir {folder})")
    else:
        say("Dashboard: not running (start both with: python dev/demo.py up)")
    return 0 if ready else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="the virtual environment, its packages and the private files")
    start = commands.add_parser("up", help="start the system and the dashboard, and open both")
    start.add_argument("--port", type=int, help="require this dashboard port (default: choose a free port, preferring 8000)")
    start.add_argument("--no-browser", action="store_true", help="don't open the browser")
    start.add_argument("--fresh", action="store_true",
                       help="start the instance in a new runtime folder, so no earlier run's decisions carry over")
    stop = commands.add_parser("down", help="stop the dashboard and the system")
    stop.add_argument("--volumes", action="store_true", help="also delete the system's state")
    commands.add_parser("status", help="say what is running")
    args = parser.parse_args(argv)
    if getattr(args, "port", None) is not None and args.port not in range(1024, 65536):
        parser.error("--port must be 1024-65535")
    return {"setup": setup, "up": up, "down": down, "status": status}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
