"""Keep every test away from the developer's private integration settings."""

import pytest

import integration_settings


@pytest.fixture(autouse=True)
def no_private_integration_settings(tmp_path_factory, monkeypatch):
    missing = tmp_path_factory.getbasetemp() / "private-settings-absent" / "integrations.toml"
    monkeypatch.setattr(integration_settings, "INTEGRATIONS_PATH", missing)
