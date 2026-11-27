"""Run an analysis and approve its proposal through the dashboard, over a contract system."""

from __future__ import annotations
from dataclasses import replace
from types import SimpleNamespace
import pytest
from starlette.testclient import TestClient
from contract_fixture import connected
from fakes import FakeModel, final, final_report, proposal, settings
from integrations.contract import tools as contract_tools
from product import investigation
from product.response import ResponseRunner, model_free
from product.investigation import InvestigationRunner
from product.runtime_store import RuntimeJournal
from dashboard import tick
from webapp import create_app, deps

MONITORING = "continue_monitoring"


def faithful(connector, evidence):
    """The least disruptive eligible action that stops every suspicious unit, and what it cites."""
    context = {"latest_sequence": evidence.data["latest_sequence"], "run_id": evidence.run_id,
               "health": evidence.health, "controls": evidence.controls,
               "mission_dependencies": [], "anomalies": evidence.anomalies}
    checked = connector.comparison(evidence.data["events"], connector.reviewed_baseline(), context)
    stopping = [item for item in checked["candidates"] if item["action"] != MONITORING and item["preconditions_hold"]
                and item["executable"] and item["would_stop_observed_activity"]]
    if not stopping:
        return MONITORING, "", [evidence.data["events"][-1]["event_id"]]
    best = min(stopping, key=lambda item: item["disruption_rank"])
    return best["action"], best["target"], best["supporting_event_ids"][-12:]


@pytest.fixture
def n(tmp_path, monkeypatch):
    env = connected(tmp_path)
    journal = RuntimeJournal(tmp_path / "journal")
    calls, says = [], {"risk_level": "needs_review", "response_review": True}

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        cited = [client.evidence.data["events"][-1]["event_id"]]
        return await InvestigationRunner(FakeModel(final_report(event_ids=cited, reference_ids=["BASE-NOTES"], **says)),
                                   client, investigation.capped(replace(settings(), max_api_rounds=8)), progress).run(
            run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest, progress):
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        if model_free(report, "contract"):
            result = await ResponseRunner(None, client, effective).run(report=report, evidence_digest=digest)
            if result["status"] != "needs_model":
                return result
        calls.append("response")
        action, target, cited = faithful(env.connector, client.evidence)
        chosen = proposal(action=action, target=target, event_ids=cited,
                          reference_ids=["BASE-NOTES", "POL-NOTES-RESPONSE"])
        chosen["other_options"] = [{"action": other, "would_stop": "Synthetic", "why_not": f"Synthetic impact of {other}"}
                                  for other in env.connector.profile.actions if other != action]
        return await ResponseRunner(FakeModel(final(chosen)), client, effective, progress).run(
            report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation)
    monkeypatch.setattr(deps, "run_live_response", fake_response)
    monkeypatch.setattr(deps, "load_settings", settings)
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)
    app = create_app(watch_loop=False, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    contract_tools.captures._captures.clear()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield SimpleNamespace(browser=browser, app=app, notes=env.notes, calls=calls, says=says, env=env)
    contract_tools.captures._captures.clear()


def analyze(n):
    tick(n.browser, n.app)  # flags the new activity
    tick(n.browser, n.app)  # it settled: one analysis runs
    task = getattr(n.app.state, "executor_task", None)
    if task is not None and not task.done():
        n.browser.portal.call(lambda: task)
    return n.browser.get("/api/overview").json()


def approve(n):
    proposal_ = n.browser.get("/api/response").json()["proposal"]
    exact = {key: proposal_[key] for key in ("proposal_id", "action", "target")}
    reply = n.browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True})
    assert reply.status_code == 200, reply.text
    n.browser.portal.call(lambda: n.app.state.executor_task)
    return n.browser.get("/api/overview").json()["execution"]
