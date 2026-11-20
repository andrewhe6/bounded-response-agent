"""Where the agent's private configuration and its runtime state live (decisions D17, D22).

The configuration folder is the one `BRA_CONFIG_DIR` names, or else `~/.bounded-response-conf`.
It holds `overrides.toml` (the model gateway), `integrations.toml` (the connected system) and the
key file `overrides.toml` names. It must stay outside every repository; the setup checker fails
when it doesn't.

The runtime folder (O2a) is the one `BRA_RUNTIME_DIR` names, or else the clone's ignored
`runtime/`; an agent installed as a program (Q1, a wheel: no clone beside it) keeps it under
`~/.bounded-response-runtime/` instead, outside every repository. It holds the agent store and the
JSONL journals of one agent, for one system: an agent for a second system gets its own pair of
folders (and its own port). Both folders are read when a module that needs them is first imported,
so set the variables before starting the agent; `bounded-agent serve --config-dir … --runtime-dir …`
does that.

An attached system (Q2, `bounded-agent attach`) has a folder of its own inside the configuration
folder, `systems/<system>/`: its `integrations.toml`, its tokens and, once reviewed, its manifest.
`BRA_SYSTEM` names the system an agent runs for (`bounded-agent serve <system>` sets it): that agent
reads its connector settings from the system's folder, the model settings and key from the
configuration folder they share, and keeps its runtime state in `<runtime root>/<system>/`, where
the runtime root is `BRA_RUNTIME_ROOT`, else `~/.bounded-response-runtime`.

Agents on this computer share one more folder, for the system locks that let only one of them
write to a given system (O2b): `<temp>/bounded-response-agent/locks`. A lock file holds no secret.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

ENV = "BRA_CONFIG_DIR"
DEFAULT = Path.home() / ".bounded-response-conf"
RUNTIME_ENV = "BRA_RUNTIME_DIR"
# Where the agent's own files are: a clone of the repository, or the folder a wheel installed its
# packages and the data beside them (manifests/, reference/, templates/, deploy/, config/) into.
ROOT = Path(__file__).resolve().parents[1]
CLONE = (ROOT / "pyproject.toml").is_file()
RUNTIME_ROOT = Path.home() / ".bounded-response-runtime"
RUNTIME_DEFAULT = ROOT / "runtime" if CLONE else RUNTIME_ROOT / "default"
RUNTIME_ROOT_ENV = "BRA_RUNTIME_ROOT"
SYSTEM_ENV = "BRA_SYSTEM"
SYSTEM_NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")  # as a manifest names its system


def shipped(relative: str) -> Path:
    """A file the agent ships beside its packages (a clone's, or an installed wheel's), such as
    `config/overrides.example.toml` or `templates/adapter`."""
    return ROOT / relative


def system() -> str | None:
    """The attached system this agent runs for (`BRA_SYSTEM`), or None for a single-system agent."""
    value = os.environ.get(SYSTEM_ENV, "").strip()
    if not value:
        return None
    if not SYSTEM_NAME.fullmatch(value):
        raise ValueError(f"{SYSTEM_ENV} names a system by a short lowercase name.")
    return value


def runtime_root() -> Path:
    """The folder that holds one runtime folder per attached system."""
    value = os.environ.get(RUNTIME_ROOT_ENV, "").strip()
    return Path(value).expanduser() if value else RUNTIME_ROOT


def runtime_dir() -> Path:
    """The agent's runtime folder: `BRA_RUNTIME_DIR` when set; else, for an attached system, its own
    folder under the runtime root; else the clone's `runtime/` (an installed agent's
    `~/.bounded-response-runtime/default`)."""
    value = os.environ.get(RUNTIME_ENV, "").strip()
    if value:
        return Path(value).expanduser()
    name = system()
    if name:
        return runtime_root() / name
    return RUNTIME_DEFAULT if CLONE else runtime_root() / "default"


def runtime_hint() -> str:
    """How messages name the runtime folder."""
    if os.environ.get(RUNTIME_ENV, "").strip():
        return f"{RUNTIME_ENV} ({runtime_dir()})"
    return "runtime/" if CLONE and not system() else str(runtime_dir())


def lock_dir() -> Path:
    """The folder of system locks every agent of this user on this computer shares (O2b)."""
    return Path(tempfile.gettempdir()) / "bounded-response-agent" / "locks"


def config_dir() -> Path:
    """The private configuration folder: `BRA_CONFIG_DIR` when set, else the default."""
    value = os.environ.get(ENV, "").strip()
    return Path(value).expanduser() if value else DEFAULT


def systems_dir() -> Path:
    """The configuration folder's folder of attached systems, one subfolder each."""
    return config_dir() / "systems"


def settings_dir() -> Path:
    """Where this agent's connector settings are: its system's folder, else the configuration folder."""
    name = system()
    return systems_dir() / name if name else config_dir()


def config_hint() -> str:
    """How messages name the folder: the variable when it is set, the default's short form otherwise."""
    return f"{ENV} ({config_dir()})" if os.environ.get(ENV, "").strip() else "~/.bounded-response-conf"
