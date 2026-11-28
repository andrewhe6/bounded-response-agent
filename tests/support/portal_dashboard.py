"""The dashboard over the document portal, and its answer key's rows."""

from __future__ import annotations
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import pytest
from starlette.testclient import TestClient
from fakes import FakeModel, final, final_report, proposal, settings
from integrations.contract import tools as contract_tools
from portal_fixture import start_portal
from product import investigation
from product.response import ResponseRunner, model_free
from product.investigation import InvestigationRunner
from product.runtime_store import RuntimeJournal
from contract_dashboard import faithful
from dashboard import tick
from webapp import create_app, deps

REPO = Path(__file__).resolve().parents[2]
ROWS = {row["row"]: row for row in json.loads(
    (REPO / "tests" / "portal_evaluation" / "expected.json").read_text(encoding="utf-8"))["rows"]}


@pytest.fixture
def p(tmp_path, monkeypatch):
    env = start_portal(tmp_path, monkeypatch)
    journal = RuntimeJournal(tmp_path / "journal")
    calls = []

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        cited = [client.evidence.data["events"][-1]["event_id"]]
        report = final_report(event_ids=cited, reference_ids=["BASE-PORTAL"], risk_level="needs_review",
                              response_review=True)
        return await InvestigationRunner(FakeModel(report), client, investigation.capped(replace(settings(), max_api_rounds=8)),
                                   progress).run(run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest, progress):
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        if model_free(report, "contract"):
            result = await ResponseRunner(None, client, effective).run(report=report, evidence_digest=digest)
            if result["status"] != "needs_model":
                return result
        calls.append("response")
        action, target, cited = faithful(env.connector, client.evidence)
        chosen = proposal(action=action, target=target, event_ids=cited,
                          reference_ids=["BASE-PORTAL", "POL-PORTAL-RESPONSE"])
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
        tick(browser, app)  # the watch's first scan of the run
        yield SimpleNamespace(browser=browser, app=app, env=env, portal=env.portal, calls=calls)
    contract_tools.captures._captures.clear()
