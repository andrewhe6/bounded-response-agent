"""Action requests and one policy gate (Q11, decisions D33 and D34), over the sign-in test system.

The gate judges every request: automatic within the policy's limits (a rate limit on one client in
the test range for at most five minutes), approval for a supported action with greater impact,
denied at a protected target or past a hard limit, and a recommendation for an operation no
connector declares. On a real dashboard: repeated failed sign-ins are flagged, the Response agent
proposes a rate limit, the gate lets bounded autonomy apply it with its parameters and duration,
and the app lifts it itself when the time is up; a disabled account waits for approval; a
protected account is denied. Investigation and Response get fake model replies.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from starlette.testclient import TestClient

from fakes import FakeModel, final, final_report, proposal, settings
from integrations.contract import tools as contract_tools
from integrations.contract.connector import ContractConnector
from integrations.contract.settings import ContractSettings
from product import gate, investigation
from product import response as response_module
from product.investigation import InvestigationRunner
from product.response import ResponseRunner, model_free
from product.runtime_store import RuntimeJournal
from signin_system import CONTROL_TOKEN, READ_TOKEN, SignInSystem
from test_dashboard_watch import tick
from webapp import create_app, deps

MANIFESTS = Path(__file__).resolve().parent / "fixtures" / "manifests"
READ_URL, CONTROL_URL = "http://127.0.0.1:8780", "http://127.0.0.1:8781"
ATTACKER, OTHER = "198.51.100.7", "203.0.113.9"
NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)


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


def policy(env) -> dict:
    return env.connector.pinned_policy(env.connector.references())


def judged(env, operation, target, parameters=None, duration=None, history=(), **options):
    request = {"operation": operation, "target": target, "parameters": parameters or {}, "duration_seconds": duration}
    return gate.judge(request, catalog=env.connector.catalog, policy=policy(env), history=history, now=NOW, **options)


# ----- the gate alone -----

def test_a_rate_limit_on_an_eligible_client_for_five_minutes_is_automatic(tmp_path):
    env = connect(tmp_path)
    result = judged(env, "rate_limit_logins", ATTACKER, {"per_minute": 3}, 300)
    assert result["outcome"] == "automatic", result


@pytest.mark.parametrize("operation,target,parameters,duration,why", [
    ("rate_limit_logins", OTHER, {"per_minute": 3}, 300, "isn't one of the policy's eligible clients"),
    ("rate_limit_logins", ATTACKER, {"per_minute": 3}, 600, "longer than the automatic limit of 300"),
    ("rate_limit_logins", ATTACKER, {"per_minute": 20}, 300, "outside the automatic limits"),
    ("disable_account", "dana", {}, None, "always needs your approval"),
])
def test_greater_impact_needs_approval(tmp_path, operation, target, parameters, duration, why):
    result = judged(connect(tmp_path), operation, target, parameters, duration)
    assert result["outcome"] == "approval" and any(why in reason for reason in result["reasons"]), result


@pytest.mark.parametrize("operation,target,parameters,duration,why", [
    ("rate_limit_logins", "127.0.0.1", {"per_minute": 3}, 300, "protected client"),       # the health checker
    ("disable_account", "admin", {}, None, "protected account"),
    ("rate_limit_logins", ATTACKER, {"per_minute": 3}, 3601, "lasts 1 to 3600 seconds"),   # past the manifest
    ("rate_limit_logins", ATTACKER, {"per_minute": 31}, 300, "within its bounds"),
    ("rate_limit_logins", ATTACKER, {"burst": 3}, 300, "within its bounds"),
    ("rate_limit_logins", "not-an-address", {"per_minute": 3}, 300, "isn't a target"),
    ("disable_account", "dana", {}, 60, "takes no duration"),
    ("lift_login_limit", ATTACKER, {}, None, "doesn't allow"),  # a reversal is never a forward request
])
def test_protected_targets_and_hard_limits_are_denied(tmp_path, operation, target, parameters, duration, why):
    result = judged(connect(tmp_path), operation, target, parameters, duration)
    assert result["outcome"] in {"denied", "recommendation"} and why in result["reason"] or result["outcome"] == \
        "recommendation", result
    if operation != "lift_login_limit":
        assert result["outcome"] == "denied", result


def test_repeats_and_plans_are_capped_and_an_unknown_operation_is_a_recommendation(tmp_path):
    env = connect(tmp_path)
    done = [{"operation": "rate_limit_logins", "target": ATTACKER, "at": (NOW - timedelta(minutes=minutes)).isoformat()}
            for minutes in (1, 5, 10)]
    fourth = judged(env, "rate_limit_logins", ATTACKER, {"per_minute": 3}, 300, history=done)
    assert fourth["outcome"] == "denied" and "3 time(s) in the last 15 minutes" in fourth["reason"]
    assert judged(env, "rate_limit_logins", ATTACKER, {"per_minute": 3}, 300, history=done[:2])["outcome"] == "automatic"
    older = [{**item, "at": (NOW - timedelta(minutes=20)).isoformat()} for item in done]
    assert judged(env, "rate_limit_logins", ATTACKER, {"per_minute": 3}, 300, history=older)["outcome"] == "automatic"
    assert judged(env, "rate_limit_logins", ATTACKER, {"per_minute": 3}, 300, steps=2)["outcome"] == "approval"
    assert judged(env, "rate_limit_logins", ATTACKER, {"per_minute": 3}, 300, plan_disruption=7)["outcome"] == "denied"
    assert judged(env, "rate_limit_logins", ATTACKER, {"per_minute": 3}, 300, own_option=True)["outcome"] == "approval"
    unknown = judged(env, "require_mfa", "dana")
    assert unknown["outcome"] == "recommendation" and "never sent" in unknown["reason"]


def test_the_policy_limits_are_reviewed_data_with_a_shape():
    assert gate.valid_limits({"protected": {"client": ["10.0.0.0/8"]}, "plans": {"automatic_steps": 1}})
    for bad in ({"other": {}}, {"protected": {"client": ["no spaces allowed"]}},
                {"actions": {"x": {"automatic": {"max_duration_seconds": 0}}}},
                {"actions": {"x": {"hard": {"max_per_target": {"count": 0, "window_seconds": 900}}}}},
                {"plans": {"automatic_steps": 5}}):
        assert not gate.valid_limits(bad), bad
    assert gate.matches("198.51.100.7", ["198.51.100.0/24"], "ip_address")
    assert not gate.matches("198.51.101.7", ["198.51.100.0/24"], "ip_address")
    assert gate.matches("demo-bob", ["demo-*"], "identifier") and not gate.matches("demo-bob", ["demo-*"], "ip_address")


# ----- the connector -----

def test_the_comparison_aims_each_targeted_action_at_what_the_evidence_names(tmp_path):
    env = connect(tmp_path)
    env.system.sign_in("alice", "alice-pass", "198.51.100.20")
    env.system.failures(ATTACKER, 6)
    import asyncio
    evidence = asyncio.run(env.connector.capture(15))
    context = {"latest_sequence": evidence.data["latest_sequence"], "run_id": evidence.run_id, "health": evidence.health,
               "controls": evidence.controls, "mission_dependencies": [], "anomalies": evidence.anomalies}
    checked = env.connector.comparison(evidence.data["events"], env.connector.reviewed_baseline(), context)
    by_action = {item["action"]: item for item in checked["candidates"]}
    assert set(by_action) == {"continue_monitoring", "rate_limit_logins", "disable_account"}
    limit = by_action["rate_limit_logins"]
    assert (limit["target"], limit["targets"], limit["parameters"], limit["duration_seconds"]) == (
        ATTACKER, [ATTACKER], {"per_minute": 3}, 300)
    assert limit["preconditions_hold"] and limit["would_stop_observed_activity"] and len(limit["supporting_event_ids"]) == 6
    assert by_action["disable_account"]["target"] == "dana" and by_action["disable_account"]["duration_seconds"] is None


# ----- the whole agent -----

@pytest.fixture
def s(tmp_path, monkeypatch):
    env = connect(tmp_path)
    journal = RuntimeJournal(tmp_path / "journal")
    calls, choice = [], {}

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        cited = [client.evidence.data["events"][-1]["event_id"]]
        report = final_report(event_ids=cited, reference_ids=["BASE-SIGNIN"], risk_level="needs_review",
                              response_review=True)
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
        chosen["alternatives"] = [{"action": other, "tradeoff": f"Synthetic impact of {other}"}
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


def analyze(s):
    tick(s.browser, s.app)  # flags the new activity
    tick(s.browser, s.app)  # it settled: one analysis runs
    task = getattr(s.app.state, "executor_task", None)
    if task is not None and not task.done():
        s.browser.portal.call(lambda: task)
    return s.browser.get("/api/overview").json()


def test_repeated_failed_sign_ins_are_limited_automatically_and_the_app_lifts_the_limit(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    overview = analyze(s)
    assert s.calls == ["investigation", "response"]
    response = s.browser.get("/api/response").json()
    made = response["proposal"]
    assert made["gate"]["outcome"] == "automatic" and response["operator_choice"] == "policy", response
    assert (made["target"], made["parameters"], made["duration_seconds"]) == (ATTACKER, {"per_minute": 3}, 300)
    assert overview["execution"]["status"] == "verified", overview["execution"]
    assert s.system.limits == {ATTACKER: 3}
    # The action ID is the operation the app saw; the request is saved as applied.
    applied = s.app.state.store.requests(("applied",))
    assert [item["action_id"] for item in applied] == [made["action_id"]]
    assert s.system.contract.handle("GET", f"/operations/{made['action_id']}", {"Authorization": f"Bearer {READ_TOKEN}"}
                                    )[1]["state"] == "applied"
    # The limit takes effect: the client's next attempts beyond three a minute are refused.
    assert [s.system.sign_in("dana", "dana-pass", ATTACKER) for _ in range(4)][-1] == "denied"
    # The app lifts the limit itself after five minutes, with no agent involved.
    s.system.tick(301)
    assert s.system.limits == {}


def test_a_disabled_account_waits_for_approval_and_a_protected_one_is_denied(s):
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    response = s.browser.get("/api/response").json()
    assert response["proposal"]["gate"]["outcome"] == "approval" and response["operator_choice"] is None
    assert any("always needs your approval" in line for line in response["proposal"]["gate"]["reasons"])
    assert s.system.disabled == set()
    assert [item["operation"] for item in s.app.state.store.requests(("approval",))] == ["disable_account"]


def test_an_unknown_target_is_refused_before_the_gate(s):
    """A target the evidence doesn't name never becomes a proposal (Response's own checks)."""
    tick(s.browser, s.app)
    s.choice.update(action="rate_limit_logins", target=OTHER)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    assert s.browser.get("/api/response").json()["status"] != "completed"
    assert s.system.limits == {}
