"""Decide once the Response agent is done (D69, DASH-3), on a real dashboard over the in-process sign-in app.

While the Response agent decides an incident (its rounds, a correction or a re-think, trusted code's answer, the
gate), none of that incident's requests can be answered, from any place: the routes refuse with `deciding`, the
views say so, and the request's lifetime doesn't run meanwhile. Once it is done they can be answered again."""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime

from bounded_agent import hub, terminal
from dashboard import tick
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for
from webapp import deps


def propose_a_disable(s):
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    return s.browser.get("/api/response").json()["proposal"]


def slow_response(s, monkeypatch):
    """The Response agent's model call runs until the gate opens."""
    gate, original = threading.Event(), deps.run_live_response

    async def slow(*args):
        while not gate.is_set():
            await asyncio.sleep(0.05)
        return await original(*args)
    monkeypatch.setattr(deps, "run_live_response", slow)
    return gate


def deciding_now(s):
    for _ in range(100):
        if s.app.state.dashboard.deciding:
            return True
        time.sleep(0.05)
    return False


def test_a_request_cant_be_answered_while_its_incident_is_being_decided(s, monkeypatch):
    made = propose_a_disable(s)
    incident = made["incident_id"]
    assert incident and s.browser.get("/api/incidents").json()["open"] == incident
    gate = slow_response(s, monkeypatch)
    s.choice.update(action="rate_limit_logins", target="198.51.100.66")
    s.system.failures("198.51.100.66", 65, user="erin")  # another client in the same incident: a new analysis of it
    for _ in range(2):
        s.browser.get("/api/watch")
        s.browser.portal.call(s.app.state.watch.tick)
    task = s.app.state.analysis_task
    assert deciding_now(s)
    waiting = s.browser.get("/api/inbox").json()["waiting"]
    assert [item["deciding"] for item in waiting] == ["the Response agent"]  # greyed out, with why
    before = waiting[0]["expires_at"]
    for choice in ("approve", "reject"):
        reply = s.browser.post("/api/inbox/review", json={"action_id": made["action_id"], "choice": choice})
        assert reply.status_code == 409 and reply.json()["deciding"] == "the Response agent", reply.text
    # DASH-11: the terminal and the hub don't offer it until it can be answered, and say that it will show
    rows = terminal.waiting("signin", s.browser.get("/api/response").json(), s.browser.get("/api/inbox").json(), {})
    assert made["action_id"] in [row["id"] for row in rows]
    assert made["action_id"] not in [row["id"] for row in terminal.answerable(rows)]
    said = []
    assert terminal.requests(None, said.append, found=[agent_for(s)]) == 0
    assert any("once the Response agent is done deciding" in line for line in said), said
    assert not any(made["action_id"] in line for line in said)
    row = hub.describe(agent_for(s).record, agent_for(s))
    assert made["action_id"] not in [item["id"] for item in row["waiting"]] and row["deciding"] == 1
    time.sleep(0.3)
    gate.set()
    s.browser.portal.call(lambda: task)
    running = getattr(s.app.state, "executor_task", None)  # the rate limit it applied automatically
    if running is not None and not running.done():
        s.browser.portal.call(lambda: running)
    assert not s.app.state.dashboard.deciding
    after = next(item for item in s.browser.get("/api/inbox").json()["waiting"] if item["action_id"] == made["action_id"])
    assert after["deciding"] is None
    assert datetime.fromisoformat(after["expires_at"]) > datetime.fromisoformat(before)  # its lifetime didn't run
    reply = s.browser.post("/api/inbox/review", json={"action_id": made["action_id"], "choice": "approve"})
    assert reply.status_code == 200, reply.text  # once it is done, it can be answered
