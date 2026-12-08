"""A night unattended, recorded (FINAL-09): the attack range in process, with its ordinary work and a random launch on a
schedule, behind the real dashboard app, its watch and a store on disk, with scripted Investigation and Response agents,
for at most 12 hours. `dev/night.py` runs it through pytest, so the suite's conftest keeps it from the private folder, a
lab on this computer and any model; the suite never collects it (its name isn't test_*).

No dashboard is open: analyses start headless (`analyze_headless`), and a request that waits for a person waits until it
expires, as it would overnight. The model budgets are the defaults. Every NIGHT_SAMPLE seconds one line goes to
`<folder>/samples.jsonl`: the process's memory, CPU time, threads and handles; the store's, the journals' and the run
folder's sizes; the range's retained events; the day's model use; the watch's ticks, its longest gap and the gaps over
twice its scan time; the analyses started, settled and the longest; what waits and the incidents; and the instance's own
health (`/api/health`, with the local API token). NIGHT_HOURS (4, at most 12), NIGHT_LAUNCH (3600 seconds), NIGHT_SAMPLE
(600 seconds) and NIGHT_FOLDER change them; a file named `stop` in the folder ends it early."""

from __future__ import annotations

import json
import os
import random
import sys
import threading
import time
import urllib.request
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fakes import settings
from preview_session import TRUSTED, attack_range
from product.agent_store import AgentStore
from served import serving
from webapp import deps

MAX_HOURS = 12


def process() -> dict[str, Any]:
    """This process's memory (resident and private, in MB), its open handles and its threads."""
    found: dict[str, Any] = {"threads": threading.active_count(), "cpu_seconds": round(time.process_time(), 1)}
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                    "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        kernel32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        handle = kernel32.GetCurrentProcess()
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
        handles = wintypes.DWORD()
        kernel32.GetProcessHandleCount(handle, ctypes.byref(handles))
        found.update(rss_mb=round(counters.WorkingSetSize / 2**20, 1),
                     private_mb=round(counters.PagefileUsage / 2**20, 1), handles=handles.value)
    else:
        pages = Path("/proc/self/statm").read_text(encoding="ascii").split()
        size = os.sysconf("SC_PAGE_SIZE")
        found.update(rss_mb=round(int(pages[1]) * size / 2**20, 1),
                     private_mb=round((int(pages[1]) - int(pages[2])) * size / 2**20, 1),
                     handles=len(os.listdir("/proc/self/fd")))
    return found


def power() -> dict[str, Any]:
    """Whether the computer runs on its battery, and its charge: a night on a battery is throttled, and may end."""
    if sys.platform != "win32":
        return {}
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                    ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
    status = Status()
    if not ctypes.WinDLL("kernel32").GetSystemPowerStatus(ctypes.byref(status)):
        return {}
    return {"on_battery": status.ACLineStatus == 0,
            "battery_percent": None if status.BatteryLifePercent == 255 else status.BatteryLifePercent}


def stay_awake(on: bool) -> None:
    """Ask Windows not to sleep while the night runs (no administrator rights; a closed lid or an empty battery still
    wins), and give the request back at the end."""
    if sys.platform == "win32":
        import ctypes
        continuous, system_required = 0x80000000, 0x00000001
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint32]
        kernel32.SetThreadExecutionState.restype = ctypes.c_uint32
        kernel32.SetThreadExecutionState(continuous | (system_required if on else 0))


def size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file()) if path.exists() else 0


class Meter:
    """The watch's ticks and the analyses' stages, as the night goes."""

    def __init__(self, scan_seconds: float) -> None:
        self.lock = threading.Lock()
        self.scan_seconds = scan_seconds
        self.ticks = 0
        self.last_tick: float | None = None
        self.longest_gap = 0.0
        self.late = 0          # gaps between two ticks longer than twice the scan time
        self.started: dict[int, tuple[str, float]] = {}
        self.counts = {"run_live_investigation": [0, 0], "run_live_response": [0, 0]}  # started, settled
        self.failed = 0
        self.longest_stage = 0.0
        self.number = 0

    def tick(self) -> None:
        now = time.monotonic()
        with self.lock:
            if self.last_tick is not None:
                gap = now - self.last_tick
                self.longest_gap = max(self.longest_gap, gap)
                self.late += gap > 2 * self.scan_seconds
            self.last_tick, self.ticks = now, self.ticks + 1

    def start(self, name: str) -> int:
        with self.lock:
            self.number += 1
            self.started[self.number] = (name, time.monotonic())
            self.counts[name][0] += 1
            return self.number

    def end(self, key: int, ok: bool) -> None:
        with self.lock:
            name, began = self.started.pop(key)
            self.counts[name][1] += 1
            self.failed += not ok
            self.longest_stage = max(self.longest_stage, time.monotonic() - began)

    def view(self) -> dict[str, Any]:
        now = time.monotonic()
        with self.lock:
            return {"ticks": self.ticks, "longest_gap_seconds": round(self.longest_gap, 1), "late_ticks": self.late,
                    "seconds_since_tick": round(now - self.last_tick, 1) if self.last_tick else None,
                    "investigations": list(self.counts["run_live_investigation"]),
                    "responses": list(self.counts["run_live_response"]), "stage_errors": self.failed,
                    "longest_stage_seconds": round(self.longest_stage, 1),
                    "running_longest_seconds": round(max((now - began for _name, began in self.started.values()),
                                                         default=0.0), 1)}


def health(port: int, token: str) -> dict[str, Any]:
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/health", headers={
        "X-Dashboard-Token": token, "X-Bounded-Source": "terminal"})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            return json.loads(reply.read())
    except Exception as error:  # noqa: BLE001 - an instance that doesn't answer is a sample too
        return {"error": f"{type(error).__name__}: {error}"[:200]}


def run_night(tmp_path: Path, monkeypatch: Any) -> None:
    hours = min(float(os.environ.get("NIGHT_HOURS", "4")), MAX_HOURS)
    launch_every = float(os.environ.get("NIGHT_LAUNCH", "3600"))
    sample_every = float(os.environ.get("NIGHT_SAMPLE", "600"))
    folder = Path(os.environ.get("NIGHT_FOLDER") or tmp_path / "night")
    folder.mkdir(parents=True, exist_ok=True)
    runtime = folder / "runtime"
    runtime.mkdir(exist_ok=True)
    pick = {"action": TRUSTED, "delay": os.environ.get("NIGHT_DELAY", "0.5")}
    monkeypatch.setattr(deps, "load_settings", settings)
    watch_settings = deps.load_watch_settings  # no page is open overnight: the watch starts each analysis itself
    monkeypatch.setattr(deps, "load_watch_settings", lambda: replace(watch_settings(), analyze_headless=True))
    monkeypatch.setattr(deps, "open_store", lambda: AgentStore(runtime / "agent.sqlite3"))  # on disk, as an instance's
    port = int(os.environ.get("NIGHT_PORT", "8795"))
    app, _operate, _forms, _picks, _run_id = attack_range(runtime, monkeypatch, pick, port)
    meter = Meter(float(app.state.watch.settings.scan_seconds))
    for name in ("run_live_investigation", "run_live_response"):
        inner = getattr(deps, name)

        async def counted(*args: Any, _inner: Any = inner, _name: str = name, **kwargs: Any) -> Any:
            key, ok = meter.start(_name), False
            try:
                result = await _inner(*args, **kwargs)
                ok = True
                return result
            finally:
                meter.end(key, ok)
        monkeypatch.setattr(deps, name, counted)
    watch = app.state.watch
    ticking = watch.tick

    async def tick() -> None:
        try:
            await ticking()
        finally:
            meter.tick()
    watch.tick = tick

    from range_system import catalogue
    rng = random.Random(int(os.environ.get("NIGHT_SEED", "0")) or None)
    launches: list[dict[str, Any]] = []
    samples = (folder / "samples.jsonl").open("a", encoding="utf-8")
    stop = folder / "stop"
    stop.unlink(missing_ok=True)
    journal = deps.RuntimeJournal()

    def sample(started: float) -> None:
        store = app.state.store
        try:
            incidents = store.incidents(500)
            waiting = len(store.requests(("waiting", "approval"), limit=500))
            expired = len(store.requests(("expired",), limit=500))
        except Exception:  # noqa: BLE001 - said in the sample
            incidents, waiting, expired = [], None, None
        line = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "hours": round((time.monotonic() - started) / 3600, 3), **process(), **power(),
                "store_bytes": size(runtime / "agent.sqlite3"), "wal_bytes": size(runtime / "agent.sqlite3-wal"),
                "journal_bytes": size(journal.directory), "folder_bytes": size(folder),
                "range_events": len(app.state.range_system.contract._events),  # noqa: SLF001 - its own range
                "launches": len(launches), "incidents": len(incidents),
                "incidents_open": sum(1 for item in incidents if item.get("status") == "open"),
                "waiting": waiting, "expired": expired, "meter": meter.view(), "health": health(port, app.state.api_token)}
        samples.write(json.dumps(line, default=str) + "\n")
        samples.flush()
        print(f"NIGHT {line['hours']:.2f} h rss {line.get('rss_mb')} MB store {line['store_bytes']} "
              f"journals {line['journal_bytes']} ticks {line['meter']['ticks']} late {line['meter']['late_ticks']} "
              f"analyses {line['meter']['investigations']} incidents {line['incidents']}", flush=True)

    stay_awake(True)
    with serving(app, port):
        started = time.monotonic()
        next_launch, next_sample = started + min(60.0, launch_every), started
        print(f"NIGHT {hours} h on http://127.0.0.1:{port}/, samples in {folder}", flush=True)
        while time.monotonic() - started < hours * 3600 and not stop.exists():
            now = time.monotonic()
            if now >= next_sample:
                sample(started)
                next_sample += sample_every
            if now >= next_launch:
                entry = rng.choice(catalogue.TECHNIQUES)
                try:
                    app.state.range_launcher.launch([entry.id])
                    launches.append({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "entry": entry.id})
                except Exception as error:  # noqa: BLE001 - recorded
                    launches.append({"entry": entry.id, "error": type(error).__name__})
                (folder / "launches.json").write_text(json.dumps(launches, indent=1) + "\n", encoding="utf-8")
                next_launch += launch_every
            time.sleep(1)
        sample(started)
    stay_awake(False)
    samples.close()


def test_night(tmp_path, monkeypatch, real_watch_loop):  # collected only when dev/night.py names this file
    run_night(tmp_path, monkeypatch)
