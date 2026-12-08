"""One page for every attached system (Q22a, decision D39), and one line each (Q22b).

The hub lists every attached system's instance, answers what waits and pauses or resumes an instance, each
through that instance's own routes with its local API token and `X-Bounded-Source: hub`; the page gets
its own token and never an instance's. Here one instance is the in-process sign-in app's and the other a
recorded stand-in, so each request can be seen to reach the right one; a system or route the hub
doesn't list is refused.
"""

from __future__ import annotations

import time

import pytest
from starlette.testclient import TestClient

from bounded_agent import hub, systems, terminal
from product import paths
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from dashboard import tick
from terminal_agent import agent_for

OVERVIEW = {"paused": False, "autonomy": {"mode": "approval_only"}, "watch": {"analyze_headless": True},
            "response": {"status": "idle"}, "restore": {"status": "idle"}, "stage": "waiting",
            "inbox": {"waiting": [{"action_id": "OP-0000000000BB", "action": "disable_account", "target": "erin",
                                   "parameters": {}, "duration_seconds": None, "why": ["it always needs approval"],
                                   "event_ids": ["evt-000001"], "expires_at": "2026-11-21T13:00:00Z",
                                   "proposal_id": "DEC-0000000000BB"}]}}


class StandIn:
    """Another system's instance: it answers its overview and records every request it gets."""

    def __init__(self) -> None:
        self.calls = []

    def __call__(self, method, path, headers, body):
        self.calls.append((method, path.split("?")[0], headers.get("X-Bounded-Source"), body))
        if method == "GET" and path.startswith("/api/overview"):
            return 200, OVERVIEW
        if method == "GET" and path == "/api/inbox":
            return 200, OVERVIEW["inbox"]
        if method == "GET" and path in ("/api/response", "/api/rollback"):
            return 200, {"status": "idle"}
        return 200, {"paused": True}


@pytest.fixture
def two(s, tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    alpha = systems.Attached(system="alpha", kind="url", read_url="http://127.0.0.1:8780",
                             control_url="http://127.0.0.1:8780", port=8001)
    beta = systems.Attached(system="beta", kind="url", read_url="http://127.0.0.1:8790",
                            control_url="http://127.0.0.1:8790", port=8002)
    for record in (alpha, beta):
        systems.save(record)
    stand_in = StandIn()
    agents = {"alpha": agent_for(s, source="hub"),
              "beta": terminal.Agent(beta, stand_in, "beta-api-token-0123456789", "hub")}
    agents["alpha"].record = alpha
    the_hub = hub.Hub(8100, connect=lambda record: agents.get(record.system))
    with TestClient(hub.create_app(the_hub), base_url="http://127.0.0.1:8100") as page:
        page.headers["X-Hub-Token"] = the_hub.token
        yield page, the_hub, stand_in


def test_both_agents_are_listed_and_an_answer_reaches_the_right_one(s, two):
    page, the_hub, stand_in = two
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    listed = {row["system"]: row for row in page.get("/api/systems").json()["systems"]}
    assert set(listed) == {"alpha", "beta"} and listed["alpha"]["state"] == "watching"
    assert listed["beta"]["mode"] == "approval_only" and listed["beta"]["stage"] == "waiting"
    (waiting,) = listed["alpha"]["waiting"]
    assert waiting["action"] == "disable_account" and waiting["target"] == "dana"
    stand_in.calls.clear()
    reply = page.post("/api/answer", json={"system": "alpha", "id": waiting["id"], "choice": "approve"})
    assert reply.status_code == 200, reply.json()
    for _ in range(100):
        if s.system.disabled:
            break
        time.sleep(0.05)
    assert s.system.disabled == {"dana"} and not [call for call in stand_in.calls if call[0] == "POST"]
    record = next(item for item in s.app.state.store.requests() if item["action_id"] == waiting["id"])
    assert record["source"] == "hub"
    # A rejection with a reason reaches the other agent, as the hub's own source.
    reply = page.post("/api/answer", json={"system": "beta", "id": "OP-0000000000BB", "choice": "reject",
                                           "reason": "Erin is on call."})
    assert reply.status_code == 200
    posted = [call for call in stand_in.calls if call[0] == "POST"]
    assert posted == [("POST", "/api/inbox/review", "hub",
                       b'{"action_id": "OP-0000000000BB", "choice": "reject", "reason": "Erin is on call."}')]


def test_pause_reaches_the_right_agent_and_what_isnt_listed_is_refused(s, two):
    page, the_hub, stand_in = two
    assert page.post("/api/pause", json={"system": "alpha", "paused": True}).json()["paused"] is True
    assert s.app.state.dashboard.paused is True and not [call for call in stand_in.calls if call[0] == "POST"]
    assert page.post("/api/pause", json={"system": "beta", "paused": True}).status_code == 200
    assert [call[1] for call in stand_in.calls if call[0] == "POST"] == ["/api/agent/pause"]
    listed = {row["system"]: row for row in page.get("/api/systems").json()["systems"]}
    assert listed["alpha"]["state"] == "paused"
    # Not listed: another system, another route, another answer.
    assert page.post("/api/answer", json={"system": "gamma", "id": "OP-1", "choice": "approve"}).status_code == 404
    assert page.post("/api/answer", json={"system": "beta", "id": "OP-NOT-WAITING", "choice": "approve"}
                     ).status_code == 409
    assert page.post("/api/answer", json={"system": "beta", "id": "OP-0000000000BB", "choice": "execute"}
                     ).status_code == 400
    assert page.get("/api/controls").status_code == 404 and page.post("/api/agent/pause", json={}).status_code == 404
    assert page.get("/api/systems", headers={"X-Hub-Token": "wrong"}).status_code == 403
    assert page.get("/api/systems", headers={"X-Hub-Token": "caf\xe9".encode("latin-1")}).status_code == 403  # FINAL-08
    assert page.post("/api/watch", content=b'{"system": "alpha", "enabled": true' + b" " * 4096 + b"}").status_code == 400
    assert page.get("/api/systems", headers={"Host": "evil.example:8100"}).status_code == 403
    html = page.get("/", headers={"X-Hub-Token": ""}).text
    assert the_hub.token in html and s.app.state.api_token not in html and "beta-api-token" not in html
    assert "script-src 'self'" in page.get("/").headers["content-security-policy"]
    assert page.get("/static/hub.js").status_code == 200 and page.get("/static/../hub.py").status_code == 404
    assert not any("http" in page.get(path).text for path in ("/static/hub.js", "/static/hub.css"))  # nothing external


def test_an_expired_request_is_listed_and_dismissed_on_the_hub(s, two):
    page, the_hub, stand_in = two
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    s.app.state.dashboard.response_state["proposal"]["expires_at"] = "2000-01-01T00:00:00+00:00"
    s.browser.get("/api/response")  # it lapses
    listed = {row["system"]: row for row in page.get("/api/systems").json()["systems"]}
    (item,) = listed["alpha"]["expired"]
    assert item["action"] == "disable_account" and listed["beta"]["expired"] == []
    assert page.post("/api/dismiss", json={"system": "alpha"}).status_code == 400
    assert page.post("/api/dismiss", json={"system": "alpha", "id": "OP-NOTTHERE0000"}).status_code == 409
    assert page.post("/api/dismiss", json={"system": "gamma", "id": item["action_id"]}).status_code == 404
    assert page.post("/api/dismiss", json={"system": "alpha", "id": item["action_id"]}).status_code == 200
    listed = {row["system"]: row for row in page.get("/api/systems").json()["systems"]}
    assert listed["alpha"]["expired"] == []
    said = []
    terminal.status(said.append, connect=lambda record: {"alpha": agent_for(s)}.get(record.system))
    assert "expired unanswered" not in said[0]


def test_status_says_one_line_per_system(s, two, capsys):
    said = []
    agents = {"alpha": agent_for(s), "beta": None}
    assert terminal.status(said.append, connect=lambda record: agents.get(record.system)) == 0
    systems_said = [line for line in said if not line.startswith("  ")]
    assert systems_said[0].startswith("alpha  enabled  mode Bounded autonomy  0 waiting")
    assert systems_said[1] == "beta  not running  no dashboard"
    # FINAL-02: a running instance's model use today, against its daily budget; none for one that doesn't run
    alpha = said[:said.index(systems_said[1])]
    assert "  model today (UTC): 0 of 100 calls and 0 of 1,000,000 tokens" in alpha
    assert not any("model today" in line for line in said[said.index(systems_said[1]):])
    # USE-2: below each, what keeps it from acting and the one command that fixes it
    beta = said[said.index(systems_said[1]) + 1:]
    assert beta[0] == "  not watching: its instance isn't running on this computer. Fix: bounded-agent start beta"


def test_a_change_with_no_undo_is_approved_from_the_hub_only_with_the_acknowledgement(s, two, monkeypatch):
    """OPT-7 (D74): the hub lists why it can't be undone, refuses an approval without the tick, and sends it along."""
    page, the_hub, stand_in = two
    item = {**OVERVIEW["inbox"]["waiting"][0], "action": "purge_sessions", "no_undo": "The sign-ins are destroyed."}
    monkeypatch.setitem(OVERVIEW, "inbox", {"waiting": [item]})
    listed = {row["system"]: row for row in page.get("/api/systems").json()["systems"]}
    (waiting,) = listed["beta"]["waiting"]
    assert waiting["no_undo"] == "The sign-ins are destroyed."
    stand_in.calls.clear()
    refused = page.post("/api/answer", json={"system": "beta", "id": item["action_id"], "choice": "approve"})
    assert refused.status_code == 409 and "can't be undone" in refused.json()["error"]
    assert not [call for call in stand_in.calls if call[0] == "POST"]
    page.post("/api/answer", json={"system": "beta", "id": item["action_id"], "choice": "approve", "acknowledged": True})
    posted = [call for call in stand_in.calls if call[0] == "POST"]
    assert posted == [("POST", "/api/inbox/review", "hub",
                       b'{"action_id": "OP-0000000000BB", "choice": "approve", "acknowledged": true}')]
