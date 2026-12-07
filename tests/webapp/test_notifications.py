"""An instance's notifications (FINAL-03, D60), on the in-process sign-in app with scripted models: a request that
waits, an automatic action, a failed verification, an escalation, the instance disabled and stopped, and a broken chain
are said, each in Bounded Response's own words with no target or evidence; `/api/notify` and `notify test` show and
try the channels. A notification answers nothing."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from bounded_agent import terminal
from integrations.contract import tools as contract_tools
from product.notify import Notifier, NotifySettings
from product.runtime_store import RuntimeJournal
from dashboard import tick
from signin_dashboard import ATTACKER, analyze, connect, scripted
from terminal_agent import agent_for, waiting_disable
from webapp import create_app, deps


@pytest.fixture
def n(tmp_path, monkeypatch):
    sent: list[tuple[str, list, int]] = []
    built: list[Notifier] = []

    def notifier(settings, system, link):
        made = Notifier(NotifySettings(desktop=True, batch_seconds=5), system, link,
                        send=lambda channel, notes, more: sent.append((channel, list(notes), more)))
        built.append(made)
        return made
    monkeypatch.setattr(deps, "notifier", notifier)
    env = connect(tmp_path)
    journal = RuntimeJournal(tmp_path / "journal")
    calls, choice = scripted(env, journal, monkeypatch)
    app = create_app(watch_loop=False, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    contract_tools.captures._captures.clear()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield SimpleNamespace(browser=browser, app=app, system=env.system, calls=calls, choice=choice, env=env,
                              sent=sent, notifier=built[0], journal=journal, tmp_path=tmp_path)
    contract_tools.captures._captures.clear()


def said(n) -> list[dict]:
    """What the channels were told so far."""
    n.notifier.flush(force=True)
    return [item.view() for _channel, notes, _more in n.sent for item in notes]


def test_a_waiting_request_is_said_once_with_no_target_and_disabling_and_stopping_are_said(n):
    action_id = waiting_disable(n)
    told = said(n)
    waiting = [item for item in told if item["kind"] == "request_waiting"]
    assert len(waiting) == 1 and action_id in waiting[0]["words"] and "waits for a person's approval" in waiting[0]["words"]
    assert waiting[0]["incident_id"].startswith("INC-")
    text = json.dumps(told)
    assert "dana" not in text and ATTACKER not in text  # no target, no event's field
    tick(n.browser, n.app)  # the request still waits: it isn't said again
    assert [item["kind"] for item in said(n)].count("request_waiting") == 1
    assert n.notifier.link == "http://127.0.0.1:8000/"
    assert n.browser.post("/api/agent/pause", json={"paused": True}).status_code == 200
    assert said(n)[-1]["kind"] == "disabled"
    n.browser.__exit__(None, None, None)  # the server stops: its last words
    assert said(n)[-1]["kind"] == "stopped"


def test_an_automatic_action_is_said_with_its_outcome(n):
    tick(n.browser, n.app)
    n.choice.update(action="rate_limit_logins", target=ATTACKER, duration_seconds=300)
    n.system.failures(ATTACKER, 6)
    analyze(n)
    automatic = [item for item in said(n) if item["kind"] == "automatic_action"]
    assert len(automatic) == 1 and "ran automatically" in automatic[0]["words"]
    assert "verified" in automatic[0]["words"] and ATTACKER not in json.dumps(automatic)


def test_a_failed_verification_and_an_escalation_are_said(n):
    proposal = {"action": "rate_limit_logins", "action_id": "OP-ABC123", "incident_id": "INC-1A2B", "target": ATTACKER}
    n.app.state.dashboard.notify_execution(proposal, "rolled_back", False)
    n.app.state.dashboard.notify_restore("undo", {"rollback_id": "RBK-AB12", "reverses": "rate_limit_logins"}, "failed")
    n.app.state.dashboard.notify_restore("undo", {"rollback_id": "RBK-CD34"}, "restored")  # nothing to say
    told = said(n)
    assert [item["kind"] for item in told] == ["verification_failed", "verification_failed"]
    assert "OP-ABC123" in told[0]["words"] and "RBK-AB12" in told[1]["words"] and ATTACKER not in json.dumps(told)
    n.app.state.dashboard.take_observe({"action": "escalate", "proposal_id": "DEC-1", "event_ids": [],
                                        "rationale": {"why_this_option": f"{ATTACKER} looks like a person"}})
    escalated = said(n)[-1]
    assert escalated["kind"] == "escalated" and ATTACKER not in escalated["words"]  # never the model's words


def test_a_broken_chain_is_said_by_the_watch_with_no_dashboard_open(n, monkeypatch):
    dashboard = n.app.state.dashboard
    monkeypatch.setattr(type(dashboard), "records_view",
                        lambda self: {"broken": ["audit (line 3)"], "verdicts": {}})
    dashboard.check_records(now=1000.0)
    dashboard.check_records(now=1100.0)  # within five minutes: not checked again
    dashboard.check_records(now=1400.0)  # checked, the same break: said once
    told = [item for item in said(n) if item["kind"] == "chain_broken"]
    assert len(told) == 1 and "audit" in told[0]["words"] and "bounded-agent check" in told[0]["words"]


def test_the_route_and_the_terminal_show_the_channels_and_send_a_test(n):
    view = n.browser.get("/api/notify").json()
    assert view["on"] is True and view["channels"][0]["channel"] == "desktop"
    assert n.browser.get("/api/overview").json()["notify"]["channels"][0]["to"] == "this computer"
    assert n.browser.post("/api/notify/test", json={"channel": "all"}).status_code == 400
    reply = n.browser.post("/api/notify/test", json={})
    assert reply.status_code == 200 and reply.json()["sent"] == ["desktop"]
    assert n.sent[-1][1][0].kind == "test"
    lines: list[str] = []
    assert terminal.notify("signin", False, lines.append, agent=agent_for(n)) == 0
    assert "desktop: to this computer; 1 sent, 0 failed" in "\n".join(lines)
    assert terminal.notify("signin", True, lines.append, agent=agent_for(n)) == 0
    assert lines[-1] == "signin: Sent through desktop."
    del n.browser.headers["X-Dashboard-Token"]
    assert n.browser.post("/api/notify/test", json={}).status_code == 403


def test_with_no_channel_the_test_is_refused_and_says_where_to_set_one_up(tmp_path, monkeypatch):
    env = connect(tmp_path)
    app = create_app(watch_loop=False, connector=env.connector)  # the private folder holds no [notify] table
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        reply = browser.post("/api/notify/test", json={})
        assert reply.status_code == 409 and "[notify]" in reply.json()["error"]
        assert browser.get("/api/notify").json()["on"] is False
