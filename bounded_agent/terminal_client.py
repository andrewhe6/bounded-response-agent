"""Reaching one instance from the terminal or the hub (CODE-4, from bounded_agent/terminal.py; D39, D47): loopback
HTTP to its port with the per-run local API token from its runtime folder, never shown, and the name of who asks."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from bounded_agent import agents
from bounded_agent.systems import Attached
from product import operators


TOKEN_FILE = "agent.token"
SOURCE = "terminal"
Transport = Callable[[str, str, dict[str, str], bytes | None], tuple[int, Any]]


class Unreachable(Exception):
    """Bounded Response didn't answer as it should."""


def http_transport(port: int) -> Transport:
    """Loopback HTTP to one instance's port, no proxy, bounded."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(method: str, path: str, headers: dict[str, str], body: bytes | None) -> tuple[int, Any]:
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method=method, headers=headers)
        try:
            with opener.open(request, timeout=15) as response:
                return response.status, json.loads(response.read(2 * 1024 * 1024) or b"null")
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read(64 * 1024) or b"null")
            except ValueError:
                return error.code, None
        except (OSError, ValueError):
            return 0, None
    return call


@dataclass
class Agent:
    """One running instance, reached with its local API token (never shown)."""
    record: Attached
    transport: Transport
    token: str
    source: str = SOURCE

    @property
    def system(self) -> str:
        return self.record.system

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
        headers = {"X-Dashboard-Token": self.token, "X-Bounded-Source": self.source}
        acting = operators.CURRENT.get()
        if self.source == "hub" and acting is not None:  # TRUST-1 (D77): the hub's signed-in operator, whose role
            headers["X-Bounded-Operator"] = acting.name  # the instance checks again
        if body is not None:
            headers["Content-Type"] = "application/json"
        return self.transport(method, path, headers, json.dumps(body).encode() if body is not None else None)

    def get(self, path: str) -> Any:
        status, data = self.call("GET", path)
        if status != 200 or type(data) is not dict:
            raise Unreachable(f"{self.system}'s instance didn't answer {path.split('?')[0]} ({status or 'no answer'}).")
        return data


def token_of(record: Attached) -> str | None:
    """The running instance's local API token, from its runtime folder; None when it isn't there."""
    try:
        token = (agents.runtime(record.system) / TOKEN_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return token if 16 <= len(token) <= 200 and token.isprintable() and " " not in token else None
