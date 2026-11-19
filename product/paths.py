"""Where the agent's private configuration and its runtime state live (decisions D17, D22).

The configuration folder is the one `BRA_CONFIG_DIR` names, or else `~/.bounded-response-conf`.
It holds `overrides.toml` (the model gateway), `integrations.toml` (the connected system) and the
key file `overrides.toml` names. It must stay outside every repository; the setup checker fails
when it doesn't.

The runtime folder (O2a) is the one `BRA_RUNTIME_DIR` names, or else the clone's ignored
`runtime/`. It holds the agent store and the JSONL journals of one agent, for one system: an agent
for a second system gets its own pair of folders (and its own port). Both folders are read when a
module that needs them is first imported, so set the variables before starting the agent;
`bra serve --config-dir … --runtime-dir …` does that.

Agents on this computer share one more folder, for the system locks that let only one of them
write to a given system (O2b): `<temp>/bounded-response-agent/locks`. A lock file holds no secret.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

ENV = "BRA_CONFIG_DIR"
DEFAULT = Path.home() / ".bounded-response-conf"
RUNTIME_ENV = "BRA_RUNTIME_DIR"
RUNTIME_DEFAULT = Path(__file__).resolve().parents[1] / "runtime"


def runtime_dir() -> Path:
    """The agent's runtime folder: `BRA_RUNTIME_DIR` when set, else the clone's `runtime/`."""
    value = os.environ.get(RUNTIME_ENV, "").strip()
    return Path(value).expanduser() if value else RUNTIME_DEFAULT


def runtime_hint() -> str:
    """How messages name the runtime folder."""
    return f"{RUNTIME_ENV} ({runtime_dir()})" if os.environ.get(RUNTIME_ENV, "").strip() else "runtime/"


def lock_dir() -> Path:
    """The folder of system locks every agent of this user on this computer shares (O2b)."""
    return Path(tempfile.gettempdir()) / "bounded-response-agent" / "locks"


def config_dir() -> Path:
    """The private configuration folder: `BRA_CONFIG_DIR` when set, else the default."""
    value = os.environ.get(ENV, "").strip()
    return Path(value).expanduser() if value else DEFAULT


def config_hint() -> str:
    """How messages name the folder: the variable when it is set, the default's short form otherwise."""
    return f"{ENV} ({config_dir()})" if os.environ.get(ENV, "").strip() else "~/.bounded-response-conf"
