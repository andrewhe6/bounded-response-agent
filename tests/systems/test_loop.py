"""The whole loop (Q28, decision D41), on the sign-in app served on loopback, with fake model replies.

Attach watches the app at once and drafts its manifest; Bounded Response's first start with a model maps
it; one confirmation pins the manifest and the map, and gives Bounded Response its tokens. Then repeated
failed sign-ins are flagged by Detection, analyzed by Investigation, answered by Response with a rate
limit the gate lets run on its own, applied and verified by the Execution agent, and followed up as
contained once the system has settled; Bounded Response is back to watching. Nothing reaches a model, a
real project or the developer's private folder.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from starlette.testclient import TestClient

from bounded_agent import agents, attach, review, systems
from bounded_agent.ask import Asker
from fakes import FakeModel, final, final_report, proposal, settings
from integrations.contract import manifest as manifests
from integrations.contract.connector import ContractConnector
from integrations.contract.settings import ContractSettings
from product import investigation
from product.agent_store import AgentStore
from product.investigation import InvestigationRunner
from product.response import ResponseRunner
from attach_docker import FakeDocker, port, Visible
from attach_docker import home, signin_listener  # noqa: F401 - a fixture
from dashboard import log, tick
from mapper_run import fake_mapper
from webapp import create_app, deps

ATTACKER = "198.51.100.7"


def fake_investigation(seen):
    async def run(client, run_id, minutes, progress):
        follow = investigation.FOLLOW_UP.get()
        seen.append("follow-up" if follow else "investigation")
        events = client.evidence.data["events"]
        report = {"event_ids": [events[-1]["event_id"]], "reference_ids": ["BASE-SIGNIN"],
                  "risk_level": "needs_review", "response_review": True,
                  "assessment": "Repeated refused sign-ins from one client."}
        if follow is not None:
            report["follow_up"] = {"finding": "contained", "units": [follow["target"]],
                                   "evidence_ids": [events[-1]["event_id"]],
                                   "summary": "The client's attempts stopped once it was limited."}
        return await InvestigationRunner(FakeModel(final_report(**report)), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(run_id=run_id, minutes=minutes)
    return run


def fake_response(seen):
    async def run(client, report, digest, progress):
        seen.append("response")
        cited = [event["event_id"] for event in client.evidence.data["events"][-6:]]
        chosen = proposal(action="rate_limit_logins", target=ATTACKER, event_ids=cited,
                          reference_ids=["BASE-SIGNIN", "POL-SIGNIN-RESPONSE"])
        chosen["parameters"], chosen["duration_seconds"] = [], None  # the option's usual values
        chosen["other_options"] = [{"action": other, "would_stop": "Synthetic", "why_not": f"Synthetic impact of {other}"}
                                  for other in client.profile.actions if other != "rate_limit_logins"]
        return await ResponseRunner(FakeModel(final(chosen)), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(report=report, evidence_digest=digest)
    return run


class Running:
    """The system's background agent, as attach and the review start and stop it."""

    def __init__(self):
        self.calls = []

    def status(self, record):
        return agents.Status(True, 8001, "running")

    def stop(self, record):
        self.calls.append("stop")
        return agents.Status(False, 8001, "stopped")

    def start(self, record, port=None):
        self.calls.append("start")
        return agents.Status(True, 8001, "running")


def agent_app(home, live, monkeypatch, *, tokens: bool):
    folder = home / "conf" / "systems" / "signin"
    connector = ContractConnector(ContractSettings(
        "signin", f"http://127.0.0.1:{live}", f"http://127.0.0.1:{live}",
        folder / "secrets" / "read.token" if tokens else None, folder / "secrets" / "control.token" if tokens else None,
        manifest="local"))
    monkeypatch.setattr(deps, "open_store", lambda: AgentStore(home / "runtime" / "signin" / "agent.sqlite3"))
    app = create_app(watch_loop=False, connector=connector)
    app.state.watch.reader = connector.reader()
    return app


def settle(browser, app):
    for name in ("mapper_task", "analysis_task", "executor_task"):
        task = getattr(app.state, name, None)
        if task is not None and not task.done():
            browser.portal.call(lambda: task)


def test_the_loop_from_attach_to_a_contained_follow_up(home, signin_listener, monkeypatch):
    app_system, live = signin_listener
    monkeypatch.setattr(manifests, "MANIFESTS", home / "no-manifests")  # this build ships none for it
    calls, seen = [], []
    monkeypatch.setattr(deps, "run_live_mapper", fake_mapper(calls))
    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation(seen))
    monkeypatch.setattr(deps, "run_live_response", fake_response(seen))
    monkeypatch.setattr(deps, "load_settings", settings)

    # 1. Attach: watched at once, its manifest drafted; no model yet, so the map waits for one.
    docker, said = FakeDocker(home / "project", {"signin": [port(live)]}, name="signin-demo"), []
    assert attach.attach("signin-demo", Asker({"system_data": "synthetic"}, interactive=False, assume_yes=True),
                         say=said.append, runner=docker,
                         start=lambda record, port=None: agents.Status(True, 8001, "running"),
                         reads=attach.reads_open) == 0, said
    text = "\n".join(said)
    assert "watches it now, with no token" in text and "the Mapper agent maps signin the first time" in text
    record = systems.load("signin")

    # 2. Map: Bounded Response's first start with a model maps what the system already holds, once.
    monkeypatch.setattr(deps, "model_configured", lambda: True)
    for user, client in (("alice", "198.51.100.20"), ("bob", "198.51.100.21")):
        app_system.sign_in(user, f"{user}-pass", client)
    app = agent_app(home, live, monkeypatch, tokens=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        settle(browser, app)
        assert calls == ["mapper"] and app.state.dashboard.mapper_state["status"] == "completed"

    # One confirmation pins the manifest and the map, and gives Bounded Response its tokens.
    visible, running, said = Visible(), Running(), []
    assert review.review("signin", Asker({"act": True, "reviewer": "Ana"}, interactive=False), said.append,
                         runner=docker, visible=visible, agent=running, mapper=None) == 0, said
    text = "\n".join(said)
    assert "Signing in" in text and "Pinned signin in the local lock" in text
    assert [run[0][-2:] for run in visible.runs] == [["up", "-d"]] and running.calls == ["stop", "start"]
    assert (record.folder / "map.json").is_file()
    secrets = record.folder / "secrets"  # the project restarted with Bounded Response's identities
    app_system.contract.read_token = (secrets / "read.token").read_text(encoding="utf-8").strip()
    app_system.contract.control_token = (secrets / "control.token").read_text(encoding="utf-8").strip()

    # 3-7. Detect, investigate, respond, act; then follow up, and watch again.
    app = agent_app(home, live, monkeypatch, tokens=True)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        dashboard = app.state.dashboard
        assert app.state.connector.manifest.pinned and app.state.connector.pinned_map()["status"] == "pinned"
        clock = [app.state.watch.clock()]
        app.state.watch.clock = lambda: clock[0]
        tick(browser, app)
        for _ in range(6):
            app_system.sign_in("dana", "wrong-password", ATTACKER)
        tick(browser, app)  # Detection flags the repeated failed sign-ins
        tick(browser, app)  # they settle: Investigation, then Response
        settle(browser, app)
        made = browser.get("/api/response").json()
        assert made["proposal"]["gate"]["outcome"] == "automatic" and made["operator_choice"] == "policy", made
        assert app_system.limits == {ATTACKER: 1}  # applied by policy, and verified
        assert browser.get("/api/overview").json()["execution"]["status"] == "verified"
        assert [item["action"] for item in dashboard.follow_ups] == ["rate_limit_logins"]
        clock[0] += timedelta(seconds=31)
        tick(browser, app)  # the system settled: the follow-up looks at what the limit did
        settle(browser, app)
        assert seen == ["investigation", "response", "follow-up"]
        assert dashboard.last_follow_up["finding"] == "contained"
        assert any(line.startswith("follow-up of rate_limit_logins on 198.51.100.7: contained")
                   for line in log(browser, "agent"))
        timeline = browser.get("/api/incidents").json()["incidents"][0]
        assert timeline["status"] == "closed" and timeline["outcome"] == "contained"
        tick(browser, app)
        assert browser.get("/api/overview").json()["stage"] == "watching"
