"""Independent warehouse Response capture, scope, freshness and disabled authority."""

import asyncio
import json
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from starlette.testclient import TestClient

import server
from product.response import ResponseRunner
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from fakes import FakeModel, final, proposal, settings
from test_warehouse import DockerReads, RUN, model_for
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence
from webapp import deps
from integrations.warehouse import deps as warehouse_deps
from pathlib import Path


@pytest.mark.parametrize("kind,count,action", [("suspicious", 21, "block_one_destination"),
    ("benign", 34, "continue_monitoring")])
def test_large_run_citation_list_gets_one_correction(kind, count, action):
    async def check():
        reads = DockerReads(kind)
        while len(reads.events["events"]) < count:
            event = deepcopy(reads.events["events"][0])
            event["event_id"] = f'evt-{len(reads.events["events"]) + 1:06d}'
            reads.events["events"].append(event)
        reads.events["latest_sequence"] = count
        reads.health["telemetry"]["retained_events"] = count
        report, client = await capture(reads)
        bad, good = selection(action), selection(action)
        bad["event_ids"] = [e["event_id"] for e in reads.events["events"]]
        model = FakeModel(final(bad), final(good))
        result = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "completed" and result["api_rounds"] == 2
        assert result["proposal"]["action"] == action
        assert result["proposal"]["event_ids"] == good["event_ids"]
        rejection = next(e for e in result["trace"] if e["stage"] == "proposal_rejected")
        assert f"{count} IDs" in rejection["reason"] and rejection["retrying"] is True
        assert "1-12 unique" in model.requests[0]["instructions"]
        schema = model.requests[0]["text"]["format"]["schema"]["properties"]["event_ids"]
        assert schema["maxItems"] == 12 and schema["minItems"] == 1
        assert "1-12 unique" in json.loads(model.requests[1]["input"])["task"]
    asyncio.run(check())


@pytest.mark.parametrize("ids,message", [(None, "must be a list"), ([], "0 IDs"),
    (["evt-000001", "evt-000001"], "duplicate"), ([7], "non-string"),
    ([""], "empty or overlong"), (["x" * 301], "empty or overlong")])
def test_event_citation_format_can_be_corrected(ids, message):
    async def check():
        report, client = await capture(DockerReads())
        bad = selection()
        bad["event_ids"] = ids
        model = FakeModel(final(bad), final(selection()))
        result = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "completed" and len(model.requests) == 2
        rejection = next(e for e in result["trace"] if e["stage"] == "proposal_rejected")
        assert message in rejection["reason"]
    asyncio.run(check())


@pytest.mark.parametrize("rounds,expected_calls", [(5, 2), (1, 1)])
def test_bad_citations_stop_after_one_retry_or_round_budget(rounds, expected_calls):
    async def check():
        report, client = await capture(DockerReads())
        bad = selection()
        bad["event_ids"] *= 2
        model = FakeModel(final(bad), final(bad))
        result = await ResponseRunner(model, client, replace(settings(), max_api_rounds=rounds)).run(
            report=report, evidence_digest=client.digest())
        assert result["status"] == "model_output_invalid" and result["proposal"] is None
        assert len(model.requests) == expected_calls
        rejections = [e for e in result["trace"] if e["stage"] == "proposal_rejected"]
        assert rejections[-1]["retrying"] is False
    asyncio.run(check())


def test_citation_error_does_not_retry_invalid_target():
    async def check():
        report, client = await capture(DockerReads("suspicious"))
        bad = selection("block_one_destination")
        bad.update(target="other.test", event_ids=["evt-000003"] * 13)
        model = FakeModel(final(bad))
        result = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "model_output_invalid" and len(model.requests) == 1
        assert "outside the synthetic policy scope" in result["message"]
    asyncio.run(check())


def selection(action="continue_monitoring", **changes):
    """A fake model proposal for warehouse mode: one of the six, with the other five compared."""
    from integrations.warehouse import actions as warehouse_actions
    from integrations.warehouse import response as warehouse_response
    entry = warehouse_actions.REGISTRY.get(action)
    data = proposal(action=action, target=entry.target if entry else "",
        event_ids=["evt-000003"] if action in warehouse_response.NEEDS_SUSPICIOUS_TRANSFER else ["evt-000001"],
        reference_ids=["BASE-WH-ORDERS", "POL-WH-RESPONSE"])
    data["alternatives"] = [{"action": other, "tradeoff": f"Synthetic impact of {other}"}
                            for other in warehouse_response.ACTIONS if other != action]
    data.update(changes)
    return data


async def capture(reads, references=None):
    investigation = await WarehouseEvidence(reads, references).capture(5)
    result = await InvestigationRunner(model_for(), investigation, settings()).run(run_id=RUN)
    assert result["status"] == "completed"
    report = result["report"]
    response = await WarehouseResponseEvidence(reads, references).capture(5, end=report["window_end"])
    assert response is not investigation and response.digest() == report["evidence_digest"]
    return report, response


@pytest.mark.parametrize("kind,action", [("normal", "continue_monitoring"),
    ("suspicious", "block_one_destination"), ("benign", "continue_monitoring")])
def test_independent_proposal_and_mission_comparison(kind, action):
    async def check():
        reads = DockerReads(kind)
        report, client = await capture(reads)
        model = FakeModel(final(selection(action)))
        result = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "completed", result
        p = result["proposal"]
        assert p["mode"] == "warehouse" and p["proposal_only"] is True
        assert p["window_end"] == report["window_end"]
        c = p["observed_comparison"]
        assert c["mission"]["mission_supported"] is True
        assert c["mission"]["processed_orders"] == 1
        candidates = {item["action"]: item for item in c["candidates"]}
        assert list(candidates) == ["continue_monitoring", "restrict_network_flow", "block_one_destination",
                                    "disable_account", "activate_backup", "isolate_workstation"]
        assert "order submissions" in candidates["isolate_workstation"]["mission_disruption"]
        assert candidates["block_one_destination"]["exact_target_observed"] == (kind != "normal")
        if kind == "benign":
            assert c["change_records"][0]["scope_supported"] is True
            assert all(c["change_records"][0]["checks"].values())
            assert '"approved_status": "unknown"' in model.requests[0]["input"]
        assert "reporting-workstation" not in model.requests[0]["instructions"]
        assert set(reads.paths) == {"/events?limit=100&after=0", "/health", "/rules", "/controls"}
        with pytest.raises(ValueError):
            await client.call_tool("execute_approved_response", {})
    asyncio.run(check())


def test_warehouse_isolation_is_compared_but_denied():
    async def check():
        report, client = await capture(DockerReads("suspicious"))
        result = await ResponseRunner(FakeModel(final(selection("isolate_workstation"))),
            client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "model_output_invalid" and result["proposal"] is None
        # Order intake is on workstation-07, so isolation is refused under rule C12 (C4e).
        assert "rule C12" in result["message"] and result["retryable"] is False
    asyncio.run(check())


def test_matching_change_record_prevents_warehouse_block():
    async def check():
        report, client = await capture(DockerReads("benign"))
        result = await ResponseRunner(FakeModel(final(selection("block_one_destination"))),
            client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "model_output_invalid" and result["proposal"] is None
        assert "uncovered suspicious-transfer evidence" in result["message"]
    asyncio.run(check())


@pytest.mark.parametrize("fault", ["partial_run", "unhealthy_workstation"])
def test_warehouse_block_requires_complete_run_and_healthy_mission(fault):
    async def check():
        reads = DockerReads("suspicious")
        if fault == "partial_run":
            reads.events["events"][-1]["timestamp"] = "2000-01-01T00:00:00+00:00"
        else:
            reads.health["workstation"]["healthy"] = False
        report, client = await capture(reads)
        result = await ResponseRunner(FakeModel(final(selection("block_one_destination"))),
            client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "model_output_invalid" and result["proposal"] is None
        assert "complete, healthy" in result["message"]
    asyncio.run(check())


@pytest.mark.parametrize("field,value", [("run_id", "b" * 24), ("scope", "workstation-99"),
    ("process", "other-helper"), ("destination", "other.test"), ("purpose", "other work"),
    ("max_requests", 0), ("max_requests", True), ("status", "pending")])
def test_scoped_change_must_match_every_dimension(field, value):
    async def check():
        reads = DockerReads("benign")
        reads.events["events"][-1]["detail"][field] = value
        report, client = await capture(reads)
        result = await ResponseRunner(FakeModel(final(selection())), client, settings()).run(
            report=report, evidence_digest=client.digest())
        assert result["status"] == "completed"
        assert result["proposal"]["observed_comparison"]["change_records"][0]["scope_supported"] is False
    asyncio.run(check())


@pytest.mark.parametrize("outcome,connection", [("denied", "denied"), ("failed", "failed"),
    ("failed", "completed"), ("denied", "completed")])
def test_attempt_does_not_support_completed_block(outcome, connection):
    async def check():
        reads = DockerReads("suspicious")
        reads.events["events"][2]["outcome"] = outcome
        reads.events["events"][2]["detail"]["connection"] = connection
        report, client = await capture(reads)
        result = await ResponseRunner(FakeModel(final(selection("block_one_destination"))), client, settings()).run(
            report=report, evidence_digest=client.digest())
        assert result["status"] == "model_output_invalid" and result["proposal"] is None
    asyncio.run(check())


@pytest.mark.parametrize("change", ["reset", "events", "health", "rules", "references"])
def test_changes_during_response_invalidate_proposal(change, tmp_path):
    async def check():
        ref = tmp_path / "warehouse.json"
        ref.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
        reads = DockerReads("suspicious")
        report, client = await capture(reads, ReferenceStore(ref))
        class ChangingModel(FakeModel):
            async def create(self, **request):
                if change == "reset": reads.events.update(run_id="b" * 24, events=[], latest_sequence=0)
                elif change == "events": reads.events["latest_sequence"] += 1
                elif change == "health": reads.health["order_service"]["available"] = False
                elif change == "rules": reads.rules["blocked"] = True
                else: ref.write_text(ref.read_text().replace('0.6.0-reviewed', '9.9.9-test'))
                return await super().create(**request)
        result = await ResponseRunner(ChangingModel(final(selection())), client, settings()).run(
            report=report, evidence_digest=client.digest())
        assert result["status"] != "completed" and result["proposal"] is None
    asyncio.run(check())


@pytest.mark.parametrize("fault", ["truncated", "dropped", "empty", "window", "sequence", "mode", "missing_policy", "gap", "telemetry"])
def test_missing_or_stale_evidence_prevents_model(fault, tmp_path):
    async def check():
        reads = DockerReads()
        if fault == "truncated": reads.events["truncated"] = True
        if fault == "dropped": reads.events["dropped_events"] = 1
        if fault == "gap": reads.events["latest_sequence"] = 2
        if fault == "telemetry": reads.health["telemetry"]["healthy"] = False
        report, client = await capture(reads)
        if fault == "empty": client.data["events"] = []
        if fault == "window": report["window_start"] = "2000-01-01T00:00:00+00:00"
        if fault == "sequence": report["event_sequence"] = "999"
        if fault == "mode": report["mode"] = "reporting"
        if fault == "missing_policy": client.references = ReferenceStore(tmp_path / "missing.json")
        model = FakeModel()
        result = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] != "completed" and not model.requests
    asyncio.run(check())


def test_warehouse_policy_requires_only_monitoring_and_approved_block(tmp_path):
    async def check():
        ref = tmp_path / "warehouse.json"
        original = json.loads(Path("reference/warehouse_reference.json").read_text())
        for field, action in (("allowed_actions", "block_one_destination"),
                              ("approval_required_for", "block_one_destination")):
            data = json.loads(json.dumps(original))
            data["response_policies"][0][field].remove(action)
            if field == "allowed_actions":
                data["response_policies"][0]["approval_required_for"].remove(action)
            ref.write_text(json.dumps(data))
            report, client = await capture(DockerReads(), ReferenceStore(ref))
            model = FakeModel()
            result = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
            assert result["status"] == "insufficient_evidence" and not model.requests
    asyncio.run(check())


def test_response_refuses_a_client_without_a_warehouse_capture():
    from mcp import Client
    async def check():
        report, _ = await capture(DockerReads())
        model = FakeModel()
        async with Client(server.mcp) as client:
            result = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest="wrong-mode")
        assert result["status"] == "stale_evidence" and not model.requests
    asyncio.run(check())


@pytest.mark.parametrize("changes", [dict(target="other.test"), dict(reference_ids=["BASE-REPORT-01"]),
    dict(event_ids=["it-0003"]), dict(reason=""), dict(reason="x" * 2001),
    dict(mission_impact="x" * 1001), dict(alternatives=[]), dict(preconditions=[]),
    dict(uncertainties=[]), dict(action="revoke_credentials")])
def test_contract_rejects_invalid_scope_citations_and_explanations(changes):
    async def check():
        report, client = await capture(DockerReads("suspicious"))
        data = selection()
        data.update(changes)
        model = FakeModel(final(data), final(data))
        result = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "model_output_invalid" and result["proposal"] is None
    asyncio.run(check())


@pytest.mark.parametrize("change", ["reset", "events", "health", "rules", "references", "none"])
def test_dashboard_warehouse_handoff_display_freshness_and_disabled_authority(change, monkeypatch, tmp_path):
    reads = DockerReads("suspicious")
    ref = tmp_path / "warehouse.json"
    ref.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(ref)
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", lambda: WarehouseEvidence(reads, refs))
    monkeypatch.setattr(warehouse_deps, "WarehouseResponseEvidence", lambda: WarehouseResponseEvidence(reads, refs))
    monkeypatch.setattr(deps, "load_settings", settings)
    monkeypatch.setattr(deps.RuntimeJournal, "append", lambda *args: None)
    async def investigation(client, run_id, minutes, progress):
        return await InvestigationRunner(model_for(), client, settings(), progress).run(run_id=run_id, minutes=minutes)
    async def response(client, report, digest, progress):
        return await ResponseRunner(FakeModel(final(selection("block_one_destination"))), client, settings(), progress).run(
            report=report, evidence_digest=digest)
    monkeypatch.setattr(deps, "run_live_investigation", investigation)
    monkeypatch.setattr(deps, "run_live_response", response)
    app = server.create_app()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        assert browser.post("/api/analysis/start", json={"minutes": 5, "mode": "warehouse"}).status_code == 202
        browser.portal.call(lambda: app.state.analysis_task)
        state = browser.get("/api/response").json()
        assert state["status"] == "completed", state
        p = state["proposal"]
        assert p["proposal_only"] is True
        assert browser.post("/api/response/review", json={}).status_code == 400
        assert browser.post("/api/executor/start", json={}).status_code == 409
        assert app.state.grants._grants == {}
        if change == "reset": reads.events.update(run_id="b" * 24, events=[], latest_sequence=0)
        elif change == "events": reads.events["latest_sequence"] += 1
        elif change == "health": reads.health["workstation"]["connected"] = False
        elif change == "rules": reads.rules["blocked"] = True
        elif change == "references": ref.write_text(ref.read_text() + " ")
        else: return
        state = browser.get("/api/response").json()
        assert state["status"] == "stale_evidence" and state["proposal"] is None
        stale = {key: p[key] for key in ("proposal_id", "action", "target")}
        assert browser.post("/api/response/review", json={**stale, "choice": "approve"}).status_code == 409


def test_run_wide_change_bound_not_confirmed_from_partial_window():
    async def check():
        reads = DockerReads("benign")
        reads.events["events"][1]["timestamp"] = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        report, client = await capture(reads)
        data = selection()
        result = await ResponseRunner(FakeModel(final(data)), client, settings()).run(report=report, evidence_digest=client.digest())
        c = result["proposal"]["observed_comparison"]
        assert c["full_run_in_window"] is False
        assert c["change_records"][0]["checks"]["request_bound"] is False
    asyncio.run(check())
