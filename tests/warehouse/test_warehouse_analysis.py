"""Combined dashboard analysis uses real evidence validators and offline models."""

import asyncio
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from openai import AuthenticationError, InternalServerError
from starlette.testclient import TestClient

import server
from product.response import ResponseRunner
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from product.runtime_store import RuntimeJournal
from fakes import FakeModel, final, settings
from warehouse_reads import DockerReads, model_for
from warehouse_selection import selection
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence
from pathlib import Path
from webapp import deps
from integrations.warehouse import deps as warehouse_deps


@pytest.fixture
def analysis(monkeypatch, tmp_path):
    reads = DockerReads()
    reference = tmp_path / "warehouse.json"
    reference.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(reference)
    journal = RuntimeJournal(tmp_path / "runtime")
    control = SimpleNamespace(action="continue_monitoring", fault=None, calls=[], gate=None,
                              entered=None, reference=reference, outcomes={}, pause_attempt=None)
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", lambda: WarehouseEvidence(reads, refs))
    monkeypatch.setattr(warehouse_deps, "WarehouseResponseEvidence", lambda: WarehouseResponseEvidence(reads, refs))
    monkeypatch.setattr(deps, "load_settings", settings)
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)

    class FailingModel:
        def __init__(self, outcome):
            self.outcome = outcome
            self.responses = self

        async def create(self, **request):
            if self.outcome == "timeout":
                raise TimeoutError("offline model timeout")
            if self.outcome in {"auth", "server_error"}:
                status = 401 if self.outcome == "auth" else 500
                reply = SimpleNamespace(status_code=status, request=SimpleNamespace(), headers={})
                error = AuthenticationError if status == 401 else InternalServerError
                raise error("offline model failure", response=reply, body=None)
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
        if outcome == "invalid":  # SPEED-3d: a Response reply gets one correction, invalid too
            return FakeModel(final({}), final({}))
        return success_model if outcome == "success" else FailingModel(outcome)

    async def investigation(client, run_id, minutes, progress):
        control.calls.append("investigation")
        if control.gate and control.fault == "pause_investigation":
            control.entered.set()
            await control.gate.wait()
        if control.fault == "investigation_exception":
            raise ValueError("Investigation unavailable")
        model = FakeModel(final({})) if control.fault == "investigation_invalid" else model_for()
        model = await model_attempt("investigation", model)
        return await InvestigationRunner(model, client, settings(), progress).run(run_id=run_id, minutes=minutes)

    class ResponseEvidence(WarehouseResponseEvidence):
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

    monkeypatch.setattr(warehouse_deps, "WarehouseResponseEvidence", lambda: ResponseEvidence(reads, refs))

    async def response(client, report, digest, progress):
        control.calls.append("response")
        if control.fault == "pause_response":
            control.entered.set()
            await control.gate.wait()
        if control.fault == "response_exception":
            raise ValueError("Response unavailable")
        data = selection(control.action)
        if control.fault == "response_invalid":
            data["target"] = "other.test"
        model = await model_attempt("response", FakeModel(final(data)))
        result = await ResponseRunner(model, client, settings(), progress).run(
            report=report, evidence_digest=digest)
        if control.fault == "during_response":
            reads.rules["blocked"] = True
        return result

    monkeypatch.setattr(deps, "run_live_investigation", investigation)
    monkeypatch.setattr(deps, "run_live_response", response)
    app = server.create_app()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield browser, app, reads, journal, control


def start(browser):
    return browser.post("/api/analysis/start", json={"minutes": 5, "mode": "warehouse"})


def finish(browser, app):
    browser.portal.call(lambda: app.state.analysis_task)
    assert browser.get("/api/investigation").json()["analysis_running"] is False
    return browser.get("/api/response").json()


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
    report = browser.get("/api/investigation").json()
    assert report["status"] == state["status"] == "completed"
    assert report["trace"] and state["trace"]
    p = state["proposal"]
    assert p["action"] == action and p["report_id"] == report["report"]["report_id"]
    assert p["approval_required"] == (kind == "suspicious")
    assert control.calls == ["investigation", "response"]
    assert state["operator_choice"] is None
    assert app.state.grants._grants == {}
    assert browser.get("/api/executor").json()["status"] == "idle"
    exact = {key: p[key] for key in ("proposal_id", "action", "target")}
    assert browser.post("/api/executor/start", json=exact).status_code == 409
    records = [json.loads(line) for line in (journal.directory / "audit.jsonl").read_text().splitlines()]
    # C6a: an approval-required proposal is put to the operator through MCP, with one audit entry.
    assert [r["event_type"] for r in records] == ["response_proposed"] + (
        ["warehouse_approval_requested"] if kind == "suspicious" else [])
    request = state["approval_request"]
    assert (request is None) if kind != "suspicious" else (
        request["status"] == "pending" and request["proposal_id"] == p["proposal_id"]
        and "grant" not in {key.lower() for key in request})
    assert len((journal.directory / "reports.jsonl").read_text().splitlines()) == 1
    if kind == "suspicious":
        assert p["target"] == "archive.example.test"
        reviewed = browser.post("/api/response/review", json={**exact, "choice": "approve"})
        assert reviewed.status_code == 200 and reviewed.json()["approval_request"]["status"] == "approved"
        assert len(app.state.grants._grants) == 1
        assert browser.get("/api/executor").json()["status"] == "ready"
        assert browser.post("/api/response/review", json={**exact, "choice": "approve"}).status_code == 409
    assert (reads.events, reads.health, reads.rules) == before


@pytest.mark.parametrize("fault,status,response_called", [
    ("investigation_exception", "idle", False), ("investigation_invalid", "idle", False),
    ("between_events", "stale_evidence", False), ("between_policy", "stale_evidence", False),
    ("capture_failure", "stale_evidence", False), ("response_exception", "unavailable", True),
    ("during_response", "stale_evidence", True)])
def test_analysis_stops_on_failure_and_clears_previous_results(analysis, fault, status, response_called, monkeypatch):
    browser, app, reads, journal, control = analysis

    async def not_early(evidence, minutes):  # the faults happen on Response's capture, after the Investigation agent
        return None
    monkeypatch.setattr(app.state.dashboard, "prepare_response", not_early)
    # Start with an approved proposal, so the failed rerun must revoke its grant too.
    source = DockerReads("suspicious")
    reads.events, reads.health = source.events, source.health
    control.action = "block_one_destination"
    assert start(browser).status_code == 202
    old = finish(browser, app)["proposal"]
    exact = {key: old[key] for key in ("proposal_id", "action", "target")}
    assert browser.post("/api/response/review", json={**exact, "choice": "approve"}).status_code == 200
    control.calls.clear()
    control.fault = fault
    assert start(browser).status_code == 202
    state = finish(browser, app)
    assert state["status"] == status, state
    assert state["proposal"] is None and state["operator_choice"] is None
    assert control.calls == (["investigation", "response"] if response_called else ["investigation"])
    if fault.startswith("investigation"):
        assert app.state.investigation_state["report"] is None
        assert app.state.investigation_state["status"] != "completed"
    else:
        assert app.state.investigation_state["report"]["report_id"] != old["report_id"]
    assert app.state.grants._grants == {}
    assert browser.post("/api/executor/start", json=exact).status_code == 409


def test_a_response_that_cant_be_used_is_answered_by_trusted_code(analysis):
    """Z1a (D46): the model's reply is invalid, so trusted code proposes, for approval; nothing runs."""
    browser, app, reads, journal, control = analysis
    source = DockerReads("suspicious")
    reads.events, reads.health = source.events, source.health
    control.fault = "response_invalid"
    assert start(browser).status_code == 202
    state = finish(browser, app)
    made = state["proposal"]
    assert state["status"] == "completed" and made["selected_by"] == "application", state
    assert made["action"] == "restrict_network_flow" and made["gate"]["outcome"] == "approval"
    assert state["operator_choice"] is None and app.state.grants._grants == {}


@pytest.mark.parametrize("fault", ["pause_investigation", "pause_capture", "pause_response"])
def test_analysis_rejects_overlapping_starts_at_each_stage(analysis, fault):
    browser, app, _, _, control = analysis
    control.fault = fault
    async def prepare():
        control.gate, control.entered = asyncio.Event(), asyncio.Event()
    browser.portal.call(prepare)
    assert start(browser).status_code == 202
    browser.portal.call(control.entered.wait)
    try:
        assert browser.get("/api/investigation").json()["analysis_running"] is True
        assert start(browser).status_code == 409
        assert browser.portal.call(app.state.investigation_only, 5).status_code == 409
        assert browser.portal.call(app.state.response_only).status_code == 409
    finally:
        browser.portal.call(control.gate.set)
    assert finish(browser, app)["status"] == "completed"
    assert control.calls == ["investigation", "response"]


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


@pytest.mark.parametrize("stage", ["investigation", "response"])
@pytest.mark.parametrize("failure", ["timeout", "invalid", "incomplete", "server_error"])
def test_a_failed_stage_is_not_retried(analysis, stage, failure):
    # Every retry would spend model calls: the analysis stops. Only the watch may start another.
    browser, app, reads, journal, control = analysis
    control.outcomes[stage] = [failure]
    before = deepcopy((reads.events, reads.health, reads.rules))
    assert start(browser).status_code == 202
    response = finish(browser, app)
    investigation = browser.get("/api/investigation").json()
    assert control.calls == (["investigation"] if stage == "investigation" else ["investigation", "response"])
    state = investigation if stage == "investigation" else response
    assert state["status"] == ("model_unavailable" if failure in {"timeout", "server_error"} else "model_output_invalid")
    assert state["message"].endswith("No proposal.") and state["retryable"] is True
    assert "attempt" not in state
    assert response["proposal"] is None
    assert not (journal.directory / "audit.jsonl").exists()
    assert browser.post("/api/response/review", json={"proposal_id": "none", "action": "block_one_destination",
        "target": "archive.example.test", "choice": "approve", "execute": True}).status_code == 409
    assert app.state.grants._grants == {}
    assert browser.get("/api/executor").json()["status"] == "idle"
    assert (reads.events, reads.health, reads.rules) == before
    assert set(reads.paths) <= {"/events?limit=100&after=0", "/health", "/rules", "/controls"}
    # The calls made count against the analysis's model budget (decision 0002: 8 per analysis).
    assert 1 <= investigation["usage"]["calls"] <= investigation["usage"]["call_limit"] == 8


@pytest.mark.parametrize("stage", ["investigation", "response"])
@pytest.mark.parametrize("outcome", ["refusal", "auth"])
def test_analysis_does_not_retry_refusal_or_authentication_failure(analysis, stage, outcome):
    browser, app, _, _, control = analysis
    control.outcomes[stage] = [outcome]
    assert start(browser).status_code == 202
    response = finish(browser, app)
    state = browser.get("/api/investigation").json() if stage == "investigation" else response
    assert state["status"] == ("model_refused" if outcome == "refusal" else "model_unavailable")
    assert state["retryable"] is False
    assert control.calls == (["investigation"] if stage == "investigation" else ["investigation", "response"])
    assert response["proposal"] is None


def test_analysis_does_not_retry_policy_denial(analysis):
    browser, app, _, _, control = analysis
    control.action = "isolate_workstation"
    assert start(browser).status_code == 202
    state = finish(browser, app)
    assert state["status"] == "model_output_invalid" and state["retryable"] is False
    assert "rule C12" in state["message"]
    assert control.calls == ["investigation", "response"]
    assert state["proposal"] is None


def test_incomplete_history_stops_response_before_any_model_call(analysis):
    browser, app, reads, _, control = analysis
    reads.events["truncated"] = True
    assert start(browser).status_code == 202
    state = finish(browser, app)
    assert browser.get("/api/investigation").json()["status"] == "completed"
    assert state["status"] == "insufficient_evidence" and state["api_rounds"] == 0
    assert control.calls == ["investigation", "response"]
    assert state["proposal"] is None


@pytest.mark.parametrize("stage", ["investigation", "response"])
def test_progress_and_overlap_guard(analysis, stage):
    browser, app, reads, _, control = analysis
    source = DockerReads("suspicious")
    reads.events, reads.health = source.events, source.health
    control.action = "block_one_destination"
    control.pause_attempt = (stage, 1)

    async def prepare():
        control.gate, control.entered = asyncio.Event(), asyncio.Event()

    browser.portal.call(prepare)
    assert start(browser).status_code == 202
    browser.portal.call(control.entered.wait)
    try:
        state = browser.get(f"/api/{stage}").json()
        assert state["status"] == "running"
        assert start(browser).status_code == 409
        assert browser.portal.call(app.state.investigation_only, 5).status_code == 409
        assert browser.portal.call(app.state.response_only).status_code == 409
        # The console's Model use tab shows the analysis's own model use.
        assert "usage.calls" in browser.get("/static/tabs/model.js").text
    finally:
        browser.portal.call(control.gate.set)
    response = finish(browser, app)
    assert response["status"] == "completed"
    assert response["proposal"]["approval_required"] is True
    assert response["operator_choice"] is None
    assert app.state.grants._grants == {}
    assert browser.get("/api/executor").json()["status"] == "idle"
