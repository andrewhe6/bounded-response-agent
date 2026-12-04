"""What an instance keeps in its runtime folder, and how much (RUN-1).

- `usage` says each part's size: the store (with its write-ahead log), each journal with its rotated files, and
  `agent.log` with its rotated ones. `status`, `check` and the dashboard's Connection view show it.
- `rotate_log` keeps `agent.log` within `[storage] log_megabytes`: the file is copied to `agent.1.log` (the older
  ones move up, and only the newest `log_files` stay) and then emptied in place. The instance writes it through its
  own handle opened for appending (`adopt_log`), so it goes on at the start of the emptied file, on Windows too,
  where a file another handle holds can't be renamed.

The journals rotate themselves (product/runtime_store.py, product/chain.py); the store prunes itself
(product/agent_store.py). Standard library only.
"""

from __future__ import annotations

import os
import shutil
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from product import chain
from product.integration_settings import StorageSettings

STORE = "agent.sqlite3"
LOG = "agent.log"
LOG_ENV = "BRA_AGENT_LOG"  # set by `bounded-agent start`: this instance's output goes to agent.log
JOURNALS = ("reports", "audit")
MEGABYTE = 1024 * 1024  # the unit of `[storage] log_megabytes`


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def rotated_logs(path: Path) -> list[Path]:
    """`agent.1.log`, `agent.2.log`, ... that exist, newest first."""
    found = []
    for each in path.parent.glob(f"{path.stem}.*{path.suffix}"):
        middle = each.name[len(path.stem) + 1:-len(path.suffix)]
        if middle.isdigit():
            found.append((int(middle), each))
    return [each for _number, each in sorted(found)]


def usage(folder: Path, limits: StorageSettings | None = None) -> dict[str, Any]:
    """Each part's bytes and files in a runtime folder, with the limits in force."""
    folder = Path(folder)
    limits = limits or StorageSettings()
    store = sum(_size(folder / f"{STORE}{suffix}") for suffix in ("", "-wal", "-shm"))
    parts: dict[str, Any] = {"store": {"bytes": store, "files": int((folder / STORE).exists())}}
    for kind in JOURNALS:
        path = folder / f"{kind}.jsonl"
        files = ([path] if path.exists() else []) + [each for _generation, each in chain.rotated_files(path)]
        parts[kind] = {"bytes": sum(_size(each) for each in files), "files": len(files)}
    log = folder / LOG
    logs = ([log] if log.exists() else []) + rotated_logs(log)
    parts["log"] = {"bytes": sum(_size(each) for each in logs), "files": len(logs)}
    return {"parts": parts, "total": sum(part["bytes"] for part in parts.values()),
            "limits": {"journal": f"{limits.journal_megabytes} MB a file, {limits.journal_files} rotated files kept",
                       "log": f"{limits.log_megabytes} MB a file, {limits.log_files} rotated files kept",
                       "incidents": f"{limits.incidents_kept} kept, at most {limits.incident_days} days once closed",
                       "requests": f"{limits.requests_kept} kept, at most {limits.request_days} days once settled"}}


def amount(size: int) -> str:
    """A size in the words `status` and the page use."""
    for unit, scale in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if size >= scale:
            return f"{size / scale:.1f} {unit}"
    return f"{size} B"


def usage_line(found: dict[str, Any]) -> str:
    """One line: `store 1.2 MB · reports 40.0 KB · audit 2.1 MB (3 files) · log 80.0 KB`."""
    words = []
    for name, part in found["parts"].items():
        files = f" ({part['files']} files)" if part["files"] > 1 else ""
        words.append(f"{name} {amount(part['bytes'])}{files}")
    return " · ".join(words)


def adopt_log(path: Path) -> bool:
    """Write this process's output (descriptors 1 and 2, and so `sys.stdout` and `sys.stderr`) through a handle of
    its own on `path`, opened for appending, so `rotate_log` can empty the file under it. False when it can't."""
    try:
        for stream in (sys.stdout, sys.stderr):
            if stream is not None:
                stream.flush()
        handle = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
        try:
            os.dup2(handle, 1)
            os.dup2(handle, 2)
        finally:
            os.close(handle)
        return True
    except (OSError, ValueError):
        return False


def rotate_log(path: Path, limits: StorageSettings) -> bool:
    """When `path` is past `log_megabytes`: its copy becomes `agent.1.log` (the older ones move up; past `log_files`
    the oldest goes) and the file is emptied in place. True when it rotated."""
    if _size(path) <= limits.log_megabytes * MEGABYTE:
        return False
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:
                stream.flush()
        except (OSError, ValueError):
            pass
    try:
        older = rotated_logs(path)
        for each in older:
            number = int(each.name[len(path.stem) + 1:-len(path.suffix)])
            if number >= limits.log_files:
                each.unlink(missing_ok=True)
        for number in range(limits.log_files - 1, 0, -1):
            source = path.with_name(f"{path.stem}.{number}{path.suffix}")
            if source.exists():
                os.replace(source, path.with_name(f"{path.stem}.{number + 1}{path.suffix}"))
        shutil.copyfile(path, path.with_name(f"{path.stem}.1{path.suffix}"))
        os.truncate(path, 0)
        return True
    except OSError:
        return False


def keep_log_bounded(path: Path, limits: Callable[[], StorageSettings], stopped: Callable[[], bool],
                     interval: float = 30.0) -> threading.Thread:
    """A background thread that rotates the instance's `agent.log` while it runs."""
    def watch() -> None:
        while not stopped():
            rotate_log(path, limits())
            event.wait(interval)

    event = threading.Event()
    thread = threading.Thread(target=watch, name="agent-log", daemon=True)
    thread.start()
    return thread
