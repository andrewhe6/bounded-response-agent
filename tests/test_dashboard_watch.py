"""The automatic watch through the dashboard server, on the vendored lab, with fake models."""

import asyncio
from dataclasses import replace
from pathlib import Path

import pytest
from starlette.testclient import TestClient

import monitor
import server
import warehouse_mcp
from decision import DecisionRunner
from monitor import MonitorRunner
from reference_store import ReferenceStore
from test_decision import FakeModel, final, settings
from test_warehouse import model_for
from test_warehouse_decision import selection
from test_warehouse_executor import lab  # noqa: F401 - the vendored lab in process
from warehouse_adapter import WarehouseEvidence
from warehouse_decision import WarehouseDecisionEvidence
from warehouse_executor import WarehouseExecutor
from warehouse_grant import WarehouseGrantAuthority


@pytest.fixture
def watched(lab, monkeypatch):
    """The dashboard app wired to the in-process lab; the watch ticks only when a test says so."""
    lab.refs.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(lab.refs)
    grants = WarehouseGrantAuthority()
    monkeypatch.setattr(server, "WarehouseEvidence", lambda: WarehouseEvidence(lab.transport.reader, refs))
    monkeypatch.setattr(server, "WarehouseDecisionEvidence",
                        lambda: WarehouseDecisionEvidence(lab.transport.reader, refs))
    monkeypatch.setattr(server, "WarehouseGrantAuthority", lambda: grants)
    monkeypatch.setattr(server, "WarehouseExecutor", lambda *a, **k: WarehouseExecutor(grants, lab.transport, lab.journal))
    monkeypatch.setattr(server, "RuntimeJournal", lambda: lab.journal)
    monkeypatch.setattr(server, "load_settings", settings)
    caps, choices = [], []

    async def fake_monitor(client, run_id, minutes, progress):
        effective = monitor.capped(replace(settings(), max_api_rounds=8))
        caps.append(("monitor", effective.max_api_rounds, minutes))
        return await MonitorRunner(model_for(), client, effective, progress).run(run_id=run_id, minutes=minutes)

    async def fake_decision(client, report, digest, progress):
        effective = monitor.capped(replace(settings(), max_api_rounds=8))
        caps.append(("decision", effective.max_api_rounds, None))
        helper = [e["event_id"] for e in client.data["events"] if e["source_asset"] == "gateway"
                  and e["detail"].get("process") == "warehouse-helper" and e["outcome"] == "observed"]
        action = choices.pop(0) if choices else "restrict_network_flow"
        model = FakeModel(final(selection(action, event_ids=helper[-1:] or ["evt-000001"])))
        return await DecisionRunner(model, client, effective, progress).run(report=report, evidence_digest=digest)

    monkeypatch.setattr(server, "run_live_monitor", fake_monitor)
    monkeypatch.setattr(server, "run_live_decision", fake_decision)
    app = server.create_app(watch_loop=False)
    app.state.watch.reader = lab.transport.reader
    warehouse_mcp.captures.clear()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield browser, app, caps, choices
    warehouse_mcp.captures.clear()


def tick(browser, app):
    view = browser.get("/api/watch").json()  # the dashboard polls: the watch may scan
    browser.portal.call(app.state.watch.tick)
    task = getattr(app.state, "analysis_task", None)
    if task is not None and not task.done():
        browser.portal.call(lambda: task)
    return view


def log(browser, kind=None):
    return [entry["text"] for entry in browser.get("/api/watch").json()["log"]
            if kind is None or entry["kind"] == kind]


def test_watch_endpoints_need_the_token_and_validate():
    app = server.create_app(watch_loop=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        assert browser.get("/api/watch").status_code == 403
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        view = browser.get("/api/watch").json()
        assert view["enabled"] is True and view["interval_seconds"] == 5 and view["budget"]["limit"] == 10
        assert app.state.watch_task is None  # the loop is off in tests
        for body in ({"enabled": "yes"}, {"enabled": True, "x": 1}, {}):
            assert browser.post("/api/watch", json=body).status_code == 400
        off = browser.post("/api/watch", json={"enabled": False}).json()
        assert off["enabled"] is False and off["status"] == "off"
        assert browser.post("/api/watch", json={"enabled": True}).json()["enabled"] is True


def test_flagged_activity_runs_one_capped_analysis_and_waits_for_approval(lab, watched):
    browser, app, caps, _ = watched
    tick(browser, app)  # the fixture's three helper steps are new: flagged, then settling
    assert app.state.watch.status == "settling" and len(log(browser, "alert")) == 6
    # The evidence panel's facts (P2.5a) come from the same model-free scan.
    scan = browser.get("/api/watch").json()["last_scan"]
    assert scan["complete"] is True and scan["healthy"] is True and scan["sequence"] > 0
    assert scan["controls"]["flow"] == {"id": "workstation-07/warehouse-helper>archive.example.test",
                                        "restricted": False} and "run_id" not in scan["controls"]
    tick(browser, app)  # quiet: the automatic analysis starts and finishes
    assert caps == [("monitor", 2, 60), ("decision", 2, None)]  # one attempt each, 2 rounds at most
    decision = browser.get("/api/decision").json()
    assert decision["status"] == "completed" and decision["proposal"]["action"] == "restrict_network_flow"
    tick(browser, app)
    assert "awaiting your approval" in log(browser, "alert")[-1]
    view = browser.get("/api/watch").json()
    assert view["budget"]["used"] == 2  # one model call each for Monitor and Decision
    # Nothing was approved or executed: that stays the operator's.
    assert lab.transport.sent == [] and browser.get("/api/executor").json()["status"] == "idle"
    tick(browser, app)
    assert len(caps) == 2  # no new activity, no new analysis


def test_after_an_approved_execution_the_probes_are_not_alerts(lab, watched):
    browser, app, caps, _ = watched
    tick(browser, app)
    tick(browser, app)
    proposal = browser.get("/api/decision").json()["proposal"]
    exact = {k: proposal[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/decision/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/executor").json()["status"] == "verified"
    alerts = len(log(browser, "alert"))
    tick(browser, app)  # the helper and reconcile probes ran in between
    assert len(log(browser, "alert")) == alerts and len(caps) == 2
    # Approved before the watch's next scan: the analysis's outcome was still logged as it ended.
    assert any("awaiting your approval [2 model calls]" in text for text in log(browser, "alert"))
    assert not any("stopped" in text for text in log(browser, "agent"))
    assert any(text.startswith("executor: verified") for text in log(browser, "agent"))
    assert any("probe events were not scanned" in text for text in log(browser, "info"))
    # The operator's next attack is flagged, but the agent's own verified restriction stopped it:
    # the process start and the denied upload need no model call.
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "helper"})
    tick(browser, app)
    assert len(log(browser, "alert")) == alerts + 2
    tick(browser, app)
    assert len(caps) == 2 and app.state.watch.pending == []
    assert "stopped by the agent's own verified restrict_network_flow" in log(browser, "agent")[-1]
    # Undoing the restriction from the lab CLI is a control changed outside the agent: analyzed.
    lab.orders.operator("/control", {"run_id": lab.run, "action": "allow_network_flow",
                                     "target": proposal["target"]})
    tick(browser, app)
    tick(browser, app)
    assert len(caps) == 4


def test_an_outcome_outlives_an_analysis_started_right_after_it(lab, watched):
    browser, app, caps, _ = watched
    tick(browser, app)
    tick(browser, app)
    lab.orders.operator("/operator/fault", {"run_id": lab.run, "operation": "arm_after_action"})
    proposal = browser.get("/api/decision").json()["proposal"]
    exact = {k: proposal[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/decision/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/executor").json()["status"] == "rolled_back"
    # The operator analyzes again before the watch's next scan; the analysis clears the Outcome panel ...
    assert browser.post("/api/analysis/start", json={"minutes": 60, "mode": "warehouse"}).status_code == 202
    browser.portal.call(lambda: app.state.analysis_task)
    assert browser.get("/api/executor").json()["result"] is None
    tick(browser, app)
    tick(browser, app)
    # ... but not the log, and the mission failure the Executor reported starts no analysis of its own.
    agent = log(browser, "agent")
    assert any(text.startswith("executor: rolled_back") for text in agent)
    assert any("as the Executor reported" in text for text in agent)
    assert len(caps) == 4 and "lab /health reports the mission unhealthy" not in log(browser, "alert")


def test_a_disabled_account_echo_needs_no_model_call(lab, watched):
    browser, app, caps, choices = watched
    choices.append("disable_account")
    tick(browser, app)
    tick(browser, app)
    proposal = browser.get("/api/decision").json()["proposal"]
    assert proposal["action"] == "disable_account"
    exact = {k: proposal[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/decision/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/executor").json()["status"] == "verified"
    tick(browser, app)  # past the Executor's own probe events
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "helper"})  # refused: account disabled
    tick(browser, app)
    tick(browser, app)
    assert len(caps) == 2 and "verified disable_account" in log(browser, "agent")[-1]
    # After an approved rollback the account is enabled again, so the next attempt is analyzed.
    rollback = browser.get("/api/rollback").json()["source"]
    proposed = browser.post("/api/rollback/request", json=rollback).json()["proposal"]
    review = {k: proposed[k] for k in ("rollback_id", "action", "target")}
    assert browser.post("/api/rollback/review", json={**review, "choice": "approve"}).status_code == 202
    browser.portal.call(lambda: app.state.rollback_task)
    assert browser.get("/api/rollback").json()["status"] == "restored"
    tick(browser, app)
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "helper"})
    tick(browser, app)
    tick(browser, app)
    assert len(caps) == 4


def test_rollback_stays_requestable_after_a_later_automatic_analysis(lab, watched):
    browser, app, caps, _ = watched
    tick(browser, app)
    tick(browser, app)
    proposal = browser.get("/api/decision").json()["proposal"]
    exact = {k: proposal[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/decision/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/rollback").json()["source"] == exact
    tick(browser, app)  # the scan that moves past the Executor's own probe events
    # Reconciliation still reaches the archive under the restriction: flagged, and not an echo.
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "reconcile"})
    tick(browser, app)
    tick(browser, app)  # its automatic analysis clears the Executor's result ...
    assert len(caps) == 4 and browser.get("/api/executor").json()["result"] is None
    state = browser.get("/api/rollback").json()  # ... but not what a rollback would reverse
    assert state["available"] is True and state["source"] == exact
    proposed = browser.post("/api/rollback/request", json=state["source"])
    assert proposed.status_code == 200 and proposed.json()["status"] == "proposed"


def test_a_failed_capture_keeps_the_flags_and_retries(lab, watched, monkeypatch):
    browser, app, caps, _ = watched
    real = server.WarehouseEvidence
    captures = []

    class FailingCapture:
        async def capture(self, minutes):
            captures.append(minutes)
            raise ValueError("Warehouse evidence changed while capturing; rerun Monitor.")
    monkeypatch.setattr(server, "WarehouseEvidence", FailingCapture)
    watch = app.state.watch
    tick(browser, app)  # flagged
    tick(browser, app)  # settled: the capture fails, so nothing starts
    assert captures == [60] and caps == [] and watch.status == "blocked" and watch.pending
    assert sum("could not be captured" in text for text in log(browser, "warn")) == 1
    assert not any("changed while capturing" in text for text in log(browser))  # a fixed message only
    monkeypatch.setattr(server, "WarehouseEvidence", real)
    tick(browser, app)  # within the pause: no new attempt
    assert caps == [] and watch.status == "blocked"
    watch.retry_at = watch.clock()  # the 30 seconds have passed
    tick(browser, app)
    assert caps == [("monitor", 2, 60), ("decision", 2, None)] and watch.pending == []


def test_the_watch_pauses_without_the_dashboard_and_resets_on_a_new_run(lab, watched):
    browser, app, caps, _ = watched
    watch = app.state.watch
    watch.last_seen = None
    browser.portal.call(watch.tick)
    assert watch.status == "paused" and caps == []
    tick(browser, app)
    lab.run = lab.orders.reset()["run_id"]  # a new scenario from the lab CLI
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "orders"})
    tick(browser, app)
    assert any(text.startswith("watching lab run") for text in log(browser, "info"))
    assert watch.pending == [] and watch.status == "watching"
