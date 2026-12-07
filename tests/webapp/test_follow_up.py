"""An analysis after every action (Q27, decision D41), over the in-process sign-in app with fake replies.

After a verified control the follow-up waits for the system to settle (a fake clock here), then
Investigation reports what the action did, and trusted code checks the finding against Detection run
again over the events since the action: contained closes the incident; contained while the client is
still flagged is refused; a side effect with no evidence is refused; continuing lets Response propose
the next step. At most three follow-ups per incident; a pause drops a due one.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from dashboard import log, tick
from signin_dashboard import analyze, ATTACKER, follow_investigation
from signin_dashboard import s  # noqa: F401 - a fixture
from webapp import deps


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


def test_with_todays_model_budget_spent_the_detection_agents_check_alone_decides(limited, monkeypatch):
    """FINAL-02 (D85): no model call until 00:00 UTC, so a due follow-up doesn't wait for the next day: the Detection
    agent's check alone decides it, and says why."""
    s, seen = limited, []
    monkeypatch.setattr(deps, "run_live_investigation", follow_investigation([{"finding": "contained"}], seen))
    day = s.app.state.watch.day_budget
    day.known()
    day.calls = day.call_limit
    follow_up_now(s)
    dashboard = s.app.state.dashboard
    assert seen == [] and dashboard.follow_ups == [] and dashboard.last_follow_up["finding"] == "contained"
    assert dashboard.last_follow_up["summary"].startswith("the Detection agent's check alone decides (today's model "
                                                          "budget is spent)")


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


def test_a_side_effect_has_its_undo_proposed_by_the_watch_with_no_refusal_logged(limited, monkeypatch):
    """FIX-17: the follow-up no longer proposes the undo from inside its own analysis (refused as busy, found in the
    demo's rehearsals); the watch proposes it at its next scan, without the quiet period."""
    s, seen = limited, []
    dashboard = s.app.state.dashboard
    monkeypatch.setattr(deps, "run_live_investigation",
                        follow_investigation([{"finding": "side_effect", "units": ["web"]}], seen))
    (key,) = [item["control_event_id"] for item in dashboard.follow_ups]  # the limit's follow-up is due
    follow_up_now(s)
    assert dashboard.last_follow_up["finding"] == "side_effect"
    assert dashboard.undo_due == {key}
    assert any("the follow-up found a side effect of rate_limit_logins: Bounded Response proposes its undo next" in line
               for line in log(s.browser, "agent")), log(s.browser, "agent")
    tick(s.browser, s.app)
    undo = s.browser.get("/api/rollback").json()
    assert undo["status"] == "proposed" and undo["proposal"]["control_event_id"] == key
    assert dashboard.undo_due == set()
    lines = log(s.browser, "agent") + log(s.browser, "warn")
    assert not any("couldn't be proposed" in line or "can't be proposed" in line for line in lines), lines


def test_a_continuing_finding_proposes_the_next_step(limited, monkeypatch):
    s, seen = limited, []
    monkeypatch.setattr(deps, "run_live_investigation", follow_investigation([{"finding": "continuing"}], seen))
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 2)  # the client goes on, below what a rule flags: the finding cites it
    follow_up_now(s)
    response = s.browser.get("/api/response").json()
    assert s.calls.count("response") == 2 and response["proposal"]["action"] == "disable_account"
    assert response["proposal"]["gate"]["outcome"] == "approval"  # the next step waits for a person


def test_continuing_needs_an_event_since_the_action_other_than_bounded_responses_own(limited, monkeypatch):
    """Found in the demo's rehearsal: a follow-up read the Execution agent's own probe as the activity going on."""
    s, seen = limited, []
    dashboard = s.app.state.dashboard
    tick(s.browser, s.app)  # the scan after the write leaves Bounded Response's own events out
    own = sorted(s.app.state.watch.skipped)
    assert own  # the limit's own control event, at least
    before = s.browser.get("/api/evidence").json()["events"][0]["event_id"]  # from before the action
    finding = {"finding": "continuing", "evidence_ids": [own[-1], before]}
    monkeypatch.setattr(deps, "run_live_investigation", follow_investigation([finding], seen))
    follow_up_now(s)
    (context,) = seen
    assert context["made_by_bounded_response"] == own  # named for the model, as its own
    assert any("the follow-up's finding 'continuing' was refused: continuing cites an event since the action other "
               "than Bounded Response's own control and probes" in line for line in log(s.browser, "agent"))
    assert dashboard.last_follow_up["finding"] == "contained" and s.calls.count("response") == 1  # nothing re-proposed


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
