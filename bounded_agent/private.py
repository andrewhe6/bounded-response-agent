"""Private files: the configuration folder's settings, tokens and keys (Q1c, Q2b, Q4b).

They live outside every repository, are readable by this user only where the system has modes
(POSIX: folders 0700, files 0600; on Windows a profile folder is the user's own already), and their
contents are never printed. Standard library only.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path


def repository_of(path: Path) -> Path | None:
    """The git repository a path lies in, if any (the folder holding `.git`)."""
    try:
        resolved = Path(path).expanduser().resolve()
    except OSError:
        return None
    for parent in (resolved, *resolved.parents):
        if (parent / ".git").exists():
            return parent
    return None


def folder(path: Path) -> bool:
    """Create a private folder (and its parents); True when it was created now."""
    path = Path(path)
    if path.is_dir():
        return False
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        path.chmod(0o700)
    return True


def write(path: Path, text: str, *, replace: bool = False, mode: int = 0o600) -> bool:
    """Write a private file; False (nothing changed) when it exists and `replace` is false.

    A token a container reads through a Compose secret (a bind mount, read by the container's own
    user) is written 0644 instead: its folder (0700) keeps every other user of this computer out."""
    path = Path(path)
    folder(path.parent)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if replace else os.O_EXCL) | getattr(os, "O_BINARY", 0)
    try:
        handle = os.open(path, flags, mode)
    except FileExistsError:
        return False
    with os.fdopen(handle, "wb") as target:
        target.write(text.encode("utf-8"))
    return True


def token() -> str:
    """A random token for an agent identity: 43 URL-safe characters."""
    return secrets.token_urlsafe(32)
