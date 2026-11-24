"""A model that can't be reached (Z1b, D46), on the in-process sign-in app: the flags are kept and tried
again, nothing is proposed meanwhile, and the dashboard, `status` and the hub say when the next try is.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest
from openai import OpenAIError

from bounded_agent import hub, systems, terminal
from dashboard import log, tick
from fakes import settings
from product import investigation
from product.investigation import InvestigationRunner
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for, RECORD
from webapp import deps


@pytest.fixture
def down(s, monkeypatch):
    """The model can't be reached until `down["up"]`."""
    state = {"up": False, "tries": 0}
    working = deps.run_live_investigation

    class Unreachable:
        async def create(self, **_):
            raise OpenAIError("the gateway is down")

        @property
        def responses(self):
            return self

    async def run(client, run_id, minutes, progress):
        state["tries"] += 1
        if state["up"]:
            return await working(client, run_id, minutes, progress)
        return await InvestigationRunner(Unreachable(), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(run_id=run_id, minutes=minutes)
    monkeypatch.setattr(deps, "run_live_investigation", run)
    return state


def flag(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    return analyze(s)


def finish(s):
    for name in ("analysis_task", "executor_task"):
        task = getattr(s.app.state, name, None)
        if task is not None and not task.done():
            s.browser.portal.call(lambda: task)


def test_the_flags_are_kept_nothing_is_proposed_and_the_next_try_answers_them(s, down):
    overview = flag(s)
    watch = s.app.state.watch
    flagged = [item["id"] for item in watch.pending]
    assert down["tries"] == 1 and flagged and overview["response"]["proposal"] is None
    retry = s.browser.get("/api/overview").json()["watch"]["retry"]
    assert retry["kept"] == len(flagged) and retry["tries"] == 1 and retry["why"] == "the model can't be reached"
    assert any("the model can't be reached, so nothing is proposed" in line for line in log(s.browser, "warn"))
    tick(s.browser, s.app)
    assert down["tries"] == 1 and s.browser.get("/api/overview").json()["system"]["status"] == "blocked"
    down["up"] = True
    watch.retry_at = watch.clock()
    tick(s.browser, s.app)
    finish(s)
    assert down["tries"] == 2 and watch.pending == [] and watch.tries == 0
    assert s.system.limits == {ATTACKER: 3}  # the flags got their analysis, and bounded autonomy its action
    assert s.browser.get("/api/overview").json()["watch"]["retry"] is None


def test_analyze_now_keeps_the_flags_too(s, down):
    flag(s)
    kept = [item["id"] for item in s.app.state.watch.pending]
    assert s.browser.post("/api/analysis/start", json={"minutes": 60, "mode": "contract"}).status_code == 202
    finish(s)
    tick(s.browser, s.app)
    assert [item["id"] for item in s.app.state.watch.pending] == kept and s.app.state.watch.tries == 2


def test_a_follow_up_that_cant_reach_the_model_gives_its_flags_back(s, down):
    down["up"] = True
    flag(s)
    assert s.system.limits == {ATTACKER: 3}
    down["up"] = False
    watch, dashboard = s.app.state.watch, s.app.state.dashboard
    tick(s.browser, s.app)  # past the Execution agent's own probe events
    s.system.failures("198.51.100.44", 6, user="bob")  # another client, flagged before the follow-up is due
    dashboard.follow_ups[0]["due_at"] = watch.clock().isoformat()
    tick(s.browser, s.app)
    finish(s)
    tick(s.browser, s.app)
    assert dashboard.last_follow_up["finding"] in {"contained", "continuing"}
    assert "the Detection agent's check alone decides" in dashboard.last_follow_up["summary"]
    assert watch.pending and watch.tries == 1 and watch.retry_view()["kept"] == len(watch.pending)


def test_status_and_the_hub_say_when_the_next_try_is(s, down, monkeypatch, capsys):
    flag(s)
    at = s.app.state.watch.retry_at.isoformat()[11:19]
    row = hub.describe(RECORD, agent_for(s, source="hub"))
    assert row["notice"].startswith("the model can't be reached: ") and row["notice"].endswith(f"tried again at {at} UTC")
    monkeypatch.setattr(systems, "attached", lambda: [RECORD])
    terminal.status(connect=lambda record: agent_for(s))
    assert row["notice"] in capsys.readouterr().out
    # Flags that left the window while it was down: the line says so instead.
    s.app.state.watch.retry_at = s.app.state.watch.clock()
    for item in s.app.state.watch.pending:
        item["at"] = (s.app.state.watch.clock() - timedelta(minutes=61)).isoformat()
    tick(s.browser, s.app)
    assert "got no analysis: they left the evidence window" in hub.describe(RECORD, agent_for(s))["notice"]
