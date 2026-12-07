"""What the web app reaches outside itself: the connector, the model runs, the journal, the store.

Every module calls these through this module (`deps.connector()` and so on), so a test can replace
one with `monkeypatch.setattr(deps, name, fake)`. The connected system itself is reached only
through the connector (product/integration.py); its own test seams are the connector's.
"""

from product import paths
from product.notify import Notifier, NotifySettings
from product.agent_store import AgentStore
from product.operations import SystemLock
from product.response import run_live_response
from product.grants import GrantAuthority
from product.integration_settings import (load_detection_settings, load_forward_settings, load_notify_settings,
                                          load_watch_settings, storage_settings)
from product.mapper import run_live_mapper
from product.investigation import load_settings, run_live_investigation
from product.registry import load as load_connector
from product.runtime_store import RuntimeJournal


def model_configured() -> bool:
    """Whether a model is set up for this instance (product/investigation.py)."""
    from product import investigation
    return investigation.model_configured()


def open_store() -> AgentStore:
    """Bounded Response's database under runtime/; tests replace this with an in-memory store."""
    return AgentStore()


def connector():
    """The configured connector (product.registry); a test may hand `create_app` another."""
    return load_connector()


def system_lock(connector_id: str, system_key: str) -> SystemLock:
    """The lock that lets one instance on this computer write to this system (O2b); tests use their own folder."""
    return SystemLock(connector_id, system_key, paths.lock_dir())


def grant_authority(connector) -> GrantAuthority:
    """The one-use grant authority over the connector's grant checks."""
    return GrantAuthority(connector.grant_checks())


def notifier(settings: NotifySettings, system: str, link: str) -> Notifier:
    """FINAL-03: the instance's notifier over its `[notify]` channels; tests hand it one that records."""
    return Notifier(settings, system, link)


__all__ = ["AgentStore", "RuntimeJournal", "connector", "grant_authority", "load_detection_settings",
           "load_forward_settings", "load_notify_settings",
           "load_settings", "load_watch_settings", "notifier", "open_store", "run_live_response", "run_live_mapper",
           "run_live_investigation", "storage_settings", "system_lock"]
