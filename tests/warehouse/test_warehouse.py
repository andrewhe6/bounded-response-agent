"""Warehouse read contract and real Investigation validation, without Docker or model calls."""

import asyncio
import json
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

import server
from integrations.warehouse import adapter as warehouse
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from product.runtime_store import RuntimeJournal
from fakes import FakeModel, final_report, investigation_settings as settings, investigation_tool_call as tool_call
from webapp import deps
from integrations.warehouse import deps as warehouse_deps
from warehouse_reads import DockerReads, model_for, RUN


@pytest.mark.parametrize("kind", ["normal", "suspicious", "benign"])
def test_mapping_and_citations(kind, tmp_path):
    reads = DockerReads(kind)
    async def check():
        client = await warehouse.WarehouseEvidence(reads).capture(5)
        result = (await client.call_tool("get_it_recent_events", {"minutes": 5, "limit": 100})).structured_content
        assert result["events"] == reads.events["events"]
        assert result["latest_sequence"] == len(reads.events["events"])
        assert (await client.call_tool("get_it_environment", {})).structured_content["health"] == reads.health
        model = model_for()
        report = await InvestigationRunner(model, client, settings()).run(run_id=client.run_id)
        assert report["status"] == "completed"
        assert report["report"]["mode"] == "warehouse" and report["report"]["run_id"] == RUN
        RuntimeJournal(tmp_path).append("reports", report["report"])
        assert "reporting-workstation" not in model.requests[0]["instructions"]
        assert "BASE-REPORT-01" not in str(report) + str(model.requests)
        assert set(reads.paths) == {"/events?limit=100&after=0", "/health", "/rules", "/controls"}
        assert "scenario" not in str(result) and "fault" not in str(result)
    asyncio.run(check())


def test_model_visible_text_matches_capability():
    # P2.2a: approved warehouse controls do execute, so no model-visible text may say otherwise.
    from integrations.warehouse.response import WarehouseResponseEvidence, comparison
    async def check():
        reads = DockerReads("suspicious")
        client = await warehouse.WarehouseEvidence(reads).capture(5)
        model = model_for()
        assert (await InvestigationRunner(model, client, settings()).run(run_id=RUN))["status"] == "completed"
        response = await WarehouseResponseEvidence(reads).capture(5)
        baseline = response.references.lookup("baselines", "BASE-WH-ORDERS")["record"]
        checked = comparison(reads.events["events"], baseline, {
            "latest_sequence": reads.events["latest_sequence"], "run_id": RUN,
            "health": reads.health, "rules": reads.rules, "controls": reads.controls})
        text = json.dumps([model.requests[0]["instructions"],
                           (await client.call_tool("get_it_environment", {})).structured_content["limitations"],
                           (await response.call_tool("get_it_environment", {})).structured_content["limitations"],
                           checked["candidates"]])
        assert "unavailable" not in text.lower() and "none is available" not in text
        assert "operator's approval" in text and "Execution agent" in text
    asyncio.run(check())


def test_warehouse_model_request_exposes_report_limits():
    async def check():
        client = await warehouse.WarehouseEvidence(DockerReads("suspicious")).capture(5)
        model = model_for()
        result = await InvestigationRunner(model, client, settings()).run(run_id=RUN)
        assert result["status"] == "completed"
        schema = model.requests[0]["text"]["format"]["schema"]
        assert schema["properties"]["assessment"]["maxLength"] == 500
        assert schema["properties"]["event_ids"]["maxItems"] == 12
        assert "representative event IDs" in model.requests[0]["instructions"]
    asyncio.run(check())


def test_empty_truncated_and_fixed_windows(monkeypatch):
    async def check():
        reads = DockerReads()
        reads.events.update(truncated=True, dropped_events=3)
        reads.events["latest_sequence"] = 4
        reads.events["events"][0]["event_id"] = "evt-000004"
        client = await warehouse.WarehouseEvidence(reads).capture(5)
        args = {"minutes": 5, "limit": 100}
        first = (await client.call_tool("get_it_recent_events", args)).structured_content
        assert "Incomplete event history" in str(first["limitations"])
        assert first == (await client.call_tool("get_it_recent_events", args)).structured_content
        class Later(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.now(tz) + timedelta(hours=1)
        monkeypatch.setattr(warehouse, "datetime", Later)
        assert first == (await client.call_tool("get_it_recent_events", args)).structured_content
        monkeypatch.setattr(warehouse, "datetime", datetime)
        with pytest.raises(ValueError, match="widen"):
            await client.call_tool("get_it_recent_events", {"minutes": 10, "limit": 100})
        reads.events.update(events=[], latest_sequence=0, dropped_events=0, truncated=False)
        client = await warehouse.WarehouseEvidence(reads).capture(5)
        result = await InvestigationRunner(FakeModel(), client, settings()).run(run_id=RUN)
        assert result["status"] == "insufficient_evidence" and result["api_rounds"] == 0
    asyncio.run(check())


@pytest.mark.parametrize("failure", ["offline", "shape", "health", "rules", "timestamp", "run", "event", "private"])
def test_invalid_or_unavailable(failure):
    reads = DockerReads()
    if failure == "shape": reads.events["events"] = "bad"
    if failure == "health": reads.health["order_service"]["available"] = "yes"
    if failure == "rules": reads.rules["blocked"] = 1
    if failure == "timestamp": reads.events["events"][0]["timestamp"] = "bad"
    if failure == "run": reads.rules["run_id"] = "b" * 24
    if failure == "event": reads.events["events"][0]["event_id"] = "it-0001"
    if failure == "private": reads.events["events"][0]["detail"]["scenario_name"] = "operator-only"
    def reader(path):
        if failure == "offline": raise OSError("offline")
        return reads(path)
    with pytest.raises((ValueError, OSError)):
        asyncio.run(warehouse.WarehouseEvidence(reader).capture(5))


def test_http_boundary_and_response_limits(monkeypatch):
    requests = []
    payload = b'{}'
    def open_read(url, timeout):
        requests.append((url, timeout))
        return BytesIO(payload)
    handlers = []
    def opener(*items):
        handlers.extend(items)
        return SimpleNamespace(open=open_read)
    monkeypatch.setattr(warehouse, "build_opener", opener)
    assert warehouse.read_docker("/health") == {}
    assert requests == [("http://127.0.0.1:8765/health", 2)]
    assert handlers[0].proxies == {} and isinstance(handlers[1], warehouse.NoRedirect)
    assert handlers[1].redirect_request(None) is None
    for path in ("/control", "http://127.0.0.1:8766/health", "/operator/reset"):
        with pytest.raises(ValueError): warehouse.read_docker(path)
    for payload in (b'[]', b'invalid', b' ' * (64 * 1024 + 1)):
        with pytest.raises(ValueError): warehouse.read_docker("/health")


def test_configured_read_url_and_invalid_settings(monkeypatch, tmp_path):
    from product import integration_settings
    from integrations.warehouse import settings as warehouse_settings
    from integrations.warehouse import control as warehouse_control
    opened = []
    def opener(*_handlers):
        return SimpleNamespace(open=lambda url, timeout: opened.append(url) or BytesIO(b'{"run_id": null}'))
    monkeypatch.setattr(warehouse, "build_opener", opener)
    monkeypatch.setattr(warehouse_control, "build_opener", opener)
    path = tmp_path / "integrations.toml"
    monkeypatch.setattr(integration_settings, "INTEGRATIONS_PATH", path)
    path.write_text(f'[warehouse]\nread_url = "http://localhost:9765"\n'
                    f'contract = "{warehouse_settings.SUPPORTED_CONTRACT}"\n')
    warehouse.read_docker("/rules")
    warehouse_control.WarehouseControl().read("ready", RUN)
    assert opened == ["http://localhost:9765/rules", "http://localhost:9765/ready"]
    path.write_text('[warehouse]\nread_url = "http://192.0.2.1:8765"\n'
                    f'contract = "{warehouse_settings.SUPPORTED_CONTRACT}"\n')
    with pytest.raises(ValueError, match="settings invalid"):
        warehouse.read_docker("/rules")
    with pytest.raises(ValueError, match="read_unavailable"):
        warehouse_control.WarehouseControl().read("ready", RUN)
    assert len(opened) == 2


@pytest.mark.parametrize("change", ["reset", "new_event", "references"])
def test_changes_during_model_reject_report(change, tmp_path):
    ref = tmp_path / "reference.json"
    ref.write_bytes((Path(warehouse.__file__).parents[2] / "reference" / "warehouse_reference.json").read_bytes())
    reads = DockerReads()
    async def check():
        client = await warehouse.WarehouseEvidence(reads, ReferenceStore(ref)).capture(5)
        class ChangingModel(FakeModel):
            async def create(self, **request):
                reply = await super().create(**request)
                if len(self.requests) == 1:  # the lab changes while the model writes its report
                    if change == "reset": reads.events.update(run_id="b" * 24, events=[], latest_sequence=0)
                    elif change == "new_event": reads.events["latest_sequence"] += 1
                    else: ref.write_text(ref.read_text() + " ")
                return reply
        model = model_for()
        result = await InvestigationRunner(ChangingModel(*model.queue), client, settings()).run(run_id=RUN)
        assert result["status"] == "stale_evidence" and result["report"] is None
    asyncio.run(check())


def test_reporting_citations_cannot_enter_warehouse():
    async def check():
        client = await warehouse.WarehouseEvidence(DockerReads()).capture(5)
        assert (await client.call_tool("get_reference_baseline", {"baseline_id": "BASE-REPORT-01"})).structured_content["status"] == "not_found"
        with pytest.raises(ValueError): await client.call_tool("execute_approved_response", {})
        bad = final_report(event_ids=["it-0003"], reference_ids=["BASE-WH-ORDERS"])
        result = await InvestigationRunner(FakeModel(bad, bad), client, settings()).run(run_id=RUN)
        assert result["status"] == "model_output_invalid"
        # No tool is offered in warehouse mode, so a model-selected read is refused, not answered.
        lookup = tool_call("get_reference_baseline", {"baseline_id": "BASE-WH-ORDERS"})
        refused = await InvestigationRunner(FakeModel(lookup), client, settings()).run(run_id=RUN)
        assert refused["status"] == "model_output_invalid" and refused["model_tool_calls"] == 0
    asyncio.run(check())


def test_dashboard_warehouse_run_and_response_boundary(monkeypatch):
    reads = DockerReads()
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", lambda: warehouse.WarehouseEvidence(reads))
    monkeypatch.setattr(deps, "load_settings", settings)
    async def run(client, run_id, minutes, progress):
        assert run_id == RUN
        return await InvestigationRunner(model_for(), client, settings(), progress).run(run_id=run_id, minutes=minutes)
    monkeypatch.setattr(deps, "run_live_investigation", run)
    monkeypatch.setattr(deps.RuntimeJournal, "append", lambda *args: None)
    app = server.create_app()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        assert "dashboard" in browser.get("/").text
        assert browser.portal.call(app.state.investigation_only, 5).status_code == 202
        # Waiting on the task avoids sleeps and proves the actual dashboard worker path.
        browser.portal.call(lambda: app.state.investigation_task)
        report = browser.get("/api/investigation").json()
        assert report["status"] == "completed" and report["report"]["run_id"] == RUN
        assert browser.post("/api/response/review", json={}).status_code == 400
        reply = browser.post("/api/executor/start", json={})
        assert reply.status_code == 409 and "No matching unspent warehouse approval" in reply.text
