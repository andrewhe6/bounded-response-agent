"""Where the agent's private configuration lives (decision D17).

The folder named by the `BRA_CONFIG_DIR` environment variable, or else `~/.bounded-response-conf`.
It holds `overrides.toml` (the model gateway), `integrations.toml` (the connected system) and the
key file `overrides.toml` names. It must stay outside every repository; the setup checker fails
when it doesn't. The folder is read when a module that needs it is first imported, so set the
variable before starting the agent.
"""

from __future__ import annotations

import os
from pathlib import Path

ENV = "BRA_CONFIG_DIR"
DEFAULT = Path.home() / ".bounded-response-conf"


def config_dir() -> Path:
    """The private configuration folder: `BRA_CONFIG_DIR` when set, else the default."""
    value = os.environ.get(ENV, "").strip()
    return Path(value).expanduser() if value else DEFAULT


def config_hint() -> str:
    """How messages name the folder: the variable when it is set, the default's short form otherwise."""
    return f"{ENV} ({config_dir()})" if os.environ.get(ENV, "").strip() else "~/.bounded-response-conf"
