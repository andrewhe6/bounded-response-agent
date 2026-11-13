"""Combined dashboard analysis uses real evidence validators and offline models."""

import asyncio
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from openai import AuthenticationError, InternalServerError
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
                              entered=None, reference=reference, outcomes={}, change=None,
                              pause_attempt=None)
    monkeypatch.setattr(server, "WarehouseEvidence", lambda: WarehouseEvidence(reads, refs))
    monkeypatch.setattr(server, "WarehouseDecisionEvidence", lambda: WarehouseDecisionEvidence(reads, refs))
    monkeypatch.setattr(server, "load_settings", settings)
    monkeypatch.setattr(server, "RuntimeJournal", lambda: journal)

    class FailingModel:
        def __init__(self, outcome):
            self.outcome = outcome
            self.responses = self

        async def create(self, **request):
            if self.outcome == "timeout":
                raise TimeoutError("offline model timeout")
            if self.outcome in {"auth", "server_error"}:
                status = 401 if self.outcome == "auth" else 500
                response = SimpleNamespace(status_code=status, request=SimpleNamespace(), headers={})
                error = AuthenticationError if status == 401 else InternalServerError
                raise error("offline model failure", response=response, body=None)
            if self.outcome == "incomplete":
                return SimpleNamespace(status="incomplete", output=[])
            return SimpleNamespace(status="completed", output=[SimpleNamespace(
                type="message", content=[SimpleNamespace(type="refusal", refusal="Declined")])])

    async def model_attempt(stage, success_model):
        if control.pause_attempt == (stage, control.calls.count(stage)):
            control.entered.set()
            await control.gate.wait()
        outcomes = control.outcomes.get(stage, [])
        outcome = outcomes.pop(0) if outcomes else "success"
        if outcome == "invalid":
            return FakeModel(final({}))
        return success_model if outcome == "success" else FailingModel(outcome)

    def change_after_failure(result):
        if result["retryable"] and control.change:
            if control.change == "events":
                reads.events["latest_sequence"] += 1
            elif control.change == "run":
                reads.events["run_id"] = "b" * 24
            elif control.change == "policy":
                reference.write_text(reference.read_text() + " ")
            elif control.change == "health":
                reads.health["order_service"]["available"] = False
            else:
                reads.rules["blocked"] = True

    async def monitor(client, run_id, minutes, progress):
        control.calls.append("monitor")
        if control.gate and control.fault == "pause_monitor":
            control.entered.set()
            await control.gate.wait()
        if control.fault == "monitor_exception":
            raise ValueError("Monitor unavailable")
        model = FakeModel(final({})) if control.fault == "monitor_invalid" else model_for()
        model = await model_attempt("monitor", model)
        result = await MonitorRunner(model, client, settings(), progress).run(run_id=run_id, minutes=minutes)
        change_after_failure(result)
        return result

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
        model = await model_attempt("decision", FakeModel(final(data)))
        result = await DecisionRunner(model, client, settings(), progress).run(
            report=report, evidence_digest=digest)
        change_after_failure(result)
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
    # C6a: an approval-required proposal is put to the operator through MCP, with one audit entry.
    assert [r["event_type"] for r in records] == ["decision_proposed"] + (
        ["warehouse_approval_requested"] if kind == "suspicious" else [])
    request = state["approval_request"]
    assert (request is None) if kind != "suspicious" else (
        request["status"] == "pending" and request["proposal_id"] == p["proposal_id"]
        and "grant" not in {key.lower() for key in request})
    assert len((journal.directory / "reports.jsonl").read_text().splitlines()) == 1
    if kind == "suspicious":
        assert p["target"] == "archive.example.test"
        reviewed = browser.post("/api/decision/review", json={**exact, "choice": "approve"})
        assert reviewed.status_code == 200 and reviewed.json()["approval_request"]["status"] == "approved"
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
    assert control.calls == (["monitor", "decision"] if decision_called else
                             ["monitor"] * (3 if fault == "monitor_invalid" else 1))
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


@pytest.mark.parametrize("stage", ["monitor", "decision"])
@pytest.mark.parametrize("failure", ["timeout", "invalid", "incomplete", "server_error"])
@pytest.mark.parametrize("failures", [1, 2, 3])
def test_analysis_retries_only_failed_stage_with_three_attempt_limit(analysis, stage, failure, failures):
    browser, app, reads, journal, control = analysis
    control.outcomes[stage] = [failure] * failures
    before = deepcopy((reads.events, reads.health, reads.rules))
    assert start(browser).status_code == 202
    decision = finish(browser, app)
    monitor = browser.get("/api/monitor").json()
    attempts = min(failures + 1, 3)
    expected = (["monitor"] * attempts + (["decision"] if failures < 3 else [])
                if stage == "monitor" else ["monitor"] + ["decision"] * attempts)
    assert control.calls == expected
    state = monitor if stage == "monitor" else decision
    assert state["attempt"] == attempts
    if failures < 3:
        assert monitor["status"] == decision["status"] == "completed"
        assert decision["proposal"]["report_id"] == monitor["report"]["report_id"]
        assert len((journal.directory / "reports.jsonl").read_text().splitlines()) == 1
        assert len((journal.directory / "audit.jsonl").read_text().splitlines()) == 1
    else:
        assert state["status"] == ("model_unavailable" if failure in {"timeout", "server_error"} else "model_output_invalid")
        assert "failed after 3 attempts" in state["message"]
        assert "Approval is unavailable" in state["message"]
        assert decision["proposal"] is None
        assert not (journal.directory / "audit.jsonl").exists()
        assert browser.post("/api/decision/review", json={"proposal_id": "none", "action": "block_one_destination",
            "target": "archive.example.test", "choice": "approve", "execute": True}).status_code == 409
    assert app.state.warehouse_grants._grants == {}
    assert browser.get("/api/executor").json()["status"] == "idle"
    assert (reads.events, reads.health, reads.rules) == before
    assert set(reads.paths) <= {"/events?limit=100&after=0", "/health", "/rules", "/controls"}


@pytest.mark.parametrize("stage", ["monitor", "decision"])
@pytest.mark.parametrize("change", ["events", "run", "policy", "health", "rules"])
def test_analysis_stops_if_evidence_changes_before_retry(analysis, stage, change):
    browser, app, _, _, control = analysis
    control.outcomes[stage] = ["timeout"]
    control.change = change
    assert start(browser).status_code == 202
    decision = finish(browser, app)
    state = browser.get("/api/monitor").json() if stage == "monitor" else decision
    assert state["status"] == "stale_evidence"
    assert "stopped before retry" in state["message"]
    assert control.calls == (["monitor"] if stage == "monitor" else ["monitor", "decision"])
    assert decision["proposal"] is None
    assert app.state.warehouse_grants._grants == {}


@pytest.mark.parametrize("stage", ["monitor", "decision"])
@pytest.mark.parametrize("outcome", ["refusal", "auth"])
def test_analysis_does_not_retry_refusal_or_authentication_failure(analysis, stage, outcome):
    browser, app, _, _, control = analysis
    control.outcomes[stage] = [outcome]
    assert start(browser).status_code == 202
    decision = finish(browser, app)
    state = browser.get("/api/monitor").json() if stage == "monitor" else decision
    assert state["status"] == ("model_refused" if outcome == "refusal" else "model_unavailable")
    assert state["retryable"] is False
    assert control.calls == (["monitor"] if stage == "monitor" else ["monitor", "decision"])
    assert decision["proposal"] is None


def test_analysis_does_not_retry_policy_denial(analysis):
    browser, app, _, _, control = analysis
    control.action = "isolate_workstation"
    assert start(browser).status_code == 202
    state = finish(browser, app)
    assert state["status"] == "model_output_invalid" and state["retryable"] is False
    assert "rule C12" in state["message"]
    assert control.calls == ["monitor", "decision"]
    assert state["proposal"] is None


def test_analysis_does_not_retry_incomplete_evidence(analysis):
    browser, app, reads, _, control = analysis
    reads.events["truncated"] = True
    control.outcomes["monitor"] = ["timeout"]
    assert start(browser).status_code == 202
    state = finish(browser, app)
    assert browser.get("/api/monitor").json()["status"] == "insufficient_evidence"
    assert control.calls == ["monitor"]
    assert state["proposal"] is None


@pytest.mark.parametrize("stage", ["monitor", "decision"])
def test_retry_progress_and_overlap_guard(analysis, stage):
    browser, app, reads, _, control = analysis
    source = DockerReads("suspicious")
    reads.events, reads.health = source.events, source.health
    control.action = "block_one_destination"
    control.outcomes[stage] = ["timeout"]
    control.pause_attempt = (stage, 2)

    async def prepare():
        control.gate, control.entered = asyncio.Event(), asyncio.Event()

    browser.portal.call(prepare)
    assert start(browser).status_code == 202
    browser.portal.call(control.entered.wait)
    try:
        state = browser.get(f"/api/{stage}").json()
        assert state["status"] == "running" and state["attempt"] == 2
        assert start(browser).status_code == 409
        assert browser.post("/api/monitor/start", json={"minutes": 5, "mode": "warehouse"}).status_code == 409
        assert browser.post("/api/decision/start").status_code == 409
        html = browser.get("/").text
        assert f"{stage.title()} attempt ${{data.attempt}} of 3" in html
    finally:
        browser.portal.call(control.gate.set)
    decision = finish(browser, app)
    assert decision["status"] == "completed"
    assert decision["proposal"]["approval_required"] is True
    assert decision["operator_choice"] is None
    assert app.state.warehouse_grants._grants == {}
    assert browser.get("/api/executor").json()["status"] == "idle"
