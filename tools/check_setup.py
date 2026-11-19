"""Check this computer's setup for the bounded response agent, without printing any secret.

Plan task P2.1a. Run it from the repository root, in the agent window:

    .venv\\Scripts\\python.exe tools\\check_setup.py            # everything, once the lab is up
    .venv\\Scripts\\python.exe tools\\check_setup.py --no-lab   # before the lab is started

Each check prints OK, WARN or FAIL, and every failure says how to fix it. The exit code is 1 if
any check failed. It reads the two private files in the configuration folder (`BRA_CONFIG_DIR`,
else ~/.bounded-response-conf), checks that the folder is outside every repository and that the API
key file holds a key without printing it, and reads the lab only through its fixed read-only
routes. It never calls a model, never writes to the lab, never opens the lab console and never changes a file.
`bra check` runs it too.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
from importlib import metadata
from pathlib import Path
from typing import Callable, NamedTuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from product import paths  # noqa: E402 - the standard library only, so it loads before the requirements

PYTHON = (3, 14)
DASHBOARD_PORT, LAB_PORTS = 8000, (8765, 8766)
# The lab's operator console (lab contract 3.0.0): 8767, or LAB_CONSOLE_PORT, or the free port
# `tools/demo.py up` chose and recorded in runtime/lab.json when 8767 was taken.
CONSOLE_PORT = 8767
LAB_FILE = ROOT / "runtime" / "lab.json"
CONFIG_HINT = paths.config_hint()


def recorded_console_port() -> int | None:
    """The console port the launcher started the lab with, if it recorded one."""
    try:
        port = json.loads(LAB_FILE.read_text(encoding="utf-8")).get("console_port")
    except (OSError, ValueError, AttributeError):
        return None
    return port if type(port) is int and 1024 <= port <= 65535 else None


def console_port(lab_answers: bool | None = None) -> int | None:
    """The console's host port: LAB_CONSOLE_PORT; else, while the lab runs, the port the launcher
    recorded; else 8767. None if the variable is malformed."""
    value = os.environ.get("LAB_CONSOLE_PORT")
    if value is None:
        return (recorded_console_port() if lab_answers else None) or CONSOLE_PORT
    return int(value) if value.isdigit() and 1024 <= int(value) <= 65535 else None


class Result(NamedTuple):
    status: str  # "OK", "WARN" or "FAIL"
    name: str
    detail: str
    fix: str = ""


def run(command: list[str], timeout: float = 60) -> subprocess.CompletedProcess:
    """One fixed local command, with its output captured (never a shell)."""
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)


def listening(port: int) -> bool:
    """Whether something accepts connections on this loopback port."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def check_python() -> Result:
    version = sys.version_info
    text = f"Python {version.major}.{version.minor}.{version.micro}"
    if version[:2] == PYTHON:
        return Result("OK", "Python", text)
    if version[:2] > PYTHON:
        return Result("WARN", "Python", f"{text}; this project is tested on 3.14",
                      "Use Python 3.14 if anything below fails: py -3.14 -m venv .venv")
    return Result("FAIL", "Python", f"{text}; this project needs 3.14",
                  "Create the virtual environment with Python 3.14: py -3.14 -m venv .venv")


def pinned_requirements() -> dict[str, str]:
    pins = {}
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"\s*([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+)\s*", line.split("#")[0])
        if match:
            pins[match[1]] = match[2]
    return pins


def check_requirements() -> Result:
    fix = r"Install them: .venv\Scripts\python.exe -m pip install -r requirements.txt"
    try:
        pins = pinned_requirements()
    except OSError:
        return Result("FAIL", "Requirements", "requirements.txt is unreadable", "Run this from a clone of the agent.")
    wrong = []
    for name, version in pins.items():
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            wrong.append(f"{name} is missing")
            continue
        if installed != version:
            wrong.append(f"{name} {installed} instead of {version}")
    if wrong:
        return Result("FAIL", "Requirements", "; ".join(wrong), fix)
    try:
        checked = run([sys.executable, "-m", "pip", "check"])
    except (OSError, subprocess.SubprocessError):
        return Result("WARN", "Requirements", f"{len(pins)} pins installed; pip check could not run")
    if checked.returncode != 0:
        first = (checked.stdout or checked.stderr).strip().splitlines()[:1]
        return Result("FAIL", "Requirements", f"pip check: {first[0] if first else 'failed'}", fix)
    return Result("OK", "Requirements", f"{len(pins)} pinned packages installed; pip check passes")


def check_model_settings() -> list[Result]:
    """overrides.toml, strictly validated, and the key file it names, never printed."""
    try:
        from product import monitor
        settings = monitor.load_settings(monitor.CONFIG_PATH)
    except ImportError:
        return [Result("FAIL", "Model settings", "the agent's modules can't be imported",
                       "Install the requirements first (see above).")]
    except ValueError as error:
        return [Result("FAIL", "Model settings", f"overrides.toml: {error}",
                       f"Copy config/overrides.example.toml to {CONFIG_HINT}/overrides.toml, then set model and "
                       "base_url (README step 3).")]
    results = [Result("OK", "Model settings", f"overrides.toml is valid; model {settings.model}, "
                      f"up to {settings.max_api_rounds} model calls per stage"),
               Result("OK", "MCP URL", "mcp_server_url is a loopback /mcp URL")]
    try:
        monitor.load_api_key(settings.api_key_file)
        results.append(Result("OK", "API key", f"{settings.api_key_file.name} holds one key (not shown)"))
    except ValueError as error:
        results.append(Result("FAIL", "API key", f"{settings.api_key_file.name}: {error}",
                              f"Put the gateway key on the first line of {settings.api_key_file.name} in "
                              f"{CONFIG_HINT}, with nothing else in the file."))
    return results


def check_config_dir() -> Result:
    """The private configuration folder: present, and outside every git repository (no secret in a
    clone). Only the folder is looked at here; its files are read by the checks below."""
    try:
        from product import integration_settings
        folder = Path(integration_settings.INTEGRATIONS_PATH).parent
    except ImportError:
        folder = paths.config_dir()
    fix = (f"Create {CONFIG_HINT} outside every repository and copy the two templates in config/ into it "
           "(README step 3); or point BRA_CONFIG_DIR at such a folder.")
    if not folder.is_dir():
        return Result("FAIL", "Config folder", f"{CONFIG_HINT} doesn't exist", fix)
    try:
        resolved = folder.resolve()
    except OSError:
        return Result("FAIL", "Config folder", f"{CONFIG_HINT} can't be resolved", fix)
    if any((parent / ".git").exists() for parent in (resolved, *resolved.parents)):
        return Result("FAIL", "Config folder", f"{CONFIG_HINT} is inside a git repository",
                      "Keep private settings outside every repository: move the folder, then set BRA_CONFIG_DIR "
                      "to it if it isn't ~/.bounded-response-conf.")
    return Result("OK", "Config folder", f"{CONFIG_HINT}, outside every repository")


def check_lab_settings() -> Result:
    """integrations.toml, strictly validated, and the lab folder it names."""
    fix = (f"Rerun the first block of README step 3, or edit {CONFIG_HINT}/integrations.toml so lab_dir is "
           "the lab clone's warehouse folder.")
    try:
        from product import integration_settings
        from integrations.warehouse import control as warehouse_control
        settings = integration_settings.load_warehouse_settings()
    except ImportError:
        return Result("FAIL", "Lab settings", "the agent's modules can't be imported",
                      "Install the requirements first (see above).")
    except ValueError as error:
        return Result("FAIL", "Lab settings", f"integrations.toml: {error}", fix)
    try:
        folder = warehouse_control.compose_dir(settings)
    except ValueError as error:
        reason = ("lab_dir is not set, so approved controls would be refused" if str(error) == "lab_dir_unset" else
                  "lab_dir isn't a warehouse folder whose compose.yaml names the warehouse-demo project")
        return Result("FAIL", "Lab settings", f"integrations.toml: {reason}", fix)
    return Result("OK", "Lab settings", f"read_url {settings.read_url}; lab_dir {folder}")


def check_watch_settings() -> Result:
    """The optional [watch] table of integrations.toml: the watch's scan interval and limits."""
    try:
        from product import integration_settings
        watch = integration_settings.load_watch_settings()
    except ImportError:
        return Result("FAIL", "Watch settings", "the agent's modules can't be imported",
                      "Install the requirements first (see above).")
    except ValueError as error:
        return Result("FAIL", "Watch settings", f"integrations.toml: {error}",
                      f"Fix or remove the [watch] table in {CONFIG_HINT}/integrations.toml; "
                      "config/integrations.example.toml shows the keys and their ranges.")
    detail = (f"scan every {watch.scan_seconds} s; undo proposed after {watch.undo_quiet_seconds} quiet s; "
              + ("analyses run with no dashboard open (analyze_headless)" if watch.analyze_headless
                 else "analyses wait for an open dashboard"))
    if watch.retired:
        return Result("WARN", "Watch settings", detail + f"; [watch] {', '.join(watch.retired)} is no longer used",
                      f"Remove it from {CONFIG_HINT}/integrations.toml; it is ignored.")
    return Result("OK", "Watch settings", detail)


def check_docker() -> Result:
    fix = "Install Docker Desktop, start it, and wait until it says it is running (Linux containers)."
    if shutil.which("docker") is None:
        return Result("FAIL", "Docker", "the docker CLI isn't on PATH", fix)
    try:
        info = run(["docker", "info", "--format", "{{.OSType}}"], timeout=30)
        compose = run(["docker", "compose", "version", "--short"], timeout=30)
    except (OSError, subprocess.SubprocessError):
        return Result("FAIL", "Docker", "docker didn't answer", fix)
    if info.returncode != 0 or info.stdout.strip() != "linux":
        return Result("FAIL", "Docker", "Docker Desktop isn't running Linux containers", fix)
    if compose.returncode != 0:
        return Result("FAIL", "Docker", "docker compose isn't available", "Update Docker Desktop.")
    return Result("OK", "Docker", f"Linux containers; Compose {compose.stdout.strip()}")


def check_lab(read: Callable[[str], dict] | None = None) -> tuple[Result, bool]:
    """The lab answers on read_url with contract 3.x, and its reads match the contract.

    Also returns whether the lab answered at all, which the ports check needs.
    """
    try:
        from integrations.warehouse import adapter as warehouse_adapter
        from integrations.warehouse import watch as warehouse_watch
    except ImportError:
        return Result("FAIL", "Lab", "the agent's modules can't be imported", "Install the requirements first."), False
    read = read or warehouse_adapter.read_docker
    answered = False
    try:
        ready = read("/ready")
        answered = True
        run_id = warehouse_watch.check_ready(ready)
        data = warehouse_adapter.validate_events(read("/events?limit=100&after=0"))
        health, rules = read("/health"), read("/rules")
        warehouse_adapter.validate_state(health, rules, run_id)
        warehouse_adapter.validate_controls(read("/controls"), run_id)
        traffic = warehouse_adapter.validate_components(read("/components"), run_id)["traffic"]
        if data["run_id"] != run_id:
            raise warehouse_watch.LabProblem("between_runs")
    except (ValueError, OSError, KeyError, TypeError) as error:
        problem = warehouse_watch.read_problem(error)
        # An HTTP error on /ready still came from the lab; a refused or settings error did not.
        answered = answered or problem.kind in {"between_runs", "invalid"}
        status = "WARN" if problem.kind in {"no_run", "between_runs"} else "FAIL"
        return Result(status, "Lab", f"{problem.kind.replace('_', ' ')}", str(problem)), answered
    return Result("OK", "Lab", f"contract 3, run {run_id[:8]}..., {data['latest_sequence']} events, "
                  f"mission {'healthy' if health['healthy'] else 'unhealthy'}, "
                  f"business traffic {'on' if traffic['enabled'] else 'off'}"), True


def check_ports(lab_answers: bool | None) -> list[Result]:
    """Port 8000 for the dashboard; 8765 and 8766 for the lab. `None`: the lab wasn't checked."""
    results = []
    if listening(DASHBOARD_PORT):
        results.append(Result("WARN", "Port 8000", "in use: is the dashboard already running?",
                              r"If it isn't, start the dashboard on another port: "
                              r".venv\Scripts\python.exe server.py --port 8001"))
    else:
        results.append(Result("OK", "Port 8000", "free for the dashboard"))
    busy = ", ".join(str(port) for port in LAB_PORTS if listening(port))
    if lab_answers:
        results.append(Result("OK", "Ports 8765, 8766", "held by the running lab"))
    elif not busy:
        results.append(Result("OK", "Ports 8765, 8766", "free for the lab"))
    elif lab_answers is None:
        results.append(Result("WARN", "Ports 8765, 8766", f"{busy} in use: is the lab already running?",
                              "Run this again without --no-lab to check the lab."))
    else:
        results.append(Result("FAIL", "Ports 8765, 8766", f"{busy} in use, but the lab doesn't answer",
                              "Stop whatever holds them, then start the lab (README step 4)."))
    results.append(check_console_port(lab_answers))
    return results


def check_console_port(lab_answers: bool | None) -> Result:
    """The lab console's host port. The checker never opens the console: it only sees whether the
    port is taken, and by the running lab or by something else."""
    port = console_port(lab_answers)
    if port is None:
        return Result("FAIL", "Console port", "LAB_CONSOLE_PORT is not a port number from 1024 to 65535",
                      "Set it to a free port, such as 8768, or unset it to use 8767.")
    name = f"Console port {port}"
    if lab_answers:
        if listening(port):
            return Result("OK", name, "held by the running lab")
        return Result("WARN", name, "nothing answers there, though the lab runs",
                      "Run this check with the LAB_CONSOLE_PORT the lab was started with.")
    if not listening(port):
        return Result("OK", name, "free for the lab's console")
    if "LAB_CONSOLE_PORT" not in os.environ and lab_answers is not None:
        return Result("WARN", name, "used by another program; tools/demo.py up picks the next free port for the "
                      "console", "Nothing to do with the launcher. Starting the lab by hand with docker compose? "
                      "Set LAB_CONSOLE_PORT to a free port first.")
    other = port + 1 if port < 65535 else 8768
    fix = (f"Something else uses {port}. Start the lab with another console port, for example "
           f"$env:LAB_CONSOLE_PORT = \"{other}\" (PowerShell) or LAB_CONSOLE_PORT={other} (bash), "
           "then run the launcher or docker compose up from the same window.")
    if lab_answers is None:
        return Result("WARN", name, "in use: is the lab already running?",
                      "Run this again without --no-lab to check the lab. If the lab isn't running: " + fix)
    return Result("FAIL", name, "in use, but the lab doesn't answer", fix)


def check_store(path: Path | None = None) -> Result:
    """The agent's SQLite store (M1c): its folder takes files, and an existing database opens read
    only at a schema this build knows. Nothing is created or changed."""
    from product import agent_store

    path = Path(path or agent_store.DEFAULT_PATH)
    folder = path.parent
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            pass
    except OSError:
        return Result("WARN", "Agent store", f"{folder.name}/ isn't writable: the agent runs without persistence "
                      "and observes only, since no write can be recorded before it is sent",
                      f"Make {folder} writable.")
    if not path.exists():
        return Result("OK", "Agent store", f"{folder.name}/{path.name} will be created at the first start")
    try:
        with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=2) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.Error as error:
        return Result("WARN", "Agent store", f"{path.name} doesn't open ({type(error).__name__})",
                      f"Stop the dashboard and move {path.name} aside; a new one is created at the next start.")
    if version > agent_store.SCHEMA_VERSION:
        return Result("FAIL", "Agent store", f"{path.name} is from a newer build (schema {version})",
                      "Run the agent build that created it, or move the file aside.")
    return Result("OK", "Agent store", f"{folder.name}/{path.name}, schema {version}")


def checks(*, lab: bool = True) -> list[Result]:
    results = [check_python(), check_requirements(), check_config_dir(), *check_model_settings(),
               check_lab_settings(), check_watch_settings(), check_docker(), check_store()]
    lab_answers = None
    if lab:
        reach, lab_answers = check_lab()
        results.append(reach)
    return results + check_ports(lab_answers)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check this computer's setup; prints no secret.")
    parser.add_argument("--no-lab", action="store_true", help="skip the lab check, before the lab is started")
    args = parser.parse_args(argv)
    results = checks(lab=not args.no_lab)
    for result in results:
        print(f"[{result.status:^4}] {result.name}: {result.detail}")
        if result.fix and result.status != "OK":
            print(f"       Fix: {result.fix}")
    failed = sum(result.status == "FAIL" for result in results)
    print("Setup OK." if not failed else f"{failed} check(s) failed; fix them and run this again.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
