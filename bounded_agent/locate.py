"""Where Bounded Response should attach (Q2a): a Compose project, a folder of one, or a contract URL.

A Compose project is found with the fixed `docker compose ls` (compose.py); its configuration
says which ports each service publishes on loopback. The agent contract is then looked for on
those ports with one `GET /ready` each, the same read-only request every contract system answers:
`200` with a valid `ready` answer is a contract system, `401` with the contract's error answer is
one that wants a read token first. Nothing else is sent before the manifest is pinned.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import contract_kit
from bounded_agent import compose
from bounded_agent.ask import Asker
from integrations.contract import settings as contract_settings

LOOPBACK = {"127.0.0.1", "localhost"}


@dataclass(frozen=True)
class Location:
    kind: str                                   # "compose" or "url"
    project: compose.Project | None = None
    summary: compose.Summary | None = None
    url: str | None = None

    def compose_parts(self) -> tuple[compose.Project, compose.Summary]:
        """A Compose location's project and its summary; a URL's has none."""
        if self.project is None or self.summary is None:
            raise ValueError(f"{self.url} isn't in a Compose project")
        return self.project, self.summary


@dataclass(frozen=True)
class Found:
    """A contract listener: its URL, the service behind it (in a project), and what /ready said."""
    url: str
    service: str | None
    ready: dict[str, Any] | None                # None: it wants a read token first


def system_name(text: str) -> str:
    """A system name (as a manifest names it) from a project's name."""
    name = re.sub(r"[^a-z0-9_]", "_", text.lower()).strip("_")
    name = re.sub(r"^[0-9_]+", "", name)[:32] or "system"
    return name if name[0].isalpha() else f"s{name}"[:32]


def loopback_url(text: str) -> str:
    url = contract_settings.url(text, "read_url")
    if url.split("//", 1)[1].split(":", 1)[0] not in LOOPBACK:
        raise ValueError("Give a URL on 127.0.0.1 or localhost: attach checks the system from this computer. An instance "
                         "in a container reaches a project's internal network; attach the project to get there.")
    return url


def resolve(text: str | None, asker: Asker, *, runner=compose.docker_local.run,
            say: Callable[[str], None] = print) -> Location:
    """The location the person named, or the project they choose from this computer's list."""
    if text and text.startswith(("http://", "https://")):
        return Location("url", url=loopback_url(text))
    if text and Path(text).expanduser().is_dir():
        summary = compose.config(directory=Path(text).expanduser(), runner=runner)
        by_name = {project.name: project for project in compose.projects(runner)}
        project = by_name.get(summary.project) or compose.Project(
            summary.project, "not created", tuple(sorted(Path(text).expanduser().resolve().glob("*compose*.y*ml")))[:1]
            or (Path(text).expanduser().resolve() / "compose.yaml",))
        return Location("compose", project=project, summary=summary)
    listed = compose.projects(runner)
    if text:
        chosen = next((project for project in listed if project.name == text), None)
        if chosen is None:
            raise ValueError(f"No Compose project named {text} on this computer (docker compose ls --all), and no "
                             "such folder. Start the project once, or give its folder or its contract's URL.")
    else:
        if not listed:
            raise ValueError("No Compose project on this computer: start the system first, or give its folder or "
                             "its contract's URL.")
        name = asker.choose("project", "Which Compose project should Bounded Response attach to?",
                            [(project.name, f"{project.status}, {project.directory}") for project in listed])
        chosen = next(project for project in listed if project.name == name)
    return Location("compose", project=chosen, summary=compose.config(project=chosen, runner=runner))


def read(url: str, path: str = "/ready", token: str | None = None, timeout: float = 3.0) -> tuple[int, Any]:
    """One GET, bounded: (status, parsed JSON or None). No proxy; never a body sent."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    request = urllib.request.Request(url + path, headers=headers, method="GET")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, json.loads(response.read(256 * 1024) or b"null")
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.loads(error.read(16 * 1024) or b"null")
        except ValueError:
            return error.code, None
    except (OSError, ValueError):
        return 0, None


def probe(url: str, token: str | None = None) -> Found | None:
    status, answer = read(url, token=token)
    if status == 200:
        try:
            return Found(url, None, contract_kit.check(answer, "ready"))
        except ValueError:
            return None
    if status == 401:
        try:
            contract_kit.check(answer, "error")
        except ValueError:
            return None
        return Found(url, None, None)
    return None


def find_contract(location: Location, token: str | None = None,
                  prober: Callable[[str, str | None], Found | None] = probe) -> list[Found]:
    """The contract listeners of a location: the URL itself, or each loopback port a project publishes."""
    if location.kind == "url":
        found = prober(location.url or "", token)
        return [found] if found else []
    results = []
    for service in location.compose_parts()[1].services.values():
        for port in service.ports:
            if port.protocol != "tcp" or not port.loopback:
                continue
            found = prober(f"http://127.0.0.1:{port.published}", token)
            if found:
                results.append(Found(found.url, service.name, found.ready))
    return results


def publisher(url: str, runner=compose.docker_local.run) -> tuple[Location, str] | None:
    """FIX-11: the running Compose project, and its service, that publishes a contract URL's loopback port, with
    only the fixed read-only reads attach may run (D26); None when none does, or Docker can't say."""
    match = re.fullmatch(r"https?://(?:127\.0\.0\.1|localhost):(\d{1,5})/?", url)
    if match is None:
        return None
    wanted = int(match[1])
    try:
        for project in compose.projects(runner):
            if not project.status.startswith("running"):
                continue
            summary = compose.config(project=project, runner=runner)
            for service in summary.services.values():
                if any(port.loopback and port.protocol == "tcp" and port.published == wanted for port in service.ports):
                    return Location("compose", project=project, summary=summary), service.name
    except (compose.DockerUnavailable, ValueError, OSError):
        return None
    return None


def other_ports(location: Location, service: str | None, read_url: str) -> list[str]:
    """The service's other loopback URLs: where its controls may listen."""
    if location.kind != "compose" or service is None:
        return []
    ports = location.compose_parts()[1].services[service].ports
    return [f"http://127.0.0.1:{port.published}" for port in ports
            if port.loopback and port.protocol == "tcp" and f"http://127.0.0.1:{port.published}" != read_url]
