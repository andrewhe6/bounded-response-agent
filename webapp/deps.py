"""What the web app reaches outside itself: the connector, the model runs, the journal, the store.

Every module calls these through this module (`deps.connector()` and so on), so a test can replace
one with `monkeypatch.setattr(deps, name, fake)`. The connected system itself is reached only
through the connector (product/integration.py); its own test seams are the connector's.
"""

from product.agent_store import AgentStore
from product.decision import run_live_decision
from product.grants import GrantAuthority
from product.integration_settings import load_detection_settings, load_watch_settings
from product.monitor import load_settings, run_live_monitor
from product.registry import load as load_connector
from product.runtime_store import RuntimeJournal


def open_store() -> AgentStore:
    """The agent's database under runtime/; tests replace this with an in-memory store."""
    return AgentStore()


def connector():
    """The configured connector (product.registry); a test may hand `create_app` another."""
    return load_connector()


def grant_authority(connector) -> GrantAuthority:
    """The one-use grant authority over the connector's grant checks."""
    return GrantAuthority(connector.grant_checks())


__all__ = ["AgentStore", "RuntimeJournal", "connector", "grant_authority", "load_detection_settings", "load_settings",
           "load_watch_settings", "open_store", "run_live_decision", "run_live_monitor"]
