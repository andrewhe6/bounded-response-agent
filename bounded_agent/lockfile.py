"""The release's dependency lock (section H, H3a): every runtime dependency, pinned with its hashes.

`config/requirements.lock` is written by `dev/lock.py` (`uv pip compile --universal --generate-hashes`) from
`pyproject.toml`'s four pins, and ships in the wheel beside the packages, so a clone and an installed program
find it at the same place. The installers install with it as constraints, so two installs of one release get the
same versions, then reinstall every locked package with `--require-hashes`, so they get the same bytes: uv's
`tool install` reads a constraints file's versions but not its hashes. `bounded-agent version` names the lock's
digest, and `bounded-agent check` says when what is installed differs from it.

Standard library only: an entry's environment marker is judged by a small evaluator for the markers a universal
lock writes (`sys_platform`, `platform_python_implementation`, `implementation_name`, `os_name`, joined by `and`
and `or`), and an entry whose marker it can't read counts as one that applies.
"""

from __future__ import annotations

import hashlib
import os
import platform
import re
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from product import paths

LOCK = "config/requirements.lock"
ENTRY = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;\\]+)\s*(?:;\s*(.*?))?\s*\\?\s*$")
HASH = re.compile(r"--hash=sha256:([0-9a-f]{64})")
TERM = re.compile(r"^\s*([a-z_]+)\s*(==|!=)\s*'([^']*)'\s*$")


@dataclass(frozen=True)
class Locked:
    name: str
    version: str
    marker: str | None
    hashes: tuple[str, ...]


def path() -> Path:
    return paths.shipped(LOCK)


def digest(lock: Path | None = None) -> str | None:
    """The lock file's SHA-256, or None when there is none."""
    try:
        return hashlib.sha256((lock or path()).read_bytes()).hexdigest()
    except OSError:
        return None


def normalized(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def entries(text: str) -> dict[str, Locked]:
    """The lock's entries by normalized name, each with its hashes."""
    found: dict[str, Locked] = {}
    current: tuple[str, str, str | None] | None = None
    hashes: list[str] = []

    def close() -> None:
        if current is not None:
            name, version, marker = current
            found[normalized(name)] = Locked(name, version, marker, tuple(hashes))

    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = ENTRY.match(line)
        if match and not line.startswith(" "):
            close()
            current, hashes = (match[1], match[2], match[3] or None), []
            continue
        hashes.extend(HASH.findall(line))
    close()
    return found


def environment() -> dict[str, str]:
    return {"sys_platform": sys.platform, "platform_python_implementation": platform.python_implementation(),
            "implementation_name": sys.implementation.name, "os_name": os.name}


def applies(marker: str | None, here: dict[str, str] | None = None) -> bool:
    """Whether an entry's environment marker holds here. `or` binds looser than `and`."""
    if not marker:
        return True
    here = here or environment()
    try:
        return any(all(term(part, here) for part in alternative.split(" and ")) for alternative in marker.split(" or "))
    except ValueError:
        return True


def term(text: str, here: dict[str, str]) -> bool:
    match = TERM.match(text.strip("() "))
    if match is None or match[1] not in here:
        raise ValueError(text)
    return (here[match[1]] == match[3]) == (match[2] == "==")


def differences(lock: Path | None = None) -> list[tuple[str, str, str | None]]:
    """Each locked package that applies here and isn't installed at its locked version: (name, locked, installed)."""
    try:
        text = (lock or path()).read_text(encoding="utf-8")
    except OSError:
        return []
    found = []
    for item in entries(text).values():
        if not applies(item.marker):
            continue
        try:
            installed: str | None = metadata.version(item.name)
        except metadata.PackageNotFoundError:
            installed = None
        if installed != item.version:
            found.append((item.name, item.version, installed))
    return found


def summary() -> str:
    """One line for `bounded-agent version`."""
    found = digest()
    if found is None:
        return "dependency lock: none found"
    count = len(entries(path().read_text(encoding="utf-8")))
    return f"dependency lock: {count} packages, sha256 {found}"
