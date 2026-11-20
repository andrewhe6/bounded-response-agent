"""The contract connector's table of the private settings, `[contract]` (O5; no secrets).

    [contract]
    system = "portal"                                   # the reviewed manifest to run: manifests/portal/
    read_url = "http://127.0.0.1:8775"                  # where the system serves the contract's reads
    control_url = "http://127.0.0.1:8776"               # and its controls (default: read_url)
    read_token_file = "secrets/portal/read.token"       # beside this file, or absolute; omit for open reads
    control_token_file = "secrets/portal/control.token"
    manifest = "committed"                              # or "local": an attached system's own (Q2, D27)

A URL is `http://` to `127.0.0.1`, `localhost` or one Compose service name (an agent in a container
reaches its system over the project's internal network), with a port and no path, query or
credentials. The token files are read when they are needed and never printed. Standard library only.

Which manifest describes the system: by default (`manifest = "committed"`) the reviewed one this
build ships in `manifests/<system>/`, pinned in `manifests/lock.json`; with `manifest = "local"`, the
one `bounded-agent attach` drafted beside these settings in the private configuration folder
(`systems/<system>/`), pinned only by the local lock a person's review writes (decision D27).

Controls go over HTTP by default (O9). A system that keeps its control identity in a program
instead says so, and the agent then runs that one program in that one service of the system's
local Compose project, with the request on standard input, and nothing else:

    control_via = "exec"
    exec_dir = "C:/path/to/the/system"      # the folder with its compose.yaml
    exec_service = "portal-api"
    exec_program = "contract-control"       # a program on that service's PATH
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse

from product import integration_settings

NAME = "contract"
KEYS = {"system", "read_url", "control_url", "read_token_file", "control_token_file", "control_via", "exec_dir",
        "exec_service", "exec_program", "docker_project", "manifest"}
MANIFEST_SOURCES = {"committed", "local"}
PROGRAM = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
SERVICE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")


@dataclass(frozen=True)
class ContractSettings:
    system: str
    read_url: str
    control_url: str
    read_token_file: Path | None
    control_token_file: Path | None
    control_via: str = "http"
    exec_dir: Path | None = None
    exec_service: str | None = None
    exec_program: str | None = None
    docker_project: str | None = None   # O10: read this opted-in local Compose project's runtime too
    manifest: str = "committed"         # Q2, D27: the shipped manifests, or an attached system's own


def url(value: Any, key: str) -> str:
    if type(value) is not str or not 1 <= len(value) <= 200:
        raise ValueError(f"contract.{key} must be a short URL string.")
    parsed = urlparse(value)
    try:
        port = parsed.port
    except ValueError:
        raise ValueError(f"contract.{key} has an invalid port.") from None
    host = parsed.hostname or ""
    if (parsed.scheme != "http" or not port or parsed.username or parsed.password
            or parsed.path not in {"", "/"} or parsed.params or parsed.query or parsed.fragment
            or not (host in {"127.0.0.1", "localhost"} or SERVICE.fullmatch(host))):
        raise ValueError(f"contract.{key} must be http://127.0.0.1:<port>, http://localhost:<port> or "
                         "http://<compose-service>:<port>.")
    return f"http://{host}:{port}"


def _file(value: Any, key: str, base: Path) -> Path:
    if type(value) is not str or not 1 <= len(value) <= 500 or "\x00" in value:
        raise ValueError(f"contract.{key} must be a file path.")
    path = Path(value).expanduser()
    return path if path.is_absolute() else base / path


def _project(value: Any) -> str:
    if type(value) is not str or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", value):
        raise ValueError("contract.docker_project is a Compose project name.")
    return value


def validate(table: Mapping[str, Any], base: Path) -> ContractSettings:
    if not set(table) <= KEYS or not {"system", "read_url"} <= set(table):
        raise ValueError("[contract] has unknown keys, or lacks system or read_url.")
    if type(table["system"]) is not str or not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", table["system"]):
        raise ValueError("contract.system must name a reviewed manifest (a short lowercase name).")
    read = url(table["read_url"], "read_url")
    via = table.get("control_via", "http")
    exec_keys = {"exec_dir", "exec_service", "exec_program"}
    if via not in {"http", "exec"} or (via == "exec") != (exec_keys <= set(table)) or (
            via == "http" and exec_keys & set(table)):
        raise ValueError('contract.control_via is "http", or "exec" with exec_dir, exec_service and exec_program.')
    if via == "exec" and (type(table["exec_service"]) is not str or not SERVICE.fullmatch(table["exec_service"])
                          or type(table["exec_program"]) is not str or not PROGRAM.fullmatch(table["exec_program"])):
        raise ValueError("contract.exec_service is a Compose service name and exec_program one program name.")
    return ContractSettings(
        system=table["system"], read_url=read,
        control_url=url(table["control_url"], "control_url") if "control_url" in table else read,
        read_token_file=_file(table["read_token_file"], "read_token_file", base) if "read_token_file" in table else None,
        control_token_file=(_file(table["control_token_file"], "control_token_file", base)
                            if "control_token_file" in table else None),
        control_via=via, exec_dir=_file(table["exec_dir"], "exec_dir", base) if via == "exec" else None,
        exec_service=table.get("exec_service"), exec_program=table.get("exec_program"),
        docker_project=_project(table["docker_project"]) if "docker_project" in table else None,
        manifest=_source(table.get("manifest", "committed")))


def _source(value: Any) -> str:
    if value not in MANIFEST_SOURCES:
        raise ValueError('contract.manifest is "committed" (the manifests this build ships) or "local" (an '
                         "attached system's own, in its folder of the private configuration).")
    return value


def load_contract_settings(path: Path | None = None) -> ContractSettings:
    """The `[contract]` table; ValueError when the settings name another connector or none."""
    found = integration_settings.connector_table(path)
    if found.name != NAME:
        raise ValueError("The settings don't configure the contract connector: add a [contract] table.")
    return validate(found.table, found.base)


def read_token(path: Path | None) -> str | None:
    """A token file's one line (at least 16 characters), read now; None when no file is set."""
    if path is None:
        return None
    try:
        token = path.read_text(encoding="utf-8-sig").strip()
    except OSError:
        raise ValueError(f"The token file {path.name} is unavailable.") from None
    if len(token) < 16 or any(character.isspace() for character in token):
        raise ValueError(f"The token file {path.name} is malformed.")
    return token
