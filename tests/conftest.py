"""Keep every test away from the developer's private settings and the agent's real database."""

import pytest

from product import integration_settings
from product.agent_store import AgentStore
from webapp import deps


@pytest.fixture(autouse=True)
def no_private_integration_settings(tmp_path_factory, monkeypatch):
    missing = tmp_path_factory.getbasetemp() / "private-settings-absent" / "integrations.toml"
    monkeypatch.setattr(integration_settings, "INTEGRATIONS_PATH", missing)


@pytest.fixture(autouse=True)
def private_agent_store(monkeypatch):
    """Each app a test creates gets its own empty in-memory store, never runtime/agent.sqlite3."""
    monkeypatch.setattr(deps, "open_store", AgentStore.in_memory)
