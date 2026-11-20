"""A restarted server resumes the same run: it analyzes nothing again and keeps what it did (M1e)."""

from __future__ import annotations

import contextlib
from dataclasses import replace
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from product import investigation
import server
from integrations.warehouse import read_tools as warehouse_mcp
from integrations.warehouse import watch as warehouse_watch
from product.agent_store import AgentStore
from product.response import ResponseRunner
from fakes import FakeModel, final, settings
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from test_dashboard_watch import exact, tick
from test_warehouse import model_for
from test_warehouse_response import selection
from test_warehouse_executor import lab  # noqa: F401 - the vendored lab in process
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence
from integrations.warehouse.executor import WarehouseExecutor
from integrations.warehouse.grant import WarehouseGrantAuthority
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


def logged(browser):
    return [entry["text"] for entry in browser.get("/api/watch").json()["log"]]


def test_a_restart_after_a_verified_control_analyzes_nothing_again_and_can_still_undo_it(lab, restartable):
    start, calls, store = restartable
    browser, app = start()
    tick(browser, app)  # the fixture's helper steps are flagged
    tick(browser, app)  # and analyzed
    proposal = browser.get("/api/response").json()["proposal"]
    assert browser.post("/api/response/review", json={**exact(proposal), "choice": "approve",
                                                      "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    tick(browser, app)  # past the Executor's own probes
    assert calls == ["investigation", "response"] and store.load_controls()[0]["restrict_network_flow"]
    incident = app.state.incidents.current["incident_id"]

    browser, app = start()  # the restart
    for _ in range(3):
        tick(browser, app)
    assert calls == ["investigation", "response"]  # nothing analyzed again
    assert any("resumed lab run" in text and "not analyzed again" in text for text in logged(browser))
    assert app.state.watch.ledger.used(app.state.watch.clock()) == 2  # the model-call ledger carried over
    assert app.state.incidents.current["incident_id"] == incident  # the same incident continues
    dashboard = app.state.dashboard
    assert list(dashboard.agent_controls) == ["restrict_network_flow"]
    assert [record["action"] for record in dashboard.executions] == ["restrict_network_flow"]
    assert browser.get("/api/watch").json()["last_scan"]["outside"] == []  # still recognized as the agent's own

    app.state.watch.quiet_since -= warehouse_watch.UNDO_QUIET
    tick(browser, app)
    undo = browser.get("/api/rollback").json()["proposal"]
    assert undo["proposed_by"] == "agent" and undo["action"] == "allow_network_flow"
    review = {key: undo[key] for key in ("rollback_id", "action", "target")}
    assert browser.post("/api/rollback/review", json={**review, "choice": "approve"}).status_code == 202
    browser.portal.call(lambda: app.state.rollback_task)
    assert browser.get("/api/rollback").json()["status"] == "restored"
    assert store.load_controls() == ({}, [])
    assert app.state.incidents.get(incident)["outcome"] == "restored"

    browser, app = start()  # a third start: the undo was offered once, and nothing else is pending
    tick(browser, app)
    app.state.watch.quiet_since -= warehouse_watch.UNDO_QUIET
    tick(browser, app)
    assert browser.get("/api/rollback").json()["status"] in {"idle", "available"} and calls == ["investigation", "response"]


def test_flags_waiting_at_a_restart_are_still_analyzed(lab, restartable):
    start, calls, store = restartable
    browser, app = start()
    tick(browser, app)  # flagged, settling: not analyzed yet
    assert calls == [] and len(store.load_cursor()["pending"]) == 6
    browser, app = start()
    tick(browser, app)
    assert calls == ["investigation", "response"]
    assert any("6 flagged event(s) still wait" in text for text in logged(browser))


def test_a_new_run_after_a_restart_starts_fresh(lab, restartable):
    start, calls, store = restartable
    browser, app = start()
    tick(browser, app)
    tick(browser, app)
    assert calls == ["investigation", "response"]
    lab.run = lab.orders.operator("/operator/reset", {"run_id": lab.run})["run_id"]
    browser, app = start()
    tick(browser, app)
    assert not any("resumed lab run" in text for text in logged(browser))
    assert store.load_cursor()["run_id"] == lab.run and store.load_cursor()["pending"] == []
