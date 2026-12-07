"""Strict loader for the private integration settings; no secrets live in this file.

`integrations.toml`, in the private folder (`BRA_CONFIG_DIR`, else
`~/.bounded-response-conf`; product/paths.py), or in an attached system's folder of it
(`systems/<system>/`, when `BRA_SYSTEM` names one), holds exactly one connector table, named for the
connector it configures (O1a), an optional `[watch]` table (the automatic watch's limits, and
whether it may start an analysis with no dashboard open), an optional `[detection]` table (the
anomaly detector's warm-up and thresholds, N5c) and an optional `[storage]` table (what the runtime folder
keeps, RUN-1). The core reads only its own tables and which
connector the file names; the connector table's keys are that connector's to validate
(`ConnectorSetup.settings`). Unknown tables or keys, wrong types and out-of-range values are
refused, never guessed at. The standard library alone loads this module, so the setup checker and
the launcher use it before Bounded Response's packages are installed.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from product import notify, paths, records_out
from product.detection.anomaly import DetectionSettings

INTEGRATIONS_PATH = paths.settings_dir() / "integrations.toml"  # an attached system's own folder (Q2)
# The core's own tables; every other table names a connector. FINAL-03: `[notify]`, the channels that tell a person
# what happened (product/notify.py); FINAL-06: `[forward]`, where the records go (product/records_out.py).
CORE_TABLES = frozenset({"watch", "detection", "storage", "notify", "forward"})
CONNECTOR_NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
# The watch's limits: (default, lowest, highest).
WATCH_LIMITS = {"scan_seconds": (2, 2, 30), "undo_quiet_seconds": (30, 10, 600),
                # SPEED-2: how long no new flag must come before flagged activity has settled.
                "settle_seconds": (3, 0, 60),
                # SPEED-4: analyses at once, the page's and those of separate activity beside it.
                "parallel_analyses": (2, 1, 3),
                # Q27a: how long a verified control or undo settles before its follow-up analysis.
                "follow_up_seconds": (30, 10, 600),
                # Z5b (D48): how much of a run an analysis compares, and an automatic action needs whole.
                "window_minutes": (60, 5, 60),
                # FIX-7 (D64): the model calls automatic analyses and follow-ups may spend in the last hour.
                "model_calls_per_hour": (60, 5, 1000),
                # FINAL-02 (D85): the model calls and tokens every agent may spend in a UTC day, together.
                "model_calls_per_day": (100, 10, 10_000), "model_tokens_per_day": (1_000_000, 100_000, 100_000_000)}
# The watch's switches, with their defaults (N8): an analysis may start with no dashboard open.
WATCH_FLAGS = {"analyze_headless": False}
# Keys an older template had, accepted and ignored so an existing file keeps working: the hourly
# model-call cap was removed on 2026-11-16 (decision 0002's second amendment).
RETIRED_WATCH_KEYS = {"hourly_model_calls"}
# The anomaly detector's settings: (default, lowest, highest). The warm-up is whole seconds.
DETECTION_LIMITS = {"warmup_seconds": (120, 30, 3600), "spike_sigma": (4.0, 2.0, 10.0),
                    "spike_ratio": (3.0, 1.5, 20.0)}
# RUN-1: how much an instance keeps in its runtime folder, (default, lowest, highest). Incidents and requests are
# pruned by count and age (an open incident, a request still waiting and a decision that still counts never are);
# the journals and agent.log rotate by size, keeping the newest files.
STORAGE_LIMITS = {"incidents_kept": (200, 20, 2000), "incident_days": (90, 1, 3650),
                  "requests_kept": (500, 50, 5000), "request_days": (90, 1, 3650),
                  "seen_events_kept": (5000, 500, 100000),
                  "journal_megabytes": (10, 1, 1024), "journal_files": (5, 1, 100),
                  "log_megabytes": (5, 1, 1024), "log_files": (3, 1, 100)}
MAX_SETTINGS_BYTES = 16 * 1024


@dataclass(frozen=True)
class ConnectorTable:
    """The connector the private settings name, and its table, which only that connector reads.

    `name` is None when there is no settings file (the registry's default connector then runs with
    its defaults); `base` is the folder relative paths in the table resolve against."""
    name: str | None
    table: Mapping[str, Any] = field(default_factory=dict)
    base: Path = Path(".")


@dataclass(frozen=True)
class WatchSettings:
    """How often the watch scans, how long nothing must be flagged before it proposes the undo of a
    control, and whether an analysis may start with no dashboard open (`analyze_headless`; the scan
    runs either way). `retired` names the ignored keys the file still holds."""
    scan_seconds: int = WATCH_LIMITS["scan_seconds"][0]
    undo_quiet_seconds: int = WATCH_LIMITS["undo_quiet_seconds"][0]
    settle_seconds: int = WATCH_LIMITS["settle_seconds"][0]
    parallel_analyses: int = WATCH_LIMITS["parallel_analyses"][0]
    follow_up_seconds: int = WATCH_LIMITS["follow_up_seconds"][0]
    window_minutes: int = WATCH_LIMITS["window_minutes"][0]
    model_calls_per_hour: int = WATCH_LIMITS["model_calls_per_hour"][0]
    model_calls_per_day: int = WATCH_LIMITS["model_calls_per_day"][0]
    model_tokens_per_day: int = WATCH_LIMITS["model_tokens_per_day"][0]
    retired: tuple[str, ...] = ()
    analyze_headless: bool = WATCH_FLAGS["analyze_headless"]


@dataclass(frozen=True)
class StorageSettings:
    """RUN-1: what an instance keeps. Incidents and requests by count and by days; the watch's own events and the
    undos it offered of one run by count; `reports.jsonl`, `audit.jsonl` and `agent.log` by size, in files of
    `*_megabytes` and the newest `*_files` rotated ones beside the current one."""
    incidents_kept: int = STORAGE_LIMITS["incidents_kept"][0]
    incident_days: int = STORAGE_LIMITS["incident_days"][0]
    requests_kept: int = STORAGE_LIMITS["requests_kept"][0]
    request_days: int = STORAGE_LIMITS["request_days"][0]
    seen_events_kept: int = STORAGE_LIMITS["seen_events_kept"][0]
    journal_megabytes: int = STORAGE_LIMITS["journal_megabytes"][0]
    journal_files: int = STORAGE_LIMITS["journal_files"][0]
    log_megabytes: int = STORAGE_LIMITS["log_megabytes"][0]
    log_files: int = STORAGE_LIMITS["log_files"][0]


def _load(path: Path) -> dict[str, Any] | None:
    """The validated tables of the file, or None when it doesn't exist."""
    try:
        with path.open("rb") as source:
            raw = source.read(MAX_SETTINGS_BYTES + 1)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise ValueError(f"The settings are unavailable ({type(error).__name__}).") from None
    if len(raw) > MAX_SETTINGS_BYTES:
        raise ValueError("The settings exceed their size limit.")
    try:
        data = tomllib.loads(raw.decode("utf-8-sig"))  # tolerate a byte-order mark from Windows editors
    except (UnicodeError, tomllib.TOMLDecodeError) as error:
        raise ValueError(f"integrations.toml is not valid TOML ({type(error).__name__}).") from None
    connectors = set(data) - CORE_TABLES
    if (len(connectors) != 1 or not CONNECTOR_NAME.fullmatch(next(iter(connectors)))
            or type(data[next(iter(connectors))]) is not dict):
        raise ValueError("integrations.toml must hold exactly one connector table, named for its connector, "
                         "and at most one [watch], one [detection], one [storage], one [notify] and one [forward] table.")
    for table in CORE_TABLES:
        if table in data and type(data[table]) is not dict:
            raise ValueError(f"[{table}] must be a table.")
    _watch(data.get("watch", {}))  # a bad core table makes the whole file invalid
    _detection(data.get("detection", {}))
    _storage(data.get("storage", {}))
    _notify(data.get("notify", {}), path.parent)
    _forward(data.get("forward"), path.parent)
    return data


def _storage(table: dict[str, Any]) -> StorageSettings:
    unknown = set(table) - set(STORAGE_LIMITS)
    if unknown:
        raise ValueError(f"[storage] has unknown keys: {', '.join(sorted(unknown))}.")
    values: dict[str, Any] = {}
    for key, (default, lowest, highest) in STORAGE_LIMITS.items():
        value = table.get(key, default)
        if type(value) is not int or not lowest <= value <= highest:
            raise ValueError(f"[storage] {key} must be a whole number from {lowest} to {highest}.")
        values[key] = value
    return StorageSettings(**values)


def _notify(table: dict[str, Any], base: Path) -> notify.NotifySettings:
    """FINAL-03: the `[notify]` table (product/notify.py checks it); relative secret files resolve beside the file."""
    return notify.parse(table, base, paths.config_dir())


def _forward(table: dict[str, Any] | None, base: Path) -> records_out.ForwardSettings:
    """FINAL-06: the `[forward]` table (product/records_out.py checks it); none when it is missing."""
    return records_out.ForwardSettings() if table is None else records_out.parse(table, base, paths.config_dir())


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


def connector_table(path: Path | None = None) -> ConnectorTable:
    """The connector the settings name, with its table; `name` None when there is no file. A file
    that names no connector, or two, or has a bad [watch] or [detection] table raises ValueError."""
    path = Path(path or INTEGRATIONS_PATH)
    data = _load(path)
    if data is None:
        return ConnectorTable(None, {}, path.parent)
    (name,) = set(data) - CORE_TABLES
    return ConnectorTable(name, dict(data[name]), path.parent)


def load_detection_settings(path: Path | None = None) -> DetectionSettings:
    """The [detection] settings; the defaults when the file or the table is missing."""
    data = _load(Path(path or INTEGRATIONS_PATH))
    return _detection((data or {}).get("detection", {}))


def load_watch_settings(path: Path | None = None) -> WatchSettings:
    """The [watch] limits; the defaults when the file or the table is missing."""
    data = _load(Path(path or INTEGRATIONS_PATH))
    return _watch((data or {}).get("watch", {}))


def load_storage_settings(path: Path | None = None) -> StorageSettings:
    """RUN-1: the [storage] limits; the defaults when the file or the table is missing."""
    data = _load(Path(path or INTEGRATIONS_PATH))
    return _storage((data or {}).get("storage", {}))


def load_forward_settings(path: Path | None = None) -> records_out.ForwardSettings:
    """FINAL-06: where the records go; nowhere when the file or the table is missing."""
    path = Path(path or INTEGRATIONS_PATH)
    data = _load(path)
    return _forward((data or {}).get("forward"), path.parent)


def load_notify_settings(path: Path | None = None) -> notify.NotifySettings:
    """FINAL-03: the [notify] channels; none when the file or the table is missing."""
    path = Path(path or INTEGRATIONS_PATH)
    data = _load(path)
    return _notify((data or {}).get("notify", {}), path.parent)


_cached_storage: tuple[Any, StorageSettings] | None = None


def storage_settings(folder: Path | None = None) -> StorageSettings:
    """The [storage] limits now in force (this instance's settings folder, or an attached system's `folder`), read
    again only when the settings file changes; the defaults when it is missing or invalid (a scan reports an invalid
    file)."""
    global _cached_storage
    path = Path(folder or paths.settings_dir()) / "integrations.toml"
    try:
        stamp: Any = (str(path), path.stat().st_mtime_ns)
    except OSError:
        stamp = (str(path), None)
    if _cached_storage is not None and _cached_storage[0] == stamp:
        return _cached_storage[1]
    try:
        found = load_storage_settings(path) if stamp[1] is not None else StorageSettings()
    except ValueError:
        found = StorageSettings()
    _cached_storage = (stamp, found)
    return found
