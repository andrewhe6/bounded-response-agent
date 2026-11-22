"""The two-step plan (M3e) through the dashboard server, on the vendored lab, with fake models.

A compromise is stopped only by isolating workstation-07, which rule C12 refuses while order intake
is on it. Response proposes the backup with `plan_next`; once the operator's approved backup is
verified, the watch runs one more analysis from fresh evidence, and Response proposes the isolation.
"""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from product import investigation
import server
from integrations.warehouse import read_tools as warehouse_mcp
from product.response import ResponseRunner
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from fakes import FakeModel, final, settings
from test_dashboard_watch import log, tick
from test_warehouse import model_for
from test_warehouse_response import selection
from test_warehouse_executor import lab  # noqa: F401 - the vendored lab in process
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence, reviewed_baseline
from integrations.warehouse.executor import WarehouseExecutor
from integrations.warehouse.grant import WarehouseGrantAuthority
from integrations.warehouse.impact import closes, suspicious_flows
from webapp import deps
from integrations.warehouse import deps as warehouse_deps

PLAN = ("activate_backup", {"plan_next": "isolate_workstation"})


@pytest.fixture
def planned(lab, monkeypatch):
    """The dashboard on a fresh lab run with one compromise step; Response's fake model answers
    from a queue of (action, extra fields), citing transfers on the flows the action closes."""
    lab.run = lab.orders.reset()["run_id"]
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "compromise"})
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
    calls, choices = [], []

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        return await InvestigationRunner(model_for(), client, effective, progress).run(run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest, progress):
        calls.append("response")
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        action, fields = choices.pop(0)
        flows = suspicious_flows(client.data["events"], reviewed_baseline(refs))
        cited = [event_id for flow in flows if closes(action, flow) for event_id in flow["event_ids"]]
        model = FakeModel(final(selection(action, event_ids=cited[-12:] or ["evt-000001"], **fields)))
        return await ResponseRunner(model, client, effective, progress).run(report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation)
    monkeypatch.setattr(deps, "run_live_response", fake_response)
    app = server.create_app(watch_loop=False)
    app.state.watch.reader = lab.transport.reader
    warehouse_mcp.captures.clear()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield browser, app, calls, choices
    warehouse_mcp.captures.clear()


def approve(browser, app):
    """Approve and execute the waiting proposal, and wait for the Executor's verdict."""
    proposal = browser.get("/api/response").json()["proposal"]
    exact = {key: proposal[key] for key in ("proposal_id", "action", "target")}
    assert browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    return proposal, browser.get("/api/executor").json()


def audits(lab):
    path = lab.journal.directory / "audit.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_a_verified_backup_with_a_plan_brings_the_isolation_from_fresh_evidence(lab, planned):
    browser, app, calls, choices = planned
    choices += [PLAN, ("isolate_workstation", {})]
    tick(browser, app)  # the compromise step is flagged
    tick(browser, app)  # settled: one automatic analysis
    backup, outcome = approve(browser, app)
    assert backup["action"] == "activate_backup" and backup["plan_next"] == "isolate_workstation"
    candidate = next(item for item in backup["observed_comparison"]["candidates"] if item["action"] == "activate_backup")
    assert candidate["enables"] == "isolate_workstation"
    assert outcome["status"] == "verified"
    continued = [item for item in audits(lab) if item["event_type"] == "plan_continued"]
    assert len(continued) == 1 and continued[0]["subject_id"] == backup["proposal_id"]
    assert json.loads(continued[0]["details"]) == {"verified": "activate_backup", "plan_next": "isolate_workstation",
                                                   "run": lab.run, "model_called": False}
    assert any("enables isolate_workstation" in text for text in log(browser, "agent"))
    tick(browser, app)  # the plan's one automatic analysis, from fresh evidence
    assert calls == ["investigation", "response"] * 2
    assert any("for the plan's next step" in text for text in log(browser, "agent"))
    isolation = browser.get("/api/response").json()["proposal"]
    assert isolation["action"] == "isolate_workstation" and isolation["plan_next"] is None
    item = next(item for item in isolation["observed_comparison"]["candidates"] if item["action"] == "isolate_workstation")
    assert item["preconditions_hold"] and item["would_stop_observed_activity"]
    assert lab.orders.get("/controls", {})["order_intake"]["active"] == "backup-station-01"
    # The incident holds both steps and the plan between them.
    incident = browser.get("/api/overview").json()["incident"]
    timeline = browser.get(f"/api/incidents/{incident['incident_id']}").json()["timeline"]
    kinds = [entry["kind"] for entry in timeline]
    assert kinds.index("verified") < kinds.index("plan_continued") < len(kinds) - 1
    # The isolation is the operator's to approve; once verified, the plan is spent.
    _, done = approve(browser, app)
    assert done["status"] == "verified"
    tick(browser, app)
    tick(browser, app)
    assert len(calls) == 4 and len([item for item in audits(lab) if item["event_type"] == "plan_continued"]) == 1


def test_without_a_plan_a_verified_backup_starts_no_analysis(lab, planned):
    browser, app, calls, choices = planned
    choices.append(("activate_backup", {}))
    tick(browser, app)
    tick(browser, app)
    backup, outcome = approve(browser, app)
    assert backup["plan_next"] is None and outcome["status"] == "verified"
    tick(browser, app)
    tick(browser, app)
    assert calls == ["investigation", "response"]
    assert not any(item["event_type"] == "plan_continued" for item in audits(lab))


def test_analyze_now_covers_the_plans_next_step(lab, planned):
    browser, app, calls, choices = planned
    choices += [PLAN, ("isolate_workstation", {})]
    tick(browser, app)
    tick(browser, app)
    _, outcome = approve(browser, app)
    assert outcome["status"] == "verified"
    watch = app.state.watch
    assert calls == ["investigation", "response"] and [item["id"][:5] for item in watch.pending] == ["plan-"]
    started = browser.post("/api/analysis/start", json={"minutes": 60, "mode": "warehouse"})
    assert started.status_code == 202, started.text
    browser.portal.call(lambda: app.state.analysis_task)
    assert calls == ["investigation", "response"] * 2 and watch.pending == []
    assert browser.get("/api/response").json()["proposal"]["action"] == "isolate_workstation"
    tick(browser, app)
    assert calls == ["investigation", "response"] * 2  # the plan's next step is analyzed once


def test_an_operator_chosen_alternative_takes_its_plan_from_the_comparison(lab, planned):
    browser, app, calls, choices = planned
    choices.append(("block_one_destination", {}))
    tick(browser, app)
    tick(browser, app)
    proposal = browser.get("/api/response").json()["proposal"]
    assert proposal["action"] == "block_one_destination" and proposal["plan_next"] is None
    chosen = browser.post("/api/response/choose", json={"proposal_id": proposal["proposal_id"],
                                                         "action": "activate_backup", "target": "order-intake"})
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["proposal"]["plan_next"] == "isolate_workstation"
