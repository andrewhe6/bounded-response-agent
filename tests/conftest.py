"""Each test owns its synthetic authority/state; no state leaks across cases."""
from pathlib import Path
import os
import pytest
from bounded_response.response import ResponseControls
from mcp_server import server


@pytest.fixture(autouse=True)
def isolated_mcp_state(monkeypatch):
    monkeypatch.setattr(server, "response_controls", ResponseControls(
        lambda: Path(os.environ.get(server.SCENARIO_PATH_ENV, str(server.DEFAULT_SCENARIO_PATH)))))
