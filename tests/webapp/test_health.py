"""Watch the watcher (FINAL-04): an instance's own health, and what it says when it stops working, on the in-process
sign-in app. `/api/health` answers the terminal and the hub with the local API token only; a stalled watch, a store
that can't be written and a spent day's budget are each notified once (FINAL-03), and again only after they cleared."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from bounded_agent import terminal
from integrations.contract import tools as contract_tools
from product.notify import Notifier, NotifySettings
from product.runtime_store import RuntimeJournal
from signin_dashboard import connect, scripted
from terminal_agent import agent_for
from webapp import create_app, deps


@pytest.fixture
def h(tmp_path, monkeypatch):
    sent: list = []

    def notifier(settings, system, link):
        return Notifier(NotifySettings(desktop=True, batch_seconds=5), system, link,
                        send=lambda channel, notes, more: sent.append(list(notes)))
    monkeypatch.setattr(deps, "notifier", notifier)
    env = connect(tmp_path)
    calls, choice = scripted(env, RuntimeJournal(tmp_path / "journal"), monkeypatch)
    app = create_app(watch_loop=False, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    contract_tools.captures._captures.clear()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield SimpleNamespace(browser=browser, app=app, dashboard=app.state.dashboard, sent=sent)
    contract_tools.captures._captures.clear()


def told(h) -> list[str]:
    h.dashboard.notifier.flush(force=True)
    return [item.kind for notes in h.sent for item in notes]


def test_health_answers_the_local_api_token_only_and_names_no_secret(h):
    assert h.browser.get("/api/health").status_code == 403  # the page's token doesn't open it
    assert h.browser.get("/api/health", headers={"X-Dashboard-Token": "wrong"}).status_code == 403
    local = {"X-Dashboard-Token": h.app.state.api_token, "X-Bounded-Source": "terminal"}
    assert h.browser.get("/api/health", headers={**local, "Host": "evil.example:8000"}).status_code == 403
    assert h.browser.get("/api/health", headers={**local, "X-Bounded-Source": "dashboard"}).status_code == 403
    reply = h.browser.get("/api/health", headers=local)
    assert reply.status_code == 200 and reply.headers["cache-control"] == "no-store"
    health = reply.json()
    assert health["system"] == "signin" and health["version"] and health["state"] == "watching"
    assert health["store"] == {"available": True, "problem": None} and health["problems"] == []
    assert set(health) >= {"started_at", "uptime_seconds", "watch", "analysis", "budget", "journals", "records",
                           "notify"}
    assert health["notify"] == {"on": True, "queued": 0, "failing": []}
    text = reply.text
    assert h.app.state.api_token not in text and h.app.state.dashboard_token not in text


def test_a_stalled_watch_is_said_once_and_again_only_after_it_scanned(h):
    dashboard, watch = h.dashboard, h.dashboard.watch
    dashboard.watch_loop = True  # as `serve` runs it
    now = time.monotonic()
    watch.ticked_at = now - 5
    assert dashboard.check_health(now) == [] and told(h) == []
    watch.ticked_at = now - 3600  # an hour without a scan
    assert dashboard.check_health(now) == ["watch_stalled"]
    assert dashboard.check_health(now + 30) == ["watch_stalled"]  # still stalled: said once
    assert told(h) == ["watch_stalled"]
    (problem,) = dashboard.health_view()["problems"]
    assert problem["kind"] == "watch_stalled" and "hasn't scanned" in problem["words"]
    watch.ticked_at = now  # it scanned again
    assert dashboard.check_health(now) == []
    watch.ticked_at = now - 3600
    assert dashboard.check_health(now) == ["watch_stalled"] and told(h) == ["watch_stalled", "watch_stalled"]
    # A disabled instance doesn't scan on purpose; neither does one whose watch loop isn't running.
    h.sent.clear()
    dashboard.paused = True
    assert dashboard.check_health(now) == []
    dashboard.paused, dashboard.watch_loop = False, False
    assert dashboard.check_health(now) == [] and told(h) == []


def test_a_store_that_cant_be_written_and_a_spent_day_are_said(h, monkeypatch):
    dashboard = h.dashboard
    monkeypatch.setattr(dashboard.store, "status", lambda: {"available": False, "problem": "disk full", "path": "x"})
    monkeypatch.setattr(dashboard.watch.day_budget, "spent", lambda: True)
    assert dashboard.check_health() == ["budget_spent", "store_unwritable"]
    assert sorted(told(h)) == ["budget_spent", "store_unwritable"]
    view = dashboard.health_view()
    assert view["store"] == {"available": False, "problem": "disk full"}  # never its path
    words = " ".join(item["words"] for item in view["problems"])
    assert "can't be written" in words and "00:00 UTC" in words


def test_status_prints_the_health_line_through_the_local_api_token(h):
    agent = agent_for(h)
    row = {"system": "signin", "health": agent.get("/api/health"), "unclean": False}
    (line,) = terminal.health_lines(row)
    assert line.startswith("health: version ") and "no analysis yet" in line and "store ok" in line
    h.dashboard.watch_loop, h.dashboard.watch.ticked_at = True, time.monotonic() - 3600
    lines = terminal.health_lines({"system": "signin", "health": agent.get("/api/health")})
    assert lines[1].startswith("problem: The watch hasn't scanned for ")
    assert terminal.health_lines({"system": "signin", "health": {"paused": True}}) == []  # an older instance
    assert terminal.health_lines({"system": "signin", "unclean": True}) == [
        "its last run ended without a clean stop: start it again (bounded-agent start signin)"]
