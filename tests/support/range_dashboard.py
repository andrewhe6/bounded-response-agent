"""The dashboard over the attack range (section L), with scripted Investigation and Response agents.

The range runs in process (range_system.py) behind the contract connector with the manifest this build ships.
A test launches catalogue entries, ticks the watch and reads what Bounded Response did; `choice` says what the
scripted Response agent proposes (an action and a target), and `risk` what the Investigation agent reports.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from fakes import FakeModel, final, final_report, proposal, settings
from integrations.contract import tools as contract_tools
from product import investigation
from product import response as response_module
from product.investigation import InvestigationRunner
from product.response import ResponseRunner, model_free
from product.runtime_store import RuntimeJournal
from range_system import RangeSystem, connect
from webapp import create_app, deps


@pytest.fixture
def r(tmp_path, monkeypatch):
    from webapp import mcp_tools
    monkeypatch.setattr(mcp_tools, "_servers", {})  # one MCP server per system: build the range's afresh
    env = connect(tmp_path, RangeSystem())
    journal = RuntimeJournal(tmp_path / "journal")
    calls, choice = [], {}

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        cited = [client.evidence.data["events"][-1]["event_id"]]
        report = final_report(event_ids=cited, reference_ids=["BASE-RANGE"],
                              risk_level=choice.get("risk", "needs_review"),
                              response_review=choice.get("risk", "needs_review") != "routine")
        return await InvestigationRunner(FakeModel(report), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest, progress):
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        if model_free(report, "contract"):
            result = await ResponseRunner(None, client, effective).run(report=report, evidence_digest=digest)
            if result["status"] != "needs_model":
                return result
        calls.append("response")
        action, target = choice.get("action", "continue_monitoring"), choice.get("target", "")
        plan = response_module.APPROVED_PLAN.get()
        if choice.get("follow_plan") and plan:
            action, target = plan["operation"], plan["target"]
        cited = [event["event_id"] for event in client.evidence.data["events"][-6:]]
        chosen = proposal(action=action, target=target, event_ids=cited,
                          reference_ids=["BASE-RANGE", "POL-RANGE-RESPONSE"])
        chosen["parameters"] = choice.get("parameters", [])
        chosen["duration_seconds"] = choice.get("duration_seconds")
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
        yield SimpleNamespace(browser=browser, app=app, system=env.system, calls=calls, choice=choice, env=env)
    contract_tools.captures._captures.clear()


def flags(r) -> list[str]:
    """The dashboard log's flag lines, newest first."""
    return [item["text"] for item in r.browser.get("/api/overview").json()["log"] if item["kind"] == "alert"]
