"""Disable, enable and what an instance leaves (Q21a, Q21b; decision D40), on the in-process sign-in app.

A paused agent scans, analyzes, maps and grants nothing, and what waited for a person expires with
the reason "paused"; the store keeps the setting, so it starts disabled after a restart. Resumed, the
watch goes on from its stored cursor and says how many events retention lost meanwhile. `GET
/api/controls` lists what the agent applied that is still in effect; `disable` offers the undo of
each lasting one, approved right there, and says how to undo one the person keeps.
"""

from __future__ import annotations

import time

import pytest
from starlette.testclient import TestClient

from bounded_agent import pausing, systems
from bounded_agent.ask import Asker
from product import paths
from product.agent_store import AgentStore
from dashboard import log, tick
from signin_dashboard import analyze, ATTACKER, connect
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for, RECORD, waiting_disable
from webapp import create_app, deps


def app_on(env, path, monkeypatch):
    """An instance over the sign-in app whose store is a file, so it outlives one server."""
    monkeypatch.setattr(deps, "open_store", lambda: AgentStore(path))
    app = create_app(watch_loop=False, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    return app


def test_a_paused_agent_does_nothing_stays_paused_after_a_restart_and_resumes_from_its_cursor(tmp_path, monkeypatch):
    async def no_model(*args, **kwargs):
        raise AssertionError("a paused agent calls no model")
    monkeypatch.setattr(deps, "run_live_investigation", no_model)
    env = connect(tmp_path)
    env.system.contract.retained_events = 4  # the app keeps only its four newest events
    path = tmp_path / "agent.sqlite3"
    app = app_on(env, path, monkeypatch)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        env.system.sign_in("alice", "alice-pass", "198.51.100.20")
        tick(browser, app)
        seen = app.state.watch.last_scan["sequence"]
        reply = browser.post("/api/agent/pause", json={"paused": True})
        assert reply.status_code == 200 and reply.json()["paused"] is True
        env.system.failures(ATTACKER, 6)
        tick(browser, app)
        tick(browser, app)
        watch = app.state.watch
        assert watch.last_scan["sequence"] == seen and watch.pending == [] and watch.status == "paused"
        assert browser.post("/api/analysis/start").status_code == 409
        assert browser.post("/api/map/start", json={"map": True}).status_code == 409
        assert browser.post("/api/watch", json={"enabled": True}).status_code == 409
        assert app.state.grants.writes_allowed() is False  # every grant refused, at issue and at consume
        assert browser.get("/api/overview").json()["paused"] is True
        assert browser.post("/api/agent/pause", json={"paused": "yes"}).status_code == 400
    assert pausing.paused.__name__  # the command reads the same setting (below)
    app = app_on(env, path, monkeypatch)  # restarted
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        tick(browser, app)
        assert app.state.watch.last_scan is None and browser.get("/api/overview").json()["paused"] is True
        assert any("started disabled" in line for line in log(browser, "agent"))
        assert browser.post("/api/agent/pause", json={"paused": False}).json()["paused"] is False
        tick(browser, app)
        assert any("2 event(s) left the system's retained log while the instance was disabled, unread" in line
                   for line in log(browser, "info")), log(browser)
        assert app.state.watch.last_scan["sequence"] == seen + 6  # read from where it left off
        # The four the app still held are read; four aren't enough for the repeat rule, so they are noted.
        assert sum("was refused" in line for line in log(browser)) == 4


def test_pausing_expires_what_waits_with_the_reason(s):
    action_id = waiting_disable(s)
    assert s.browser.post("/api/agent/pause", json={"paused": True}).status_code == 200
    record = next(item for item in s.app.state.store.requests() if item["action_id"] == action_id)
    assert record["state"] == "expired" and record["reason"] == "paused"
    assert s.browser.get("/api/response").json()["status"] == "stale_evidence"
    assert any(line.startswith("disabled: nothing is scanned") for line in log(s.browser, "agent"))


@pytest.fixture
def attached_signin(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    systems.save(RECORD)
    return RECORD


def applied_both(s) -> str:
    """An automatic rate limit (temporary), then an account disabled by the person's approval (lasting)."""
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    assert s.system.limits == {ATTACKER: 3}
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures("198.51.100.8", 6)  # another client: the repeat rule flags each one once per window
    analyze(s)
    action_id = s.browser.get("/api/response").json()["proposal"]["action_id"]
    from bounded_agent import terminal
    said = []
    assert terminal.approve(action_id, Asker({}, interactive=False, assume_yes=True), said.append,
                            found=[agent_for(s)], sleep=lambda seconds: time.sleep(0.05)) == 0, said
    tick(s.browser, s.app)  # the watch sees the control in effect
    return action_id


def test_the_controls_left_in_effect_and_disable_undoing_the_lasting_one(s, attached_signin):
    action_id = applied_both(s)
    controls = {item["action"]: item for item in s.browser.get("/api/controls").json()["controls"]}
    assert controls["rate_limit_logins"]["temporary"] is True and controls["rate_limit_logins"]["expires_at"]
    assert controls["disable_account"] == {**controls["disable_account"], "action_id": action_id, "target": "dana",
                                           "temporary": False}
    said, replies = [], iter(["y", "y"])
    asker = Asker(interactive=True, read=lambda question: next(replies), write=said.append)
    assert pausing.disable("signin", asker, said.append, agent=agent_for(s), sleep=lambda seconds: time.sleep(0.05)) == 0
    text = "\n".join(said)
    assert "limit one client's sign-in attempts on 198.51.100.7 (ends by itself at" in text
    assert "disable one account on dana (lasts until it is undone)" in text
    assert "Undone and verified" in text and s.system.disabled == set(), text
    assert "Disabled signin" in text and s.browser.get("/api/overview").json()["paused"] is True
    said = []
    assert pausing.enable("signin", said.append, agent=agent_for(s), wait=0) == 0
    assert said[0].startswith("Enabled signin")


def test_a_declined_undo_stays_and_says_how_to_undo_it_later(s, attached_signin):
    action_id = applied_both(s)
    said = []
    asker = Asker({f"undo.{action_id}": False}, interactive=False)
    assert pausing.disable("signin", asker, said.append, agent=agent_for(s)) == 0
    assert s.system.disabled == {"dana"}
    assert any(f"Undo it later: bounded-agent enable signin, then bounded-agent undo {action_id}" in line for line in said)


def test_disable_and_enable_with_the_agent_stopped_write_its_store(attached_signin, monkeypatch, tmp_path):
    from bounded_agent import agents, terminal
    monkeypatch.setattr(agents, "runtime", lambda system: tmp_path / "runtime" / system)
    monkeypatch.setattr(terminal, "connect", lambda record, **options: None)
    said = []
    assert pausing.disable("signin", Asker(interactive=False), said.append) == 0
    assert "it starts disabled" in said[0] and pausing.paused(RECORD) is True
    assert pausing.enable("signin", said.append) == 0 and pausing.paused(RECORD) is False


def test_disable_offers_the_undo_the_agent_already_proposed(s, attached_signin):
    """Found live (revision 12): the watch had proposed the disabled account's undo after its quiet
    period, so disable's own request was refused; it now offers the undo already waiting."""
    action_id = applied_both(s)
    dashboard = s.app.state.dashboard
    key = next(item["key"] for item in s.browser.get("/api/rollback").json()["candidates"]
               if item.get("action_id") == action_id)
    status, error = s.browser.portal.call(dashboard.propose_rollback, "agent", key)
    assert error is None and s.browser.get("/api/rollback").json()["status"] == "proposed"
    said, replies = [], iter(["y", "y"])
    asker = Asker(interactive=True, read=lambda question: next(replies), write=said.append)
    assert pausing.disable("signin", asker, said.append, agent=agent_for(s), sleep=lambda seconds: time.sleep(0.05)) == 0
    assert "Undone and verified" in "\n".join(said) and s.system.disabled == set()


def test_what_happened_while_paused_is_read_even_right_after_an_undo(s, attached_signin):
    """Found live (revision 12): an undo that ended just before the pause left the watch's skip of
    the Execution agent's own events for the first scan after the resume, which then skipped the failed
    sign-ins made while the instance was disabled. Events after the pause are now always read."""
    s.app.state.watch.clock = lambda: s.system.now  # the app's and Bounded Response's clocks agree, as on one computer
    applied_both(s)
    said, replies = [], iter(["y", "y"])
    asker = Asker(interactive=True, read=lambda question: next(replies), write=said.append)
    assert pausing.disable("signin", asker, said.append, agent=agent_for(s), sleep=lambda seconds: time.sleep(0.05)) == 0
    assert "Undone and verified" in "\n".join(said) and s.system.disabled == set()
    s.system.tick(61)
    s.system.failures("198.51.100.40", 6)  # while Bounded Response is paused
    assert s.browser.post("/api/agent/pause", json={"paused": False}).status_code == 200
    tick(s.browser, s.app)
    lines = log(s.browser)
    # FIX-2: the undo named its own events, so only those are left out and everything since is read.
    assert any("control and probe event(s) are left out" in line and "other event(s) since are read" in line
               for line in lines), lines[-6:]
    assert any(line.startswith("flagged: 5 failed sign-ins from 198.51.100.40") for line in lines)


def test_reading_whether_an_agent_is_paused_leaves_its_store_free(attached_signin, monkeypatch, tmp_path):
    """Found live (revision 12): the hub, reading whether each instance was paused, kept every store open,
    so `detach` couldn't remove a detached system's runtime folder on Windows."""
    import shutil

    from bounded_agent import agents
    monkeypatch.setattr(agents, "runtime", lambda system: tmp_path / "runtime" / system)
    assert pausing.store_paused(RECORD, True) and pausing.paused(RECORD) is True
    shutil.rmtree(tmp_path / "runtime" / "signin")  # nothing holds the store open
    assert not (tmp_path / "runtime" / "signin").exists()
