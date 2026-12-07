"""Every action in both places (D71, DASH-6): the page's new controls (the watch, the system check, the history's
export, dismissing every expired request), the hub's (start and stop, the watch, log-in start, the check, detach, the
demo, the version) and the terminal's new views (incidents, evidence, audit, usage, suggestions, the map, a proposal's
comparison), each over the route its command uses."""

from __future__ import annotations

import json
import zlib
import base64

import pytest
from starlette.testclient import TestClient

from bounded_agent import hub, systems, terminal_views
from dashboard import tick
from product import paths
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for


def test_the_history_downloads_as_jsonl_with_or_without_its_captures(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    plain = s.browser.get("/api/history/export")
    assert plain.status_code == 200 and plain.headers["content-disposition"].startswith("attachment; filename=")
    lines = [json.loads(line) for line in plain.text.splitlines()]
    assert lines and lines[0]["decision_id"].startswith("DEC-") and "capture_zlib_base64" not in lines[0]
    kept = [json.loads(line) for line in s.browser.get("/api/history/export?captures=1").text.splitlines()]
    packed = [item for item in kept if "capture_zlib_base64" in item]
    assert packed and json.loads(zlib.decompress(base64.b64decode(packed[0]["capture_zlib_base64"])))
    assert s.browser.get("/api/history/export", headers={"X-Dashboard-Token": "wrong"}).status_code == 403


def test_the_system_check_is_read_only_and_names_no_secret(s):
    found = s.browser.get("/api/system-check").json()["checks"]
    assert found and all({"status", "name", "detail", "fix"} == set(item) for item in found)
    assert s.app.state.dashboard_token not in json.dumps(found)


def test_the_terminal_shows_what_the_page_shows(s):
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    agent, said = agent_for(s), []
    incident = s.browser.get("/api/incidents").json()["incidents"][0]["incident_id"]
    for view, args in ((terminal_views.incidents, ("signin",)), (terminal_views.incidents, ("signin", incident)),
                       (terminal_views.evidence, ("signin",)), (terminal_views.audit, ("signin",)),
                       (terminal_views.usage, ("signin",)), (terminal_views.suggestions, ("signin",)),
                       (terminal_views.map_show, ("signin",)), (terminal_views.details, ("signin",))):
        said.clear()
        assert view(*args, say=said.append, agent=agent) == 0, (view.__name__, said)
        assert said, view.__name__
    said.clear()
    terminal_views.incidents("signin", incident, say=said.append, agent=agent)
    assert said[0].startswith(incident) and any("steps:" in line for line in said)
    said.clear()
    terminal_views.evidence("signin", None, say=said.append, agent=agent)
    assert any("[S1]" in line for line in said)  # the flagged event, marked
    said.clear()
    terminal_views.details("signin", say=said.append, agent=agent)
    assert said[0].endswith("disable_account -> dana") and any("(proposed)" in line for line in said)
    said.clear()
    terminal_views.usage("signin", say=said.append, agent=agent)  # FINAL-02: today's use, as the page's Today card
    today = s.browser.get("/api/model-use").json()["today"]
    assert said[0] == (f"today (UTC): {today['calls']} of 100 calls and {today['tokens']:,} of 1,000,000 tokens")
    assert today["calls"] >= 1 and said[1].startswith("this analysis: ")


@pytest.fixture
def the_hub(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    record = systems.Attached(system="beta", kind="url", read_url="http://127.0.0.1:8790",
                              control_url="http://127.0.0.1:8790", port=8002)
    systems.save(record)
    calls = []

    def stand_in(method, path, headers, body):
        calls.append((method, path, body))
        if path.startswith("/api/overview"):
            return 200, {"paused": False, "watch": {"enabled": True}, "inbox": {"waiting": []}}
        return 200, {"status": "idle"}
    from bounded_agent import terminal
    agent = terminal.Agent(record, stand_in, "beta-api-token-0123456789", "hub")
    made = hub.Hub(8100, connect=lambda found: agent)
    with TestClient(hub.create_app(made), base_url="http://127.0.0.1:8100") as page:
        page.headers["X-Hub-Token"] = made.token
        yield page, calls, monkeypatch


def test_the_hub_does_what_the_terminal_does_for_one_system(the_hub):
    from bounded_agent import agents, autostart, demo, detach
    page, calls, monkeypatch = the_hub
    done = []
    monkeypatch.setattr(agents, "start", lambda record: done.append(("start", record.system)) or "started")
    monkeypatch.setattr(agents, "stop", lambda record: done.append(("stop", record.system)) or "stopped")
    monkeypatch.setattr(autostart, "set_for", lambda system, on, say: done.append(("autostart", system, on)) or 0)
    monkeypatch.setattr(detach, "detach", lambda system, asker, say: done.append(
        ("detach", system, asker.yes("remove", "?", default=False), asker.yes("export", "?", default=False))) or 0)
    monkeypatch.setattr(demo, "stop", lambda say: done.append(("demo", "stop")) or 0)
    monkeypatch.setattr(demo, "start", lambda say, asker=None: done.append(("demo", "start", asker.assume_yes)) or 0)
    for path, body in (("/api/lifecycle", {"system": "beta", "act": "start"}), ("/api/lifecycle", {"system": "beta", "act": "stop"}),
                       ("/api/autostart", {"system": "beta", "on": True}),
                       ("/api/detach", {"system": "beta", "keep_copy": False}),
                       ("/api/demo", {"act": "start"}), ("/api/demo", {"act": "stop"})):
        assert page.post(path, json=body).status_code == 200, (path, body)
    assert done == [("start", "beta"), ("stop", "beta"), ("autostart", "beta", True), ("detach", "beta", True, False),
                    ("demo", "start", True), ("demo", "stop")]
    assert page.post("/api/watch", json={"system": "beta", "enabled": False}).status_code == 200
    assert ("POST", "/api/watch", json.dumps({"enabled": False}).encode()) in [
        (method, path, body if isinstance(body, bytes) else json.dumps(body).encode()) for method, path, body in calls]
    assert page.post("/api/lifecycle", json={"system": "beta", "act": "explode"}).status_code == 400
    assert page.post("/api/lifecycle", json={"system": "nobody", "act": "start"}).status_code == 400
    listed = page.get("/api/systems").json()
    assert listed["version"][0].startswith("bounded-response-agent ") and listed["systems"][0]["watch"] is True


def test_attach_and_review_run_from_the_hub_with_the_persons_answers(the_hub):
    """DASH-7: the hub runs the terminal's own flows; a question the page hasn't answered comes back to it, and the
    compose command runs only with the person's yes (D26)."""
    from bounded_agent import attach, review
    page, _calls, monkeypatch = the_hub
    seen = []

    def fake_attach(text, asker, *, say=print, **options):
        name = asker.text("system", "The system's short name")
        say(f"Attaching {text} as {name}. To start it with Bounded Response's override: docker compose -p {name} up -d")
        if asker.yes("run_up", "Run it now?", default=False):
            seen.append(("up", name))
            return 0
        if asker.yes("started", "Has the project been started?", default=True):
            seen.append(("assumed", name))
        say(f"Run it, then: bounded-agent attach {name}")
        return 1
    monkeypatch.setattr(attach, "attach", fake_attach)
    first = page.post("/api/attach", json={"location": "shop", "answers": {}}).json()
    assert first["needs"] == {"key": "system", "question": "The system's short name"} and seen == []
    second = page.post("/api/attach", json={"location": "shop", "answers": {"system": "shop"}}).json()
    assert any("docker compose -p shop up -d" in line for line in second["lines"]) and seen == []  # shown, not run
    third = page.post("/api/attach", json={"location": "shop", "answers": {"system": "shop", "run_up": True}}).json()
    assert third["code"] == 0 and seen == [("up", "shop")]
    assert page.post("/api/attach", json={"location": "x" * 301, "answers": {}}).status_code == 400

    def fake_review(system, asker, say=print, **options):
        say(f"1. What it watches: {system}")
        if not asker.yes("act", f"Let Bounded Response act on {system}?", default=False):
            say("Nothing pinned.")
            return 1
        seen.append(("pinned", system, asker.yes("restart", "Restart?", default=True)))
        return 0
    monkeypatch.setattr(review, "review", fake_review)
    shown = page.post("/api/review", json={"system": "beta", "answers": {}}).json()
    assert shown["lines"][-1] == "Nothing pinned." and ("pinned", "beta", False) not in seen
    assert page.post("/api/review", json={"system": "beta", "answers": {"act": True}}).json()["code"] == 0
    assert seen[-1] == ("pinned", "beta", False)  # the restart, only with its own yes
