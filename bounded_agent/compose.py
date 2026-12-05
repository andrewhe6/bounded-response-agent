"""The Docker commands `bounded-agent attach` may run (decision D26, amended by Q7): fixed and local.

    docker compose ls --all --format json                      this computer's Compose projects
    docker compose [-p NAME] [-f FILE ...] config --format json one project's resolved configuration
    docker compose -p NAME logs --no-color --tail 50 SERVICE   a service's last 50 lines, to propose
                                                               how the adapter reads them (Q18c, D38)
    docker compose -p NAME -f FILE ... -f OVERRIDE up -d [--build]
                                                               the project with Bounded Response's override,
                                                               only after the person confirms it

The first three are reads; of the logs, nothing is kept, written or printed but a count of the lines
a format reads (bounded_agent/adapter.py, `guess_format`). The last is the one command attach may
run that changes a project: the
exact command attach printed, built here from the project's own files and the override attach
wrote, run only once the person answered yes (`up`). All three are fixed argument lists, never a
shell, and run only against this computer's engine (`integrations/contract/docker_local.py`: no
`DOCKER_HOST`, a local context, never from inside a container). `docker compose config` resolves
the project's environment too, which can hold the app's own passwords: only the summary below
leaves this module (services, their published ports, health checks, networks, logging driver, labels
and image names, the last only to match a reviewed recipe, D76), and nothing of it is printed whole or stored.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from integrations.contract import docker_local

PROJECT = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
SERVICE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}$")
IMAGE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]{0,199}$")  # an image reference: a registry, a name, a tag
MAX_OUTPUT = 4 * 1024 * 1024
LIST = ["docker", "compose", "ls", "--all", "--format", "json"]
UP_TIMEOUT = 900  # seconds: an adapter's first build pulls its base image


class DockerUnavailable(RuntimeError):
    """Docker can't be read here, and why (never a command's raw output)."""


@dataclass(frozen=True)
class Project:
    """One Compose project on this computer: its name, state and configuration files, and the systems whose
    override attach wrote it last ran with (FIX-8: a system attached before, by its folder's name)."""
    name: str
    status: str
    files: tuple[Path, ...]
    overridden_by: tuple[str, ...] = ()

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
    health_test: tuple[str, ...] = ()
    networks: tuple[str, ...] = ()
    logging: str = "json-file"
    labels: dict[str, str] = field(default_factory=dict)
    image: str = ""  # USE-4 (D76): only to match a reviewed recipe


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
        # A project last started with Bounded Response's own override lists that file too: it isn't the
        # project's, and attach adds the current one itself (found live, Q7).
        own = [Path(part.strip()) for part in files.split(",") if part.strip() and not agents_file(part.strip())]
        overridden = tuple(dict.fromkeys(system for part in files.split(",") if part.strip()
                                         for system in [overriding_system(part.strip())] if system))
        if own:
            found.append(Project(name, str(item.get("Status") or "")[:40], tuple(own), overridden))
    return sorted(found, key=lambda project: project.name)


def overriding_system(path: str | Path) -> str | None:
    """FIX-8: the system an override in the private folder belongs to (`systems/<system>/...`), or None."""
    from product import paths

    try:
        parts = Path(path).expanduser().resolve().relative_to(paths.config_dir().resolve()).parts
    except (OSError, ValueError):
        return None
    return parts[1] if len(parts) == 3 and parts[0] == "systems" and SERVICE.fullmatch(parts[1]) else None


def agents_file(path: str | Path) -> bool:
    """A file in the private folder: one of the overrides attach wrote."""
    from product import paths

    try:
        Path(path).expanduser().resolve().relative_to(paths.config_dir().resolve())
    except (OSError, ValueError):
        return False
    return True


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
    folder = project.directory if project is not None else Path(directory or "")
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


def logs_command(project: str, service: str) -> list[str]:
    """`docker compose -p <project> logs --no-color --tail 50 <service>`, exactly (D38)."""
    if not PROJECT.fullmatch(project or "") or not SERVICE.fullmatch(service or ""):
        raise ValueError("Reading a service's output needs its project's and its own name.")
    return ["docker", "compose", "-p", project, "logs", "--no-color", "--tail", "50", service]


def logs(project: str, service: str, *, runner: docker_local.Runner = docker_local.run) -> list[str]:
    """A service's last 50 lines of output, without Compose's `<container> | ` prefix, on this
    computer's engine. The caller keeps nothing of them but counts (Q18c)."""
    _check_engine(runner)
    try:
        done = runner(logs_command(project, service), timeout=60)
    except (OSError, ValueError) as error:
        raise DockerUnavailable(f"docker compose logs couldn't run ({type(error).__name__}).") from None
    if done.returncode != 0 or done.stdout is None or len(done.stdout) > MAX_OUTPUT:
        raise DockerUnavailable(f"docker compose logs gave no usable answer for {service}.")
    return [PREFIX.sub("", line, count=1) for line in done.stdout.splitlines()][-50:]


# Compose's own prefix before each line of `logs`: the container's name and a bar.
PREFIX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\s*\|\s?")


def up_tail(build: bool = False, recreate: tuple[str, ...] = ()) -> list[str]:
    """What follows the files: `up -d`, `--build` for an adapter, and (D63, FIX-8) `--force-recreate` with the one
    service whose mounted tokens attach replaced, when the project already ran with an override it wrote."""
    return ["up", "-d", *(["--build"] if build else []), *(["--force-recreate", *recreate] if recreate else [])]


def up_command(project: str, files: list[str], overrides: list[Path], *, build: bool = False,
               recreate: tuple[str, ...] = ()) -> list[str]:
    """`docker compose -p <project> -f <its files> -f <the agent's overrides> up -d [--build]
    [--force-recreate <service>]`."""
    if not PROJECT.fullmatch(project or "") or not files or not overrides:
        raise ValueError("Starting a project needs its name, its Compose files and Bounded Response's override.")
    if len(recreate) > 1 or any(not SERVICE.fullmatch(name) for name in recreate):
        raise ValueError("Only the one service whose tokens attach mounts is recreated.")
    command = ["docker", "compose", "-p", project]
    for path in dict.fromkeys([*map(str, files), *map(str, overrides)]):  # each file once, in order
        command += ["-f", path]
    return command + up_tail(build, recreate)


def shown(command: list[str]) -> str:
    """A command as attach prints it for the person to read or run."""
    return " ".join(f'"{part}"' if " " in part else part for part in command)


def run_visible(command: list[str], **options) -> subprocess.CompletedProcess:
    """A command whose progress the person watches in this terminal (never a shell)."""
    return subprocess.run(command, check=False, **options)


def up(command: list[str], directory: Path, *, runner: docker_local.Runner = docker_local.run,
       visible: docker_local.Runner = run_visible, recreate: tuple[str, ...] = ()) -> None:
    """Run the `up` command attach printed, after the person confirmed it (D26, amended by Q7).

    It must have the shape `up_command` builds; the engine is checked as for the reads. Its output
    goes to the person's terminal: Compose prints container states and build steps, never the
    project's environment.
    """
    at = command.index("up") if "up" in command else -1
    files = command[4:at] if at > 4 else []
    if (command[:3] != ["docker", "compose", "-p"] or len(command) < 4 or not PROJECT.fullmatch(command[3])
            or command[at:] not in (up_tail(False, recreate), up_tail(True, recreate))
            or len(files) < 4 or len(files) % 2 or any(part != "-f" for part in files[0::2])):
        raise ValueError("attach runs only the docker compose up command it printed.")
    _check_engine(runner)
    sys.stdout.flush()  # what attach said comes before Compose's own output, in a log file too
    try:
        done = visible(command, cwd=str(directory), timeout=UP_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise DockerUnavailable(f"docker compose up didn't finish in {UP_TIMEOUT // 60} minutes: check Docker Desktop, "
                                "then run attach again.") from None
    except OSError as error:
        raise DockerUnavailable(f"docker compose up couldn't run ({type(error).__name__}).") from None
    if done.returncode != 0:
        raise DockerUnavailable("docker compose up failed (its output is above): fix what it says, then run attach "
                                "again.")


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
        given = spec.get("logging")
        logging: dict[str, Any] = given if type(given) is dict else {}
        image = spec.get("image")
        services[service] = Service(
            name=service, ports=tuple(ports),
            health_test=test, networks=tuple(sorted(networks)) if type(networks) in (dict, list) else (),
            logging=str(logging.get("driver") or "json-file")[:40],
            labels={str(key)[:100]: str(value)[:200] for key, value in labels.items()} if type(labels) is dict else {},
            image=image if type(image) is str and IMAGE.fullmatch(image) else "")
    networks = data.get("networks") or {}
    return Summary(name, services, tuple(sorted(networks)) if type(networks) is dict else ())
