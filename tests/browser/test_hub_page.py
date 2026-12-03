"""The hub in a browser (DASH-1): it lists each attached system with what waits there, with no error and nothing
its content security policy refuses. Its systems here are stand-ins that answer their overview."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from bounded_agent import hub, systems, terminal
from product import paths
from served import free_port, serving

OVERVIEW = {"paused": False, "autonomy": {"mode": "approval_only"}, "watch": {"analyze_headless": True},
            "response": {"status": "idle"}, "restore": {"status": "idle"}, "stage": "waiting",
            "inbox": {"waiting": [{"action_id": "OP-0000000000BB", "action": "disable_account", "target": "erin",
                                   "parameters": {}, "duration_seconds": None, "why": ["it always needs approval"],
                                   "event_ids": ["evt-000001"], "expires_at": "2099-11-21T13:00:00Z",
                                   "proposal_id": "DEC-0000000000BB"}]}}


def stand_in(method, path, headers, body):
    if method == "GET" and path.startswith("/api/overview"):
        return 200, OVERVIEW
    if method == "GET" and path == "/api/inbox":
        return 200, OVERVIEW["inbox"]
    return 200, {"status": "idle"}


@pytest.fixture
def the_hub(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    record = systems.Attached(system="beta", kind="url", read_url="http://127.0.0.1:8790",
                              control_url="http://127.0.0.1:8790", port=8002)
    systems.save(record)
    agent = terminal.Agent(record, stand_in, "beta-api-token-0123456789", "hub")
    port = free_port()
    made = hub.Hub(port, connect=lambda found: agent if found.system == "beta" else None)
    with serving(hub.create_app(made), port):
        yield f"http://127.0.0.1:{port}/"


def test_the_hub_lists_each_system_and_what_waits(the_hub, page):
    page.goto(the_hub)
    expect(page.get_by_text("beta").first).to_be_visible()
    expect(page.get_by_text("disable_account", exact=False).first).to_be_visible()
    assert page.problems == []
