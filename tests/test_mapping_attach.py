"""The Mapper at attach (Q24, decision D41), over the in-process sign-in app with a fake Mapper reply.

Attaching counts as the person asking for the system's map: with a model set up, attach asks the
running agent to map; with none, the agent's store remembers, and the agent maps the system at its
first start with a model, once. A scan never maps. The review shows the Mapper's draft and pins it
with the manifest; when a mapping is still running, it waits up to 60 seconds, then pins the rest
and leaves the map for a second review, which shows only the map and signs the entry again.
"""

from __future__ import annotations

import json

from starlette.testclient import TestClient

from bounded_agent import attach, review, systems, terminal
from bounded_agent.ask import Asker
from fakes import FakeModel, final, settings
from integrations.contract import local_lock
from integrations.contract.manifest import load
from product import mapper, paths
from product.agent_store import AgentStore
from product.investigation import RunBudget
from test_attach import home  # noqa: F401 - the fixture
from test_dashboard_watch import tick
from test_gate import ATTACKER, connect
from test_review import NOW, drafted_signin
from webapp import create_app, deps
from webapp.mapping import MAP_SETTING


def naming_for(graph):
    flows = [edge["id"] for edge in graph["edges"] if edge["kind"] == "flow" and not edge["suspicious"]]
    return {"functions": [{"function": "sign-in", "label": "Signing in", "criticality": "mission", "nodes": [],
                           "flows": flows, "reason": "People sign in to the demo app."}],
            "routine_flows": flows, "unsure": [], "summary": "People sign in."}


def fake_mapper(calls):
    async def run(client, progress=None, budget=None):
        calls.append("mapper")
        graph = mapper.maps.get(client.map_id)["graph"]
        return await mapper.MapperRunner(FakeModel(final(naming_for(graph))), client, settings(), progress,
                                         budget or RunBudget(mapper.MAPPER_CALLS, mapper.MAPPER_TOKENS)).run()
    return run


class Recorder:
    """A running agent that records what attach asks of it."""

    def __init__(self, status=202):
        self.calls, self.status = [], status

    def call(self, method, path, body=None):
        self.calls.append((method, path, body))
        return self.status, {"status": "running"}


def test_attach_asks_for_one_map_with_a_model_and_leaves_it_wanted_without(home):
    record = systems.Attached(system="signin", kind="url", read_url="http://127.0.0.1:8780",
                              control_url="http://127.0.0.1:8780", port=8001)
    systems.save(record)
    agent, said = Recorder(), []
    assert attach.map_step(record, said.append, connect=lambda record: agent, model=lambda: True) == "started"
    assert agent.calls == [("POST", "/api/map/start", {"map": True})] and "The Mapper maps signin now" in said[-1]
    agent.calls.clear()
    assert attach.map_step(record, said.append, connect=lambda record: agent, model=lambda: False) == "wanted"
    assert agent.calls == [] and "the first time its agent starts with one" in said[-1]
    store = AgentStore(home / "runtime" / "signin" / "agent.sqlite3")
    assert store.get_setting(MAP_SETTING) == "wanted"
    store.close()
    (record.folder / "map.json").write_text("{}", encoding="utf-8")
    assert attach.map_step(record, said.append, connect=lambda record: agent, model=lambda: True) == "has_map"
    assert agent.calls == []


def app_for(env, path, monkeypatch, *, model: bool):
    monkeypatch.setattr(deps, "open_store", lambda: AgentStore(path))
    monkeypatch.setattr(deps, "model_configured", lambda: model)
    app = create_app(watch_loop=False, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    return app


def test_the_agent_maps_once_at_its_first_start_with_a_model_and_never_on_a_scan(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    calls = []
    monkeypatch.setattr(deps, "run_live_mapper", fake_mapper(calls))
    env = connect(tmp_path)
    path = tmp_path / "agent.sqlite3"
    store = AgentStore(path)
    store.set_setting(MAP_SETTING, "wanted")  # attach left it: no model then
    store.close()
    app = app_for(env, path, monkeypatch, model=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        env.system.sign_in("alice", "alice-pass", "198.51.100.20")  # ordinary sign-ins: the flows to name
        env.system.sign_in("bob", "bob-pass", "198.51.100.21")
        env.system.failures(ATTACKER, 3)
        for _ in range(3):
            tick(browser, app)
        assert calls == [] and app.state.store.get_setting(MAP_SETTING) == "wanted"  # no model; never on a scan
    app = app_for(env, path, monkeypatch, model=True)  # a model was set up; the agent restarts
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        browser.portal.call(lambda: app.state.mapper_task)
        assert calls == ["mapper"] and app.state.store.get_setting(MAP_SETTING) == "ran"
        draft = json.loads((tmp_path / "conf" / "drafts" / "signin" / "map.json").read_text(encoding="utf-8"))
        assert draft["draft"] is True and draft["system"] == "signin"
        tick(browser, app)
    app = app_for(env, path, monkeypatch, model=True)  # once only
    with TestClient(app, base_url="http://127.0.0.1:8000"):
        assert calls == ["mapper"] and getattr(app.state, "mapper_task", None) is None


def write_draft(tmp_path):
    """The Mapper's draft of the sign-in app, as the agent writes it: from the run's own flow graph."""
    import asyncio

    from product import flowgraph, flowmap

    env = connect(tmp_path / "graph")
    env.system.sign_in("alice", "alice-pass", "198.51.100.20")
    env.system.failures(ATTACKER, 2)
    graph = flowgraph.from_capture(env.connector, asyncio.run(env.connector.capture(10)))
    naming = {**naming_for(graph), "unsure": [{"note": "whether the health checker's sign-ins are routine",
                                               "ids": [graph["edges"][0]["id"]]}]}
    draft = flowmap.draft(graph, naming, system="signin", title="Demo sign-in app")
    flowmap.write_draft(paths.config_dir() / "drafts" / "signin", draft)


class Mapping:
    """The agent's /api/map, still mapping."""

    def get(self, path):
        assert path == "/api/map"
        return {"mapper": {"running": True}}


def test_the_review_shows_the_map_and_pins_it_with_the_manifest(home, tmp_path):
    record = drafted_signin(home)
    write_draft(tmp_path)
    said = []
    asker = Asker({"act": True, "reviewer": "Ana", "restart": False}, interactive=False)
    assert review.review("signin", asker, said.append, now=NOW, agent=_Stopped(), mapper=_Idle()) == 0
    text = "\n".join(said)
    assert "Signing in (mission): depends on 198.51.100.20, web; 1 flow(s)" in text
    assert "The Mapper wasn't sure: whether the health checker's sign-ins are routine" in text
    entry = local_lock.entries(paths.config_dir())[0]["signin"]
    pinned = json.loads((record.folder / "map.json").read_text(encoding="utf-8"))
    assert "map" in entry and "draft" not in pinned and pinned["reviewed_on"]
    assert load("signin", local=True).pinned


def test_the_review_waits_60_seconds_then_pins_the_rest_and_the_map_alone_later(home, tmp_path):
    record = drafted_signin(home)
    now = [0.0]
    said = []
    asker = Asker({"act": True, "reviewer": "Ana", "restart": False}, interactive=False)
    assert review.review("signin", asker, said.append, now=NOW, agent=_Stopped(), mapper=Mapping(),
                         sleep=lambda seconds: now.__setitem__(0, now[0] + seconds), clock=lambda: now[0]) == 0
    text = "\n".join(said)
    assert "waiting up to 60 seconds" in text and "The Mapper's map isn't ready yet: the rest is pinned now" in text
    assert now[0] >= 60 and "map" not in local_lock.entries(paths.config_dir())[0]["signin"]
    write_draft(tmp_path)  # the mapping finished
    said = []
    assert review.review("signin", Asker({"act": True, "reviewer": "Ana"}, interactive=False), said.append, now=NOW,
                         agent=_Stopped(), mapper=_Idle()) == 0
    text = "\n".join(said)
    assert "Signing in (mission)" in text and "Pinned signin's map in the local lock with its manifest" in text
    assert "Never acted on" not in text  # only the map was shown
    assert "map" in local_lock.entries(paths.config_dir())[0]["signin"] and load("signin", local=True).pinned


class _Idle:
    def get(self, path):
        return {"mapper": {"running": False}}


class _Stopped:
    """The system's agent, not running: the review leaves it so."""

    def status(self, record):
        from bounded_agent import agents
        return agents.Status(False, None, "stopped")
