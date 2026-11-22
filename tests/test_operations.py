"""Durable operations and the writer lease (N7, decision D17).

Every control, undo and repair is written before it is dispatched, marked dispatched under the
lease immediately before its write, and settled as it ends. A stopped server's unsettled operation
is reconciled through the connector's read-only lookup and never sent again; one instance writes.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
from starlette.testclient import TestClient

import server
from integrations.warehouse import actions
from integrations.warehouse import operations as warehouse_operations
from integrations.warehouse.adapter import events_path, read_run_events
from product.agent_store import AgentStore
from product.operations import LEASE_TTL, Lease, OperationLog
from test_dashboard_watch import exact, tick
from test_restart import restartable  # noqa: F401 - the dashboard over one store, restarted at will
from test_warehouse_executor import lab  # noqa: F401 - the vendored lab in process
from warehouse_e2e import approve
from webapp import deps

T0 = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc)
RESTRICT, ALLOW = "restrict_network_flow", "allow_network_flow"


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


def journal(path, clock):
    store = AgentStore(path)
    lease = Lease(store, clock=clock)
    return store, lease, OperationLog(store, lease, clock=clock)


def begin(log, action=RESTRICT, subject="DEC-1"):
    return log.begin(kind="control", subject_id=subject, action=action, target=actions.REGISTRY[action].target,
                     run_id="a" * 24, authorized_by="operator")


# ----- the store: the lease and the journal

def test_the_lease_lets_one_instance_write_until_it_lapses_or_is_released(tmp_path):
    clock = Clock()
    path = tmp_path / "agent.sqlite3"
    first, second = Lease(AgentStore(path), clock=clock), Lease(AgentStore(path), clock=clock)
    assert first.hold() and not second.hold()
    assert second.view() == {"held": False, "instance": second.holder[:6], "expires_at": None,
                             "other_expires_at": (T0 + LEASE_TTL).isoformat(), "other_agent": False}
    clock.now += timedelta(seconds=10)
    assert first.hold()  # renewed until T0+40s
    clock.now += timedelta(seconds=25)
    assert not second.hold()
    clock.now += timedelta(seconds=10)  # T0+45s: the first instance stopped renewing, so it lapsed
    assert second.hold() and not first.hold()
    second.release()
    assert first.hold()
    assert Lease(None, clock=clock).hold() is False  # no store, no lease


def test_an_operation_is_written_before_dispatch_and_settled_once(tmp_path):
    clock = Clock()
    store, lease, log = journal(tmp_path / "agent.sqlite3", clock)
    assert lease.hold()
    operation = begin(log)
    assert operation.startswith("OP-") and [row["state"] for row in log.unsettled()] == ["started"]
    assert begin(log, subject="DEC-2") is None  # nothing new while one is unsettled
    assert log.dispatcher(operation)(RESTRICT, 41) is True
    row = log.unsettled()[0]
    assert row["state"] == "dispatched" and row["dispatched_at"] == T0.isoformat()
    assert row["dispatches"] == [{"action": RESTRICT, "sequence": 41, "at": T0.isoformat()}]
    assert log.finish(operation, {"status": "verified", "reason": "verified", "control_event_id": "evt-000042"})
    assert log.unsettled() == [] and not log.finish(operation, {"status": "failed"})  # settled once
    settled = log.recent(1)[0]
    assert (settled["state"], settled["outcome"], settled["control_event_id"]) == ("finished", "verified", "evt-000042")
    assert begin(log, subject="DEC-3") is not None  # the next one may start


def test_a_dispatch_needs_the_lease_in_its_own_transaction(tmp_path):
    clock = Clock()
    path = tmp_path / "agent.sqlite3"
    store, lease, log = journal(path, clock)
    assert lease.hold()
    operation = begin(log)
    clock.now += LEASE_TTL + timedelta(seconds=1)  # this instance stalled; another took over
    assert Lease(AgentStore(path), clock=clock).hold()
    assert log.dispatcher(operation)(RESTRICT, 41) is False
    assert log.unsettled()[0]["state"] == "started" and log.unsettled()[0]["dispatches"] == []


# ----- the executor's hook

def test_the_executor_sends_nothing_unless_the_write_is_recorded(lab):
    executor, grant, proposal, report, evidence = asyncio.run(approve(lab, RESTRICT))
    executor.before_write = lambda action, sequence: False
    result = asyncio.run(executor.execute(grant, proposal, report, evidence))
    assert result["status"] == "denied" and result["reason"] == "denied_not_recorded"
    assert [operation for operation, _ in lab.transport.sent if operation in actions.REGISTRY] == []


def test_the_executor_records_each_write_with_the_sequence_before_it(lab):
    executor, grant, proposal, report, evidence = asyncio.run(approve(lab, RESTRICT))
    seen = []
    executor.before_write = lambda action, sequence: seen.append((action, sequence)) or True
    result = asyncio.run(executor.execute(grant, proposal, report, evidence))
    assert result["status"] == "verified" and seen == [(RESTRICT, evidence.data["latest_sequence"])]


# ----- the warehouse lookup, read-only

def latest(lab):
    return read_run_events(lambda after: lab.transport.reader(events_path(after)))["latest_sequence"]


def control(lab, action):
    lab.orders.operator("/control", {"run_id": lab.run, "action": action, "target": actions.REGISTRY[action].target})


def operation(lab, *steps, run=None):
    return {"operation_id": "OP-1", "kind": "control", "run_id": run or lab.run,
            "dispatches": [{"action": action, "sequence": sequence} for action, sequence in steps]}


def test_the_lookup_says_whether_a_dispatched_write_took_effect(lab):
    before = latest(lab)
    found = warehouse_operations.lookup(lab.transport.reader, operation(lab, (RESTRICT, before)))
    assert (found["verdict"], found["in_effect"]) == ("not_applied", False)
    control(lab, RESTRICT)
    found = warehouse_operations.lookup(lab.transport.reader, operation(lab, (RESTRICT, before)))
    assert (found["verdict"], found["in_effect"]) == ("applied", True)
    assert found["control_event_id"] == f"evt-{before + 1:06d}" and "never verified" in found["detail"]
    # Dispatched after the control's event: in effect, but nothing ties it to this operation.
    found = warehouse_operations.lookup(lab.transport.reader, operation(lab, (RESTRICT, latest(lab))))
    assert (found["verdict"], found["in_effect"]) == ("unknown", True)
    middle = latest(lab)
    control(lab, ALLOW)  # its own rollback, dispatched next
    found = warehouse_operations.lookup(lab.transport.reader, operation(lab, (RESTRICT, before), (ALLOW, middle)))
    assert (found["verdict"], found["in_effect"]) == ("reversed", False)
    found = warehouse_operations.lookup(lab.transport.reader, operation(lab, (RESTRICT, before), run="b" * 24))
    assert found["verdict"] == "unknown" and "another run" in found["detail"]
    assert lab.transport.sent == []  # the lookup only reads


# ----- through the dashboard: journaled, reconciled after a restart, one writer

def test_an_approved_control_is_journaled_from_dispatch_to_its_outcome(lab, restartable):
    start, _, store = restartable
    browser, app = start()
    tick(browser, app)
    tick(browser, app)  # the helper steps, analyzed: the restriction waits for approval
    proposal = browser.get("/api/response").json()["proposal"]
    assert browser.post("/api/response/review", json={**exact(proposal), "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    recent = browser.get("/api/overview").json()["operations"]["recent"]
    assert len(recent) == 1 and recent[0]["state"] == "finished" and recent[0]["outcome"] == "verified"
    assert (recent[0]["kind"], recent[0]["action"], recent[0]["subject_id"]) == ("control", RESTRICT,
                                                                                proposal["proposal_id"])
    assert recent[0]["dispatched_at"] and recent[0]["control_event_id"].startswith("evt-")
    assert store.unsettled_operations() == []


def stopped_mid_write(app, lab, *, applied):
    """What a server killed during a write leaves: an operation dispatched, its write sent or not."""
    log = app.state.dashboard.operations
    operation_id = log.begin(kind="control", subject_id="DEC-STOPPED", action=RESTRICT,
                             target=actions.REGISTRY[RESTRICT].target, run_id=lab.run, authorized_by="operator")
    assert log.dispatcher(operation_id)(RESTRICT, latest(lab))
    if applied:
        control(lab, RESTRICT)
    return operation_id


def test_a_write_a_stopped_server_sent_is_reconciled_and_never_sent_again(lab, restartable):
    start, _, store = restartable
    browser, app = start()
    operation_id = stopped_mid_write(app, lab, applied=True)
    browser, app = start()  # the next server reconciles at startup
    view = browser.get("/api/overview").json()
    settled = view["operations"]["recent"][0]
    assert (settled["operation_id"], settled["state"], settled["verdict"]) == (operation_id, "reconciled", "applied")
    assert view["operations"]["reconcile_pending"] is False and view["autonomy"]["writes_allowed"] is True
    note = next(text for text in (entry["text"] for entry in view["log"]) if text.startswith("reconciled OP-"))
    assert "applied" in note and "a control outside the agent, which you may lift" in note
    assert note.endswith("nothing was sent again")
    assert lab.transport.sent == []  # reconciled by reading; the restriction was never resent
    audit = [entry for entry in lab.journal.tail("audit", 20) if entry["event_type"] == "operation_reconciled"]
    assert len(audit) == 1 and json.loads(audit[0]["details"])["verdict"] == "applied"
    tick(browser, app)
    assert browser.get("/api/watch").json()["last_scan"]["outside"] == [RESTRICT]  # not the agent's verified own


def test_a_write_never_sent_is_settled_without_a_lookup(lab, restartable, monkeypatch):
    start, _, store = restartable
    browser, app = start()
    log = app.state.dashboard.operations
    log.begin(kind="control", subject_id="DEC-UNSENT", action=RESTRICT, target=actions.REGISTRY[RESTRICT].target,
              run_id=lab.run, authorized_by="operator")
    asked = []
    monkeypatch.setattr(type(app.state.connector), "lookup", lambda self, op: asked.append(op))
    browser, app = start()
    settled = browser.get("/api/overview").json()["operations"]["recent"][0]
    assert (settled["state"], settled["outcome"], settled["verdict"]) == ("abandoned", "not_dispatched", "not_applied")
    assert asked == [] and lab.transport.sent == []


def test_until_it_is_reconciled_nothing_new_runs(lab, restartable, monkeypatch):
    start, _, store = restartable
    browser, app = start()
    stopped_mid_write(app, lab, applied=False)
    connector = type(app.state.connector)
    readable = connector.lookup

    async def unreadable(self, op):
        raise OSError("the lab is down")
    monkeypatch.setattr(connector, "lookup", unreadable)
    browser, app = start()
    tick(browser, app)
    tick(browser, app)  # the helper steps are analyzed; the restriction can't run yet
    overview = browser.get("/api/overview").json()
    assert overview["operations"]["reconcile_pending"] is True
    assert "not reconciled yet" in overview["autonomy"]["write_refusal"]
    proposal = overview["response"]["proposal"]
    refused = browser.post("/api/response/review", json={**exact(proposal), "choice": "approve"})
    assert refused.status_code == 409 and "not reconciled yet" in refused.json()["error"]
    monkeypatch.setattr(connector, "lookup", readable)  # the lab answers again: the next scan settles it
    tick(browser, app)
    overview = browser.get("/api/overview").json()
    assert overview["operations"]["recent"][0]["verdict"] == "not_applied"
    assert overview["autonomy"]["write_refusal"] is None
    assert [operation for operation, _ in lab.transport.sent if operation in actions.REGISTRY] == []


def test_a_second_instance_on_the_same_store_observes_only(lab, tmp_path, monkeypatch):
    path = tmp_path / "agent.sqlite3"
    monkeypatch.setattr(deps, "open_store", lambda: AgentStore(path))
    first, second = server.create_app(watch_loop=False), server.create_app(watch_loop=False)
    with TestClient(first, base_url="http://127.0.0.1:8000") as one, \
            TestClient(second, base_url="http://127.0.0.1:8000") as two:
        one.headers["X-Dashboard-Token"] = first.state.dashboard_token
        two.headers["X-Dashboard-Token"] = second.state.dashboard_token
        assert one.get("/api/overview").json()["autonomy"]["writes_allowed"] is True
        view = two.get("/api/overview").json()
        assert view["autonomy"]["writes_allowed"] is False and view["operations"]["lease"]["held"] is False
        assert view["autonomy"]["write_refusal"].startswith("Another agent instance holds the writer lease")
        assert view["operations"]["lease"]["other_expires_at"]
        first.state.dashboard.shutdown()  # the first stops cleanly and releases it
        assert two.get("/api/overview").json()["autonomy"]["writes_allowed"] is True
