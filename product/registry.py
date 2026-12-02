"""Which connector the instance runs with (decisions D15, D19): built from a name, never imported by the core.

Each connector has a name and a dotted path (`package.module:Class`), loaded only when Bounded Response
asks for it, so nothing in `product/` or `webapp/` imports a connector module. A connector may also
name its setup hooks (`product.integration.ConnectorSetup`), which load with the standard library
alone. Three sources, in order:

- `BUILT_IN`: the connectors this build ships. Their names can't be taken by another source.
- `register`: a connector added at run time (the tests register a fake one).
- Plugins (O1b): an installed package's entry points in the `bounded_response.connectors` group
  (the connector class) and, optionally, `bounded_response.setup` (its setup hooks).

The private settings choose the connector by the one connector table they hold (O1a); without a
settings file the instance runs the default connector. A connector that is unknown, isn't a connector
or implements another interface version is refused with what to do about it.
"""

from __future__ import annotations

import importlib
import re
from importlib import metadata
from pathlib import Path
from typing import Any

from product import integration_settings
from product.integration import INTERFACE, Connector, ConnectorSetup

BUILT_IN = {"warehouse": "integrations.warehouse.connector:WarehouseConnector",
            "contract": "integrations.contract.connector:ContractConnector"}
BUILT_IN_SETUP = {"warehouse": "integrations.warehouse.setup:WarehouseSetup",
                  "contract": "integrations.contract.setup:ContractSetup"}
DEFAULT = "warehouse"
GROUP, SETUP_GROUP = "bounded_response.connectors", "bounded_response.setup"
NAME = integration_settings.CONNECTOR_NAME
PATH = re.compile(r"^[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$")

_connectors: dict[str, str] = dict(BUILT_IN)
_setups: dict[str, str] = dict(BUILT_IN_SETUP)


class ConnectorProblem(ValueError):
    """A connector Bounded Response can't run: unknown, not a connector, or another interface version.
    The message says which connector and how to fix it."""


def register(name: str, path: str, setup: str | None = None) -> None:
    """Add a connector by name, with its setup hooks if it has them; a built-in name can't be replaced."""
    if not NAME.fullmatch(name or "") or not PATH.fullmatch(path or "") or (
            setup is not None and not PATH.fullmatch(setup)):
        raise ValueError("A connector needs a short lowercase name and a module:Class path.")
    if name in BUILT_IN and (path != BUILT_IN[name] or setup not in (None, BUILT_IN_SETUP.get(name))):
        raise ValueError(f"{name} is a built-in connector.")
    _connectors[name] = path
    if setup is not None:
        _setups[name] = setup


def unregister(name: str) -> None:
    """Remove a connector `register` added; built-in connectors stay."""
    if name not in BUILT_IN:
        _connectors.pop(name, None)
        _setups.pop(name, None)


def _plugins(group: str) -> dict[str, str]:
    """Installed entry points in `group`, by name. A malformed one, or one that would take a
    built-in or registered name, is left out: an installed package never replaces a connector."""
    try:
        points = metadata.entry_points(group=group)
    except Exception:  # a broken installation's metadata must not stop Bounded Response: no plugins then
        return {}
    found: dict[str, str] = {}
    for point in points:
        if NAME.fullmatch(point.name) and PATH.fullmatch(point.value) and point.name not in _connectors:
            found.setdefault(point.name, point.value)
    return found


def _path(name: str) -> str | None:
    return _connectors.get(name) or _plugins(GROUP).get(name)


def names() -> tuple[str, ...]:
    return tuple(sorted(set(_connectors) | set(_plugins(GROUP))))


def configured_name(path: Path | None = None) -> str:
    """The connector the private settings name (their one connector table); the default when there
    is no settings file. A file that names no connector, or two, raises ValueError."""
    return integration_settings.connector_table(path).name or DEFAULT


def _unknown(name: str) -> ConnectorProblem:
    return ConnectorProblem(
        f"Unknown connector: {name}. This build knows {', '.join(names())}. Name one of them as the settings' "
        f"connector table, or install the package that provides {name} (entry point group {GROUP}).")


def _attribute(path: str) -> Any:
    module_name, attribute = path.split(":")
    return getattr(importlib.import_module(module_name), attribute)


def connector_class(name: str | None = None) -> type[Any]:
    """The named (or configured) connector's class, once it declares this build's interface."""
    name = name or configured_name()
    path = _path(name)
    if path is None:
        raise _unknown(name)
    cls = _attribute(path)
    declared = getattr(cls, "interface", None)
    if declared != INTERFACE:
        raise ConnectorProblem(
            f"The {name} connector implements connector interface {declared!r}; this build speaks "
            f"interface {INTERFACE}. Install a {name} connector built for interface {INTERFACE}, or an instance "
            "build that speaks its interface.")
    return cls


def setup(name: str | None = None) -> ConnectorSetup | None:
    """The named (or configured) connector's setup hooks, without importing the connector itself;
    None when the connector offers none."""
    name = name or configured_name()
    if _path(name) is None:
        raise _unknown(name)
    path = _setups.get(name) or (None if name in _connectors else _plugins(SETUP_GROUP).get(name))
    if path is None:
        return None
    hooks = _attribute(path)()
    if not isinstance(hooks, ConnectorSetup) or hooks.id != name:
        raise ConnectorProblem(f"The {name} connector's setup hooks don't implement the setup interface.")
    return hooks


def load(name: str | None = None, **options: Any) -> Connector:
    """Build the named (or configured) connector, and check that it is one."""
    name = name or configured_name()
    connector = connector_class(name)(**options)
    if not isinstance(connector, Connector):
        raise ConnectorProblem(f"{name} does not implement the connector interface.")
    if connector.id != name:
        raise ConnectorProblem(f"The {name} connector reports the id {connector.id!r}.")
    return connector
