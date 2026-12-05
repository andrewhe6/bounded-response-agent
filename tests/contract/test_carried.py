"""What the watch carries over from earlier in a run (Z5c, Z5f; D48).

Activity already answered: the flagged events of a unit that all came before a verified control which
stopped it, when its follow-up found it contained, are left out of the comparison, until something flags
the unit again. Approved changes: the watch keeps a run's changes and its counts of requests and receipts,
so a change older than the window still covers its activity. Both are frozen into the capture and bound by
its digest; without every event of the run seen, nothing is carried over.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import timedelta

import pytest

from comparison_cases import CASES
from dashboard import log, tick
from integrations.warehouse.reference import WarehouseReferenceStore
from product import autonomy, comparison
from product.carried import frozen as frozen_carried, MAX_CHANGES
from signin_dashboard import analyze, ATTACKER, follow_investigation
from signin_dashboard import s  # noqa: F401 - a fixture
from warehouse_model import MODEL, state
from warehouse_reads import default_controls
from webapp import deps

SECOND = "198.51.100.44"
BASELINE = WarehouseReferenceStore().lookup("baselines", "BASE-WH-ORDERS")["record"]


# ----- answered activity (Z5f), through the sign-in app's dashboard -----

@pytest.fixture
def limited(s):
    """An automatic rate limit on the first client, verified; the watch's clock is the test's."""
    clock = [s.app.state.watch.clock()]
    s.app.state.watch.clock = lambda: clock[0]
    s.clock = clock
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    assert s.system.limits == {ATTACKER: 3}
    return s


def follow_up(s):
    """The settle period passes; the follow-up runs (the fixture's report has no finding, so Detection's check decides)."""
    s.clock[0] += timedelta(seconds=31)
    tick(s.browser, s.app)
    for name in ("analysis_task", "executor_task"):
        task = getattr(s.app.state, name, None)
        if task is not None and not task.done():
            s.browser.portal.call(lambda: task)
    tick(s.browser, s.app)
    return s.app.state.dashboard.last_follow_up["finding"]


def second_client(s, client=SECOND, user="bob"):
    s.choice.update(action="rate_limit_logins", target=client)
    s.system.failures(client, 6, user=user)
    return analyze(s)


def test_the_next_clients_limit_is_automatic_once_the_first_is_found_contained(limited):
    """Found live (section X): the contained client still counted, so the next limit waited for approval."""
    s = limited
    assert follow_up(s) == "contained"
    s.system.tick(400)  # its limit runs out, so nothing holds it any more
    (record,) = s.app.state.dashboard.answered
    assert (record["action"], record["target"]) == ("rate_limit_logins", ATTACKER)
    overview = second_client(s)
    made = overview["response"]["proposal"]
    assert s.system.limits == {SECOND: 3}, overview["response"]["autonomy"]
    (left,) = made["observed_comparison"]["answered"]
    assert (left["action"], left["target"], left["unit"]) == ("rate_limit_logins", ATTACKER, f"client {ATTACKER}")
    assert left["event_ids"] and left["control_event_id"] == record["control_event_id"]
    assert comparison.ANSWERED in made["observed_comparison"]["uncertainties"]  # it says so, to the model and on the card
    limit = next(item for item in made["observed_comparison"]["candidates"] if item["action"] == "rate_limit_logins")
    assert limit["targets"] == [SECOND] and limit["would_stop_observed_activity"] is True


def test_before_its_follow_up_the_first_client_still_counts(limited):
    s = limited
    s.app.state.dashboard.follow_ups.clear()
    tick(s.browser, s.app)  # past the Execution agent's own events
    s.system.tick(400)
    overview = second_client(s)
    assert s.system.limits == {} and overview["response"]["proposal"]["observed_comparison"]["answered"] == []
    assert "it would not stop every observed suspicious flow" in overview["response"]["autonomy"]["reason"]


def test_a_client_that_is_flagged_again_counts_again(limited):
    s = limited
    assert follow_up(s) == "contained"
    s.system.tick(400)  # its limit runs out, and it starts again
    s.system.failures(ATTACKER, 6)
    s.choice.update(action="rate_limit_logins", target=ATTACKER)
    overview = analyze(s)
    compared = overview["response"]["proposal"]["observed_comparison"]
    assert compared["answered"] == [] and ATTACKER in next(
        item for item in compared["candidates"] if item["action"] == "rate_limit_logins")["targets"]
    assert s.system.limits == {ATTACKER: 3}  # limited again, as any client


def test_a_follow_up_that_found_it_continuing_answers_nothing(limited):
    s = limited
    tick(s.browser, s.app)
    for _ in range(70):
        s.system.sign_in("dana", "wrong-password", ATTACKER)  # more of the same, past the limit
        s.system.tick(1)
    tick(s.browser, s.app)
    finding = follow_up(s)
    assert (finding == "contained") is bool(s.app.state.dashboard.answered)


def test_the_accounts_the_contained_client_tried_are_left_out_for_every_option(limited):
    s = limited
    assert follow_up(s) == "contained"
    s.system.tick(400)
    overview = second_client(s, user="bob")
    disable = next(item for item in overview["response"]["proposal"]["observed_comparison"]["candidates"]
                   if item["action"] == "disable_account")
    assert disable["targets"] == ["bob"]  # dana was the first client's, and answered


def test_what_is_answered_survives_a_restart_and_ends_with_the_run(limited):
    s = limited
    follow_up(s)
    from webapp.state import ANSWERED_SETTING
    kept = s.app.state.store.get_setting(ANSWERED_SETTING)
    assert kept == s.app.state.dashboard.answered and len(kept) == 1
    frozen = frozen_carried({"answered": kept}, s.system.contract.run_id)
    assert frozen["answered"][0]["sequence"] == int(kept[0]["control_event_id"].rsplit("-", 1)[1])
    s.system.contract.new_run()
    assert frozen_carried({"answered": kept}, s.system.contract.run_id) == {"answered": [], "run": None}


def test_it_is_bound_by_the_captures_digest(limited):
    s = limited
    follow_up(s)
    connector = s.env.connector
    carried = {"answered": s.app.state.dashboard.answered, "run": None}
    plain = s.browser.portal.call(lambda: connector.capture(60))
    with_it = s.browser.portal.call(lambda: connector.capture(60, end=plain.end.isoformat(), carried=carried))
    assert plain.carried == {"answered": [], "run": None} and with_it.digest() != plain.digest()
    again = s.browser.portal.call(lambda: connector.response_capture(60, end=plain.end.isoformat(), base=with_it))
    assert again.carried == with_it.carried and again.digest() == with_it.digest()


@pytest.mark.parametrize("reported", [True, False])
def test_a_client_flagged_before_the_follow_up_gets_its_own_analysis(limited, monkeypatch, reported):
    """Found in section Z: the follow-up covered it, its finding was about the first client alone, and the
    second got no proposal."""
    s = limited
    working = deps.run_live_investigation
    if reported:  # the Investigation agent's own finding; else its reply is invalid and Detection's check decides
        monkeypatch.setattr(deps, "run_live_investigation", follow_investigation([{"finding": "contained"}], []))
    tick(s.browser, s.app)  # past the Execution agent's own events
    s.choice.update(action="rate_limit_logins", target=SECOND)
    s.system.failures(SECOND, 6, user="bob")
    assert follow_up(s) == "contained"
    assert any("wait for an analysis of their own" in line for line in log(s.browser, "agent"))
    monkeypatch.setattr(deps, "run_live_investigation", working)
    s.clock[0] += timedelta(seconds=31)  # past the pause after a follow-up that failed
    for _ in range(3):
        tick(s.browser, s.app)
    task = getattr(s.app.state, "executor_task", None)
    if task is not None and not task.done():
        s.browser.portal.call(lambda: task)
    assert s.system.limits == {ATTACKER: 3, SECOND: 3}


def test_a_follow_up_without_evidence_is_unchecked_never_contained(limited, monkeypatch):
    """Found in section Z: with no capture there were no events, so nothing was flagged, so it was `contained`."""
    s = limited

    async def fails(*args, **options):
        raise ValueError("The system changed while it was captured; analyze again.")
    monkeypatch.setattr(s.env.connector, "capture", fails)
    assert follow_up(s) == "unchecked" and s.app.state.dashboard.answered == []
    assert s.app.state.incidents.current is not None  # the incident stays open
    assert any("couldn't be checked" in line for line in log(s.browser, "warn"))


def test_an_undo_answers_nothing(s):
    dashboard = s.app.state.dashboard
    dashboard.note_answered({"kind": "undo", "action": "enable_account", "target": "dana", "run_id": "r",
                             "control_event_id": "sgn-000001"})
    dashboard.note_answered({"kind": "control", "action": "disable_account", "target": "dana", "run_id": None,
                             "control_event_id": "sgn-000001"})
    assert dashboard.answered == []


@pytest.mark.parametrize("bad", [None, [], {"answered": [1, {}, {"run_id": "r"}]}, {"answered": [{
    "run_id": "r", "action": "a", "target": "t", "control_event_id": "not-an-event"}]},
    {"run": {"run_id": "r", "complete": False}}, {"run": {"run_id": "r", "complete": True, "through": "1"}}])
def test_what_is_malformed_is_left_out(bad):
    assert frozen_carried(bad, "r") == {"answered": [], "run": None}


# ----- answered units of a comparison model (Z5f) -----

def warehouse(name):
    label, events, health, rules = next(case for case in CASES if case[0].startswith(name))
    return [{**event, "sequence": int(event["event_id"][4:])} for event in events["events"]], health


def compared(events, health, *, latest=None, history=None, **carried):
    return MODEL.compare(events, BASELINE, {
        "state": state({"controls": default_controls(health["run_id"]), "health": health}), "run_id": health["run_id"],
        "latest_sequence": latest or events[-1]["sequence"], "dependencies": [], "anomalies": None, "controls": None,
        **({"history": history} if history else {}), **carried})


def test_a_unit_whose_events_all_came_before_the_control_is_left_out():
    events, health = next((events, health) for events, health in (warehouse(case[0]) for case in CASES)
                          if events and compared(events, health)["suspicious_flows"])
    before = compared(events, health)
    last = max(int(event_id[4:]) for event_id in before["suspicious_request_ids"])
    record = {"action": "restrict_network_flow", "target": "x", "control_event_id": f"evt-{last + 1:06d}", "sequence": last + 1}
    after = compared(events, health, answered=[record])
    assert before["suspicious_flows"] and after["suspicious_flows"] == []
    assert after["answered"][0]["event_ids"] == before["suspicious_flows"][0]["event_ids"]
    assert all(not item["would_stop_observed_activity"] for item in after["candidates"])
    # One event after the control, or a control that doesn't stop the unit, and it counts as before.
    for still in ({**record, "sequence": last}, {**record, "action": "activate_backup"}, {**record, "action": "unknown"}):
        assert compared(events, health, answered=[still])["suspicious_flows"] == before["suspicious_flows"]


# ----- approved changes (Z5c) -----

def scan(events, run="run", **fields):
    return {"run_id": run, "new": events, "gap": False, "complete": True, **fields}


def notes_of(events, run):
    """The watch's record of a run, scanned a few events at a time."""
    notes = None
    for start in range(0, len(events), 5):
        notes = MODEL.carry(notes, scan(events[start:start + 5], run))
    return notes


def test_the_watch_keeps_a_runs_changes_and_counts():
    events, health = warehouse("W07")
    notes = notes_of(events, health["run_id"])
    whole = compared(events, health)
    assert notes["complete"] is True and notes["through"] == events[-1]["sequence"]
    assert [event["event_id"] for event in notes["changes"]] == [item["event_id"] for item in whole["change_records"]]
    assert notes["requests"] == whole["request_count"] and notes["receipts"] == len(whole["receipt_ids"])
    assert MODEL.carry(notes, scan(events[-3:], health["run_id"])) == notes  # each event once
    assert MODEL.carry(notes, scan(events[:2], "another-run"))["requests"] == 0  # another run starts over


@pytest.mark.parametrize("lose", ["an event", "a gap", "unhealthy", "its start", "too many"])
def test_a_run_not_wholly_seen_is_not_carried_over(lose):
    events, health = warehouse("W07")
    run = health["run_id"]
    if lose == "an event":
        notes = MODEL.carry(MODEL.carry(None, scan(events[:5], run)), scan(events[6:], run))
    elif lose == "a gap":
        notes = MODEL.carry(notes_of(events[:5], run), scan(events[5:], run, gap=True))
    elif lose == "unhealthy":
        notes = MODEL.carry(notes_of(events[:5], run), scan(events[5:], run, complete=False))
    elif lose == "its start":
        notes = notes_of(events[4:], run)
    else:
        change = next(event for event in events if event["event_type"] == "change_record")
        notes = MODEL.carry(None, scan([{**change, "sequence": number} for number in range(1, 40)], run))
        assert len(notes["changes"]) == MAX_CHANGES
    assert notes["complete"] is False
    notes = MODEL.carry(notes, scan([], run))
    assert notes["complete"] is False and frozen_carried({"run": notes}, run)["run"] is None  # lost for good
    assert compared(events[6:], health, history=comparison.WHOLE_WINDOW, earlier=notes)["changes_visible"] is False


def test_a_change_older_than_the_window_still_covers_its_activity():
    events, health = warehouse("W07")
    whole, window = compared(events, health), events[10:]
    alone = compared(window, health, history=comparison.WHOLE_WINDOW)
    assert alone["changes_visible"] is False and alone["change_records"] == []
    notes = notes_of(events, health["run_id"])
    kept = compared(window, health, history=comparison.WHOLE_WINDOW, earlier=notes)
    assert kept["changes_visible"] is True and kept["full_run_in_window"] is False
    (change,) = kept["change_records"]
    assert change["event_id"] == whole["change_records"][0]["event_id"] and change["checks"]["request_bound"] is True
    covered = [item["failed_preconditions"] for item in kept["candidates"] if item["action"] == "restrict_network_flow"]
    assert MODEL.covered_name in covered[0] or not kept["suspicious_flows"]
    assert any("the watch's own record of the run" in line for line in kept["uncertainties"])


def test_the_runs_count_must_be_within_the_changes_bound():
    events, health = warehouse("W07")
    notes = notes_of(events, health["run_id"])
    over = {**deepcopy(notes), "requests": 10}  # the change allows nine
    (change,) = compared(events[10:], health, history=comparison.WHOLE_WINDOW, earlier=over)["change_records"]
    assert change["checks"]["request_bound"] is False and change["scope_supported"] is False


def test_requests_since_the_last_scan_are_counted_too():
    events, health = warehouse("W07")
    run = health["run_id"]
    early = notes_of(events[:20], run)  # the capture holds newer events than the watch had seen
    kept = compared(events[10:], health, history=comparison.WHOLE_WINDOW, earlier=early)
    later = compared(events[10:], health, history=comparison.WHOLE_WINDOW, earlier=notes_of(events, run))
    assert kept["change_records"] == later["change_records"]
    # A record that ends before the capture begins leaves a hole, so nothing is carried over.
    assert compared(events[10:], health, history=comparison.WHOLE_WINDOW, earlier=notes_of(events[:5], run)
                    )["changes_visible"] is False


@pytest.mark.parametrize("visible,reason", [(True, None), (False, "an approved change may have been recorded before the window")])
def test_the_automatic_check_follows_it(visible, reason):
    events, health = warehouse("W07")
    checked = compared(events[10:], health, history=comparison.WHOLE_WINDOW,
                       earlier=notes_of(events, health["run_id"]) if visible else None)
    result = autonomy.gate(mode=autonomy.ON, store_available=True, policy={}, policy_pinned=True,
                           proposal={"action": "restrict_network_flow", "observed_comparison": checked}, report={}, current=True,
                           executing=False, ledger=[], now=__import__("datetime").datetime(2026, 11, 24, tzinfo=__import__("datetime").timezone.utc),
                           catalog=__import__("integrations.warehouse.actions", fromlist=["x"]))
    check = next(item for item in result["checks"] if item["check"] == "evidence_current")
    assert check["passed"] is visible and (reason is None or reason in check["detail"])


def test_the_log_of_the_first_limit_says_what_followed(limited):
    follow_up(limited)
    assert any("contained" in line for line in log(limited.browser, "agent"))


# ----- Bounded Response's own events (FIX-15) -----

def test_its_own_events_are_frozen_only_as_named_for_this_run():
    from product.carried import MAX_OWN, activity, own

    run = "RUN-1"
    named = {"run_id": run, "events": ["sgn-000012", "sgn-000003", "bad id", 7, "sgn-000012"]}
    assert frozen_carried({"own": named}, run)["own"] == ["sgn-000003", "sgn-000012"]  # by sequence, once each
    assert "own" not in frozen_carried({"own": {**named, "run_id": "RUN-2"}}, run)  # another run's: none
    assert "own" not in frozen_carried({"own": {"run_id": run, "events": []}}, run)  # none: the shape it always had
    assert frozen_carried({}, run) == {"answered": [], "run": None}
    many = {"run_id": run, "events": [f"sgn-{number:06d}" for number in range(MAX_OWN + 5)]}
    assert frozen_carried({"own": many}, run)["own"][0] == "sgn-000005"  # the newest
    carried = frozen_carried({"own": named}, run)
    assert own(carried) == {"sgn-000003", "sgn-000012"} and own(None) == frozenset()
    events = [{"event_id": "sgn-000002"}, {"event_id": "sgn-000003"}, {"event_id": "sgn-000004"}]
    assert activity(events, carried) == [{"event_id": "sgn-000002"}, {"event_id": "sgn-000004"}]
    assert activity(events, None) == events


def test_no_unit_is_made_of_its_own_events():
    """The declarative engine leaves Bounded Response's own events out of its units: a probe is no flow."""
    events, health = next((events, health) for events, health in (warehouse(case[0]) for case in CASES)
                          if events and compared(events, health)["suspicious_flows"])
    before = compared(events, health)
    probe = before["suspicious_flows"][0]["event_ids"]
    after = compared(events, health, own=probe)  # as if the Execution agent's probes had made them
    assert all(set(probe).isdisjoint(flow["event_ids"]) for flow in after["suspicious_flows"])
    assert after["request_count"] == before["request_count"]  # the system's counts stay as they are


def test_the_next_capture_names_its_own_events_to_the_model(limited):
    """On a contract system: the rate limit's own control event, as its executor named it, is carried into the next
    analysis's capture, bound by its digest, and the model's listing names it."""
    s = limited
    tick(s.browser, s.app)  # the scan after the write leaves its own events out, and keeps their names
    own = set(s.app.state.watch.named_own)
    assert own
    s.choice.update(action="continue_monitoring", target="")  # nothing changes, so the capture stays current
    s.system.failures(SECOND, 6, user="bob")
    analyze(s)
    evidence = s.app.state.dashboard.analysis_evidence
    assert own <= set(evidence.carried["own"])
    listing = s.browser.portal.call(evidence.call_tool, "get_it_recent_events",
                                    {"minutes": evidence.minutes, "limit": 100}).structured_content
    assert listing["made_by_bounded_response"] and set(listing["made_by_bounded_response"]) <= own
    assert any("made_by_bounded_response" in line for line in listing["limitations"])
    digest = evidence.digest()
    evidence.carried = {**evidence.carried, "own": []}
    assert evidence.digest() != digest  # bound by its digest
