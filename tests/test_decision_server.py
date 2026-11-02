"""Dashboard Decision handoff and operator choices never execute controls."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from starlette.testclient import TestClient

import server
from decision import snapshot_digest
from environment import ITEnvironment
from runtime_store import RuntimeJournal


def accepted_report(sandbox: ITEnvironment) -> dict:
    return {"report_id": "RPT-TEST", "run_id": sandbox.run_id, "window_minutes": 5,
            "window_end": sandbox.snapshot()["replay_time"],
            "reference_sha256": server.references.catalog()["sha256"],
            "event_ids": [item["event_id"] for item in sandbox.recent_events(5, 100)["events"]]}


def decision_proposal(report: dict, digest: str) -> dict:
    now = datetime.now(timezone.utc)
    return {"proposal_id": "DEC-TEST", "created_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=15)).isoformat(),
            "report_id": report["report_id"], "run_id": report["run_id"],
            "evidence_digest": digest, "policy_sha256": report["reference_sha256"],
            "policy_version": "1.0.0", "action": "isolate_workstation", "target": "workstation-07",
            "reason": "Synthetic proposal for operator review.", "mission_impact": "Reporting may stop.",
            "alternatives": [{"action": "continue_monitoring", "tradeoff": "Preserves reporting."},
                             {"action": "block_one_destination", "tradeoff": "Narrower scope."}],
            "uncertainties": [], "preconditions": ["Recheck workstation state."],
            "event_ids": report["event_ids"], "reference_ids": ["POL-RESPONSE-01"],
            "approval_required": True}


def wait_for_decision(browser: TestClient) -> dict:
    for _ in range(80):
        state = browser.get("/api/decision").json()
        if state["status"] != "running":
            return state
        time.sleep(0.01)
    raise AssertionError("Decision job did not finish")


def test_dashboard_review_is_action_bound_and_executor_changes_only_synthetic_controls(monkeypatch, tmp_path) -> None:
    sandbox = ITEnvironment()
    monkeypatch.setattr(server, "environment", sandbox)
    monkeypatch.setattr(server, "load_settings", lambda: SimpleNamespace(model="synthetic-test-model"))
    audit_path = tmp_path / "runtime" / "audit.jsonl"
    monkeypatch.setattr(server, "RuntimeJournal", lambda: RuntimeJournal(tmp_path / "runtime"))

    async def fake_decision(_client, report, digest, progress):
        progress({"stage": "tool_result", "selected_by": "decision_preflight",
                  "tool": "get_response_policy", "arguments": {}, "result": {"status": "ok"}})
        await asyncio.sleep(0.15)
        return {"status": "completed", "message": "Decision proposal ready for operator review.",
                "proposal": decision_proposal(report, digest), "trace": [{"stage": "proposal_accepted"}],
                "api_rounds": 1, "model_tool_calls": 0, "model": "synthetic-test-model"}

    monkeypatch.setattr(server, "run_live_decision", fake_decision)
    app = server.create_app()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        assert browser.post("/api/decision/start").status_code == 400
        assert browser.post("/api/command", json={"command": "scenario normal"}).status_code == 200
        report = accepted_report(sandbox)
        app.state.monitor_state.update({"status": "completed", "report": report})
        assert browser.post("/api/decision/start").status_code == 202
        assert browser.post("/api/command", json={"command": "reset"}).status_code == 409
        assert browser.post("/api/monitor/start", json={"minutes": 5}).status_code == 409
        state = wait_for_decision(browser)
        assert state["status"] == "completed"
        proposal = state["proposal"]
        before = sandbox.snapshot()
        choice = {"proposal_id": proposal["proposal_id"], "action": proposal["action"],
                  "target": proposal["target"], "choice": "approve"}
        assert browser.post("/api/decision/review", json={**choice, "target": "workstation-99"}).status_code == 409
        assert browser.post("/api/decision/review", json=choice,
                            headers={"Origin": "https://foreign.example"}).status_code == 403
        reviewed = browser.post("/api/decision/review", json=choice)
        assert reviewed.status_code == 200
        assert reviewed.json()["operator_choice"] == "approve"
        assert "Run Executor" in reviewed.json()["message"]
        assert browser.post("/api/decision/review", json=choice).status_code == 409
        assert sandbox.snapshot() == before
        execution = browser.post("/api/executor/start", json={key: choice[key]
            for key in ("proposal_id", "action", "target")})
        assert execution.status_code == 200
        assert execution.json()["status"] == "verified"
        assert sandbox.snapshot()["state"]["workstation_connected"] is False
        assert sandbox.snapshot()["state"]["reporting_app_available"] is False
        assert browser.post("/api/executor/start", json={key: choice[key]
            for key in ("proposal_id", "action", "target")}).status_code == 409
        audit = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
        assert [record["event_type"] for record in audit] == [
            "decision_proposed", "decision_approved", "execution_started", "execution_verified"]
        assert browser.post("/api/command", json={"command": "reset"}).status_code == 200
        cleared = browser.get("/api/decision").json()
        assert cleared["status"] == "idle" and cleared["proposal"] is None
        assert browser.get("/api/executor").json()["status"] == "idle"


def test_stale_or_expired_proposal_cannot_be_reviewed(monkeypatch) -> None:
    sandbox = ITEnvironment()
    monkeypatch.setattr(server, "environment", sandbox)
    monkeypatch.setattr(server, "load_settings", lambda: SimpleNamespace(model="synthetic-test-model"))
    monkeypatch.setattr(server, "RuntimeJournal", lambda: SimpleNamespace(append=lambda *_: None))

    async def fake_decision(_client, report, digest, _progress):
        return {"status": "completed", "message": "Ready", "proposal": decision_proposal(report, digest),
                "trace": [], "api_rounds": 1, "model_tool_calls": 0, "model": "synthetic-test-model"}

    monkeypatch.setattr(server, "run_live_decision", fake_decision)
    app = server.create_app()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        browser.post("/api/command", json={"command": "scenario normal"})
        app.state.monitor_state.update({"status": "completed", "report": accepted_report(sandbox)})
        assert browser.post("/api/decision/start").status_code == 202
        proposal = wait_for_decision(browser)["proposal"]
        choice = {"proposal_id": proposal["proposal_id"], "action": proposal["action"],
                  "target": proposal["target"], "choice": "reject"}
        app.state.decision_state["proposal"]["expires_at"] = "2000-01-01T00:00:00+00:00"
        assert browser.post("/api/decision/review", json=choice).status_code == 409
        assert browser.get("/api/decision").json()["status"] == "stale_evidence"

        assert browser.post("/api/decision/start").status_code == 202
        proposal = wait_for_decision(browser)["proposal"]
        choice.update({"proposal_id": proposal["proposal_id"]})
        assert browser.post("/api/decision/review", json=choice).status_code == 200
        assert browser.get("/api/decision").json()["operator_choice"] == "reject"
        assert browser.post("/api/executor/start", json={
            "proposal_id": proposal["proposal_id"], "action": proposal["action"],
            "target": proposal["target"]}).status_code == 409
        assert snapshot_digest(sandbox.snapshot()) == proposal["evidence_digest"]
