"""The warehouse connector's setup hooks (O1c): its settings, its setup checks and its launcher.

`bounded_agent/check_setup.py` (`bounded-agent check`) and `dev/demo.py` reach the lab only through these hooks
(`product.integration.ConnectorSetup`), found by name through `product.registry`. This module loads
with the standard library alone; a check that needs Bounded Response's packages imports them when it runs
and says so if they are missing. Nothing here writes to the lab, calls a model, opens the lab
console or prints a secret: the console's link carries a per-boot token, so it is opened, never
printed. Operator actions (attacks, scenarios, faults) stay in the lab's own console and CLI.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable, Mapping

from integrations.warehouse import settings as warehouse_settings
from product import localhost, paths
from product.integration import Check

RUNTIME = paths.runtime_dir()  # BRA_RUNTIME_DIR, else the clone's runtime/ (O2a)
LAB_FILE = RUNTIME / "lab.json"  # the console port the launcher started the lab with
LAB_PORTS = (8765, 8766)
# The lab's operator console (lab contract 3.0.0): 8767, or LAB_CONSOLE_PORT, or the free port the
# launcher chose and recorded in runtime/lab.json when 8767 was taken.
CONSOLE_PORT = 8767
CONSOLE_PORTS = (CONSOLE_PORT, *range(8768, 8800))  # the lab's default first, then the fallbacks
LAB_WAIT = 180  # seconds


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


# ----- setup checks -----

def check_lab_settings() -> Check:
    """The [warehouse] table, strictly validated, and the lab folder it names."""
    hint = paths.config_hint()
    fix = (f"Rerun the first block of README step 3, or edit {hint}/integrations.toml so lab_dir is "
           "the lab clone's warehouse folder.")
    try:
        from integrations.warehouse import control as warehouse_control
        settings = warehouse_settings.load_warehouse_settings()
    except ImportError:
        return Check("FAIL", "Lab settings", "Bounded Response's modules can't be imported",
                     "Install the requirements first (see above).")
    except ValueError as error:
        return Check("FAIL", "Lab settings", f"integrations.toml: {error}", fix)
    try:
        folder = warehouse_control.compose_dir(settings)
    except ValueError as error:
        reason = ("lab_dir is not set, so approved controls would be refused" if str(error) == "lab_dir_unset" else
                  "lab_dir isn't a warehouse folder whose compose.yaml names the warehouse-demo project")
        return Check("FAIL", "Lab settings", f"integrations.toml: {reason}", fix)
    return Check("OK", "Lab settings", f"read_url {settings.read_url}; lab_dir {folder}")


def check_docker() -> Check:
    """The lab's control program runs through `docker compose exec`: Docker must run Linux containers."""
    fix = "Install Docker Desktop, start it, and wait until it says it is running (Linux containers)."
    if shutil.which("docker") is None:
        return Check("FAIL", "Docker", "the docker CLI isn't on PATH", fix)
    try:
        info = localhost.run(["docker", "info", "--format", "{{.OSType}}"], timeout=30, capture=True)
        compose = localhost.run(["docker", "compose", "version", "--short"], timeout=30, capture=True)
    except (OSError, subprocess.SubprocessError):
        return Check("FAIL", "Docker", "docker didn't answer", fix)
    if info.returncode != 0 or info.stdout.strip() != "linux":
        return Check("FAIL", "Docker", "Docker Desktop isn't running Linux containers", fix)
    if compose.returncode != 0:
        return Check("FAIL", "Docker", "docker compose isn't available", "Update Docker Desktop.")
    return Check("OK", "Docker", f"Linux containers; Compose {compose.stdout.strip()}")


def check_lab(read: Callable[[str], dict] | None = None) -> tuple[Check, bool]:
    """The lab answers on read_url with contract 3.x, and its reads match the contract.

    Also returns whether the lab answered at all, which the ports check needs.
    """
    try:
        from integrations.warehouse import adapter as warehouse_adapter
        from integrations.warehouse import watch as warehouse_watch
    except ImportError:
        return Check("FAIL", "Lab", "Bounded Response's modules can't be imported", "Install the requirements first."), False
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
        return Check(status, "Lab", f"{problem.kind.replace('_', ' ')}", str(problem)), answered
    return Check("OK", "Lab", f"contract 3, run {run_id[:8]}..., {data['latest_sequence']} events, "
                 f"mission {'healthy' if health['healthy'] else 'unhealthy'}, "
                 f"business traffic {'on' if traffic['enabled'] else 'off'}"), True


def check_lab_ports(lab_answers: bool | None) -> Check:
    """8765 and 8766 for the lab. `None`: the lab wasn't checked."""
    name = "Ports " + ", ".join(map(str, LAB_PORTS))
    busy = ", ".join(str(port) for port in LAB_PORTS if localhost.listening(port))
    if lab_answers:
        return Check("OK", name, "held by the running lab")
    if not busy:
        return Check("OK", name, "free for the lab")
    if lab_answers is None:
        return Check("WARN", name, f"{busy} in use: is the lab already running?",
                     "Run this again without --before-start to check the lab.")
    return Check("FAIL", name, f"{busy} in use, but the lab doesn't answer",
                 "Stop whatever holds them, then start the lab (README step 4).")


def check_console_port(lab_answers: bool | None) -> Check:
    """The lab console's host port. The checker never opens the console: it only sees whether the
    port is taken, and by the running lab or by something else."""
    port = console_port(lab_answers)
    if port is None:
        return Check("FAIL", "Console port", "LAB_CONSOLE_PORT is not a port number from 1024 to 65535",
                     "Set it to a free port, such as 8768, or unset it to use 8767.")
    name = f"Console port {port}"
    if lab_answers:
        if localhost.listening(port):
            return Check("OK", name, "held by the running lab")
        return Check("WARN", name, "nothing answers there, though the lab runs",
                     "Run this check with the LAB_CONSOLE_PORT the lab was started with.")
    if not localhost.listening(port):
        return Check("OK", name, "free for the lab's console")
    if "LAB_CONSOLE_PORT" not in os.environ and lab_answers is not None:
        return Check("WARN", name, "used by another program; dev/demo.py up picks the next free port for the "
                     "console", "Nothing to do with the launcher. Starting the lab by hand with docker compose? "
                     "Set LAB_CONSOLE_PORT to a free port first.")
    other = port + 1 if port < 65535 else 8768
    fix = (f"Something else uses {port}. Start the lab with another console port, for example "
           f"$env:LAB_CONSOLE_PORT = \"{other}\" (PowerShell) or LAB_CONSOLE_PORT={other} (bash), "
           "then run the launcher or docker compose up from the same window.")
    if lab_answers is None:
        return Check("WARN", name, "in use: is the lab already running?",
                     "Run this again without --before-start to check the lab. If the lab isn't running: " + fix)
    return Check("FAIL", name, "in use, but the lab doesn't answer", fix)


# ----- the launcher -----

def lab_run(read_url: str) -> str | None:
    """The lab's run ID once the coordinator and every peer agree on one, else None."""
    import urllib.request
    try:
        with urllib.request.urlopen(read_url + "/ready", timeout=2) as response:
            ready = json.load(response)
    except (OSError, ValueError):
        return None
    run_id = ready.get("run_id") if type(ready) is dict else None
    peers = ready.get("peers") if type(ready) is dict else None
    return run_id if run_id and type(peers) is dict and set(peers.values()) == {run_id} else None


def choose_console_port() -> tuple[int | None, str]:
    """(port, how it was chosen) for the lab console; (None, why) when there is none to use."""
    value = os.environ.get("LAB_CONSOLE_PORT")
    if value is not None:
        if value.isdigit() and 1024 <= int(value) <= 65535:
            if localhost.port_free(int(value)):
                return int(value), "set by LAB_CONSOLE_PORT"
            return None, f"port {value} is unavailable; unset LAB_CONSOLE_PORT to choose a free one automatically"
        return None, "LAB_CONSOLE_PORT must be a port number from 1024 to 65535"
    port = localhost.free_port(CONSOLE_PORTS)
    if port is None:
        return None, "no free loopback port is available"
    return port, "the default" if port == CONSOLE_PORTS[0] else f"{CONSOLE_PORTS[0]} is taken"


class WarehouseLauncher:
    """Starts and stops the lab with `docker compose` in its folder (dev/demo.py up, down, status)."""

    console_name = "the lab console"
    console_hint = "For the lab console run, in the lab folder: docker compose exec orders python demo.py console"

    def __init__(self, lab_dir: Path, read_url: str) -> None:
        self.lab_dir, self.read_url = lab_dir, read_url

    def compose(self, *args: str, capture: bool = False, timeout: float = 600,
                env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return localhost.run(["docker", "compose", *args], cwd=self.lab_dir, capture=capture, timeout=timeout, env=env)

    def start(self, say: Callable[[str], None]) -> bool:
        if shutil.which("docker") is None:
            say("The docker CLI isn't on PATH: install or start Docker Desktop.")
            return False
        if lab_run(self.read_url):
            # A lab that already runs is left alone: rebuilding it would recreate its containers and
            # start a new lab run in the middle of a demo.
            say("The lab is already running; it is left as it is.")
        else:
            console, why = choose_console_port()
            if console is None:
                say(f"No port for the lab console: {why}.")
                return False
            if console != CONSOLE_PORTS[0]:
                say(f"The lab console uses port {console} ({why}).")
            say(f"Starting the lab in {self.lab_dir} (a first build takes a few minutes) ...")
            if self.compose("up", "-d", "--build", "--wait", "--wait-timeout", str(LAB_WAIT),
                            timeout=LAB_WAIT + 600, env={**os.environ, "LAB_CONSOLE_PORT": str(console)}).returncode:
                say("The lab didn't start. Ports 8765 and 8766 must be free, and so must the console's "
                    f"{console}; then run up again. See: docker compose ps")
                return False
            LAB_FILE.parent.mkdir(parents=True, exist_ok=True)
            LAB_FILE.write_text(json.dumps({"console_port": console}), encoding="utf-8")
        if not localhost.wait(lambda: lab_run(self.read_url), 60):
            say("The lab answers but has no run yet; check: docker compose ps")
            return False
        say(f"Lab ready: run {(lab_run(self.read_url) or '')[:8]}...")
        return True

    def stop(self, *, volumes: bool, say: Callable[[str], None]) -> bool:
        result = self.compose(*(["down", "--volumes"] if volumes else ["down"]))
        say("Lab stopped" + (" and its state deleted." if volumes else ".") if result.returncode == 0
            else "docker compose down failed; see its output above.")
        if result.returncode == 0:
            LAB_FILE.unlink(missing_ok=True)
        return result.returncode == 0

    def status(self) -> tuple[bool, str]:
        run_id = lab_run(self.read_url)
        console = recorded_console_port()
        return bool(run_id), (f"Lab ({self.lab_dir}): " + (f"ready, run {run_id[:8]}..." if run_id else "not ready")
                              + (f"; console on port {console}" if run_id and console else ""))

    def console(self) -> str | None:
        """The lab console's link for this boot, from the lab's own CLI inside its container."""
        result = self.compose("exec", "-T", "orders", "python", "demo.py", "console", capture=True, timeout=60)
        try:
            link = json.loads(result.stdout)["console"] if result.returncode == 0 else None
        except (ValueError, KeyError, TypeError):
            return None
        return link if type(link) is str and link.startswith("http://127.0.0.1:") else None


class WarehouseSetup:
    """The warehouse lab's setup hooks."""

    id = warehouse_settings.NAME

    def settings(self, table: Mapping[str, Any], base: Path) -> warehouse_settings.WarehouseSettings:
        return warehouse_settings.validate(table, base)

    def checks(self, *, live: bool) -> list[Check]:
        results = [check_lab_settings(), check_docker()]
        lab_answers = None
        if live:
            reach, lab_answers = check_lab()
            results.append(reach)
        return results + [check_lab_ports(lab_answers), check_console_port(lab_answers)]

    def launcher(self) -> WarehouseLauncher:
        try:
            settings = warehouse_settings.load_warehouse_settings()
        except ValueError as error:
            raise ValueError(f"integrations.toml: {error} Run: python dev/demo.py setup") from None
        if settings.lab_dir is None or not (settings.lab_dir / "compose.yaml").is_file():
            raise ValueError(f"Set lab_dir in integrations.toml in {paths.config_hint()} to the warehouse folder of "
                             "a bounded-response-docker clone (the folder with compose.yaml).")
        return WarehouseLauncher(settings.lab_dir, settings.read_url)
