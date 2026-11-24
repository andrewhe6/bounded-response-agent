"""The warehouse connector on a long run (Z5a, D48), on the vendored lab in process.

It judges the analysis's window as the contract connector does (D45): events that only left the lab's log
are no gap, an automatic action needs the whole window (and the watch's record of the run, for its
approved changes), and on part of it a control needs approval. Until now it needed the whole run, so
after an hour or 1,024 events every control waited for a new run.
"""

import asyncio
from collections import deque
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from comparison_cases import CASES
from fakes import FakeModel, final_report, settings
from dashboard import exact, log, quiet, restore, tick, watched  # noqa: F401 - a fixture
from integrations.warehouse import operations
from integrations.warehouse.adapter import events_path, gapless, read_run_events, WarehouseEvidence
from integrations.warehouse.executor import since, Stopped, WarehouseExecutor
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from integrations.warehouse.response import carry, comparison
from product import investigation
from product.comparison import HISTORY_LIMITS, INCOMPLETE, PART_WINDOW, WHOLE_RUN, WHOLE_WINDOW
from product.gate import why_waiting
from product.investigation import InvestigationRunner
from warehouse_grants import WarehouseGrantAuthority
from warehouse_lab import lab  # noqa: F401 - a fixture
from warehouse_model import decisive, generic_comparison
from warehouse_reads import default_controls
from webapp import deps

BASELINE = ReferenceStore().lookup("baselines", "BASE-WH-ORDERS")["record"]


def age(lab, minutes=90):
    """Every event so far happened `minutes` earlier; the lab's own order is kept."""
    for event in lab.orders.events:
        event["timestamp"] = (datetime.fromisoformat(event["timestamp"]) - timedelta(minutes=minutes)).isoformat()


def helper(lab, count=1):
    for _ in range(count):
        lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "helper"})


def shorten(lab, monkeypatch):
    """The lab keeps 256 events (the older contract's limit), so a test needn't make 1,024."""
    monkeypatch.setattr(lab.service, "RETENTION", 256)
    lab.orders.events = deque(lab.orders.events, maxlen=256)


def fill(lab, monkeypatch, steps=45):
    """A run longer than the lab's log."""
    shorten(lab, monkeypatch)
    for _ in range(steps):
        lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "bulk"})
    tail = lab.transport.reader("/events?limit=100&after=0")
    assert tail["dropped_events"] > 0, tail["latest_sequence"]
    return tail


def read(lab):
    return read_run_events(lambda after: lab.transport.reader(events_path(after)))


def evidence(lab, minutes=60):
    lab.refs.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    return asyncio.run(WarehouseEvidence(lab.transport.reader, ReferenceStore(lab.refs)).capture(minutes))


# ----- reading -----

def test_the_log_is_read_from_its_oldest_event_when_older_ones_left_it(lab, monkeypatch):
    tail = fill(lab, monkeypatch)
    data = read(lab)
    assert gapless(data) and len(data["events"]) == 256 and data["dropped_events"] == tail["dropped_events"]
    assert data["events"][0]["event_id"] == f"evt-{tail['dropped_events'] + 1:06d}"
    held = evidence(lab)
    assert held.history() == PART_WINDOW and asyncio.run(held.is_current())
    assert len(asyncio.run(WarehouseExecutor(WarehouseGrantAuthority(), lab.transport, lab.journal).snapshot(lab.run)
                           )["data"]["events"]) == 256


def test_an_event_dropped_while_paging_is_incomplete(lab, monkeypatch):
    fill(lab, monkeypatch)
    paged = []

    def moving(after):
        if after and not paged:  # one more event lands between two pages, so the oldest leaves the log
            paged.append(after)
            helper(lab)
        return lab.transport.reader(events_path(after))
    assert read_run_events(moving)["truncated"] is True


@pytest.mark.parametrize("change", [{"truncated": True}, {"dropped_events": 1}, {"latest_sequence": 9}])
def test_a_gap_is_a_gap(lab, change):
    data = read(lab)
    assert gapless(data) and not gapless({**data, **change}) and not gapless({**data, "events": data["events"][1:]})
    assert not gapless({**data, "events": [*data["events"][:2], data["events"][3], data["events"][2], *data["events"][4:]]})


def test_what_a_capture_covers_of_its_window(lab, monkeypatch):
    assert evidence(lab).history() == WHOLE_RUN
    age(lab)
    helper(lab)
    held = evidence(lab)
    assert held.history() == WHOLE_WINDOW and len(held.window_events()) < len(held.data["events"])
    result = asyncio.run(held.call_tool("get_it_recent_events", {"minutes": 60, "limit": 100})).structured_content
    assert "The run has events older than this window; they aren't listed." in result["limitations"]
    held.data["events"][-1]["timestamp"] = "2000-01-01T00:00:00+00:00"  # dated before the window, recorded last
    assert held.history() == INCOMPLETE
    lab.orders.events[-1]["timestamp"] = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    later = evidence(lab)
    assert later.history() == INCOMPLETE  # dated after the capture's end


def test_the_watchs_scan_stays_complete_once_events_leave_the_log(lab, monkeypatch):
    from integrations.warehouse.watch import Scanner
    scanner = Scanner()
    assert scanner.scan(lab.transport.reader)["complete"] is True
    shorten(lab, monkeypatch)
    for _ in range(45):
        lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "bulk"})
        scan = scanner.scan(lab.transport.reader)
        assert scan["complete"] is True and scan["gap"] is False
    assert scan["events"][0]["event_id"] != "evt-000001"
    late = Scanner()
    late.run_id, late.sequence = lab.run, 1
    assert late.scan(lab.transport.reader)["complete"] is False  # events left the log unseen


# ----- through the dashboard -----

@pytest.fixture
def long(watched, monkeypatch):
    """The dashboard, with an Investigation that cites the window's newest event."""
    browser, app, caps, _ = watched

    async def newest(client, run_id, minutes, progress):
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        cited = [client.evidence.window_events()[-1]["event_id"]] if client.evidence.window_events() else ["evt-000001"]
        report = final_report(event_ids=cited, reference_ids=["BASE-WH-ORDERS"], risk_level="needs_review",
                              response_review=True)
        return await InvestigationRunner(FakeModel(report), client, effective, progress).run(run_id=run_id, minutes=minutes)
    monkeypatch.setattr(deps, "run_live_investigation", newest)
    return browser, app


def test_a_run_older_than_an_hour_acts_as_usual(lab, long):
    browser, app = long
    age(lab)
    tick(browser, app)
    tick(browser, app)  # what was flagged is older than the window
    helper(lab)
    tick(browser, app)
    tick(browser, app)
    overview = browser.get("/api/overview").json()
    made = overview["response"]["proposal"]
    assert made["observed_comparison"]["history"] == WHOLE_WINDOW and made["observed_comparison"]["changes_visible"] is True
    assert overview["response"]["operator_choice"] == "policy", overview["response"]["autonomy"]
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/executor").json()["status"] == "verified" and lab.labs["gateway"].restricted is True
    tick(browser, app)
    quiet(app)  # and its undo
    tick(browser, app)
    assert restore(browser, app)["status"] == "restored" and lab.labs["gateway"].restricted is False


def test_without_the_whole_run_seen_an_older_change_may_be_unseen_so_it_needs_approval(lab, long):
    browser, app = long
    age(lab)
    tick(browser, app)
    tick(browser, app)
    app.state.watch.run_notes = {**app.state.watch.run_notes, "complete": False}
    helper(lab)
    tick(browser, app)
    tick(browser, app)
    response = browser.get("/api/response").json()
    assert response["operator_choice"] is None
    assert response["autonomy"]["reason"] == "an approved change may have been recorded before the window of evidence"
    reply = browser.post("/api/response/review", json={**exact(response["proposal"]), "choice": "approve", "execute": True})
    assert reply.status_code == 200, reply.text
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/executor").json()["status"] == "verified"


def test_on_part_of_the_window_a_control_needs_approval_and_says_so(lab, long, monkeypatch):
    browser, app = long
    tick(browser, app)
    shorten(lab, monkeypatch)
    for _ in range(45):
        lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "bulk"})
        if _ % 5 == 0:
            tick(browser, app)
    helper(lab)
    for _ in range(3):
        tick(browser, app)
    response = browser.get("/api/response").json()
    made = response["proposal"]
    assert made["observed_comparison"]["history"] == PART_WINDOW, made["observed_comparison"]["history"]
    assert HISTORY_LIMITS[PART_WINDOW][0] in made["observed_comparison"]["uncertainties"]
    assert response["operator_choice"] is None
    assert any("the system no longer holds the whole window of evidence" in line
               for line in why_waiting(made, response["autonomy"]))
    reply = browser.post("/api/response/review", json={**exact(made), "choice": "approve", "execute": True})
    assert reply.status_code == 200, reply.text
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/executor").json()["status"] == "verified", browser.get("/api/executor").json()
    assert not any("run history is incomplete" in line for line in log(browser))


# ----- the Execution agent -----

def snapshot(first, last, dropped=None):
    events = [{"event_id": f"evt-{i:06d}"} for i in range(first, last + 1)]
    return {"data": {"events": events, "latest_sequence": last, "dropped_events": first - 1 if dropped is None else dropped}}


def test_what_both_reads_hold_must_be_equal_and_the_new_events_are_those_after():
    assert [e["event_id"] for e in since(snapshot(1, 5), snapshot(1, 7))] == ["evt-000006", "evt-000007"]
    assert [e["event_id"] for e in since(snapshot(3, 8), snapshot(5, 10))] == ["evt-000009", "evt-000010"]
    changed = snapshot(1, 7)
    changed["data"]["events"][2] = {"event_id": "evt-000003", "changed": True}
    for after in (changed, snapshot(1, 4), snapshot(1, 7, dropped=-1)):
        with pytest.raises(Stopped):
            since(snapshot(1, 5), after)
    with pytest.raises(Stopped):
        since(snapshot(5, 8), snapshot(3, 9))  # a log that grew backwards is another log


def test_a_lost_operation_is_found_after_older_events_left_the_log(lab, monkeypatch):
    fill(lab, monkeypatch)
    before = read(lab)["latest_sequence"]
    lab.orders.operator("/control", {"run_id": lab.run, "action": "restrict_network_flow",
                                     "target": "workstation-07/warehouse-helper>archive.example.test"})
    operation = {"run_id": lab.run, "dispatches": [{"action": "restrict_network_flow", "sequence": before}]}
    assert operations.lookup(lab.transport.reader, operation)["verdict"] == "applied"
    operation["dispatches"][0]["sequence"] = 1  # it was dispatched before the oldest event the lab still holds
    assert operations.lookup(lab.transport.reader, operation)["verdict"] == "unknown"


def test_an_undo_needs_its_controls_event_in_the_log(lab, monkeypatch):
    """The lab's /controls doesn't name the event that last changed a control, so past 1,024 events it can't be told."""
    lab.orders.operator("/control", {"run_id": lab.run, "action": "restrict_network_flow",
                                     "target": "workstation-07/warehouse-helper>archive.example.test"})
    event = read(lab)["events"][-1]["event_id"]
    rollback = {"run_id": lab.run, "reverses": "restrict_network_flow", "action": "allow_network_flow",
                "target": "workstation-07/warehouse-helper>archive.example.test", "control_event_id": event}
    executor = WarehouseExecutor(WarehouseGrantAuthority(), lab.transport, lab.journal)
    assert asyncio.run(executor.check_rollback(rollback)) is None
    fill(lab, monkeypatch)
    assert asyncio.run(executor.check_rollback(rollback)) == "denied_not_own_control"


# ----- the comparison, and the engine that a manifest describes it to -----

def recorded(name):
    label, events, health, rules = next(case for case in CASES if case[0].startswith(name))
    return events["events"], health, rules


def compared(events, health, rules, latest, engine=False, **context):
    values = {"latest_sequence": latest, "run_id": health["run_id"], "health": health, "rules": rules,
              "controls": default_controls(health["run_id"]), "mission_dependencies": [], **context}
    if not engine:
        return comparison(events, BASELINE, values)
    numbered = [{**event, "sequence": int(event["event_id"][4:])} for event in events]
    carried = context.get("carried") or {}
    run = carried.get("run") and {**carried["run"], "changes": [{**event, "sequence": int(event["event_id"][4:])}
                                                               for event in carried["run"]["changes"]]}
    from warehouse_model import MODEL, state
    return MODEL.compare(numbered, BASELINE, {
        "state": state(values), "run_id": values["run_id"], "latest_sequence": latest, "dependencies": [],
        "anomalies": None, "controls": values["controls"], "history": context.get("history"),
        "answered": carried.get("answered"), "earlier": run})


def notes(events, run):
    kept = None
    for start in range(0, len(events), 4):
        kept = carry(kept, {"run_id": run, "new": events[start:start + 4], "gap": False, "complete": True})
    return kept


def test_an_older_change_covers_its_activity_and_the_engine_agrees():
    events, health, rules = recorded("W07")
    latest = len(events)
    kept = {"answered": [], "run": notes(events, health["run_id"])}
    assert kept["run"]["complete"] is True and kept["run"]["through"] == latest
    for start in (0, 5, 10, 20):
        held = WHOLE_RUN if start == 0 else WHOLE_WINDOW
        for carried in (None, kept):
            ours = compared(events[start:], health, rules, latest, history=held, carried=carried)
            theirs = compared(events[start:], health, rules, latest, engine=True, history=held, carried=carried)
            assert decisive(ours) == decisive(theirs), (start, bool(carried))
            assert ours["changes_visible"] is theirs["changes_visible"] is (start == 0 or carried is not None)
    covered = compared(events[10:], health, rules, latest, history=WHOLE_WINDOW, carried=kept)
    (change,) = covered["change_records"]
    assert change["event_id"] == "evt-000001" and change["scope_supported"] is True
    over = {"answered": [], "run": {**kept["run"], "requests": 10}}  # the change allows nine
    assert compared(events[10:], health, rules, latest, history=WHOLE_WINDOW, carried=over
                    )["change_records"][0]["checks"]["request_bound"] is False


def test_an_answered_flow_is_left_out_and_the_engine_agrees():
    for label, events, health, rules in CASES:
        if not events["events"]:
            continue
        listed, latest = events["events"], events["latest_sequence"]
        plain = compared(listed, health, rules, latest)
        if not plain["suspicious_flows"]:
            continue
        last = max(int(event_id[4:]) for event_id in plain["suspicious_request_ids"])
        for action in ("restrict_network_flow", "block_one_destination", "isolate_workstation"):
            record = {"action": action, "target": "t", "control_event_id": f"evt-{last + 1:06d}", "sequence": last + 1}
            for sequence in (last + 1, last):
                carried = {"answered": [{**record, "sequence": sequence}], "run": None}
                ours = compared(listed, health, rules, latest, carried=carried)
                theirs = compared(listed, health, rules, latest, engine=True, carried=carried)
                assert decisive(ours) == decisive(theirs) and ours["answered"] == [
                    {**item, "target": "t"} for item in theirs["answered"]], (label, action, sequence)
                if sequence == last:
                    assert len(ours["suspicious_flows"]) >= 1  # one request after the control: it counts
        return
    raise AssertionError("no recorded run has a suspicious flow")


def test_the_default_context_still_means_the_whole_run():
    events, health, rules = recorded("W02")
    partial = compared(events, health, rules, len(events) + 5)
    assert partial["history"] == INCOMPLETE and decisive(partial) == decisive(
        generic_comparison(events, BASELINE, {"latest_sequence": len(events) + 5, "run_id": health["run_id"], "health": health,
                                              "rules": rules, "controls": default_controls(health["run_id"])}))
