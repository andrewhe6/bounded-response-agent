"""Operators, their roles and their sessions (TRUST-1, decision D77).

One list for the computer, `operators.json` in the private folder: each operator's name, role (viewer, approver or
admin) and a scrypt hash of their password, never the password itself. Only the terminal writes it
(`bounded-agent operator`). Sign-in is on once the list names someone; with no list, the dashboard and the hub work
as they did for the computer's one user (D39), and nothing here is asked.

A session lives in one process's memory: a random value in an HttpOnly, SameSite=Strict cookie named for the port,
ending after 30 minutes idle, after 12 hours, at sign-out, when its operator leaves the list or changes password, or
when the process stops. Failed sign-ins slow down by name and for the whole process. The operator a request acts as
is kept in `CURRENT` while it runs, so every record it writes names them (the incident, the audit journal, the
decision history, a mark). Standard library only.
"""

from __future__ import annotations

import base64
import binascii
import contextvars
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from product import paths

FILE = "operators.json"
ROLES = ("viewer", "approver", "admin")
NAME = re.compile(r"^[a-z][a-z0-9._-]{0,31}$")
MIN_PASSWORD = 12
MAX_PASSWORD = 200
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}
MAXMEM = 64 * 1024 * 1024
IDLE_SECONDS = 30 * 60
LIFETIME_SECONDS = 12 * 60 * 60
NAME_FAILURES = 5          # failed sign-ins for one name before each further one waits
GLOBAL_FAILURES = 20       # failed sign-ins in a minute, for every name together, before all wait a minute
MAX_WAIT_SECONDS = 15 * 60


@dataclass(frozen=True)
class Operator:
    name: str
    role: str

    def label(self) -> str:
        return f"{self.name} ({self.role})"

    def may(self, role: str) -> bool:
        return ROLES.index(self.role) >= ROLES.index(role)


# Who the request being served acts for; None with no list (one user) and for the watch's own work.
CURRENT: contextvars.ContextVar[Operator | None] = contextvars.ContextVar("bounded_response_operator", default=None)


def label() -> str | None:
    """The current operator, as a record names them, or None."""
    found = CURRENT.get()
    return found.label() if found else None


class OperatorError(ValueError):
    """A change to the list that isn't allowed, said plainly."""


def path() -> Path:
    return paths.config_dir() / FILE


# ----- the list -----

def _hash(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=MAXMEM, dklen=32)


def hashed(password: str) -> dict[str, Any]:
    salt = secrets.token_bytes(16)
    return {**SCRYPT, "salt": base64.b64encode(salt).decode(), "hash": base64.b64encode(_hash(password, salt, **SCRYPT)).decode()}


DUMMY = {**SCRYPT, "salt": base64.b64encode(b"\0" * 16).decode(), "hash": base64.b64encode(b"\0" * 32).decode()}


def matches(password: str, stored: dict[str, Any]) -> bool:
    try:
        salt, expected = base64.b64decode(stored["salt"], validate=True), base64.b64decode(stored["hash"], validate=True)
        n, r, p = int(stored["n"]), int(stored["r"]), int(stored["p"])
        if not (2 ** 14 <= n <= 2 ** 17 and 1 <= r <= 16 and 1 <= p <= 4):
            return False
        return hmac.compare_digest(_hash(password, salt, n, r, p), expected)
    except (KeyError, TypeError, ValueError, binascii.Error, MemoryError):
        return False


def read(file: Path | None = None) -> dict[str, Any]:
    """The list as written, or an empty one when there is no file. A file that can't be read is an error: sign-in
    can't be turned off by damaging it."""
    file = file or path()
    try:
        raw = file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"version": 1, "local": None, "operators": {}}
    data = json.loads(raw)
    if (type(data) is not dict or type(data.get("operators")) is not dict
            or any(not NAME.match(name) or type(entry) is not dict or entry.get("role") not in ROLES
                   for name, entry in data["operators"].items())):
        raise ValueError(f"{file.name} isn't a list of operators")
    return data


def write(data: dict[str, Any], file: Path | None = None) -> None:
    """The list, replaced in one step, readable by this user alone (0600 where modes exist)."""
    file = file or path()
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_name(f".{file.name}.{secrets.token_hex(4)}")
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(handle, "wb") as target:
        target.write((json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    os.replace(temporary, file)
    if os.name == "posix":
        file.chmod(0o600)


def admins(data: dict[str, Any]) -> list[str]:
    return sorted(name for name, entry in data["operators"].items() if entry["role"] == "admin")


def add(name: str, role: str, password: str, *, local: bool = False, file: Path | None = None) -> dict[str, Any]:
    """Add an operator. The first must be an admin and becomes the computer's own (the terminal's)."""
    data = read(file)
    may_add(name, role, data)
    check_password(password)
    data["operators"][name] = {"role": role, "scrypt": hashed(password),
                               "added_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if local or not data.get("local"):
        data["local"] = name
    write(data, file)
    return data


def may_add(name: str, role: str, data: dict[str, Any] | None = None) -> None:
    """Whether `name` may be added with `role`, before a password is asked for; OperatorError says why not."""
    data = data if data is not None else read()
    if not NAME.match(name):
        raise OperatorError("a name is 1 to 32 lowercase letters, digits, dots, dashes or underscores, from a letter")
    if role not in ROLES:
        raise OperatorError(f"a role is one of {', '.join(ROLES)}")
    if name in data["operators"]:
        raise OperatorError(f"{name} is listed already: bounded-agent operator password {name} changes the password")
    if not data["operators"] and role != "admin":
        raise OperatorError("the first operator is an admin: sign-in turns on with them")


def check_password(password: str) -> None:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise OperatorError(f"a password has {MIN_PASSWORD} to {MAX_PASSWORD} characters")


def remove(name: str, *, file: Path | None = None) -> dict[str, Any]:
    """Remove an operator; never the last admin while anyone else is listed. The last one turns sign-in off."""
    data = read(file)
    if name not in data["operators"]:
        raise OperatorError(f"{name} isn't listed")
    rest = {key: value for key, value in data["operators"].items() if key != name}
    if rest and data["operators"][name]["role"] == "admin" and not admins({"operators": rest}):
        raise OperatorError(f"{name} is the last admin: add another admin first, or remove the others")
    data["operators"] = rest
    if data.get("local") == name:
        data["local"] = next(iter(admins(data)), None)
    write(data, file)
    return data


def set_password(name: str, password: str, *, file: Path | None = None) -> None:
    data = read(file)
    if name not in data["operators"]:
        raise OperatorError(f"{name} isn't listed")
    check_password(password)
    data["operators"][name]["scrypt"] = hashed(password)
    write(data, file)


def set_local(name: str, *, file: Path | None = None) -> None:
    data = read(file)
    if name not in data["operators"]:
        raise OperatorError(f"{name} isn't listed")
    data["local"] = name
    write(data, file)


# ----- what a process reads -----

class Roster:
    """The list as one process sees it, read again whenever the file changes."""

    def __init__(self, file: Callable[[], Path] = path) -> None:
        self.file = file
        self._seen: tuple[float, int] | None = None
        self._data: dict[str, Any] = {"version": 1, "local": None, "operators": {}}

    def data(self) -> dict[str, Any]:
        file = self.file()
        try:
            stat = file.stat()
            seen: tuple[float, int] | None = (stat.st_mtime, stat.st_size)
        except FileNotFoundError:
            seen = None
        if seen != self._seen:
            self._data = read(file)  # a damaged list raises: the caller refuses, it never turns sign-in off
            self._seen = seen
        return self._data

    def on(self) -> bool:
        """Whether sign-in is on: someone is listed."""
        return bool(self.data()["operators"])

    def get(self, name: str) -> Operator | None:
        entry = self.data()["operators"].get(name)
        return Operator(name, entry["role"]) if entry else None

    def local(self) -> Operator | None:
        """The computer's own operator, whom the terminal acts as: the list's `local`, else its first admin."""
        data = self.data()
        name = data.get("local") if data.get("local") in data["operators"] else next(iter(admins(data)), None)
        return self.get(name) if name else None

    def stamp(self, name: str) -> str | None:
        """Changes when the operator's password does, so their sessions end."""
        entry = self.data()["operators"].get(name)
        return hashlib.sha256(json.dumps(entry["scrypt"], sort_keys=True).encode()).hexdigest()[:16] if entry else None

    def check(self, name: str, password: str) -> Operator | None:
        entry = self.data()["operators"].get(name) if NAME.match(name) else None
        ok = matches(password, entry["scrypt"] if entry else DUMMY)  # the same cost whether or not the name is listed
        return Operator(name, entry["role"]) if ok and entry else None


@dataclass
class Session:
    name: str
    stamp: str
    created: float
    last: float


@dataclass
class Sessions:
    """One process's sessions and its failed sign-ins, kept in memory: a restart ends every session."""
    roster: Roster
    clock: Callable[[], float] = time.monotonic
    sessions: dict[str, Session] = field(default_factory=dict)
    failures: dict[str, list[float]] = field(default_factory=dict)
    recent: list[float] = field(default_factory=list)

    @staticmethod
    def key(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def wait(self, name: str) -> int:
        """Seconds before another sign-in may be tried for `name` (0: now)."""
        now = self.clock()
        self.recent = [at for at in self.recent if now - at < 60]
        if len(self.recent) >= GLOBAL_FAILURES:
            return int(60 - (now - self.recent[0])) + 1
        failed = [at for at in self.failures.get(name, []) if now - at < MAX_WAIT_SECONDS]
        self.failures[name] = failed
        if len(failed) < NAME_FAILURES:
            return 0
        delay = min(2 ** (len(failed) - NAME_FAILURES + 1), MAX_WAIT_SECONDS)
        return max(0, int(failed[-1] + delay - now) + 1) if now - failed[-1] < delay else 0

    def sign_in(self, name: str, password: str) -> tuple[str | None, Operator | None, int]:
        """(the session's token, its operator, 0) on success; (None, None, seconds to wait or 0) otherwise."""
        name = name[:64]
        waiting = self.wait(name)
        if waiting:
            return None, None, waiting
        operator = self.roster.check(name, password[:MAX_PASSWORD])
        if operator is None:
            now = self.clock()
            self.failures.setdefault(name, []).append(now)
            self.recent.append(now)
            return None, None, 0
        self.failures.pop(name, None)
        token = secrets.token_urlsafe(32)
        now = self.clock()
        self.sessions[self.key(token)] = Session(name, self.roster.stamp(name) or "", now, now)
        self.prune(now)
        return token, operator, 0

    def operator(self, token: str | None) -> Operator | None:
        """The operator a session acts for, or None when it ended; a live one's idle time starts again."""
        if not token or len(token) > 100:
            return None
        key = self.key(token)
        found = self.sessions.get(key)
        if found is None:
            return None
        now = self.clock()
        operator = self.roster.get(found.name)
        if (operator is None or self.roster.stamp(found.name) != found.stamp
                or now - found.last > IDLE_SECONDS or now - found.created > LIFETIME_SECONDS):
            del self.sessions[key]
            return None
        found.last = now
        return operator

    def sign_out(self, token: str | None) -> None:
        if token:
            self.sessions.pop(self.key(token), None)

    def prune(self, now: float) -> None:
        for key, found in list(self.sessions.items()):
            if now - found.last > IDLE_SECONDS or now - found.created > LIFETIME_SECONDS:
                del self.sessions[key]


def cookie_name(port: int) -> str:
    """Named for the port: cookies don't keep ports apart, and each dashboard and the hub has its own sessions."""
    return f"bra_session_{port}"


def cookie(port: int, token: str) -> str:
    return f"{cookie_name(port)}={token}; Path=/; HttpOnly; SameSite=Strict"


def cleared(port: int) -> str:
    return f"{cookie_name(port)}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"
