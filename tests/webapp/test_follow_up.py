"""An analysis after every action (Q27, decision D41), over the in-process sign-in app with fake replies.

After a verified control the follow-up waits for the system to settle (a fake clock here), then
Investigation reports what the action did, and trusted code checks the finding against Detection run
again over the events since the action: contained closes the incident; contained while the client is
still flagged is refused; a side effect with no evidence is refused; continuing lets Response propose
the next step. At most three follow-ups per incident; a pause drops a due one.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from fakes import FakeModel, final_report, settings
from product import investigation
from product.investigation import InvestigationRunner
from dashboard import log, tick
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from webapp import deps


def follow_investigation(findings, seen):
    """Investigation's model, scripted: a follow-up's report carries the next finding."""
    async def run(client, run_id, minutes, progress):
        follow = investigation.FOLLOW_UP.get()
        seen.append(follow)
        events = client.evidence.data["events"]
        report = {"event_ids": [events[-1]["event_id"]], "reference_ids": ["BASE-SIGNIN"],
                  "risk_level": "needs_review", "response_review": True}
        if follow is not None:
            finding = dict(findings.pop(0))
            finding.setdefault("evidence_ids", [events[-1]["event_id"]])
            finding.setdefault("units", [follow["target"]])
            finding.setdefault("summary", "What the control did, from the events since it.")
            report["follow_up"] = finding
        reply = final_report(**report)
        return await InvestigationRunner(FakeModel(reply), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(run_id=run_id, minutes=minutes)
    return run


@pytest.fixture
def limited(s, monkeypatch):
    """An automatic rate limit, verified; the watch's clock is the test's."""
    clock = [s.app.state.watch.clock()]
    s.app.state.watch.clock = lambda: clock[0]
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    assert s.system.limits == {ATTACKER: 3}
    s.clock = clock
    return s


def follow_up_now(s):
    """The settle period passes; the next scan starts the follow-up, which runs to its end."""
    s.clock[0] += timedelta(seconds=31)
    tick(s.browser, s.app)
    for name in ("analysis_task", "executor_task"):
        task = getattr(s.app.state, name, None)
        if task is not None and not task.done():
            s.browser.portal.call(lambda: task)


def test_an_automatic_limit_is_followed_up_as_contained_after_the_settle_period(limited, monkeypatch):
    s, seen = limited, []
    monkeypatch.setattr(deps, "run_live_investigation", follow_investigation([{"finding": "contained"}], seen))
    dashboard = s.app.state.dashboard
    assert [item["action"] for item in dashboard.follow_ups] == ["rate_limit_logins"]
    tick(s.browser, s.app)  # not yet: the system settles first
    assert seen == [] and dashboard.follow_ups
    follow_up_now(s)
    (context,) = seen
    assert context["action"] == "rate_limit_logins" and context["target"] == ATTACKER
    assert context["parameters"] == {"per_minute": 3} and context["duration_seconds"] == 300 and context["ends_at"]
    assert "grant" not in str(context) and "OP-" not in str(context)
    assert dashboard.last_follow_up["finding"] == "contained" and dashboard.follow_ups == []
    # Found live: the follow-up's model call is in the ledger, and it is no "manual analysis".
    assert s.app.state.watch.ledger.used(s.app.state.watch.clock()) >= 3
    assert not any("manual analysis" in line for line in log(s.browser, "agent"))
    assert any(line.startswith("follow-up of rate_limit_logins on 198.51.100.7: contained")
               for line in log(s.browser, "agent"))
    assert s.calls.count("response") == 1  # contained: Response isn't asked again


def test_contained_is_refused_while_the_client_is_still_flagged_and_continuing_asks_response(limited, monkeypatch):
    s, seen = limited, []
    monkeypatch.setattr(deps, "run_live_investigation", follow_investigation([{"finding": "contained"}], seen))
    s.system.tick(61)  # a new window for the repeat rule
    s.system.failures(ATTACKER, 6)  # the client goes on, refused beyond its limit
    follow_up_now(s)
    assert any("the follow-up's finding 'contained' was refused: the Detection agent still flags 198.51.100.7" in line
               for line in log(s.browser, "agent")), log(s.browser, "agent")
    assert s.app.state.dashboard.last_follow_up["finding"] == "continuing"
    assert s.calls.count("response") == 2  # continuing: Response proposes the next step through the gate


def test_a_side_effect_without_evidence_is_refused(limited, monkeypatch):
    s, seen = limited, []
    finding = {"finding": "side_effect", "units": ["web"], "evidence_ids": ["sgn-999999"]}
    monkeypatch.setattr(deps, "run_live_investigation", follow_investigation([finding], seen))
    follow_up_now(s)
    assert any("'side_effect' was refused: a side effect cites an event of the capture" in line
               for line in log(s.browser, "agent")), log(s.browser, "agent")
    assert s.app.state.dashboard.last_follow_up["finding"] == "continuing"


def test_a_continuing_finding_proposes_the_next_step(limited, monkeypatch):
    s, seen = limited, []
    monkeypatch.setattr(deps, "run_live_investigation", follow_investigation([{"finding": "continuing"}], seen))
    s.choice.update(action="disable_account", target="dana")
    follow_up_now(s)
    response = s.browser.get("/api/response").json()
    assert s.calls.count("response") == 2 and response["proposal"]["action"] == "disable_account"
    assert response["proposal"]["gate"]["outcome"] == "approval"  # the next step waits for a person


def test_at_most_three_follow_ups_per_incident_and_a_pause_drops_a_due_one(limited, monkeypatch):
    s = limited
    dashboard = s.app.state.dashboard
    for _ in range(3):
        dashboard.schedule_follow_up("control", "rate_limit_logins", ATTACKER, {}, {"status": "verified"})
    assert len(dashboard.follow_ups) == 3  # the limit's own, and two more
    assert any("this incident had its 3 follow-ups" in line for line in log(s.browser, "agent"))
    assert s.browser.post("/api/agent/pause", json={"paused": True}).status_code == 200
    assert dashboard.follow_ups == []
    assert any("is dropped: the instance is disabled" in line for line in log(s.browser, "agent"))
    seen = []
    monkeypatch.setattr(deps, "run_live_investigation", follow_investigation([], seen))
    follow_up_now(s)
    assert seen == []  # nothing follows up while paused
