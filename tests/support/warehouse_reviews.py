"""Propose, approve and audit a warehouse response through the dashboard."""

import json
import pytest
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
