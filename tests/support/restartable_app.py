"""A dashboard app that can be stopped and started again on the same store."""

from __future__ import annotations
import contextlib
from dataclasses import replace
from pathlib import Path
import pytest
from starlette.testclient import TestClient
from product import investigation
import server
from integrations.warehouse import read_tools as warehouse_mcp
from product.agent_store import AgentStore
from product.response import ResponseRunner
from fakes import FakeModel, final, settings
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from warehouse_reads import model_for
from warehouse_selection import selection
from warehouse_lab import lab  # noqa: F401 - a fixture
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence
from integrations.warehouse.executor import WarehouseExecutor
from warehouse_grants import WarehouseGrantAuthority
from webapp import deps
from integrations.warehouse import deps as warehouse_deps


@pytest.fixture
def restartable(lab, monkeypatch):
    """Start the dashboard app on the in-process lab as often as a test likes, over one database."""
    lab.refs.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(lab.refs)
    store = AgentStore.in_memory()
    calls = []
    monkeypatch.setattr(deps, "open_store", lambda: store)
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", lambda: WarehouseEvidence(lab.transport.reader, refs))
    monkeypatch.setattr(warehouse_deps, "WarehouseResponseEvidence",
                        lambda: WarehouseResponseEvidence(lab.transport.reader, refs))
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: lab.journal)
    monkeypatch.setattr(deps, "load_settings", settings)

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        return await InvestigationRunner(model_for(), client, effective, progress).run(run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest, progress):
        calls.append("response")
        helper = [e["event_id"] for e in client.data["events"] if e["source_asset"] == "gateway"
                  and e["detail"].get("process") == "warehouse-helper" and e["outcome"] == "observed"]
        model = FakeModel(final(selection("restrict_network_flow", event_ids=helper[-1:])))
        return await ResponseRunner(model, client, settings(), progress).run(report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation)
    monkeypatch.setattr(deps, "run_live_response", fake_response)
    with contextlib.ExitStack() as stack:
        started = []

        def start():
            # Each start is a new server: fresh memory, a fresh grant authority, the same database.
            # The one before it stopped cleanly, so its writer lease is released (N7).
            for previous in started:
                previous.state.dashboard.shutdown()
            grants = WarehouseGrantAuthority()
            monkeypatch.setattr(deps, "grant_authority", lambda connector: grants)
            monkeypatch.setattr(warehouse_deps, "WarehouseExecutor",
                                lambda *a, **k: WarehouseExecutor(grants, lab.transport, lab.journal))
            app = server.create_app(watch_loop=False)
            app.state.watch.reader = lab.transport.reader
            started.append(app)
            warehouse_mcp.captures.clear()
            browser = stack.enter_context(TestClient(app, base_url="http://127.0.0.1:8000"))
            browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
            return browser, app
        yield start, calls, store
