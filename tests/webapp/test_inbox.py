"""The inbox (Q12, decision D36), on a real dashboard over the sign-in test system.

A request that needs approval waits on the response card; when new activity needs an analysis, it
moves to the inbox instead of being replaced, and Bounded Response goes on: the same client keeps failing,
a new flag is analyzed and answered with a rate limit under bounded autonomy, and the waiting
request, approved later, is checked again and applied. A rejected request changes nothing; a newer
request for the same action and target replaces the older; Observe only clears the inbox.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from dashboard import tick
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture


def waiting(s):
    return s.browser.get("/api/inbox").json()["waiting"]


def propose_a_disable(s):
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    made = s.browser.get("/api/response").json()["proposal"]
    assert made["action"] == "disable_account" and waiting(s) == []  # it waits on the card for now
    return made


OTHER = "198.51.100.66"  # another client, which the waiting request's analysis never weighed


def keep_failing(s, **choice):
    """Another client fails for another minute, at another account: new activity, a new flag and a new analysis.
    (The same account's or the same client's failures would join the request that waits, with no analysis: FIX-7,
    FIX-13.)"""
    s.choice.clear()
    s.choice.update({"target": OTHER, **choice})  # the scripted Response limits that client, unless told otherwise
    s.system.failures(OTHER, 65, user="erin")
    return analyze(s)


def test_a_waiting_request_lets_the_agent_go_on_and_is_approved_later(s):
    made = propose_a_disable(s)
    overview = keep_failing(s)  # another client: Response picks its rate limit, which waits too (the first is open)
    assert s.calls == ["investigation", "response", "investigation", "response"]
    assert overview["response"]["proposal"]["action"] == "rate_limit_logins" and s.system.limits == {}
    inbox = waiting(s)
    assert [(item["action_id"], item["action"], item["target"]) for item in inbox] == [
        (made["action_id"], "disable_account", "dana")]
    assert s.system.disabled == set()
    # Approved now: the gate and the review run again on its own capture (a limit applied to the
    # client since bears on another target), then the Execution agent applies exactly it.
    reply = s.browser.post("/api/inbox/review", json={"action_id": made["action_id"], "choice": "approve"})
    assert reply.status_code == 200, reply.text
    s.browser.portal.call(lambda: s.app.state.executor_task)
    assert s.system.disabled == {"dana"}
    assert [item["action"] for item in waiting(s)] == ["rate_limit_logins"]  # the card's request moved to the inbox
    states = {item["operation"]: item["state"] for item in s.app.state.store.requests()}
    assert states == {"disable_account": "applied", "rate_limit_logins": "waiting"}


def test_a_rejected_request_changes_nothing_and_a_newer_one_keeps_the_olders_id(s):
    """FIX-7: found live, each new analysis replaced a waiting request with an identical one under a new ID, so the
    ID a person was shown was gone. A newer proposal of the same action, target and values keeps it."""
    first = propose_a_disable(s)
    keep_failing(s, action="disable_account", target="dana")   # the first moves to the inbox; the newer takes its ID
    second = s.browser.get("/api/response").json()["proposal"]
    assert second["action_id"] == first["action_id"] and second["proposal_id"] != first["proposal_id"]
    assert waiting(s) == []  # one request, waiting on the card, on the newer evidence
    keep_failing(s, action="disable_account", target="dana")   # and again
    third = s.browser.get("/api/response").json()["proposal"]
    assert third["action_id"] == first["action_id"] and waiting(s) == []
    reply = s.browser.post("/api/response/review", json={**{key: third[key] for key in ("proposal_id", "action",
                                                                                          "target")},
                                                         "choice": "reject"})
    assert reply.status_code == 200 and s.system.disabled == set()
    states = {item["action_id"]: item["state"] for item in s.app.state.store.requests()}
    assert states[first["action_id"]] == "rejected"


def state_of(s, made) -> tuple[str, str]:
    record = next(item for item in s.app.state.store.requests() if item["action_id"] == made["action_id"])
    return record["state"], record.get("reason")


def test_a_request_that_lapses_on_the_card_is_recorded_as_expired(s):
    """Found live (section X): its record still said `approval` until the instance restarted."""
    made = propose_a_disable(s)
    assert state_of(s, made)[0] == "approval"
    s.app.state.dashboard.response_state["proposal"]["expires_at"] = "2000-01-01T00:00:00+00:00"
    assert s.browser.get("/api/response").json()["stale_reason"] == "expired"
    assert state_of(s, made) == ("expired", "it waited past its proposal's lifetime")


def test_a_request_the_system_changed_under_is_recorded_as_expired(s):
    made = propose_a_disable(s)
    s.system.disabled.add("bob")  # another control, applied outside Bounded Response
    s.system.contract.new_run()  # and a new run: nothing captured holds any more
    assert s.browser.get("/api/response").json()["stale_reason"] == "evidence_changed"
    assert state_of(s, made) == ("expired", "the system changed before it was answered")


def test_a_request_withdrawn_from_the_card_is_recorded_as_cleared(s):
    made = propose_a_disable(s)
    assert s.browser.post("/api/autonomy", json={"mode": "observe_only"}).status_code == 200
    state, reason = state_of(s, made)
    assert state == "cleared" and "bserve only" in reason


def test_observe_only_clears_the_inbox(s):
    made = propose_a_disable(s)
    keep_failing(s, action="disable_account", target="erin")
    assert [item["action_id"] for item in waiting(s)] == [made["action_id"]]
    reply = s.browser.post("/api/autonomy", json={"mode": "observe_only"})
    assert reply.status_code == 200, reply.text
    assert waiting(s) == [] and s.system.disabled == set()
    assert {item["action_id"]: item["state"] for item in s.app.state.store.requests()}[made["action_id"]] == "cleared"


def test_approving_from_the_inbox_moves_the_cards_waiting_proposal_there(s):
    """Found live (Q16): a request on the card and one in the inbox; approving the inbox's moves the
    card's into the inbox instead of refusing as busy."""
    made = propose_a_disable(s)
    keep_failing(s, action="disable_account", target="erin")      # the first moves to the inbox
    second = s.browser.get("/api/response").json()["proposal"]      # the second waits on the card
    reply = s.browser.post("/api/inbox/review", json={"action_id": made["action_id"], "choice": "approve"})
    assert reply.status_code == 200, reply.text
    s.browser.portal.call(lambda: s.app.state.executor_task)
    assert s.system.disabled == {"dana"}
    assert [item["action_id"] for item in waiting(s)] == [second["action_id"]]


def test_a_restart_expires_the_requests_left_waiting(s):
    propose_a_disable(s)
    keep_failing(s, action="disable_account", target="erin")
    store = s.app.state.store
    assert [item["state"] for item in store.requests(("waiting",))] == ["waiting"]
    s.app.state.dashboard.expire_after_restart()  # what a restarted server does at startup
    assert store.requests(("waiting",)) == [] and "restarted" in store.requests(("expired",))[0]["reason"]


def test_a_limit_autonomy_declines_is_saved_as_waiting_for_approval_and_a_restart_expires_it(s):
    """Found live (revision 12): the gate judged a re-thought rate limit automatic and bounded
    autonomy declined it, so it waited for a person; its saved request still said `automatic`, and
    the restart that ended its wait left it so."""
    assert s.browser.post("/api/autonomy", json={"mode": "approval_only"}).status_code == 200
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    response = s.browser.get("/api/response").json()
    assert response["proposal"]["gate"]["outcome"] == "automatic" and response["operator_choice"] is None
    assert s.system.limits == {}
    store = s.app.state.store
    assert [item["state"] for item in store.requests()] == ["approval"]
    s.app.state.dashboard.expire_after_restart()
    assert [(item["state"], "restarted" in item["reason"]) for item in store.requests()] == [("expired", True)]


def test_a_request_on_the_card_expires_when_its_incident_closes(s):
    """FIX-9: found live, a request outlived its incident (the follow-up had found the activity contained)."""
    made = propose_a_disable(s)
    s.app.state.incidents.close("contained", "the follow-up found it contained")
    state, reason = state_of(s, made)
    assert state == "expired" and reason == "its incident closed: the follow-up found it contained"
    assert s.browser.get("/api/response").json()["proposal"] is None
    assert s.browser.post("/api/inbox/review", json={"action_id": made["action_id"], "choice": "approve"}
                          ).status_code == 409 and s.system.disabled == set()


def test_a_request_in_the_inbox_expires_with_its_incident_and_no_other(s):
    made = propose_a_disable(s)
    keep_failing(s)  # it moves to the inbox; a rate limit answers the new flag
    assert [item["action_id"] for item in waiting(s)] == [made["action_id"]]
    (expire,) = s.app.state.incidents.closing
    assert expire({"refs": {"proposals": ["DEC-000000000000"]}, "summary": "another incident"}) == 0
    assert [item["action_id"] for item in waiting(s)] == [made["action_id"]]  # another incident's close leaves it
    s.app.state.incidents.close("contained", "the follow-up found it contained")
    assert waiting(s) == [] and state_of(s, made)[0] == "expired"


class Running:
    """An analysis that hasn't ended."""

    def done(self) -> bool:
        return False


def test_an_approval_given_while_a_stage_runs_is_taken_at_once_and_runs_after_it(s):
    """DASH-11: never `busy`. An approval given while an analysis runs is taken at once (202, saying what happens) and
    runs before the watch's next scan once the analysis ended; meanwhile no new analysis or follow-up starts (found
    live with the range: flags kept coming, and each analysis began within a scan of the last one's end)."""
    made = propose_a_disable(s)
    keep_failing(s)  # it moves to the inbox; another client's rate limit waits on the card
    dashboard = s.app.state.dashboard
    dashboard.schedule_follow_up("control", "rate_limit_logins", OTHER, {}, {"status": "verified"})  # one is due later
    body = {"action_id": made["action_id"], "choice": "approve"}
    s.app.state.analysis_task = Running()
    reply = s.browser.post("/api/inbox/review", json=body)
    assert reply.status_code == 202 and reply.json()["queued"] is True, reply.text
    assert reply.json()["message"].endswith("runs as soon as the current step ends.")
    view = s.browser.get("/api/inbox").json()
    assert view["approving"] == made["action_id"]  # no page offers to answer it again
    assert view["answering"] == [{"id": made["action_id"], "choice": "approve"}]
    s.app.state.analysis_task = None  # that analysis ends: the next scan would start another, but the approval goes first
    calls = list(s.calls)
    assert dashboard.approval_held()
    assert s.browser.portal.call(dashboard.watch_start_analysis) is False
    assert dashboard.follow_ups  # the rate limit's follow-up, due by then
    later = datetime.now(timezone.utc) + timedelta(hours=1)
    assert s.browser.portal.call(dashboard.watch_follow_up, later) is False
    assert s.calls == calls  # no model was called
    s.browser.portal.call(s.app.state.watch.tick)  # before the next scan, the approval runs: nobody sends it again
    s.browser.portal.call(lambda: s.app.state.executor_task)
    assert s.system.disabled == {"dana"} and not dashboard.approval_held()
    assert s.browser.get("/api/inbox").json()["answering"] == []


def test_a_queued_answer_holds_the_watch_a_while_at_most_and_observe_only_drops_it(s, monkeypatch):
    from webapp import answers

    clock = [1000.0]
    monkeypatch.setattr(answers, "monotonic", lambda: clock[0])
    made = propose_a_disable(s)
    keep_failing(s)
    dashboard = s.app.state.dashboard
    s.app.state.analysis_task = Running()
    reply = s.browser.post("/api/inbox/review", json={"action_id": made["action_id"], "choice": "approve"})
    assert reply.status_code == 202, reply.text
    clock[0] += answers.HOLD_MAX_SECONDS - 1
    assert dashboard.approval_held()
    clock[0] += 1
    assert not dashboard.approval_held()  # new activity is analyzed again; the answer still waits for its step
    assert s.browser.get("/api/inbox").json()["answering"] == [{"id": made["action_id"], "choice": "approve"}]
    assert s.browser.post("/api/autonomy", json={"mode": "observe_only"}).status_code == 200
    assert s.browser.get("/api/inbox").json()["answering"] == []  # withdrawn with every pending authority
    s.app.state.analysis_task = None
    s.browser.portal.call(dashboard.drain_answers)
    assert s.system.disabled == set()


def timeline_texts(s):
    incident = s.app.state.incidents.current or s.app.state.incidents.list(1)[0]
    return [entry["text"] for entry in s.browser.get(f"/api/incidents/{incident['incident_id']}").json()["timeline"]]


def test_a_rejection_with_no_rethink_says_why_on_the_incident(s, monkeypatch):
    from webapp import deps

    monkeypatch.setattr(deps, "model_configured", lambda: True)
    made = propose_a_disable(s)
    keep_failing(s)
    (entry,) = s.app.state.dashboard.inbox
    entry["budget"].calls = entry["budget"].call_limit  # its analysis has no model call left for a re-think
    reply = s.browser.post("/api/inbox/review", json={"action_id": made["action_id"], "choice": "reject",
                                                      "reason": "dana is at her desk"})
    assert reply.status_code == 200, reply.text
    texts = timeline_texts(s)
    assert any("dana is at her desk" in text and "nothing is re-thought: its analysis has no model call left" in text
               for text in texts), texts


def test_a_rejection_while_another_analysis_runs_waits_for_it_and_re_thinks_on_its_own_budget(s, monkeypatch):
    """FIX-14: found on the range, a request rejected from the inbox while another analysis ran closed with no
    re-think, and its incident said "no model call is left for this analysis, or no model is set up": the inbox
    checked the last analysis's budget before it checked whether another stage ran. The rejection now waits for the
    running analysis, and the re-think spends its own analysis's budget."""
    from product import investigation
    from webapp import deps

    monkeypatch.setattr(deps, "model_configured", lambda: True)
    made = propose_a_disable(s)
    keep_failing(s, action="disable_account", target="erin")  # it moves to the inbox; another analysis runs
    dashboard = s.app.state.dashboard
    s.app.state.analysis_task = Running()
    reply = s.browser.post("/api/inbox/review", json={"action_id": made["action_id"], "choice": "reject"})
    assert reply.status_code == 202 and reply.json()["queued"] is True, reply.text
    dashboard.at_boundary = True  # at the running analysis's boundary an approval would go; a rejection still waits
    s.browser.portal.call(dashboard.drain_answers)
    assert s.browser.get("/api/inbox").json()["answering"] == [{"id": made["action_id"], "choice": "reject"}]
    dashboard.at_boundary = False
    spent = investigation.RunBudget()
    spent.calls = spent.call_limit
    s.app.state.analysis_task, s.app.state.analysis_budget = None, spent  # it ends, its budget spent
    calls = len(s.calls)
    s.browser.portal.call(dashboard.drain_answers)
    s.browser.portal.call(lambda: s.app.state.analysis_task)  # the re-think
    assert s.calls[calls:] == ["response"]  # re-thought, within the rejected request's own analysis's budget
    texts = timeline_texts(s)
    assert any("the Response agent re-thinks after the rejection of disable_account" in text for text in texts), texts
    assert not any("nothing is re-thought" in text for text in texts), texts
    assert s.system.disabled == set()


def test_each_reason_for_no_rethink_is_said_as_it_is(s, monkeypatch):
    from product import investigation
    from webapp import deps

    review = s.app.state.dashboard
    assert review.rethink_refusal(investigation.RunBudget(), {"report_id": "INV-1"}) == "no model is set up"
    monkeypatch.setattr(deps, "model_configured", lambda: True)
    budget, spent = investigation.RunBudget(), investigation.RunBudget()
    spent.calls = spent.call_limit
    report = {"report_id": "INV-1"}
    assert review.rethink_refusal(budget, report) is None
    assert review.rethink_refusal(spent, report) == "its analysis has no model call left"
    assert review.rethink_refusal(None, report) == "its analysis has no model call left"
    assert review.rethink_refusal(budget, None) == "its analysis's report wasn't kept"
    day = s.app.state.watch.day_budget  # FINAL-02: with today's model budget spent, the fixed order answers
    day.known()
    day.calls = day.call_limit
    assert review.rethink_refusal(budget, report).startswith("today's model budget is spent (100 of 100 calls")
    review.paused = True
    assert review.rethink_refusal(budget, report) == "the instance is disabled"


def test_an_approval_goes_between_the_stages_of_a_running_analysis(s, monkeypatch):
    """SPEED-4: an approval given while an analysis runs goes once its Investigation stage ends, before its Response
    stage, instead of after the whole analysis; the analysis then finds that the control changed the system under
    its capture, stops as stale, and the watch reads again."""
    import threading

    from webapp import deps

    made = propose_a_disable(s)
    keep_failing(s)  # the disable waits in the inbox
    dashboard, gate, original = s.app.state.dashboard, threading.Event(), deps.run_live_investigation

    async def slow_investigation(*args):
        import asyncio
        while not gate.is_set():  # the Investigation agent's model call, still running
            await asyncio.sleep(0.05)
        return await original(*args)
    monkeypatch.setattr(deps, "run_live_investigation", slow_investigation)
    s.system.failures("203.0.113.9", 6, user="frank")  # another client at another account: a new analysis
    for _ in range(2):  # flagged, then settled: the analysis starts and runs on
        s.browser.get("/api/watch")
        s.browser.portal.call(s.app.state.watch.tick)
    task = s.app.state.analysis_task
    assert task is not None and not task.done(), s.calls
    body = {"action_id": made["action_id"], "choice": "approve"}
    reply = s.browser.post("/api/inbox/review", json=body)
    assert reply.status_code == 202 and reply.json()["queued"] is True, reply.text  # DASH-11: taken now
    gate.set()  # the Investigation stage ends: at its boundary the approval goes, sent by nobody again
    s.browser.portal.call(lambda: task)
    assert s.system.disabled == {"dana"} and not dashboard.at_boundary
    assert s.calls[-1] == "investigation"  # its Response stage never ran on the stale capture
    assert s.browser.get("/api/investigation").json()["status"] == "stale_run"  # read again, by the watch
    incident = s.browser.get("/api/incidents").json()["incidents"][0]
    notes = [item["note"] for item in incident["timing"] if item["stage"] == "waited"]
    assert "the analysis, while an approved control ran" in notes
