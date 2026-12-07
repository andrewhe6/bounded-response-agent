"""One instance per attached system, run in the background on this computer (Q2e, decision D22).

`start` runs `bounded-agent serve <system>` as a detached process on a free loopback port, its
output in `agent.log` and its process ID in `agent.json`, both in the system's runtime folder;
`status` asks the port whether the instance for that system answers there; `stop` leaves a `stop`
file Bounded Response watches (server.py), so it shuts down gracefully, and ends the process only if it
is still the same instance after the wait. Nothing here calls a model or reaches the system.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from bounded_agent import systems
from bounded_agent.systems import Attached
from product import agent_store, integration_settings, localhost, paths, storage

PORTS = range(8001, 8100)
STATE, LOG, STOP, STORE = "agent.json", "agent.log", "stop", "agent.sqlite3"
# FINAL-04: the local API token, which a running instance keeps in its runtime folder and removes at a clean stop, and
# the mark that an unclean stop was said, with the token's time.
TOKEN, NOTICED = "agent.token", "agent.noticed"
SETTLE = 120.0  # seconds a token must be old before a missing answer counts, so an instance that is starting isn't one


@dataclass(frozen=True)
class Status:
    running: bool
    port: int | None
    detail: str

    @property
    def url(self) -> str | None:
        return f"http://127.0.0.1:{self.port}" if self.port else None


def runtime(system: str) -> Path:
    return paths.runtime_root() / system


def _state(system: str) -> dict:
    try:
        data = json.loads((runtime(system) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if type(data) is dict else {}


def answers_as(port: int, system: str, timeout: float = 3.0) -> bool:
    """Whether the dashboard on this loopback port is the instance for this system."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/agent", timeout=timeout) as response:
            data = json.loads(response.read(16 * 1024))
    except (OSError, ValueError, urllib.error.URLError):
        return False
    return type(data) is dict and data.get("agent") == "bounded-response-agent" and data.get("system") == system


def taken_ports(exclude: str | None = None) -> set[int]:
    return {record.port for record in systems.attached() if record.port and record.system != exclude}


def free_port(system: str, preferred: int | None = None) -> int:
    """The system's port when it's free, else the first free loopback port no other system was given."""
    taken = taken_ports(exclude=system)
    for port in ([preferred] if preferred else []) + list(PORTS):
        if port not in taken and not localhost.listening(port):
            return port
    raise RuntimeError("No free loopback port between 8001 and 8099 for Bounded Response.")


def status(record: Attached) -> Status:
    port = _state(record.system).get("port") or record.port
    if record.mode == "container":
        return Status(answers_as(port, record.system) if port else False, port,
                      "runs in a container on the system's network (docker compose ps says more)")
    if not port:
        return Status(False, None, "not started")
    if answers_as(port, record.system):
        return Status(True, port, "running")
    return Status(False, port, "stopped" if not localhost.listening(port) else
                  f"port {port} answers as something else")


def command(record: Attached, port: int) -> list[str]:
    return [sys.executable, "-m", "bounded_agent", "serve", record.system, "--port", str(port)]


def environment(record: Attached) -> dict[str, str]:
    """Bounded Response's folders, named explicitly so it finds them whatever started it."""
    env = {key: value for key, value in os.environ.items() if key != paths.RUNTIME_ENV}
    env[paths.ENV] = str(paths.config_dir().resolve())
    env[paths.RUNTIME_ROOT_ENV] = str(paths.runtime_root().resolve())
    env[paths.SYSTEM_ENV] = record.system
    from bounded_agent import why
    start = why.start_command(record)  # USE-2: the page names it where the system doesn't answer; never run
    if start:
        env[paths.START_ENV] = start
    else:
        env.pop(paths.START_ENV, None)
    env["PYTHONUNBUFFERED"] = "1"
    if paths.CLONE:  # a clone run without `pip install -e .`: its packages are beside paths.ROOT
        env["PYTHONPATH"] = os.pathsep.join([str(paths.ROOT), *filter(None, [env.get("PYTHONPATH")])])
    return env


def unclean(record: Attached, *, settle: float = SETTLE, now: float | None = None) -> int | None:
    """FINAL-04: when the instance's last run ended without a clean stop (its token is still in its runtime folder,
    older than `settle` seconds, and nothing answers for it) and that wasn't said yet, the token's time (ns); else
    None. An instance in a container keeps its runtime folder there: its engine says more."""
    if record.mode == "container":
        return None
    folder = runtime(record.system)
    try:
        stamp = (folder / TOKEN).stat().st_mtime_ns
    except OSError:
        return None
    if (now if now is not None else time.time()) - stamp / 1e9 < settle:
        return None
    try:
        if (folder / NOTICED).read_text(encoding="utf-8").strip() == str(stamp):
            return None
    except OSError:
        pass
    return None if status(record).running else stamp


def notice_unclean(record: Attached, say: Callable[[str], None] = print, *, settle: float = SETTLE,
                   notifier=None, now: float | None = None) -> bool:
    """FINAL-04: say once, through the system's notification channels (FINAL-03), that its instance stopped without a
    clean stop or doesn't answer: the hub looks every minute, and `start` (the login entry's too) before it starts
    one again. True when it was said."""
    from bounded_agent import private
    from product import notify

    stamp = unclean(record, settle=settle, now=now)
    if stamp is None:
        return False
    began = datetime.fromtimestamp(stamp / 1e9, timezone.utc).isoformat(timespec="seconds")
    words = (f"The instance for {record.system} stopped without a clean stop, or doesn't answer: it started at "
             f"{began}. Nothing is watched until it runs again (bounded-agent start {record.system}).")
    if notifier is None:
        try:
            settings = integration_settings.load_notify_settings(record.folder / "integrations.toml")
        except ValueError:
            settings = notify.NotifySettings()
        notifier = notify.Notifier(settings, record.system,
                                   f"http://127.0.0.1:{record.port}/" if record.port else None)
    notifier.notify("not_answering", words)
    notifier.stop()  # sent now
    private.write(runtime(record.system) / NOTICED, str(stamp) + "\n", replace=True)
    say(f"{record.system}: its instance stopped without a clean stop" + (" (notified)" if notifier.on() else ""))
    return True


def start(record: Attached, *, port: int | None = None, wait: float = 30.0,
          spawn: Callable[..., subprocess.Popen] = subprocess.Popen) -> Status:
    """Start the system's instance in the background, unless it already runs; wait for its dashboard."""
    current = status(record)
    if current.running:
        return current
    try:  # FINAL-04: a last run that ended without a clean stop is said before this one starts
        notice_unclean(record, lambda _line: None, settle=0)
    except Exception:
        pass
    folder = runtime(record.system)
    found = agent_store.inspect(folder / STORE)
    if found is not None and found["newer"]:  # RUN-2: refused calmly, before anything starts
        return Status(False, None, agent_store.newer_words(found["version"], found["schema"]))
    port = free_port(record.system, port or record.port)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / STOP).unlink(missing_ok=True)
    env = environment(record)
    env[storage.LOG_ENV] = str((folder / LOG).resolve())  # RUN-1: the instance keeps its log bounded while it runs
    options: dict = {"stdin": subprocess.DEVNULL, "close_fds": True, "env": env, "cwd": str(folder)}
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    else:
        options["start_new_session"] = True
    storage.rotate_log(folder / LOG, integration_settings.storage_settings(record.folder))  # a stopped one's too
    with (folder / LOG).open("ab") as log:
        log.write(f"\n--- started {datetime.now(timezone.utc).isoformat(timespec='seconds')} on port {port}\n".encode())
        log.flush()
        process = spawn(command(record, port), stdout=log, stderr=subprocess.STDOUT, **options)
    (folder / STATE).write_text(json.dumps({"pid": process.pid, "port": port}) + "\n", encoding="utf-8")
    record.port = port
    systems.save(record)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if answers_as(port, record.system, timeout=2.0):
            return Status(True, port, "running")
        if process.poll() is not None:
            return Status(False, port, f"it stopped at start (exit {process.returncode}): see {folder / LOG}")
        time.sleep(0.5)
    return Status(False, port, f"it didn't answer within {wait:.0f} s: see {folder / LOG}")


def exited(pid: int, seconds: float) -> bool:
    """Wait up to `seconds` for a process to end; True once it has (or can't be found)."""
    deadline = time.monotonic() + seconds
    if sys.platform == "win32":
        import ctypes

        synchronize = 0x00100000
        handle = ctypes.windll.kernel32.OpenProcess(synchronize, False, pid)
        if not handle:
            return True
        try:
            return ctypes.windll.kernel32.WaitForSingleObject(handle, int(seconds * 1000)) == 0
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    while time.monotonic() < deadline:
        # CODE-3, found on Linux: a process this one started stays a zombie once it ends, which a signal still
        # reaches, until it is reaped; reap it here. Another's process is reaped by its own parent.
        try:
            if os.waitpid(pid, os.WNOHANG)[0] == pid:
                return True
        except ChildProcessError:
            pass
        try:
            os.kill(pid, 0)
        except OSError:
            return True
        time.sleep(0.2)
    return False


def stop(record: Attached, *, wait: float = 20.0) -> Status:
    """Ask Bounded Response to stop, and wait; end it only if the same instance still answers after the wait."""
    current = status(record)
    port = current.port
    if not current.running or port is None:
        return Status(False, current.port, "not running")
    folder = runtime(record.system)
    (folder / STOP).write_text("stop\n", encoding="utf-8")
    deadline = time.monotonic() + wait
    pid = _state(record.system).get("pid")
    while time.monotonic() < deadline:
        if not localhost.listening(port):
            # Found live (revision 12): the port closes a moment before the process ends and releases
            # the program's files, which an upgrade then can't replace; wait for the process too.
            if type(pid) is int and pid > 0:
                exited(pid, max(1.0, deadline - time.monotonic()))
            return Status(False, port, "stopped")
        time.sleep(0.5)
    if type(pid) is int and pid > 0 and answers_as(port, record.system):
        try:
            os.kill(pid, signal.SIGTERM)  # on Windows, TerminateProcess
        except OSError:
            pass
        time.sleep(1.0)
        (folder / TOKEN).unlink(missing_ok=True)  # FINAL-04: ended on purpose, so not an unclean stop to say
    stopped = not localhost.listening(port)
    return Status(not stopped, port, "stopped (ended after the wait)" if stopped else
                  f"still running on port {port}: stop it from its terminal or task manager")


# `stop --all` remembers what it stopped, so `start --again` (the installer, after an upgrade)
# starts exactly those instances again and no other (found live, revision 12: every upgrade left the
# instances stopped). The record is used once, and only for a day.
STOPPED = "stopped.json"
AGAIN_WITHIN = 24 * 3600


def stop_all(say: Callable[[str], None] = print, *, stop_one=None) -> int:
    """`bounded-agent stop --all`: stop every running instance, and remember which."""
    from bounded_agent import private

    stop_one = stop_one or stop
    stopped = [record.system for record in systems.attached()
               if status(record).running and not stop_one(record).running]
    private.write(paths.runtime_root() / STOPPED, json.dumps(
        {"stopped": stopped, "at": datetime.now(timezone.utc).isoformat()}) + "\n", replace=True)
    say(f"Stopped {', '.join(stopped)}; bounded-agent start --again starts them again." if stopped
        else "No instance was running.")
    return 0


def start_again(say: Callable[[str], None] = print, *, start_one=None, now: datetime | None = None) -> int:
    """`bounded-agent start --again`: start the instances the last `stop --all` stopped, within a day."""
    start_one = start_one or start
    path = paths.runtime_root() / STOPPED
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        path.unlink()
        names = record["stopped"]
        age = ((now or datetime.now(timezone.utc)) - datetime.fromisoformat(record["at"])).total_seconds()
    except (OSError, ValueError, KeyError, TypeError):
        names, age = [], 0.0
    if type(names) is not list or not 0 <= age <= AGAIN_WITHIN:
        names = []
    attached = {record.system: record for record in systems.attached()}
    failed = 0
    for name in names:
        if name in attached:
            state = start_one(attached[name])
            say(f"Started {name} again: {state.url if state.running else state.detail}")
            failed += 0 if state.running else 1
    if not any(name in attached for name in names):
        say("No instance to start again.")
    return 1 if failed else 0
