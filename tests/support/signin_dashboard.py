"""The dashboard over the sign-in app, and an analysis of its flagged sign-ins."""

from __future__ import annotations
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
import pytest
from starlette.testclient import TestClient
from fakes import FakeModel, final, final_report, proposal, settings
from integrations.contract import tools as contract_tools
from integrations.contract.connector import ContractConnector
from integrations.contract.settings import ContractSettings
from product import investigation
from product import response as response_module
from product.investigation import InvestigationRunner
from product.response import ResponseRunner, model_free
from product.runtime_store import RuntimeJournal
from signin_system import CONTROL_TOKEN, READ_TOKEN, SignInSystem
from dashboard import tick
from webapp import create_app, deps

MANIFESTS = Path(__file__).resolve().parents[1] / "fixtures" / "manifests"
READ_URL, CONTROL_URL = "http://127.0.0.1:8780", "http://127.0.0.1:8781"
ATTACKER, OTHER = "198.51.100.7", "203.0.113.9"


def connect(tmp_path: Path, system: SignInSystem | None = None) -> SimpleNamespace:
    system = system or SignInSystem()
    secrets = tmp_path / "secrets"
    secrets.mkdir(parents=True, exist_ok=True)
    (secrets / "read.token").write_text(READ_TOKEN + "\n", encoding="utf-8")
    (secrets / "control.token").write_text(CONTROL_TOKEN + "\n", encoding="utf-8")
    settings_ = ContractSettings(system="signin", read_url=READ_URL, control_url=CONTROL_URL,
                                 read_token_file=secrets / "read.token", control_token_file=secrets / "control.token")

    def transport(method, url, headers, body):
        parts = urlsplit(url)
        return system.contract.handle(method, parts.path + (f"?{parts.query}" if parts.query else ""), headers, body)
    return SimpleNamespace(system=system, connector=ContractConnector(settings_, transport=transport,
                                                                      manifests=MANIFESTS))


def scripted(env: SimpleNamespace, journal: RuntimeJournal, monkeypatch) -> tuple[list, dict]:
    """The dashboard's agents with scripted models over `env`'s sign-in app: the calls made, and the choice the
    Response agent's model makes (a test sets `action`, `target` and the rest)."""
    calls, choice = [], {}

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        cited = [client.evidence.data["events"][-1]["event_id"]]
        report = final_report(event_ids=cited, reference_ids=["BASE-SIGNIN"], risk_level="needs_review",
                              response_review=True, **{key: choice[key] for key in ("assessment",) if key in choice})
        result = await InvestigationRunner(FakeModel(report), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(run_id=run_id, minutes=minutes)
        if choice.get("ambient_between"):  # an ordinary sign-in lands between Investigation and Response
            env.system.sign_in("alice", "alice-pass", "198.51.100.20")
        return result

    async def fake_response(client, report, digest, progress):
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        if model_free(report, "contract"):
            result = await ResponseRunner(None, client, effective).run(report=report, evidence_digest=digest)
            if result["status"] != "needs_model":
                return result
        calls.append("response")
        action, target = choice.get("action", "rate_limit_logins"), choice.get("target", ATTACKER)
        plan = response_module.APPROVED_PLAN.get()
        if choice.get("follow_plan") and plan:  # Q13: the approved plan's next step, from fresh evidence
            action, target = plan["operation"], plan["target"]
        cited = [event["event_id"] for event in client.evidence.data["events"][-6:]]
        chosen = proposal(action=action, target=target, event_ids=cited,
                          reference_ids=["BASE-SIGNIN", "POL-SIGNIN-RESPONSE"])
        chosen["parameters"] = choice.get("parameters", [])
        chosen["duration_seconds"] = choice.get("duration_seconds")
        for key in ("option", "steps", "recommendations"):
            if key in choice:
                chosen[key] = choice[key]
        chosen["other_options"] = [{"action": other, "would_stop": "Synthetic", "why_not": f"Synthetic impact of {other}"}
                                  for other in env.connector.profile.actions if other != action]
        return await ResponseRunner(FakeModel(final(chosen)), client, effective, progress).run(
            report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation)
    monkeypatch.setattr(deps, "run_live_response", fake_response)
    monkeypatch.setattr(deps, "load_settings", settings)
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)
    return calls, choice


@pytest.fixture
def s(tmp_path, monkeypatch):
    env = connect(tmp_path)
    calls, choice = scripted(env, RuntimeJournal(tmp_path / "journal"), monkeypatch)
    app = create_app(watch_loop=False, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    contract_tools.captures._captures.clear()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield SimpleNamespace(browser=browser, app=app, system=env.system, calls=calls, choice=choice, env=env)
    contract_tools.captures._captures.clear()


def analyze(s):
    tick(s.browser, s.app)  # flags the new activity
    tick(s.browser, s.app)  # it settled: one analysis runs
    task = getattr(s.app.state, "executor_task", None)
    if task is not None and not task.done():
        s.browser.portal.call(lambda: task)
    return s.browser.get("/api/overview").json()


def follow_investigation(findings, seen):
    """Investigation's model, scripted: a follow-up's report carries the next finding."""
    async def run(client, run_id, minutes, progress):
        follow = investigation.FOLLOW_UP.get()
        seen.append(follow)
        events = client.evidence.data["events"]
        report = {"event_ids": [events[-1]["event_id"]], "reference_ids": ["BASE-SIGNIN"],
                  "risk_level": "needs_review", "response_review": True}
        if follow is not None:
            finding = dict(findings.pop(0))
            finding.setdefault("evidence_ids", [events[-1]["event_id"]])
            finding.setdefault("units", [follow["target"]])
            finding.setdefault("summary", "What the control did, from the events since it.")
            report["follow_up"] = finding
        reply = final_report(**report)
        return await InvestigationRunner(FakeModel(reply), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(run_id=run_id, minutes=minutes)
    return run
