"""Strict loader for the private integration settings; no secrets live in this file.

`integrations.toml`, in the private configuration folder (`BRA_CONFIG_DIR`, else
`~/.bounded-response-conf`; product/paths.py), holds one required `[warehouse]` table (where the lab
is), an optional `[watch]` table (the automatic watch's limits, and whether it may start an
analysis with no dashboard open) and an optional `[detection]` table (the anomaly detector's
warm-up and thresholds, N5c). Unknown tables or keys, wrong types and out-of-range values are
refused, never guessed at.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from product import paths
from product.detection.anomaly import DetectionSettings

INTEGRATIONS_PATH = paths.config_dir() / "integrations.toml"
DEFAULT_READ_URL = "http://127.0.0.1:8765"
# The lab contract MAJOR this agent build speaks. The setting must name it exactly.
SUPPORTED_CONTRACT = "3"
WAREHOUSE_KEYS = {"read_url", "lab_dir", "contract"}
# The watch's limits: (default, lowest, highest).
WATCH_LIMITS = {"scan_seconds": (5, 2, 30), "undo_quiet_seconds": (30, 10, 600)}
# The watch's switches, with their defaults (N8): an analysis may start with no dashboard open.
WATCH_FLAGS = {"analyze_headless": False}
# Keys an older template had, accepted and ignored so an existing file keeps working: the hourly
# model-call cap was removed on 2026-11-16 (decision 0002's second amendment).
RETIRED_WATCH_KEYS = {"hourly_model_calls"}
# The anomaly detector's settings: (default, lowest, highest). The warm-up is whole seconds.
DETECTION_LIMITS = {"warmup_seconds": (120, 30, 3600), "spike_sigma": (4.0, 2.0, 10.0),
                    "spike_ratio": (3.0, 1.5, 20.0)}
TABLES = {"warehouse", "watch", "detection"}
MAX_SETTINGS_BYTES = 16 * 1024


@dataclass(frozen=True)
class WarehouseSettings:
    read_url: str = DEFAULT_READ_URL
    lab_dir: Path | None = None
    contract: str = SUPPORTED_CONTRACT


@dataclass(frozen=True)
class WatchSettings:
    """How often the watch scans, how long nothing must be flagged before it proposes the undo of a
    control, and whether an analysis may start with no dashboard open (`analyze_headless`; the scan
    runs either way). `retired` names the ignored keys the file still holds."""
    scan_seconds: int = WATCH_LIMITS["scan_seconds"][0]
    undo_quiet_seconds: int = WATCH_LIMITS["undo_quiet_seconds"][0]
    retired: tuple[str, ...] = ()
    analyze_headless: bool = WATCH_FLAGS["analyze_headless"]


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
    if "warehouse" not in data or not set(data) <= TABLES or type(data["warehouse"]) is not dict:
        raise ValueError("Integration settings must hold one [warehouse] table and at most one [watch] and "
                         "one [detection] table.")
    for table in ("watch", "detection"):
        if table in data and type(data[table]) is not dict:
            raise ValueError(f"[{table}] must be a table.")
    _watch(data.get("watch", {}))  # a bad [watch] or [detection] table makes the whole file invalid
    _detection(data.get("detection", {}))
    return data


def _detection(table: dict[str, Any]) -> DetectionSettings:
    unknown = set(table) - set(DETECTION_LIMITS)
    if unknown:
        raise ValueError(f"[detection] has unknown keys: {', '.join(sorted(unknown))}.")
    values: dict[str, Any] = {}
    for key, (default, lowest, highest) in DETECTION_LIMITS.items():
        value = table.get(key, default)
        number = type(value) is int or (type(value) is float and type(default) is float)
        if not number or not lowest <= value <= highest:
            raise ValueError(f"[detection] {key} must be a number from {lowest} to {highest}"
                             + (" (whole seconds)." if type(default) is int else "."))
        values[key] = float(value) if type(default) is float else value
    return DetectionSettings(**values)


def _watch(table: dict[str, Any]) -> WatchSettings:
    unknown = set(table) - set(WATCH_LIMITS) - set(WATCH_FLAGS) - RETIRED_WATCH_KEYS
    if unknown:
        raise ValueError(f"[watch] has unknown keys: {', '.join(sorted(unknown))}.")
    values: dict[str, Any] = {}
    for key, (default, lowest, highest) in WATCH_LIMITS.items():
        value = table.get(key, default)
        if type(value) is not int or not lowest <= value <= highest:
            raise ValueError(f"[watch] {key} must be a whole number from {lowest} to {highest}.")
        values[key] = value
    for key, default in WATCH_FLAGS.items():
        value = table.get(key, default)
        if type(value) is not bool:
            raise ValueError(f"[watch] {key} must be true or false.")
        values[key] = value
    return WatchSettings(**values, retired=tuple(sorted(RETIRED_WATCH_KEYS & set(table))))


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


def load_detection_settings(path: Path | None = None) -> DetectionSettings:
    """The [detection] settings; the defaults when the file or the table is missing."""
    data = _load(Path(path or INTEGRATIONS_PATH))
    return _detection((data or {}).get("detection", {}))


def load_watch_settings(path: Path | None = None) -> WatchSettings:
    """The [watch] limits; the defaults when the file or the table is missing."""
    data = _load(Path(path or INTEGRATIONS_PATH))
    return _watch((data or {}).get("watch", {}))
