"""Combined dashboard analysis uses real evidence validators and offline models."""

import asyncio
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

import server
from decision import DecisionRunner
from monitor import MonitorRunner
from reference_store import ReferenceStore
from runtime_store import RuntimeJournal
from test_decision import FakeModel, final, settings
from test_warehouse import DockerReads, model_for
from test_warehouse_decision import selection
from warehouse_adapter import WarehouseEvidence
from warehouse_decision import WarehouseDecisionEvidence


@pytest.fixture
def analysis(monkeypatch, tmp_path):
    reads = DockerReads()
    reference = tmp_path / "warehouse.json"
    reference.write_bytes(server.Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(reference)
    journal = RuntimeJournal(tmp_path / "runtime")
    control = SimpleNamespace(action="continue_monitoring", fault=None, calls=[], gate=None,
                              entered=None, reference=reference)
    monkeypatch.setattr(server, "WarehouseEvidence", lambda: WarehouseEvidence(reads, refs))
    monkeypatch.setattr(server, "WarehouseDecisionEvidence", lambda: WarehouseDecisionEvidence(reads, refs))
    monkeypatch.setattr(server, "load_settings", settings)
    monkeypatch.setattr(server, "RuntimeJournal", lambda: journal)

    async def monitor(client, run_id, minutes, progress):
        control.calls.append("monitor")
        if control.gate and control.fault == "pause_monitor":
            control.entered.set()
            await control.gate.wait()
        if control.fault == "monitor_exception":
            raise ValueError("Monitor unavailable")
        model = FakeModel(final({})) if control.fault == "monitor_invalid" else model_for()
        return await MonitorRunner(model, client, settings(), progress).run(run_id=run_id, minutes=minutes)

    class DecisionEvidence(WarehouseDecisionEvidence):
        async def capture(self, *args, **kwargs):
            if control.fault == "pause_capture":
                control.entered.set()
                await control.gate.wait()
            if control.fault == "between_events":
                reads.events["latest_sequence"] += 1
            if control.fault == "between_policy":
                reference.write_text(reference.read_text() + " ")
            if control.fault == "capture_failure":
                raise OSError("Evidence unavailable")
            return await super().capture(*args, **kwargs)

    monkeypatch.setattr(server, "WarehouseDecisionEvidence", lambda: DecisionEvidence(reads, refs))

    async def decision(client, report, digest, progress):
        control.calls.append("decision")
        if control.fault == "pause_decision":
            control.entered.set()
            await control.gate.wait()
        if control.fault == "decision_exception":
            raise ValueError("Decision unavailable")
        data = selection(control.action)
        if control.fault == "decision_invalid":
            data["target"] = "other.test"
        result = await DecisionRunner(FakeModel(final(data)), client, settings(), progress).run(
            report=report, evidence_digest=digest)
        if control.fault == "during_decision":
            reads.rules["blocked"] = True
        return result

    monkeypatch.setattr(server, "run_live_monitor", monitor)
    monkeypatch.setattr(server, "run_live_decision", decision)
    app = server.create_app()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield browser, app, reads, journal, control


def start(browser):
    return browser.post("/api/analysis/start", json={"minutes": 5, "mode": "warehouse"})


def finish(browser, app):
    browser.portal.call(lambda: app.state.analysis_task)
    assert browser.get("/api/monitor").json()["analysis_running"] is False
    return browser.get("/api/decision").json()


@pytest.mark.parametrize("kind,action", [("normal", "continue_monitoring"),
    ("benign", "continue_monitoring"), ("suspicious", "block_one_destination")])
def test_combined_analysis_keeps_stages_audit_and_manual_approval(analysis, kind, action):
    browser, app, reads, journal, control = analysis
    source = DockerReads(kind)
    reads.events, reads.health = source.events, source.health
    control.action = action
    before = deepcopy((reads.events, reads.health, reads.rules))
    assert start(browser).status_code == 202
    state = finish(browser, app)
    report = browser.get("/api/monitor").json()
    assert report["status"] == state["status"] == "completed"
    assert report["trace"] and state["trace"]
    p = state["proposal"]
    assert p["action"] == action and p["report_id"] == report["report"]["report_id"]
    assert p["approval_required"] == (kind == "suspicious")
    assert control.calls == ["monitor", "decision"]
    assert state["operator_choice"] is None
    assert app.state.warehouse_grants._grants == {}
    assert browser.get("/api/executor").json()["status"] == "idle"
    exact = {key: p[key] for key in ("proposal_id", "action", "target")}
    assert browser.post("/api/executor/start", json=exact).status_code == 409
    records = [json.loads(line) for line in (journal.directory / "audit.jsonl").read_text().splitlines()]
    assert [r["event_type"] for r in records] == ["decision_proposed"]
    assert len((journal.directory / "reports.jsonl").read_text().splitlines()) == 1
    if kind == "suspicious":
        assert p["target"] == "archive.example.test"
        assert browser.post("/api/decision/review", json={**exact, "choice": "approve"}).status_code == 200
        assert len(app.state.warehouse_grants._grants) == 1
        assert browser.get("/api/executor").json()["status"] == "ready"
        assert browser.post("/api/decision/review", json={**exact, "choice": "approve"}).status_code == 409
    assert (reads.events, reads.health, reads.rules) == before


@pytest.mark.parametrize("fault,status,decision_called", [
    ("monitor_exception", "idle", False), ("monitor_invalid", "idle", False),
    ("between_events", "stale_evidence", False), ("between_policy", "stale_evidence", False),
    ("capture_failure", "stale_evidence", False), ("decision_exception", "unavailable", True),
    ("decision_invalid", "model_output_invalid", True), ("during_decision", "stale_evidence", True)])
def test_analysis_stops_on_failure_and_clears_previous_results(analysis, fault, status, decision_called):
    browser, app, reads, journal, control = analysis
    # Start with an approved proposal, so the failed rerun must revoke its grant too.
    source = DockerReads("suspicious")
    reads.events, reads.health = source.events, source.health
    control.action = "block_one_destination"
    assert start(browser).status_code == 202
    old = finish(browser, app)["proposal"]
    exact = {key: old[key] for key in ("proposal_id", "action", "target")}
    assert browser.post("/api/decision/review", json={**exact, "choice": "approve"}).status_code == 200
    control.calls.clear()
    control.fault = fault
    assert start(browser).status_code == 202
    state = finish(browser, app)
    assert state["status"] == status, state
    assert state["proposal"] is None and state["operator_choice"] is None
    assert control.calls == (["monitor", "decision"] if decision_called else ["monitor"])
    if fault.startswith("monitor"):
        assert app.state.monitor_state["report"] is None
        assert app.state.monitor_state["status"] != "completed"
    else:
        assert app.state.monitor_state["report"]["report_id"] != old["report_id"]
    assert app.state.warehouse_grants._grants == {}
    assert browser.post("/api/executor/start", json=exact).status_code == 409


@pytest.mark.parametrize("fault", ["pause_monitor", "pause_capture", "pause_decision"])
def test_analysis_rejects_overlapping_starts_at_each_stage(analysis, fault):
    browser, app, _, _, control = analysis
    control.fault = fault
    async def prepare():
        control.gate, control.entered = asyncio.Event(), asyncio.Event()
    browser.portal.call(prepare)
    assert start(browser).status_code == 202
    browser.portal.call(control.entered.wait)
    try:
        assert browser.get("/api/monitor").json()["analysis_running"] is True
        assert start(browser).status_code == 409
        assert browser.post("/api/monitor/start", json={"minutes": 5, "mode": "warehouse"}).status_code == 409
        assert browser.post("/api/decision/start").status_code == 409
        assert browser.post("/api/command", json={"command": "reset"}).status_code == 409
    finally:
        browser.portal.call(control.gate.set)
    assert finish(browser, app)["status"] == "completed"
    assert control.calls == ["monitor", "decision"]


def test_analysis_keeps_dashboard_auth_and_warehouse_scope(analysis):
    browser, app, _, _, _ = analysis
    assert start(browser).status_code == 202
    finish(browser, app)
    assert browser.post("/api/analysis/start", json={"minutes": 5}).status_code == 400
    assert browser.post("/api/analysis/start", json={"minutes": 0, "mode": "warehouse"}).status_code == 400
    assert browser.post("/api/analysis/start", content="x" * 129).status_code == 413
    assert browser.post("/api/analysis/start", json={"minutes": 5, "mode": "warehouse"},
                        headers={"Origin": "https://foreign.example"}).status_code == 403
    browser.headers["X-Dashboard-Token"] = "wrong"
    assert start(browser).status_code == 403
