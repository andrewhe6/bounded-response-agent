"""The contract connector's table of the private settings, `[contract]` (O5; no secrets).

    [contract]
    system = "portal"                                   # the reviewed manifest to run: manifests/portal/
    read_url = "http://127.0.0.1:8775"                  # where the system serves the contract's reads
    control_url = "http://127.0.0.1:8776"               # and its controls (default: read_url)
    read_token_file = "secrets/portal/read.token"       # beside this file, or absolute; omit for open reads
    control_token_file = "secrets/portal/control.token"

A URL is `http://` to `127.0.0.1`, `localhost` or one Compose service name (an agent in a container
reaches its system over the project's internal network), with a port and no path, query or
credentials. The token files are read when they are needed and never printed. Standard library only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse

from product import integration_settings

NAME = "contract"
KEYS = {"system", "read_url", "control_url", "read_token_file", "control_token_file"}
SERVICE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")


@dataclass(frozen=True)
class ContractSettings:
    system: str
    read_url: str
    control_url: str
    read_token_file: Path | None
    control_token_file: Path | None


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


def validate(table: Mapping[str, Any], base: Path) -> ContractSettings:
    if not set(table) <= KEYS or not {"system", "read_url"} <= set(table):
        raise ValueError("[contract] has unknown keys, or lacks system or read_url.")
    if type(table["system"]) is not str or not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", table["system"]):
        raise ValueError("contract.system must name a reviewed manifest (a short lowercase name).")
    read = url(table["read_url"], "read_url")
    return ContractSettings(
        system=table["system"], read_url=read,
        control_url=url(table["control_url"], "control_url") if "control_url" in table else read,
        read_token_file=_file(table["read_token_file"], "read_token_file", base) if "read_token_file" in table else None,
        control_token_file=(_file(table["control_token_file"], "control_token_file", base)
                            if "control_token_file" in table else None))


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
