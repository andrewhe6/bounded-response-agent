"""Analyses side by side (task SPEED-4), on a real dashboard over the sign-in test system.

While one analysis runs, separate activity (another client) gets an analysis of its own beside it, in an incident of
its own: its request waits in the inbox with its own approval request, its model calls count in the hourly cap, and an
approval of it is recorded on its incident. The same activity waits for the running analysis, as before; with
`parallel_analyses = 1` nothing starts beside it; an analysis that can't finish gives its flags back to the watch; and
no analysis acts automatically on a target another running analysis proposes for (threat-model T58).
"""

from __future__ import annotations

import asyncio
import threading
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from dashboard import tick
from signin_dashboard import ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from product import incidents
from product.approvals import approvals
from webapp import deps
from webapp.state import SLOT, Slot

OTHER = "203.0.113.9"


def scan(s):
    """One scan with the page open, without waiting for the analysis it starts."""
    s.browser.get("/api/watch")
    s.browser.portal.call(s.app.state.watch.tick)


def hold_the_primary(s, monkeypatch, *, side_fails: bool = False, side_gate: threading.Event | None = None
                     ) -> threading.Event:
    """The page's analysis waits on its Investigation agent's model until the event is set; one beside it doesn't (or,
    with `side_fails`, its model can't be reached; with `side_gate`, it waits for that one)."""
    gate, original = threading.Event(), deps.run_live_investigation

    async def investigation(*args):
        if incidents.ACTIVE.get() is not None:
            if side_fails:
                raise ValueError("The model could not be reached.")
            gate_ = side_gate
        else:
            gate_ = gate
        while gate_ is not None and not gate_.is_set():
            await asyncio.sleep(0.02)
        return await original(*args)
    monkeypatch.setattr(deps, "run_live_investigation", investigation)
    return gate


def started_beside(s) -> list[Slot]:
    """The slots of the analyses the watch starts beside the running one, as each starts."""
    watch, dashboard, started = s.app.state.watch, s.app.state.dashboard, []
    real = watch.start_side

    async def start_side(flags):
        began = await real(flags)
        if began:
            started.extend(slot for slot in dashboard.side_slots.values() if slot not in started)
        return began
    watch.start_side = start_side
    return started


def primary_running(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    scan(s)
    scan(s)  # settled: the page's analysis starts, and waits on its model
    task = s.app.state.analysis_task
    assert task is not None and not task.done()
    return task


def finish(s, gate, task):
    gate.set()
    s.browser.portal.call(lambda: task)
    executor = getattr(s.app.state, "executor_task", None)
    if executor is not None and not executor.done():
        s.browser.portal.call(lambda: executor)


def test_separate_activity_gets_an_analysis_of_its_own_beside_the_running_one(s, monkeypatch):
    gate, started = hold_the_primary(s, monkeypatch), started_beside(s)
    dashboard, watch = s.app.state.dashboard, s.app.state.watch
    primary = primary_running(s)
    page_incident = s.app.state.incidents.current_id()
    s.choice.update(action="disable_account", target="carol")  # the analysis beside it asks for this
    s.system.failures(OTHER, 6, user="carol")
    scan(s)  # flagged
    scan(s)  # settled: another client, so separate activity
    assert len(started) == 1
    slot = started[0]
    s.browser.portal.call(lambda: slot.task)
    assert not primary.done() and dashboard.investigation_state["status"] == "running"  # the page's, untouched
    side_incident = slot.analysis_incident
    assert side_incident and side_incident != page_incident and s.app.state.incidents.current_id() == page_incident
    waiting = s.browser.get("/api/inbox").json()["waiting"]
    assert [(item["action"], item["target"], item["incident_id"]) for item in waiting] == [
        ("disable_account", "carol", side_incident)]
    entry = dashboard.inbox[0]
    assert entry["approval"]["status"] == "pending"  # its own approval request, recorded through MCP
    assert approvals.status(entry["proposal"]["proposal_id"])["status"] == "not_found"  # not the server's
    calls = slot.budget.calls
    assert calls >= 1 and watch.ledger.used(datetime.now(timezone.utc)) >= calls  # in the hourly cap
    assert not watch.sided and not dashboard.side_slots
    timeline = s.browser.get(f"/api/incidents/{side_incident}").json()["timeline"]
    assert any("analyzed beside the running analysis" in item["text"] for item in timeline)

    s.choice.update(action="rate_limit_logins", target=ATTACKER)
    finish(s, gate, primary)  # the page's analysis ends: its rate limit runs automatically
    assert s.system.limits == {ATTACKER: 3} and s.system.disabled == set()
    reply = s.browser.post("/api/inbox/review", json={"action_id": entry["proposal"]["action_id"], "choice": "approve"})
    assert reply.status_code == 200, reply.text
    s.browser.portal.call(lambda: s.app.state.executor_task)
    assert s.system.disabled == {"carol"}
    timeline = s.browser.get(f"/api/incidents/{side_incident}").json()["timeline"]
    assert any(item["role"] == "person" for item in timeline)  # the approval is on its own incident
    tick(s.browser, s.app)  # nothing of it waits or runs: it closes
    closed = s.browser.get(f"/api/incidents/{side_incident}").json()
    assert closed["status"] == "closed" and closed["outcome"] == "contained"


def test_a_rejected_request_beside_is_recorded_on_its_own_incident(s, monkeypatch):
    gate, started = hold_the_primary(s, monkeypatch), started_beside(s)
    primary = primary_running(s)
    page_incident = s.app.state.incidents.current_id()
    s.choice.update(action="disable_account", target="carol")
    s.system.failures(OTHER, 6, user="carol")
    scan(s)
    scan(s)
    s.browser.portal.call(lambda: started[0].task)
    s.choice.update(action="rate_limit_logins", target=ATTACKER)
    finish(s, gate, primary)
    s.app.state.analysis_budget = None  # no model call left for a re-think
    action_id = s.app.state.dashboard.inbox[0]["proposal"]["action_id"]
    reply = s.browser.post("/api/inbox/review", json={"action_id": action_id, "choice": "reject",
                                                      "reason": "carol is on leave"})
    assert reply.status_code == 200, reply.text
    side_incident = started[0].analysis_incident
    timeline = s.browser.get(f"/api/incidents/{side_incident}").json()["timeline"]
    assert any(item["kind"] == "rejected" and "carol is on leave" in item["text"] for item in timeline)
    page = s.browser.get(f"/api/incidents/{page_incident}").json()["timeline"]
    assert not any("carol is on leave" in item["text"] for item in page)  # not on the page's incident
    tick(s.browser, s.app)
    closed = s.browser.get(f"/api/incidents/{side_incident}").json()
    assert closed["status"] == "closed" and closed["outcome"] == "stood_down"


@pytest.mark.parametrize("case", ["same activity", "one at a time"])
def test_nothing_starts_beside_for_the_same_activity_or_with_one_analysis_allowed(s, monkeypatch, case):
    gate, started = hold_the_primary(s, monkeypatch), started_beside(s)
    watch = s.app.state.watch
    if case == "one at a time":
        watch.settings = replace(watch.settings, parallel_analyses=1)
    primary = primary_running(s)
    if case == "same activity":
        s.system.failures(ATTACKER, 65, user="erin")  # the same client a minute on, at another account: it covers it
    else:
        s.system.failures(OTHER, 6, user="carol")
    scan(s)
    scan(s)
    assert started == [] and watch.pending and not watch.sided  # its flags wait for the running analysis
    finish(s, gate, primary)


def test_an_analysis_beside_that_cant_finish_gives_its_flags_back(s, monkeypatch):
    gate, started = hold_the_primary(s, monkeypatch, side_fails=True), started_beside(s)
    watch = s.app.state.watch
    primary = primary_running(s)
    s.system.failures(OTHER, 6, user="carol")
    scan(s)
    scan(s)
    assert len(started) == 1
    s.browser.portal.call(lambda: started[0].task)
    flagged = {item["id"] for item in started[0].flags}
    assert flagged <= {item["id"] for item in watch.pending} and not watch.sided  # they wait for the next analysis
    closed = s.browser.get(f"/api/incidents/{started[0].analysis_incident}").json()
    assert closed["status"] == "closed" and "its flags wait for the next analysis" in closed["timeline"][-1]["text"]
    assert s.app.state.dashboard.inbox == []
    finish(s, gate, primary)


def test_an_analysis_beside_never_holds_up_an_approval(s, monkeypatch):
    side_gate = threading.Event()
    gate, started = hold_the_primary(s, monkeypatch, side_gate=side_gate), started_beside(s)
    primary = primary_running(s)
    s.system.failures(OTHER, 6, user="carol")
    scan(s)
    scan(s)
    assert len(started) == 1
    s.choice.update(action="disable_account", target="dana")
    finish(s, gate, primary)  # the page's analysis asks to disable dana; the one beside it still runs
    proposal = s.browser.get("/api/response").json()["proposal"]
    assert proposal["action"] == "disable_account" and not started[0].task.done()
    exact = {key: proposal[key] for key in ("proposal_id", "action", "target")}
    reply = s.browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True})
    assert reply.status_code == 200, reply.text  # not held for the analysis beside it
    s.browser.portal.call(lambda: s.app.state.executor_task)
    assert s.system.disabled == {"dana"}
    side_gate.set()
    s.browser.portal.call(lambda: started[0].task)


def test_an_analysis_beside_that_comes_to_the_waiting_request_joins_it(s, monkeypatch):
    """Found live (stager): the same activity, flagged by its counters and then by rules, was analyzed beside the page's
    analysis, and both asked to block the same destination: two requests for one control. The one beside asks nothing
    more; its flags join the page's request, and are analyzed again if it is rejected."""
    side_gate = threading.Event()
    gate, started = hold_the_primary(s, monkeypatch, side_gate=side_gate), started_beside(s)
    dashboard, watch = s.app.state.dashboard, s.app.state.watch
    primary = primary_running(s)
    s.system.failures(OTHER, 6, user="carol")
    scan(s)
    scan(s)
    assert len(started) == 1
    s.choice.update(action="disable_account", target="dana")  # what both analyses come to
    finish(s, gate, primary)
    waits = s.browser.get("/api/response").json()["proposal"]
    assert (waits["action"], waits["target"]) == ("disable_account", "dana")
    side_gate.set()
    s.browser.portal.call(lambda: started[0].task)
    assert s.browser.get("/api/inbox").json()["waiting"] == []  # no second request
    still = s.browser.get("/api/response").json()
    assert still["proposal"]["proposal_id"] == waits["proposal_id"]  # the page's request, untouched
    assert "analyzed beside it and came to this same request" in still["joined"]["line"]
    flagged = {item["id"] for item in started[0].flags}
    assert flagged <= {item["id"] for item in dashboard.joined[("disable_account", "dana")]}
    side_incident = started[0].analysis_incident
    timeline = s.browser.get(f"/api/incidents/{side_incident}").json()["timeline"]
    assert any(item["kind"] == "joined" and "already waits for your approval" in item["text"] for item in timeline)
    tick(s.browser, s.app)  # nothing of it waits: it closes
    assert s.browser.get(f"/api/incidents/{side_incident}").json()["status"] == "closed"

    s.app.state.analysis_budget = None  # no model call left for a re-think
    exact = {key: waits[key] for key in ("proposal_id", "action", "target")}
    reply = s.browser.post("/api/response/review", json={**exact, "choice": "reject", "reason": "dana is on call"})
    assert reply.status_code == 200, reply.text
    assert flagged <= {item["id"] for item in watch.pending if item.get("reraised")}  # analyzed again, together


class Running:
    def done(self):
        return False


def test_no_analysis_acts_automatically_on_a_target_another_running_one_proposes_for(s):
    dashboard = s.app.state.dashboard
    dashboard.primary.response_state["proposal"] = {"proposal_id": "P-1", "action": "disable_account", "target": "dana"}
    side = Slot({}, {"proposal": None}, side=True)
    token = SLOT.set(side)
    try:
        assert dashboard.rival_proposal({"action": "rate_limit_logins", "target": "dana"}) is None  # it isn't running
        s.app.state.analysis_task = Running()
        rival = dashboard.rival_proposal({"action": "rate_limit_logins", "target": "dana"})
        assert rival is not None and rival["proposal_id"] == "P-1"
        assert dashboard.rival_proposal({"action": "rate_limit_logins", "target": ATTACKER}) is None
    finally:
        SLOT.reset(token)
        s.app.state.analysis_task = None


def test_a_sweep_while_the_analysis_beside_captures_its_evidence_leaves_its_incident_open(s, monkeypatch):
    """DASH-12 found it with several attacks at once: the incident beside the running analysis was closed as answered
    by a sweep that ran while its evidence was still being captured, before its analysis had a task."""
    gate, started = hold_the_primary(s, monkeypatch), started_beside(s)
    dashboard = s.app.state.dashboard
    primary = primary_running(s)
    capturing, real = threading.Event(), dashboard.connector.capture
    swept: list[str] = []

    async def capture(*args, **kwargs):
        capturing.set()
        for incident_id, incident in list(s.app.state.incidents.side.items()):
            dashboard.sweep_side()  # the watch's sweep, while the capture is awaited
            swept.append(incident_id if incident_id in s.app.state.incidents.side else "")
        return await real(*args, **kwargs)
    monkeypatch.setattr(dashboard.connector, "capture", capture)
    s.choice.update(action="disable_account", target="carol")
    s.system.failures(OTHER, 6, user="carol")
    scan(s)
    scan(s)
    assert capturing.is_set() and len(started) == 1
    side_incident = started[0].analysis_incident
    assert swept == [side_incident]  # still open after the sweep
    s.browser.portal.call(lambda: started[0].task)
    assert s.browser.get(f"/api/incidents/{side_incident}").json()["status"] == "open"
    waiting = s.browser.get("/api/inbox").json()["waiting"]
    assert [(item["action"], item["incident_id"]) for item in waiting] == [("disable_account", side_incident)]
    finish(s, gate, primary)
