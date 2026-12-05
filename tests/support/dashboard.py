"""The dashboard over the vendored warehouse lab: ticks, its log and its undo state."""

from dataclasses import replace
from pathlib import Path
import pytest
from starlette.testclient import TestClient
from product import investigation
import server
from integrations.warehouse import read_tools as warehouse_mcp
from product import watch as watch_core
from product.response import ResponseRunner
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from fakes import FakeModel, final, settings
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
def watched(lab, monkeypatch):
    """The dashboard app wired to the in-process lab; the watch ticks only when a test says so."""
    lab.refs.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(lab.refs)
    grants = WarehouseGrantAuthority()
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", lambda: WarehouseEvidence(lab.transport.reader, refs))
    monkeypatch.setattr(warehouse_deps, "WarehouseResponseEvidence",
                        lambda: WarehouseResponseEvidence(lab.transport.reader, refs))
    monkeypatch.setattr(deps, "grant_authority", lambda connector: grants)
    monkeypatch.setattr(warehouse_deps, "WarehouseExecutor", lambda *a, **k: WarehouseExecutor(grants, lab.transport, lab.journal))
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: lab.journal)
    monkeypatch.setattr(deps, "load_settings", settings)
    caps, choices = [], []

    async def fake_investigation(client, run_id, minutes, progress):
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        caps.append(("investigation", effective.max_api_rounds, minutes))
        return await InvestigationRunner(model_for(), client, effective, progress).run(run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest, progress):
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        caps.append(("response", effective.max_api_rounds, None))
        own = set((getattr(client, "carried", None) or {}).get("own") or ())  # FIX-15: never its own probes
        helper = [e["event_id"] for e in client.data["events"] if e["source_asset"] == "gateway"
                  and e["detail"].get("process") in ("warehouse-helper", "archive-sync") and e["outcome"] == "observed"
                  and e["event_id"] not in own]
        action = choices.pop(0) if choices else "restrict_network_flow"
        model = FakeModel(final(selection(action, event_ids=helper[-1:] or ["evt-000001"])))
        return await ResponseRunner(model, client, effective, progress).run(report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation)
    monkeypatch.setattr(deps, "run_live_response", fake_response)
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


def exact(proposal):
    return {key: proposal[key] for key in ("proposal_id", "action", "target")}


def analyzed(browser, app):
    """Two ticks: the fixture's helper steps are flagged, then analyzed. Returns the proposal."""
    tick(browser, app)
    tick(browser, app)
    return browser.get("/api/response").json()["proposal"]


def restore(browser, app, choice="approve"):
    """Approve or reject the pending undo or repair; wait for it to run."""
    pending = browser.get("/api/rollback").json()["proposal"]
    review = {key: pending[key] for key in ("rollback_id", "action", "target")}
    reply = browser.post("/api/rollback/review", json={**review, "choice": choice})
    assert reply.status_code in (200, 202), reply.text
    if choice == "approve":
        browser.portal.call(lambda: app.state.rollback_task)
    return browser.get("/api/rollback").json()


def quiet(app):
    app.state.watch.quiet_since -= watch_core.UNDO_QUIET
