"""A run longer than its window or its system's log (D45).

A system holds only its newest events, and an analysis compares the last 60 minutes. Found live
(section X): on the sign-in app's 2,914-event run every analysis ended `stale_evidence`, because each
new event pushed an old one out; reproduced offline, a run older than an hour could never be approved,
and a control whose own event had left the log could not be undone. Now:

- events that leave the log are no gap, a missing or changed one is;
- automatic actions need the whole window, and no approved change that could be older than it;
- with only part of the window held, a control is proposed with that limitation, for approval;
- an undo works on a long run, as long as the system still names the control's own event.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from bounded_agent import terminal
from bounded_agent.ask import Asker
from integrations.contract import client as contract_client
from integrations.contract.client import unrecorded
from integrations.contract.evidence import extends, history, history_complete, same_health
from integrations.contract.scan import own, sequence
from product import autonomy, comparison, gate
from product.grants import GrantAuthority
from product.runtime_store import RuntimeJournal
from contract_fixture import connected
from contract_runs import journaled, keyops_upload, proposed
from dashboard import log, tick
from notes_system import CONTROL_TOKEN as NOTES_TOKEN
from notes_system import NotesSystem
from signin_dashboard import ATTACKER, analyze, connect
from signin_dashboard import s  # noqa: F401 - a fixture
from signin_system import CONTROL_TOKEN as SIGNIN_TOKEN
from terminal_agent import agent_for

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)
ALICE = ("alice", "alice-pass", "198.51.100.20")


# ----- pure -----

def event(number: int, minutes_ago: float = 1.0) -> dict:
    return {"event_id": f"sgn-{number:06d}", "sequence": number, "event_type": "login",
            "timestamp": (NOW - timedelta(minutes=minutes_ago)).isoformat()}


def page(first: int, last: int, *, run="run-000001", dropped=None, retained=None, minutes_ago=1.0) -> dict:
    retained = first if retained is None else retained
    return {"run_id": run, "events": [event(number, minutes_ago) for number in range(first, last + 1)],
            "latest_sequence": last, "first_retained": retained,
            "dropped_events": retained - 1 if dropped is None else dropped, "truncated": False}


HEALTH = {"health": {"telemetry": {"healthy": True, "retained_events": 100, "dropped_events": 7}}}


def test_events_that_leave_the_log_are_no_loss():
    assert extends(page(1, 10), page(1, 10)) and extends(page(1, 10), page(1, 12))
    assert extends(page(1, 10), page(4, 13)) and extends(page(5, 14), page(8, 17))
    assert extends(page(1, 10), page(11, 20))  # every captured event left; nothing is missing between
    assert not extends(page(1, 10), page(12, 20))  # event 11 was never seen
    assert not extends(page(4, 13), page(1, 13))  # a log that grows backwards isn't the same log
    assert not extends(page(1, 10), page(1, 9)) and not extends(page(1, 10), page(1, 10, run="run-000002"))
    changed = page(4, 13)
    changed["events"][0]["event_type"] = "other"  # event 4, which the capture holds too
    assert not extends(page(1, 10), changed)
    holed = page(4, 13)
    del holed["events"][3]
    assert not extends(page(1, 10), holed)
    assert not extends(page(1, 10), page(1, 12, dropped=2))  # two events couldn't be recorded
    # A large log read from its newest events: the capture begins after what the system still holds.
    assert extends(page(301, 1200, retained=1), page(306, 1205, retained=1))
    assert not extends(page(301, 1200, retained=1), page(1203, 1205, retained=1))


def test_a_capture_without_a_gap_is_complete_whatever_it_begins_with():
    assert history_complete(page(1, 10), HEALTH, {}) and history_complete(page(8, 20), HEALTH, {})
    assert history_complete(page(301, 1200, retained=1) | {"dropped_events": 0},
                            {"health": {"telemetry": {"healthy": True, "retained_events": 1200, "dropped_events": 0}}}, {})
    holed = page(8, 20)
    del holed["events"][5]
    cut = page(8, 20)
    cut["events"].pop()
    for bad in (holed, cut, {**page(8, 20), "truncated": True}, page(8, 20, dropped=3), page(1, 10, dropped=1)):
        assert not history_complete(bad, HEALTH, {})
    telemetry = {**HEALTH["health"]["telemetry"]}
    for change in ({"healthy": False}, {"retained_events": 5}):
        assert not history_complete(page(8, 20), {"health": {"telemetry": {**telemetry, **change}}}, {})
    assert not unrecorded(page(8, 20)) and not unrecorded(page(8, 20, dropped=0)) and unrecorded(page(8, 20, dropped=9))


def test_what_a_capture_covers_of_its_window():
    start = NOW - timedelta(minutes=60)
    assert history(page(1, 10), start, NOW) == comparison.WHOLE_RUN
    older = page(1, 10)
    older["events"][0] = event(1, 90)
    assert history(older, start, NOW) == comparison.WHOLE_WINDOW  # the run is older than the window
    rolled = page(5, 14)
    assert history(rolled, start, NOW) == comparison.PART_WINDOW  # event 4 may have been in the window
    rolled["events"][0] = event(5, 61)
    assert history(rolled, start, NOW) == comparison.WHOLE_WINDOW  # the log reaches back past the window
    ahead = page(1, 10)
    ahead["events"][-1] = event(10, -1)
    assert history(ahead, start, NOW) == comparison.INCOMPLETE  # dated after the capture
    assert history(page(1, 0), start, NOW) == comparison.WHOLE_RUN


def test_health_agrees_whatever_the_log_holds():
    def health(retained, dropped, met=True):
        return {"healthy": met, "telemetry": {"healthy": True, "retained_events": retained, "dropped_events": dropped}}
    assert same_health(health(10, 0), health(1024, 3)) and not same_health(health(10, 0), health(10, 0, met=False))


def test_a_connector_that_names_no_history_still_needs_the_whole_run():
    assert comparison.history_of([1, 2], {"latest_sequence": 2}) == comparison.WHOLE_RUN
    assert comparison.history_of([2], {"latest_sequence": 2}) == comparison.INCOMPLETE
    assert comparison.history_of([2], {"latest_sequence": 2, "history": "anything"}) == comparison.INCOMPLETE
    assert comparison.history_of([2], {"latest_sequence": 2, "history": "whole_window"}) == comparison.WHOLE_WINDOW


@pytest.mark.parametrize("held, visible, passes, said", [
    (comparison.WHOLE_RUN, True, True, "complete and current"),
    (comparison.WHOLE_WINDOW, True, True, "complete and current"),
    (comparison.WHOLE_WINDOW, False, False, "an approved change may have been recorded before the window"),
    (comparison.PART_WINDOW, True, False, autonomy.PART_EVIDENCE),
    (comparison.INCOMPLETE, True, False, "incomplete or changed"),
])
def test_an_automatic_action_needs_the_whole_window(held, visible, passes, said):
    proposal = {"action": "rate_limit_logins", "observed_comparison": {
        "candidates": [], "mission": {"mission_supported": True}, "history": held, "changes_visible": visible,
        "full_run_in_window": held == comparison.WHOLE_RUN}}

    class Catalog:
        AUTONOMY_ELIGIBLE = frozenset()

        @staticmethod
        def forward(name):
            return None
    result = autonomy.gate(mode=autonomy.ON, store_available=True, policy={}, policy_pinned=True, proposal=proposal,
                           report={}, current=True, executing=False, ledger=[], now=NOW, catalog=Catalog)
    check = next(item for item in result["checks"] if item["check"] == "evidence_current")
    assert check["passed"] is passes and said in check["detail"]


def test_a_request_says_why_it_waits():
    automatic = {"gate": {"outcome": "automatic", "reasons": ["it fits the policy's automatic limits"]}}
    assert gate.why_waiting(automatic) == ["it fits the policy's automatic limits"]
    assert gate.why_waiting(automatic, {"reason": "the mission is not healthy"}) == [
        "within the automatic limits, but the mission is not healthy"]
    part = {"gate": {"outcome": "approval", "reasons": ["disable_account always needs your approval"]},
            "observed_comparison": {"history": comparison.PART_WINDOW}}
    assert gate.why_waiting(part, None) == ["disable_account always needs your approval", autonomy.PART_EVIDENCE]
    limited = {**automatic, "observed_comparison": {"history": comparison.PART_WINDOW}}
    assert gate.why_waiting(limited, {"reason": autonomy.PART_EVIDENCE}) == [
        f"within the automatic limits, but {autonomy.PART_EVIDENCE}"]


def outside(contract, token: str, action: str, target: str, operation: str, **fields) -> None:
    """A control applied outside Bounded Response, with the control token."""
    body = {"operation_id": operation, "target": target, "run_id": contract.run_id, **fields}
    reply = contract.handle("POST", f"/controls/{action}", {"Authorization": f"Bearer {token}"}, json.dumps(body).encode())
    assert reply[0] == 200, reply[1]


# ----- reading -----

def test_a_log_longer_than_the_pages_read_is_read_from_its_newest_events(tmp_path, monkeypatch):
    env = connected(tmp_path, NotesSystem(retained_events=5000))
    for _ in range(700):
        env.notes.read("key-staff")  # two events each
    client = env.connector.client
    run = env.notes.contract.run_id
    held = client.held_events(run)
    assert held["truncated"] is False and held["latest_sequence"] == 1400 and len(held["events"]) == 900
    assert held["events"][0]["sequence"] == 501 and held["first_retained"] == 1
    evidence = asyncio.run(env.connector.capture(60))
    assert len(evidence.data["events"]) == 900 and evidence.history() == comparison.PART_WINDOW
    env.notes.read("key-staff")
    assert asyncio.run(evidence.is_current())
    monkeypatch.setattr(contract_client, "MAX_PAGES", 20)
    assert len(client.held_events(run)["events"]) == 1402


def test_the_scan_keeps_its_own_control_when_its_event_leaves_the_log(tmp_path):
    env = connected(tmp_path, NotesSystem(retained_events=6))
    scanner, reader = env.connector.scanner(), env.connector.reader()
    made, report, client = proposed(env, "revoke_key", "key-ops", keyops_upload(env))
    scanner.scan(reader)
    grants = GrantAuthority(env.connector.grant_checks())
    grant = asyncio.run(grants.issue(made, report, client))
    executor = env.connector.executor(grants, RuntimeJournal(tmp_path / "journal"), journaled()[0])
    result = asyncio.run(executor.execute(grant, made, report, client))
    assert result["status"] == "verified", result
    mine = {"revoke_key": {"run_id": made["run_id"], "control_event_id": result["control_event_id"]}}
    for _ in range(4):
        scanner.scan(reader)
        for _ in range(2):
            env.notes.read("key-staff")
    scanner.events = scanner.events[-6:]  # what a scanner that started now would hold
    scan = scanner.scan(reader)
    assert scan["complete"] is True and scan["gap"] is False
    assert scan["events"][0]["sequence"] > sequence(result["control_event_id"])
    assert scan["control_events"]["revoke_key"] == result["control_event_id"]
    assert own(env.connector.manifest, mine, scan) == {"revoke_key": sequence(result["control_event_id"])}
    # Lifted and applied again by someone else: the system names the newer event, so it isn't ours.
    for number, action in enumerate(("restore_key", "revoke_key")):
        outside(env.notes.contract, NOTES_TOKEN, action, "key-ops", f"OP-00000000CC0{number}")
    for _ in range(4):
        env.notes.read("key-staff")
    scanner.events = []
    scan = scanner.scan(reader)
    assert own(env.connector.manifest, mine, scan) == {}


# ----- the loop on a long run (the sign-in app) -----

def ordinary(s, count: int) -> None:
    """Ordinary sign-ins, with a scan often enough to miss none."""
    for number in range(count):
        s.system.sign_in(*ALICE)
        if number % 20 == 0:
            tick(s.browser, s.app)
    tick(s.browser, s.app)


def test_a_run_older_than_its_window_acts_as_usual(s):
    tick(s.browser, s.app)
    s.system.now -= timedelta(minutes=80)
    s.system.sign_in(*ALICE)
    s.system.now += timedelta(minutes=80)
    s.system.failures(ATTACKER, 6)
    overview = analyze(s)
    assert overview["execution"]["status"] == "verified" and s.system.limits == {ATTACKER: 3}
    proposal = overview["response"]["proposal"]
    assert proposal["observed_comparison"]["history"] == comparison.WHOLE_WINDOW
    assert proposal["observed_comparison"]["full_run_in_window"] is False


def test_with_part_of_the_window_a_control_waits_for_approval_and_says_why(s):
    s.system.contract.retained_events = 40
    tick(s.browser, s.app)
    ordinary(s, 60)
    s.choice.update(ambient_between=True)  # the log moves while the analysis runs, too
    s.system.failures(ATTACKER, 6)
    overview = analyze(s)
    assert s.calls == ["investigation", "response"] and s.system.limits == {}
    response = overview["response"]
    assert response["proposal"]["observed_comparison"]["history"] == comparison.PART_WINDOW
    assert response["autonomy"]["reason"] == autonomy.PART_EVIDENCE
    assert any("no longer holds the window's oldest events" in line
               for line in response["proposal"]["observed_comparison"]["uncertainties"])
    rows = terminal.waiting_in(agent_for(s))
    assert [row["why"] for row in rows] == [f"within the automatic limits, but {autonomy.PART_EVIDENCE}"]
    ordinary(s, 10)  # ordinary work goes on, and pushes the capture's oldest events out
    said = []
    assert terminal.approve(rows[0]["id"], Asker({}, interactive=False, assume_yes=True), said.append,
                            found=[agent_for(s)], sleep=lambda seconds: time.sleep(0.05)) == 0, said
    assert s.system.limits == {ATTACKER: 3}


def test_a_flood_that_replaces_the_whole_capture_leaves_the_request_stale(s):
    s.system.contract.retained_events = 40
    tick(s.browser, s.app)
    ordinary(s, 60)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    proposal = s.browser.get("/api/response").json()["proposal"]
    for _ in range(90):  # more than the log holds, so events between the capture and now are gone
        s.system.sign_in(*ALICE)
    exact = {key: proposal[key] for key in ("proposal_id", "action", "target")}
    reply = s.browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True})
    # stale: nothing applied, and (DASH-11) the request is read again for a new approval instead of refused
    assert reply.status_code == 202 and reply.json()["renewing"] is True and s.system.limits == {}


def disabled_account(s) -> str:
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures("198.51.100.8", 6)
    analyze(s)
    action_id = s.browser.get("/api/response").json()["proposal"]["action_id"]
    said = []
    assert terminal.approve(action_id, Asker({}, interactive=False, assume_yes=True), said.append,
                            found=[agent_for(s)], sleep=lambda seconds: time.sleep(0.05)) == 0, said
    tick(s.browser, s.app)
    return action_id


def test_an_undo_works_after_the_controls_event_left_the_log(s):
    s.system.contract.retained_events = 40
    action_id = disabled_account(s)
    ordinary(s, 80)
    overview = s.browser.get("/api/overview").json()
    assert overview["restore"]["candidates"][0]["action_id"] == action_id
    said = []
    assert terminal.undo(action_id, said.append, found=[agent_for(s)]) == 0, said
    undo_id = said[-1].split()[2]
    assert s.system.disabled == {"dana"}  # it waits for approval like any undo
    assert terminal.approve(undo_id, Asker({}, interactive=False, assume_yes=True), said.append,
                            found=[agent_for(s)], sleep=lambda seconds: time.sleep(0.05)) == 0, said
    assert s.system.disabled == set()


def test_an_undo_is_refused_once_someone_else_changed_the_control(s):
    s.system.contract.retained_events = 40
    action_id = disabled_account(s)
    outside(s.system.contract, SIGNIN_TOKEN, "enable_account", "dana", "OP-00000000DD00")
    outside(s.system.contract, SIGNIN_TOKEN, "disable_account", "dana", "OP-00000000DD01", parameters={})
    ordinary(s, 80)
    said = []
    assert terminal.undo(action_id, said.append, found=[agent_for(s)]) == 1
    assert "can be undone now" in said[-1] and s.system.disabled == {"dana"}
    # It is listed as someone else's, with its own event, and the Execution agent refuses ours (Z4b).
    (row,) = s.browser.get("/api/rollback").json()["candidates"]
    assert row["origin"] == "outside" and row["target"] == "dana"
    record = {"run_id": s.system.contract.run_id, "action": "enable_account", "reverses": "disable_account",
              "target": "dana", "control_event_id": "sgn-000007"}
    executor = s.env.connector.executor(s.app.state.grants, None)
    assert s.browser.portal.call(executor.check_rollback, record) == "denied_foreign_control"


def test_the_scan_stays_complete_on_a_long_run(s):
    s.system.contract.retained_events = 40
    tick(s.browser, s.app)
    ordinary(s, 120)
    assert s.browser.get("/api/evidence").json()["complete"] is True
    assert log(s.browser, "warn") == []


def test_a_system_that_could_not_record_events_is_still_refused(tmp_path, monkeypatch):
    env = connect(tmp_path)
    for _ in range(3):
        env.system.sign_in(*ALICE)
    real = env.connector.client.read

    def lossy(route):
        answer = real(route)
        return {**answer, "dropped_events": 2} if route.startswith("/events") else answer
    monkeypatch.setattr(env.connector.client, "read", lossy)
    evidence = asyncio.run(env.connector.capture(60))
    assert not history_complete(evidence.data, {"health": evidence.health}, {})
    events = asyncio.run(evidence.call_tool("get_it_recent_events", {"minutes": 60, "limit": 10})).structured_content
    assert any("Incomplete event history" in line for line in events["limitations"])
