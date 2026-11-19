"""Which connector the agent runs with (decision D15): built from a name, never imported by the core.

Each connector has a name and a dotted path (`package.module:Class`), loaded only when the agent
asks for it, so nothing in `product/` or `webapp/` imports a connector module. `BUILT_IN` holds the
one connector this build ships; `register` adds another (the tests register a fake one). The
private settings choose the connector by the table they hold: `[warehouse]`, or no settings file at
all, is the warehouse lab, today the only connector.
"""

from __future__ import annotations

import importlib
import re
from typing import Any

from product.integration import Connector

BUILT_IN = {"warehouse": "integrations.warehouse.connector:WarehouseConnector"}
DEFAULT = "warehouse"
NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
PATH = re.compile(r"^[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$")

_connectors: dict[str, str] = dict(BUILT_IN)


def register(name: str, path: str) -> None:
    """Add a connector by name; a built-in name can't be replaced."""
    if not NAME.fullmatch(name or "") or not PATH.fullmatch(path or ""):
        raise ValueError("A connector needs a short lowercase name and a module:Class path.")
    if name in BUILT_IN and path != BUILT_IN[name]:
        raise ValueError(f"{name} is a built-in connector.")
    _connectors[name] = path


def unregister(name: str) -> None:
    """Remove a connector `register` added; built-in connectors stay."""
    if name not in BUILT_IN:
        _connectors.pop(name, None)


def names() -> tuple[str, ...]:
    return tuple(sorted(_connectors))


def configured_name() -> str:
    """The connector the private settings describe. Each connector reads its own table; the only
    table a valid settings file can hold today is `[warehouse]`, so the answer is the warehouse."""
    return DEFAULT


def connector_class(name: str | None = None) -> type:
    name = name or configured_name()
    path = _connectors.get(name)
    if path is None:
        raise ValueError(f"Unknown connector: {name}.")
    module_name, attribute = path.split(":")
    return getattr(importlib.import_module(module_name), attribute)


def load(name: str | None = None, **options: Any) -> Connector:
    """Build the named (or configured) connector, and check that it is one."""
    name = name or configured_name()
    connector = connector_class(name)(**options)
    if not isinstance(connector, Connector):
        raise TypeError(f"{name} does not implement the connector interface.")
    if connector.id != name:
        raise ValueError(f"The {name} connector reports the id {connector.id!r}.")
    return connector
