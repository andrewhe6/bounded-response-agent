"""Strict loader for the private integration settings; no secrets live in this file.

`~/.bounded-response-conf/integrations.toml` holds one required `[warehouse]` table (where the lab
is) and one optional `[watch]` table (the automatic watch's limits). Unknown tables or keys, wrong
types and out-of-range values are refused, never guessed at.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

INTEGRATIONS_PATH = Path.home() / ".bounded-response-conf" / "integrations.toml"
DEFAULT_READ_URL = "http://127.0.0.1:8765"
# The lab contract MAJOR this agent build speaks. The setting must name it exactly.
SUPPORTED_CONTRACT = "2"
WAREHOUSE_KEYS = {"read_url", "lab_dir", "contract"}
# The watch's limits: (default, lowest, highest). Decision 0002 sets the hourly default.
WATCH_LIMITS = {"scan_seconds": (5, 2, 30), "hourly_model_calls": (10, 0, 30), "undo_quiet_seconds": (30, 10, 600)}
MAX_SETTINGS_BYTES = 16 * 1024


@dataclass(frozen=True)
class WarehouseSettings:
    read_url: str = DEFAULT_READ_URL
    lab_dir: Path | None = None
    contract: str = SUPPORTED_CONTRACT


@dataclass(frozen=True)
class WatchSettings:
    """How often the watch scans, how many model calls its analyses may spend in a rolling hour, and
    how long nothing must be flagged before it proposes the undo of a control."""
    scan_seconds: int = WATCH_LIMITS["scan_seconds"][0]
    hourly_model_calls: int = WATCH_LIMITS["hourly_model_calls"][0]
    undo_quiet_seconds: int = WATCH_LIMITS["undo_quiet_seconds"][0]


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


def _load(path: Path) -> dict[str, Any] | None:
    """The validated tables of the file, or None when it doesn't exist."""
    try:
        with path.open("rb") as source:
            raw = source.read(MAX_SETTINGS_BYTES + 1)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise ValueError(f"Integration settings unavailable ({type(error).__name__}).") from None
    if len(raw) > MAX_SETTINGS_BYTES:
        raise ValueError("Integration settings exceed their size limit.")
    try:
        data = tomllib.loads(raw.decode("utf-8-sig"))  # tolerate a byte-order mark from Windows editors
    except (UnicodeError, tomllib.TOMLDecodeError) as error:
        raise ValueError(f"Integration settings are not valid TOML ({type(error).__name__}).") from None
    if "warehouse" not in data or not set(data) <= {"warehouse", "watch"} or type(data["warehouse"]) is not dict:
        raise ValueError("Integration settings must hold one [warehouse] table and at most one [watch] table.")
    if "watch" in data and type(data["watch"]) is not dict:
        raise ValueError("[watch] must be a table.")
    _watch(data.get("watch", {}))  # a bad [watch] table makes the whole file invalid
    return data


def _watch(table: dict[str, Any]) -> WatchSettings:
    unknown = set(table) - set(WATCH_LIMITS)
    if unknown:
        raise ValueError(f"[watch] has unknown keys: {', '.join(sorted(unknown))}.")
    values = {}
    for key, (default, lowest, highest) in WATCH_LIMITS.items():
        value = table.get(key, default)
        if type(value) is not int or not lowest <= value <= highest:
            raise ValueError(f"[watch] {key} must be a whole number from {lowest} to {highest}.")
        values[key] = value
    return WatchSettings(**values)


def load_warehouse_settings(path: Path | None = None) -> WarehouseSettings:
    """Missing file: the defaults. Present file: exactly the known keys, validated."""
    path = Path(path or INTEGRATIONS_PATH)
    data = _load(path)
    if data is None:
        return WarehouseSettings()
    warehouse = data["warehouse"]
    if not set(warehouse) <= WAREHOUSE_KEYS or "contract" not in warehouse:
        raise ValueError("[warehouse] has unknown keys or lacks contract.")
    if warehouse["contract"] != SUPPORTED_CONTRACT:
        raise ValueError(f"[warehouse] contract must be \"{SUPPORTED_CONTRACT}\" for this agent build.")
    return WarehouseSettings(
        read_url=_read_url(warehouse["read_url"]) if "read_url" in warehouse else DEFAULT_READ_URL,
        lab_dir=_lab_dir(warehouse["lab_dir"], path.parent) if "lab_dir" in warehouse else None,
        contract=SUPPORTED_CONTRACT)


def load_watch_settings(path: Path | None = None) -> WatchSettings:
    """The [watch] limits; the defaults when the file or the table is missing."""
    data = _load(Path(path or INTEGRATIONS_PATH))
    return _watch((data or {}).get("watch", {}))
