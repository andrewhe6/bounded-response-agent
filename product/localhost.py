"""Loopback ports and fixed local commands, for the launcher and the setup checker (O1c).

The standard library alone loads this module: the setup checker and the launcher run before Bounded
Response's packages are installed. A command is always a fixed argument list, never a shell; a port
is always on 127.0.0.1. Tests replace these functions to run the launcher and the checker offline.
"""

from __future__ import annotations

import socket
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Callable


def run(command: list[str], *, cwd: Path | None = None, timeout: float = 600, capture: bool = False,
        env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """One fixed local command, never through a shell."""
    return subprocess.run(command, cwd=cwd, timeout=timeout, check=False, text=True,
                          capture_output=capture, env=env)


def listening(port: int) -> bool:
    """Whether something accepts connections on this loopback port."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def port_free(port: int) -> bool:
    """Nothing answers on this loopback port, and a listener could bind it."""
    if listening(port):
        return False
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


def answers(url: str, host: str | None = None) -> bool:
    """Whether a loopback URL answers 200."""
    try:
        headers = {"Host": host} if host else {}
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=2) as response:
            return response.status == 200
    except (OSError, ValueError):
        return False


def wait(condition: Callable[[], object], seconds: float) -> bool:
    """Poll `condition` once a second until it holds or `seconds` pass."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(1)
    return False
