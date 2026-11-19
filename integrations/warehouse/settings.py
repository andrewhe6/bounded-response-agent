"""The warehouse connector's table of the private settings, `[warehouse]` (O1a); no secrets.

`integrations.toml` names the connector by its one connector table (product/integration_settings.py);
this module validates the warehouse's: where the lab's read listener is, the lab folder whose fixed
control program approved controls run, and the lab contract MAJOR. A missing file means the
defaults. Unknown keys, wrong types and values outside loopback are refused, never guessed at. The
standard library alone loads it, for the setup checker and the launcher.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse

from product import integration_settings

NAME = "warehouse"
DEFAULT_READ_URL = "http://127.0.0.1:8765"
# The lab contract MAJOR this agent build speaks. The setting must name it exactly.
SUPPORTED_CONTRACT = "3"
KEYS = {"read_url", "lab_dir", "contract"}


@dataclass(frozen=True)
class WarehouseSettings:
    read_url: str = DEFAULT_READ_URL
    lab_dir: Path | None = None
    contract: str = SUPPORTED_CONTRACT


def _read_url(value: object) -> str:
    if type(value) is not str or not 1 <= len(value) <= 200:
        raise ValueError("warehouse.read_url must be a short URL string.")
    parsed = urlparse(value)
    try:
        port = parsed.port
    except ValueError:
        raise ValueError("warehouse.read_url has an invalid port.") from None
    if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"} or not port
            or parsed.username or parsed.password or parsed.path not in {"", "/"}
            or parsed.params or parsed.query or parsed.fragment):
        raise ValueError("warehouse.read_url must be http://127.0.0.1:<port> or http://localhost:<port>.")
    return f"http://{parsed.hostname}:{port}"


def _lab_dir(value: object, base: Path) -> Path:
    if type(value) is not str or not 1 <= len(value) <= 500 or "\x00" in value:
        raise ValueError("warehouse.lab_dir must be a folder path.")
    path = Path(value).expanduser()
    return path if path.is_absolute() else base / path


def validate(table: Mapping[str, Any], base: Path) -> WarehouseSettings:
    """The `[warehouse]` table: exactly the known keys, validated; relative paths resolve at `base`."""
    if not set(table) <= KEYS or "contract" not in table:
        raise ValueError("[warehouse] has unknown keys or lacks contract.")
    if table["contract"] != SUPPORTED_CONTRACT:
        raise ValueError(f"[warehouse] contract must be \"{SUPPORTED_CONTRACT}\" for this agent build.")
    return WarehouseSettings(
        read_url=_read_url(table["read_url"]) if "read_url" in table else DEFAULT_READ_URL,
        lab_dir=_lab_dir(table["lab_dir"], base) if "lab_dir" in table else None,
        contract=SUPPORTED_CONTRACT)


def load_warehouse_settings(path: Path | None = None) -> WarehouseSettings:
    """Missing file: the defaults. A file that configures another connector is refused."""
    found = integration_settings.connector_table(path)
    if found.name is None:
        return WarehouseSettings()
    if found.name != NAME:
        raise ValueError(f"The settings configure the {found.name} connector, not the warehouse.")
    return validate(found.table, found.base)
