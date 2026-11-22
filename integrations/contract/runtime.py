"""Container-runtime signals, read-only (O10, decision D21): counters from the Docker engine for a
system with little telemetry of its own.

When the `[contract]` table names the system's Compose project (`docker_project`), each scan also
runs three fixed reads of that project, never anything else:

    docker compose -p <project> ps --all --format json
    docker inspect <its containers>
    docker stats --no-stream --format "{{json .}}" <its containers>

and turns them into labeled cumulative counters the anomaly detector learns like the system's own:
`docker_restarts{service}`, `docker_net_rx_bytes{service}` and `docker_net_tx_bytes{service}`, plus
each service's state. Nothing is read unless the engine is this computer's (docker_local.py), Bounded
Response isn't in a container, and every container of the project carries the opt-in label
`bounded-response.agent=read`; otherwise the reads are refused, with the reason shown. Bounded Response
never applies a container-level control (O11 waits for a later decision).
"""

from __future__ import annotations

import json
import re
from typing import Any

from integrations.contract import docker_local

LABEL, VALUE = "bounded-response.agent", "read"
PROJECT = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
NETWORK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
CONTAINER = re.compile(r"^[a-f0-9]{12,64}$")
UNITS = {"b": 1, "kb": 1000, "mb": 1000**2, "gb": 1000**3, "tb": 1000**4,
         "kib": 1024, "mib": 1024**2, "gib": 1024**3, "tib": 1024**4}
SERIES = ("docker_restarts", "docker_net_rx_bytes", "docker_net_tx_bytes")


def size(text: str) -> int | None:
    """'1.5kB' -> 1500; None when it isn't a size."""
    found = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]{1,3})\s*", text or "")
    if not found or found[2].lower() not in UNITS:
        return None
    return int(float(found[1]) * UNITS[found[2].lower()])


def _lines(text: str) -> list[Any]:
    """Compose prints a JSON array or one JSON object a line, by version."""
    text = (text or "").strip()
    if not text:
        return []
    if text.startswith("["):
        value = json.loads(text)
        return value if type(value) is list else []
    return [json.loads(line) for line in text.splitlines() if line.strip()]


class RuntimeReader:
    """The fixed, read-only Docker reads of one opted-in local Compose project."""

    def __init__(self, project: str, runner: docker_local.Runner = docker_local.run) -> None:
        if not PROJECT.fullmatch(project or ""):
            raise ValueError("contract.docker_project is a Compose project name.")
        self.project, self.runner = project, runner
        self.problem: str | None = None

    def read(self) -> dict[str, Any] | None:
        """{service: {state, health, restarts, rx_bytes, tx_bytes, networks}}, or None with `problem` set."""
        refused = docker_local.refusal(self.runner)
        if refused:
            self.problem = refused
            return None
        try:
            listed = self.runner(["docker", "compose", "-p", self.project, "ps", "--all", "--format", "json"],
                                 timeout=30)
            rows = _lines(listed.stdout) if listed.returncode == 0 else None
            if not rows:
                self.problem = f"No container of the {self.project} project is running."
                return None
            ids = [row.get("ID") for row in rows if type(row) is dict]
            if not ids or not all(type(item) is str and CONTAINER.fullmatch(item) for item in ids):
                raise ValueError("unexpected ps output")
            inspected = self.runner(["docker", "inspect", *ids], timeout=30)
            details = json.loads(inspected.stdout) if inspected.returncode == 0 else None
            if type(details) is not list or len(details) != len(ids):
                raise ValueError("unexpected inspect output")
            if any(((item.get("Config") or {}).get("Labels") or {}).get(LABEL) != VALUE for item in details):
                self.problem = (f"A container of the {self.project} project lacks the opt-in label {LABEL}={VALUE}: "
                                "its runtime isn't read.")
                return None
            stats = self.runner(["docker", "stats", "--no-stream", "--format", "{{json .}}", *ids], timeout=60)
            traffic = {}
            for item in _lines(stats.stdout) if stats.returncode == 0 else []:
                received, _, sent = str(item.get("NetIO", "")).partition("/")
                traffic[str(item.get("ID", ""))[:12]] = (size(received), size(sent))
        except (OSError, ValueError, TypeError):
            self.problem = "The Docker engine's answers couldn't be read."
            return None
        services: dict[str, Any] = {}
        for row, item in zip(rows, details):
            service = str(row.get("Service") or "")[:40]
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", service):
                continue
            state = item.get("State") or {}
            rx, tx = traffic.get(str(row.get("ID"))[:12], (None, None))
            attached = ((item.get("NetworkSettings") or {}).get("Networks") or {})
            services[service] = {"state": str(state.get("Status") or "unknown")[:20],
                                 "health": str((state.get("Health") or {}).get("Status") or "none")[:20],
                                 "restarts": item.get("RestartCount") if type(item.get("RestartCount")) is int else 0,
                                 "rx_bytes": rx, "tx_bytes": tx,
                                 # S1: the networks it is attached to, for the flow graph's links.
                                 "networks": sorted(name for name in attached if type(name) is str
                                                    and NETWORK.fullmatch(name))[:8]
                                 if type(attached) is dict else []}
        self.problem = None
        return services

    @staticmethod
    def series(services: dict[str, Any]) -> list[dict[str, Any]]:
        """The services as labeled cumulative counters."""
        found = []
        for service, item in sorted(services.items()):
            for name, value in (("docker_restarts", item["restarts"]), ("docker_net_rx_bytes", item["rx_bytes"]),
                                ("docker_net_tx_bytes", item["tx_bytes"])):
                if type(value) is int and value >= 0:
                    found.append({"name": name, "labels": {"service": service}, "value": value})
        return found
