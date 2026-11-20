"""The two Docker reads `bounded-agent attach` may run (decision D26): fixed, read-only, local.

    docker compose ls --all --format json                      this computer's Compose projects
    docker compose [-p NAME] [-f FILE ...] config --format json one project's resolved configuration

Both are fixed argument lists, never a shell, and run only against this computer's engine
(`integrations/contract/docker_local.py`: no `DOCKER_HOST`, a local context, never from inside a
container). `docker compose config` resolves the project's environment too, which can hold the
app's own passwords: only the summary below leaves this module (services, their published ports,
health checks, networks, logging driver and labels), and nothing of it is printed whole or stored.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from integrations.contract import docker_local

PROJECT = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
SERVICE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}$")
MAX_OUTPUT = 4 * 1024 * 1024
LIST = ["docker", "compose", "ls", "--all", "--format", "json"]


class DockerUnavailable(RuntimeError):
    """Docker can't be read here, and why (never a command's raw output)."""


@dataclass(frozen=True)
class Project:
    """One Compose project on this computer: its name, state and configuration files."""
    name: str
    status: str
    files: tuple[Path, ...]

    @property
    def directory(self) -> Path:
        return self.files[0].parent


@dataclass(frozen=True)
class Port:
    host_ip: str
    published: int
    target: int
    protocol: str

    @property
    def loopback(self) -> bool:
        return self.host_ip in {"127.0.0.1", "localhost"}


@dataclass(frozen=True)
class Service:
    name: str
    ports: tuple[Port, ...] = ()
    expose: tuple[int, ...] = ()
    health_test: tuple[str, ...] = ()
    networks: tuple[str, ...] = ()
    logging: str = "json-file"
    labels: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Summary:
    """What attach may know of a project's configuration: never its environment or secrets."""
    project: str
    services: dict[str, Service]
    networks: tuple[str, ...]


def _check_engine(runner: docker_local.Runner) -> None:
    refused = docker_local.refusal(runner)
    if refused:
        raise DockerUnavailable(refused)


def _json(output: str | None, what: str) -> Any:
    if not output or len(output) > MAX_OUTPUT:
        raise DockerUnavailable(f"{what} gave no usable answer.")
    try:
        return json.loads(output)
    except ValueError:
        raise DockerUnavailable(f"{what} didn't answer JSON.") from None


def projects(runner: docker_local.Runner = docker_local.run) -> list[Project]:
    """This computer's Compose projects, running or stopped."""
    _check_engine(runner)
    try:
        done = runner(LIST, timeout=60)
    except (OSError, ValueError) as error:
        raise DockerUnavailable(f"docker compose ls couldn't run ({type(error).__name__}).") from None
    if done.returncode != 0:
        raise DockerUnavailable("docker compose ls failed: is Docker running?")
    found = []
    for item in _json(done.stdout, "docker compose ls") or []:
        if type(item) is not dict:
            continue
        name, files = item.get("Name"), item.get("ConfigFiles")
        if type(name) is not str or not PROJECT.fullmatch(name) or type(files) is not str or not files:
            continue
        found.append(Project(name, str(item.get("Status") or "")[:40],
                             tuple(Path(part.strip()) for part in files.split(",") if part.strip())))
    return sorted(found, key=lambda project: project.name)


def config_command(project: Project | None) -> list[str]:
    command = ["docker", "compose"]
    if project is not None:
        command += ["-p", project.name]
        for path in project.files:
            command += ["-f", str(path)]
    return command + ["config", "--format", "json"]


def config(*, project: Project | None = None, directory: Path | None = None,
           runner: docker_local.Runner = docker_local.run) -> Summary:
    """One project's configuration, summarized: by its listed files, or the Compose files in a folder."""
    if project is None and directory is None:
        raise ValueError("Name a project or a folder.")
    _check_engine(runner)
    folder = project.directory if project is not None else Path(directory)
    if not folder.is_dir():
        raise DockerUnavailable(f"{folder} isn't a folder on this computer.")
    try:
        done = runner(config_command(project), cwd=str(folder), timeout=60)
    except (OSError, ValueError) as error:
        raise DockerUnavailable(f"docker compose config couldn't run ({type(error).__name__}).") from None
    if done.returncode != 0:
        # Its error text can quote the project's files: say only what to do.
        raise DockerUnavailable("docker compose config failed there: run it yourself in that folder to see why "
                                "(a missing variable or file, or no Compose file).")
    return summarize(_json(done.stdout, "docker compose config"))


def _int(value: Any) -> int | None:
    try:
        number = int(str(value).split("/")[0])
    except (TypeError, ValueError):
        return None
    return number if 0 < number < 65536 else None


def summarize(data: Any) -> Summary:
    """The parts of a resolved configuration attach uses; environment, secrets and volumes are dropped."""
    if type(data) is not dict or type(data.get("services")) is not dict:
        raise DockerUnavailable("docker compose config answered without services.")
    name = data.get("name")
    if type(name) is not str or not PROJECT.fullmatch(name):
        raise DockerUnavailable("docker compose config answered without a project name.")
    services = {}
    for service, spec in data["services"].items():
        if type(service) is not str or not SERVICE.fullmatch(service) or type(spec) is not dict:
            continue
        ports = []
        for item in spec.get("ports") or []:
            if type(item) is not dict:
                continue
            published, target = _int(item.get("published")), _int(item.get("target"))
            if published and target:
                ports.append(Port(str(item.get("host_ip") or "0.0.0.0"), published, target,
                                  str(item.get("protocol") or "tcp")))
        test = (spec.get("healthcheck") or {}).get("test") if type(spec.get("healthcheck")) is dict else None
        test = tuple(str(part)[:300] for part in test[:12]) if type(test) is list else (
            (str(test)[:300],) if type(test) is str else ())
        networks = spec.get("networks") or {}
        labels = spec.get("labels") or {}
        logging = spec.get("logging") if type(spec.get("logging")) is dict else {}
        services[service] = Service(
            name=service, ports=tuple(ports),
            expose=tuple(number for number in (_int(value) for value in spec.get("expose") or []) if number),
            health_test=test, networks=tuple(sorted(networks)) if type(networks) in (dict, list) else (),
            logging=str(logging.get("driver") or "json-file")[:40],
            labels={str(key)[:100]: str(value)[:200] for key, value in labels.items()} if type(labels) is dict else {})
    networks = data.get("networks") or {}
    return Summary(name, services, tuple(sorted(networks)) if type(networks) is dict else ())
