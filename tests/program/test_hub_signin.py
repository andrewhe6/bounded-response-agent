"""Sign-in and roles on the hub (TRUST-1, decision D77).

With operators listed, the hub serves its page once its viewer signs in, checks the role each change needs, and
names its signed-in operator to the instance it reaches (`X-Bounded-Operator`, beside the local API token), which
checks that operator's role again (tests/webapp/test_signin.py). Here the instance is a recorded stand-in.
"""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from bounded_agent import hub, systems, terminal
from product import operators, paths

PASSWORDS = {"ada": "ada's long password", "bo": "bo's long password", "cy": "cy's long password"}
OVERVIEW = {"paused": False, "autonomy": {"mode": "approval_only"}, "watch": {"analyze_headless": True},
            "response": {"status": "idle"}, "restore": {"status": "idle"}, "stage": "waiting",
            "inbox": {"waiting": [], "expired": [{"action_id": "OP-0000000000CC", "action": "block_client",
                                                  "target": "198.51.100.9", "ended_at": "2026-12-05T00:00:00Z"}]}}


class StandIn:
    """An instance that answers its reads and records every request, with its headers."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict]] = []

    def __call__(self, method, path, headers, body):
        self.calls.append((method, path.split("?")[0], dict(headers)))
        if method == "GET" and path.startswith("/api/overview"):
            return 200, OVERVIEW
        if method == "GET" and path == "/api/inbox":
            return 200, OVERVIEW["inbox"]
        if method == "GET" and path in ("/api/response", "/api/rollback"):
            return 200, {"status": "idle"}
        return 200, {"ok": True}


@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    record = systems.Attached(system="beta", kind="url", read_url="http://127.0.0.1:8790",
                              control_url="http://127.0.0.1:8790", port=8002)
    systems.save(record)
    stand_in = StandIn()
    agent = terminal.Agent(record, stand_in, "beta-api-token-0123456789", "hub")
    the_hub = hub.Hub(8100, connect=lambda found: agent if found.system == "beta" else None)
    with TestClient(hub.create_app(the_hub), base_url="http://127.0.0.1:8100") as client:
        client.headers["X-Hub-Token"] = the_hub.token
        yield client, stand_in


def listed(**roles):
    for name, role in roles.items():
        operators.add(name, role, PASSWORDS[name])


def sign_in(client, name):
    reply = client.post("/api/sign-in", json={"name": name, "password": PASSWORDS[name]})
    assert reply.status_code == 200 and reply.headers["set-cookie"].startswith("bra_session_8100="), reply.text


def test_every_change_on_the_hub_names_its_role():
    routes = {route.path for route in hub.create_app(hub.Hub(8100)).routes if "POST" in (route.methods or ())}
    assert routes - {"/api/sign-in", "/api/sign-out"} == set(hub.ROLES)


def test_with_no_one_listed_the_hub_is_as_it_was(page):
    client, stand_in = page
    assert "hub.js" in client.get("/").text and client.get("/api/systems").status_code == 200
    assert client.post("/api/mode", json={"system": "beta", "mode": "observe_only"}).status_code == 200
    assert "X-Bounded-Operator" not in stand_in.calls[-1][2]


def test_once_someone_is_listed_the_hub_asks_who_you_are(page):
    client, _ = page
    listed(ada="admin")
    text = client.get("/").text
    assert "signin.js" in text and "hub.js" not in text
    assert client.get("/static/signin.js").status_code == 200 and client.get("/static/signin.css").status_code == 200
    reply = client.get("/api/systems")
    assert reply.status_code == 401 and reply.json()["signin"] is True
    sign_in(client, "ada")
    assert 'name="operator" content="ada (admin)"' in client.get("/").text
    assert client.get("/api/systems").status_code == 200


def test_the_hub_checks_each_role_and_names_the_operator_to_the_instance(page):
    client, stand_in = page
    listed(ada="admin", bo="approver", cy="viewer")
    sign_in(client, "cy")
    refused = client.post("/api/dismiss", json={"system": "beta", "id": "OP-0000000000CC"})
    assert refused.status_code == 403 and "cy (viewer)" in refused.json()["error"]
    assert client.post("/api/notify/test", json={"system": "beta"}).status_code == 403  # a test needs an approver
    assert not [call for call in stand_in.calls if call[0] == "POST"]
    client.post("/api/sign-out", json={})
    sign_in(client, "bo")
    assert client.post("/api/dismiss", json={"system": "beta", "id": "OP-0000000000CC"}).status_code == 200
    method, path, headers = stand_in.calls[-1]
    assert (method, path) == ("POST", "/api/inbox/dismiss")
    assert headers["X-Bounded-Source"] == "hub" and headers["X-Bounded-Operator"] == "bo"
    assert client.post("/api/mode", json={"system": "beta", "mode": "observe_only"}).status_code == 403
    assert client.post("/api/lifecycle", json={"system": "beta", "act": "stop"}).status_code == 403
