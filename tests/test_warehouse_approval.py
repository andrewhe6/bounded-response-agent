"""Offline warehouse approval: exact, one-use server-held grants."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from starlette.testclient import TestClient

import server
from product.response import ResponseRunner
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from product.runtime_store import RuntimeJournal
from fakes import FakeModel, final, settings
from test_warehouse import DockerReads, model_for
from test_warehouse_response import capture, selection
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence
from integrations.warehouse.grant import WarehouseGrantAuthority
from pathlib import Path
from webapp import deps
from integrations.warehouse import deps as warehouse_deps


@pytest.fixture
def review(monkeypatch, tmp_path):
    reads = DockerReads("suspicious")
    ref = tmp_path / "warehouse.json"
    ref.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(ref)
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", lambda: WarehouseEvidence(reads, refs))
    monkeypatch.setattr(warehouse_deps, "WarehouseResponseEvidence", lambda: WarehouseResponseEvidence(reads, refs))
    monkeypatch.setattr(deps, "load_settings", settings)
    journal = RuntimeJournal(tmp_path / "runtime")
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)

    async def investigation(client, run_id, minutes, progress):
        return await InvestigationRunner(model_for(), client, settings(), progress).run(run_id=run_id, minutes=minutes)

    async def response(client, report, digest, progress):
        return await ResponseRunner(FakeModel(final(selection(report.get("test_action", "block_one_destination")))),
            client, settings(), progress).run(report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_investigation", investigation)
    monkeypatch.setattr(deps, "run_live_response", response)
    app = server.create_app()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        assert browser.portal.call(app.state.investigation_only, 5).status_code == 202
        browser.portal.call(lambda: app.state.investigation_task)
        yield browser, app, reads, ref, journal


def propose(review, action="block_one_destination"):
    browser, app, *_ = review
    app.state.investigation_state["report"]["test_action"] = action
    assert browser.portal.call(app.state.response_only).status_code == 202
    browser.portal.call(lambda: app.state.response_task)
    state = browser.get("/api/response").json()
    assert state["status"] == "completed", state
    return {**{k: state["proposal"][k] for k in ("proposal_id", "action", "target")}, "choice": "approve"}


def audit(journal):
    return [json.loads(line) for line in (journal.directory / "audit.jsonl").read_text().splitlines()]


@pytest.mark.parametrize("action", ["block_one_destination", "continue_monitoring"])
@pytest.mark.parametrize("choice", ["approve", "reject"])
def test_choice_audited_and_only_block_approval_gets_grant(review, action, choice):
    browser, app, reads, ref, journal = review
    request = {**propose(review, action), "choice": choice}
    proposal = app.state.response_state["proposal"]
    before_ref = ref.read_bytes()
    reply = browser.post("/api/response/review", json=request)
    assert reply.status_code == 200, reply.text
    # A rejected containment is answered with the next less disruptive eligible response.
    followed = choice == "reject" and action == "block_one_destination"
    if followed:
        answer = reply.json()["proposal"]
        assert reply.json()["operator_choice"] is None and reply.json()["status"] == "completed"
        assert answer["action"] == "restrict_network_flow" and answer["after_rejection"] == "less_disruptive"
        assert answer["replaces_proposal_id"] == proposal["proposal_id"]
    else:
        assert reply.json()["operator_choice"] == choice
        assert "Warehouse" in reply.json()["message"] or "warehouse" in reply.json()["message"]
    assert '"grant_id"' not in json.dumps(reply.json())
    assert '"executor_grant"' not in json.dumps(reply.json())
    assert browser.post("/api/response/review", json=request).status_code == 409
    executable = choice == "approve" and action == "block_one_destination"
    if not executable:
        assert browser.post("/api/executor/start", json={k: request[k] for k in request if k != "choice"}).status_code == 409
    assert browser.get("/api/executor").json()["status"] == (
        "ready" if executable else "idle" if followed else "blocked")
    assert len(app.state.grants._grants) == int(choice == "approve" and action == "block_one_destination")
    records = audit(journal)
    if followed:
        assert records.pop()["event_type"] == "warehouse_followup_proposed"
    assert len(records) == 2
    expected = "rejected" if choice == "reject" else "acknowledged" if action == "continue_monitoring" else "approved"
    assert records[-1]["event_type"] == "warehouse_response_" + expected
    assert records[-1]["subject_id"] == proposal["proposal_id"]
    details = json.loads(records[-1]["details"])
    assert details == {"choice": choice, "run": proposal["run_id"],
        "report": proposal["report_id"], "action": action, "target": request["target"],
        "evidence": proposal["evidence_digest"], "sequence": proposal["event_sequence"],
        "policy": "POL-WH-RESPONSE", "version": proposal["policy_version"],
        "sha256": proposal["policy_sha256"], "policy_reviewed": True,
        "grant_issued": choice == "approve" and action == "block_one_destination",
        "grant_expires_at": (next(iter(app.state.grants._grants.values()))["expires_at"]
                             if choice == "approve" and action == "block_one_destination" else None),
        "source": "dashboard"}  # Q20a: who answered
    assert ref.read_bytes() == before_ref
    assert set(reads.paths) == {"/events?limit=100&after=0", "/health", "/rules", "/controls"}
    card = browser.get("/static/response.js").text  # the console's response card
    assert "This approval applies only to this action and target" in card
    assert "Approve and execute: " in card and "less_disruptive_eligible" in card


def current_grant_evidence(review):
    _, app, reads, ref, _ = review
    proposal = app.state.response_state["proposal"]
    return asyncio.run(WarehouseResponseEvidence(reads, ReferenceStore(ref)).capture(
        5, end=proposal["window_end"]))


def test_grant_is_short_lived_server_held_and_one_use(review):
    browser, app, _, _, _ = review
    request = propose(review)
    assert app.state.grants._grants == {}
    reply = browser.post("/api/response/review", json=request)
    assert reply.status_code == 200
    assert "grant_id" not in reply.text
    grant_id, grant = next(iter(app.state.grants._grants.items()))
    assert datetime.now(timezone.utc) < datetime.fromisoformat(grant["expires_at"])
    assert datetime.fromisoformat(grant["expires_at"]) <= datetime.now(timezone.utc) + timedelta(minutes=5)
    proposal = app.state.response_state["proposal"]
    report = app.state.investigation_state["report"]
    evidence = current_grant_evidence(review)
    assert asyncio.run(app.state.grants.consume(grant_id, proposal, report, evidence)) is True
    assert asyncio.run(app.state.grants.consume(grant_id, proposal, report, evidence)) is False
    assert app.state.grants._grants == {}


def test_simultaneous_grant_claims_allow_one_use(review):
    browser, app, _, _, _ = review
    assert browser.post("/api/response/review", json=propose(review)).status_code == 200
    grant_id = next(iter(app.state.grants._grants))
    proposal = app.state.response_state["proposal"]
    report = app.state.investigation_state["report"]
    evidence = current_grant_evidence(review)
    async def claim_twice():
        return await asyncio.gather(*(app.state.grants.consume(
            grant_id, proposal, report, evidence) for _ in range(2)))
    assert sorted(asyncio.run(claim_twice())) == [False, True]


def test_new_investigation_clears_unspent_warehouse_grant(review):
    browser, app, _, _, _ = review
    assert browser.post("/api/response/review", json=propose(review)).status_code == 200
    assert len(app.state.grants._grants) == 1
    assert browser.portal.call(app.state.investigation_only, 5).status_code == 202
    assert app.state.grants._grants == {}
    browser.portal.call(lambda: app.state.investigation_task)


def test_new_proposal_under_modified_policy_cannot_get_grant(tmp_path):
    async def check():
        ref = tmp_path / "warehouse.json"
        data = json.loads(Path("reference/warehouse_reference.json").read_text())
        data["response_policies"][0]["title"] += " changed"
        ref.write_text(json.dumps(data))
        report, evidence = await capture(DockerReads("suspicious"), ReferenceStore(ref))
        result = await ResponseRunner(FakeModel(final(selection("block_one_destination"))),
            evidence, settings()).run(report=report, evidence_digest=evidence.digest())
        assert result["status"] == "completed"
        authority = WarehouseGrantAuthority()
        assert await authority.issue(result["proposal"], report, evidence) is None
        assert authority._grants == {}
    asyncio.run(check())


@pytest.mark.parametrize("fault", ["proposal", "report", "expiry", "events", "health", "policy"])
def test_grant_claim_fails_closed_and_consumes_on_mismatch(review, fault):
    browser, app, reads, ref, _ = review
    assert browser.post("/api/response/review", json=propose(review)).status_code == 200
    grant_id = next(iter(app.state.grants._grants))
    proposal = dict(app.state.response_state["proposal"])
    report = dict(app.state.investigation_state["report"])
    evidence = current_grant_evidence(review)
    if fault == "proposal": proposal["target"] = "other.test"
    elif fault == "report": report["report_id"] = "MON-OTHER"
    elif fault == "expiry":
        app.state.grants._grants[grant_id]["expires_at"] = "2000-01-01T00:00:00+00:00"
    elif fault == "events": reads.events["latest_sequence"] += 1
    elif fault == "health": reads.health["order_service"]["available"] = False
    else: ref.write_text(ref.read_text().replace("0.6.0-reviewed", "9.9.9-test"))
    assert asyncio.run(app.state.grants.consume(grant_id, proposal, report, evidence)) is False
    assert asyncio.run(app.state.grants.consume(grant_id, app.state.response_state["proposal"],
                                                     app.state.investigation_state["report"], evidence)) is False
    assert app.state.grants._grants == {}


@pytest.mark.parametrize("field,value", [("proposal_id", "DEC-OTHER"),
    ("action", "isolate_workstation"), ("target", "workstation-07"),
    ("target", "archive.example.test ")])
def test_exact_displayed_proposal_required(review, field, value):
    browser, app, _, _, journal = review
    request = propose(review)
    assert browser.post("/api/response/review", json={**request, field: value}).status_code == 409
    assert app.state.response_state["operator_choice"] is None
    assert len(audit(journal)) == 1
    assert browser.post("/api/response/review", json=request).status_code == 200


@pytest.mark.parametrize("fault", ["expired", "reset", "events", "captured_event", "health", "rules",
    "policy", "unavailable_policy", "unavailable_reads", "incomplete", "missing_binding",
    "investigation_mode", "report_mode", "proposal_mode", "investigation_unaccepted", "policy_digest", "policy_version"])
def test_stale_incomplete_unavailable_and_cross_mode_reviews_denied(review, monkeypatch, fault):
    browser, app, reads, ref, journal = review
    request = propose(review)
    p = app.state.response_state["proposal"]
    if fault == "expired": p["expires_at"] = "2000-01-01T00:00:00+00:00"
    elif fault == "reset": reads.events["run_id"] = "b" * 24
    elif fault == "events": reads.events["latest_sequence"] += 1
    elif fault == "captured_event": reads.events["events"][0]["detail"]["accepted"] = False
    elif fault == "health": reads.health["order_service"]["available"] = False
    elif fault == "rules": reads.rules["blocked"] = True
    elif fault == "policy": ref.write_text(ref.read_text().replace("0.6.0-reviewed", "9.9.9-test"))
    elif fault == "unavailable_policy": ref.write_text("{}")
    elif fault == "unavailable_reads":
        def unavailable(*_): raise OSError("Unavailable")
        monkeypatch.setattr(DockerReads, "__call__", unavailable)
    elif fault == "incomplete": reads.events["truncated"] = True
    elif fault == "missing_binding": del app.state.investigation_state["report"]["evidence_digest"]
    elif fault == "investigation_mode": app.state.investigation_state["mode"] = "reporting"
    elif fault == "report_mode": app.state.investigation_state["report"]["mode"] = "reporting"
    elif fault == "proposal_mode": p["mode"] = "reporting"
    elif fault == "investigation_unaccepted": app.state.investigation_state["status"] = "unavailable"
    elif fault == "policy_digest": p["policy_sha256"] = "f" * 64
    elif fault == "policy_version": p["policy_version"] = "other"
    assert browser.post("/api/response/review", json=request).status_code == 409
    assert app.state.response_state["operator_choice"] is None
    assert len(audit(journal)) == 1
    assert app.state.grants._grants == {}


@pytest.mark.parametrize("execute", [False, True])
def test_audit_failure_fails_closed(review, monkeypatch, execute):
    browser, app, _, _, journal = review
    request = {**propose(review), "execute": execute}
    def fail(*_): raise OSError("Disk unavailable")
    monkeypatch.setattr(journal, "append", fail)
    assert browser.post("/api/response/review", json=request).status_code == 503
    assert app.state.response_state["status"] == "completed"
    assert app.state.response_state["operator_choice"] is None
    assert app.state.grants._grants == {}
    assert browser.post("/api/executor/start", json={}).status_code == 409
    assert not hasattr(app.state, "executor_task")


@pytest.mark.parametrize("action,choice", [("continue_monitoring", "approve"),
    ("continue_monitoring", "reject"), ("block_one_destination", "reject")])
def test_approve_execute_never_executes_monitoring_or_rejection(review, action, choice):
    browser, app, _, _, _ = review
    request = {**propose(review, action), "choice": choice, "execute": True}
    assert browser.post("/api/response/review", json=request).status_code == 200
    assert app.state.grants._grants == {}
    # A rejected block is answered with a new proposal, which again waits for an approval.
    assert app.state.executor_state["status"] == ("idle" if action == "block_one_destination" else "blocked")
    assert not hasattr(app.state, "executor_task")


@pytest.mark.parametrize("fault", ["target", "stale", "policy", "execute_type", "origin", "token"])
def test_approve_execute_rejects_invalid_or_unauthorized_requests(review, fault):
    browser, app, reads, ref, journal = review
    request = {**propose(review), "execute": True}
    status = 409
    headers = {}
    if fault == "target": request["target"] = "other.test"
    elif fault == "stale": reads.events["latest_sequence"] += 1
    elif fault == "policy": ref.write_text(ref.read_text() + " ")
    elif fault == "execute_type":
        request["execute"], status = "true", 400
    elif fault == "origin":
        headers, status = {"Origin": "https://foreign.example"}, 403
    else:
        headers, status = {"X-Dashboard-Token": "wrong"}, 403
    assert browser.post("/api/response/review", json=request, headers=headers).status_code == status
    assert app.state.grants._grants == {}
    assert not hasattr(app.state, "executor_task")
    assert len(audit(journal)) == 1


@pytest.mark.parametrize("fault", ["expiry_during_read", "handoff_replaced"])
def test_final_check_after_asynchronous_reads(review, monkeypatch, fault):
    browser, app, _, _, journal = review
    request = propose(review)
    original = WarehouseResponseEvidence.is_current
    async def changed(client):
        result = await original(client)
        if fault == "expiry_during_read":
            app.state.response_state["proposal"]["expires_at"] = "2000-01-01T00:00:00+00:00"
        else:
            app.state.investigation_state["report"] = dict(app.state.investigation_state["report"])
        return result
    monkeypatch.setattr(WarehouseResponseEvidence, "is_current", changed)
    assert browser.post("/api/response/review", json=request).status_code == 409
    assert len(audit(journal)) == 1


def test_simultaneous_reviews_are_one_use(review, monkeypatch):
    browser, _, _, _, journal = review
    request = propose(review)
    original = WarehouseResponseEvidence.is_current
    async def slow(client):
        await asyncio.sleep(0.03)
        return await original(client)
    monkeypatch.setattr(WarehouseResponseEvidence, "is_current", slow)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: browser.post("/api/response/review", json=request), range(2)))
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert len(audit(journal)) == 2


def test_event_change_between_state_reads_is_stale():
    reads = DockerReads()
    evidence = asyncio.run(WarehouseEvidence(reads).capture(5))
    def changed(path):
        result = reads(path)
        if path == "/rules": reads.events["latest_sequence"] += 1
        return result
    evidence.reader = changed
    assert asyncio.run(evidence.is_current()) is False
