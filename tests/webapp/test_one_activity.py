"""One analysis for one activity (FIX-7), on a real dashboard over the sign-in test system with fake models.

Found live: the same activity was analyzed again and again, each time re-proposing a request that waited or a
control already in effect. A flag on the target of a request that waits, or on a unit its analysis weighed (FIX-13, D75), by a rule and
techniques its analysis covered, now joins it with no model call, and is analyzed again if that request is rejected or
expires; a proposal whose control already holds there asks nothing."""

from __future__ import annotations

from dashboard import log, tick
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture


def test_the_same_activity_on_a_waiting_request_joins_it_with_no_model_call(s):
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    made = analyze(s)["response"]["proposal"]
    assert made["action"] == "disable_account" and s.calls == ["investigation", "response"]
    s.system.tick(61)
    s.system.failures(ATTACKER, 6)  # the same client, the same account: the same activity
    for _ in range(4):
        tick(s.browser, s.app)
    assert s.calls == ["investigation", "response"]  # no new analysis
    assert any("flagged event(s) join disable_account -> dana, which waits for your approval" in line
               for line in log(s.browser)), log(s.browser)[-6:]
    waiting = s.browser.get("/api/response").json()["proposal"]
    assert waiting["action_id"] == made["action_id"]  # the same request, still waiting
    timeline = s.browser.get(f"/api/incidents/{s.app.state.incidents.current['incident_id']}").json()["timeline"]
    assert any(entry["kind"] == "joined" for entry in timeline)


OTHER = "198.51.100.66"


def waiting_disable(s):
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    made = analyze(s)["response"]["proposal"]
    assert made["action"] == "disable_account" and s.calls == ["investigation", "response"]
    # FIX-13 (D75): its analysis weighed the client too (each option on a client named it)
    assert ATTACKER in s.app.state.dashboard.covered[("disable_account", "dana")]["units"]
    return made


def joined_on_erin(s):
    """The same client goes on at another account, which its analysis didn't weigh: the flag names the client it did."""
    s.system.tick(61)
    s.system.failures(ATTACKER, 6, user="erin")
    for _ in range(3):
        tick(s.browser, s.app)


def test_another_client_on_another_account_is_new_activity_and_is_analyzed(s):
    waiting_disable(s)
    s.system.tick(61)
    s.choice.update(action="disable_account", target="erin")
    s.system.failures(OTHER, 6, user="erin")
    analyze(s)
    assert s.calls == ["investigation", "response", "investigation", "response"]


def test_a_flag_on_a_unit_its_analysis_weighed_joins_the_waiting_request_which_lists_it(s):
    """FIX-13 (D75): found live, S2 flagged carol from one address after another while a block waited, and each flag
    started an analysis that proposed the same block again. A flag on a unit the waiting request's analysis weighed,
    by a rule and techniques it covered, joins it; every place that shows the request lists what joined it."""
    from bounded_agent import terminal
    from terminal_agent import agent_for

    made = waiting_disable(s)
    joined_on_erin(s)
    assert s.calls == ["investigation", "response"]  # no new analysis
    assert any("join disable_account -> dana, which waits for your approval" in line for line in log(s.browser))
    view = s.browser.get("/api/response").json()["joined"]
    assert view["count"] >= 1 and "erin" in view["units"] and ATTACKER in view["units"]
    assert "If you reject it, or it expires, they are analyzed again together." in view["line"]
    assert s.browser.get("/api/overview").json()["response"]["joined"] == view
    said = []
    assert terminal.requests(None, said.append, found=[agent_for(s)]) == 0
    assert any(line.strip() == f"joined: {view['line']}" for line in said), said
    assert s.browser.get("/api/response").json()["proposal"]["action_id"] == made["action_id"]


def test_a_rejected_request_has_what_joined_it_analyzed_again_without_the_rejected_option(s, monkeypatch):
    from product import response
    from webapp import deps

    made = waiting_disable(s)
    joined_on_erin(s)
    seen, usual = [], deps.run_live_response

    async def spy(*args, **kwargs):
        seen.append(response.REJECTIONS.get())
        return await usual(*args, **kwargs)
    monkeypatch.setattr(deps, "run_live_response", spy)
    s.choice.update(action="rate_limit_logins", target=ATTACKER)
    reply = s.browser.post("/api/response/review", json={**{key: made[key] for key in ("proposal_id", "action",
                                                                                          "target")},
                                                         "choice": "reject"})
    assert reply.status_code == 200, reply.text
    assert any("that joined disable_account -> dana are analyzed again together: it was rejected" in line
               for line in log(s.browser)), log(s.browser)[-6:]
    assert all(item.get("reraised") for item in s.app.state.watch.pending)
    tick(s.browser, s.app)
    task = getattr(s.app.state, "executor_task", None)
    if task is not None and not task.done():
        s.browser.portal.call(lambda: task)
    assert s.calls == ["investigation", "response", "investigation", "response"]  # one analysis, together
    (rejected,) = seen
    assert [(item["action"], item["target"]) for item in rejected] == [("disable_account", "dana")]
    assert s.app.state.dashboard.joined == {} and s.app.state.dashboard.reraise_rejections == []
    assert s.system.disabled == set()


def test_an_expired_request_has_what_joined_it_analyzed_again_and_an_approved_one_does_not(s):
    dashboard = s.app.state.dashboard
    waiting_disable(s)
    joined_on_erin(s)
    dashboard.response_state["proposal"]["expires_at"] = "2000-01-01T00:00:00+00:00"
    s.browser.get("/api/response")  # it lapses on the card: expired
    assert any("are analyzed again together: it was not answered in time" in line for line in log(s.browser))
    tick(s.browser, s.app)
    assert s.calls.count("investigation") == 2
    assert dashboard.joined == {}
    # Approved instead: the follow-up covers what goes on after its control; nothing is re-raised.
    s.system.tick(61)
    s.choice.update(action="disable_account", target="bob")
    s.system.failures(OTHER, 6, user="bob")
    again = analyze(s)["response"]["proposal"]
    assert again["action"] == "disable_account" and again["target"] == "bob"
    s.system.tick(61)
    s.system.failures(OTHER, 6, user="frank")
    for _ in range(3):
        tick(s.browser, s.app)
    assert dashboard.joined.get(("disable_account", "bob"))
    calls = list(s.calls)
    reply = s.browser.post("/api/response/review", json={**{key: again[key] for key in ("proposal_id", "action",
                                                                                         "target")},
                                                         "choice": "approve", "execute": True})
    assert reply.status_code == 200, reply.text
    s.browser.portal.call(lambda: s.app.state.executor_task)
    assert s.system.disabled == {"bob"}
    tick(s.browser, s.app)
    assert dashboard.joined == {} and s.calls == calls
    assert not any("it was approved" in line for line in log(s.browser))


def test_a_proposal_whose_control_already_holds_asks_nothing(s):
    """Found live: a block approved while the next analysis ran was proposed again from that analysis's capture.
    Before the gate, a proposal whose control holds on its target now asks nothing, and the incident says so."""
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    first = analyze(s)  # the fake Response picks the rate limit, which runs automatically
    assert first["execution"]["status"] == "verified" and s.system.limits == {ATTACKER: 3}
    state = s.app.state.dashboard
    again = {**first["response"]["proposal"], "proposal_id": "DEC-AGAIN0000000"}  # the same control, from older evidence
    state.response_state.update(status="completed", proposal=again)
    assert state.already_held() is True
    assert state.response_state["proposal"] is None
    assert state.response_state["message"] == "Already in effect: rate_limit_logins -> 198.51.100.7, so nothing is asked."
    timeline = s.browser.get(f"/api/incidents/{state.incidents.current['incident_id']}").json()["timeline"]
    assert any(entry["kind"] == "already_in_effect" for entry in timeline)
    state.response_state.update(status="completed", proposal={**again, "target": "198.51.100.8"})
    assert state.already_held() is False  # another client: nothing holds there
