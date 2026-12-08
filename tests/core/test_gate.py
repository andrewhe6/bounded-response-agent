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

from datetime import datetime, timedelta, timezone

import pytest

from product import gate
from signin_system import READ_TOKEN
from dashboard import tick
from signin_dashboard import analyze, ATTACKER, connect, OTHER
from signin_dashboard import s  # noqa: F401 - a fixture

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)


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


@pytest.mark.parametrize("operation,target,parameters,duration", [
    ("rate_limit_logins", "::ffff:127.0.0.1", {"per_minute": 3}, 300),  # the health checker, as a dual-stack app logs it
    ("disable_account", "Admin", {}, None),
    ("disable_account", "ADMIN", {}, None),
])
def test_a_protected_target_written_another_way_is_still_denied(tmp_path, operation, target, parameters, duration):
    """FINAL-08: the format check takes `::ffff:127.0.0.1` and `Admin` as they are, so the gate reads a protection in
    every spelling the system may read the same."""
    result = judged(connect(tmp_path), operation, target, parameters, duration)
    assert result["outcome"] == "denied" and "is a protected" in result["reason"], result


def test_another_spelling_is_protected_but_never_made_automatic():
    assert gate.is_protected("::ffff:192.0.2.10", ["192.0.2.0/24"], "ip_address")
    assert gate.is_protected("svc-Monitor", ["SVC-*"], "identifier")
    assert gate.is_protected("192.0.2.10", ["192.0.2.10"], "ip_address")
    assert not gate.is_protected("::ffff:198.51.100.7", ["192.0.2.0/24"], "ip_address")
    assert not gate.is_protected("2001:db8::1", ["192.0.2.0/24"], "ip_address")       # IPv6, and not a mapped IPv4
    assert not gate.is_protected("198.51.100.7", ["192.0.2.0/24"], "ip_address")       # IPv4 that isn't protected
    assert not gate.is_protected("not-an-address", ["192.0.2.0/24"], "ip_address")
    assert not gate.is_protected("Admin", ["admin"], None)                             # a format the gate doesn't read
    # An automatic target still matches exactly: a mapped address in the test range waits for a person.
    assert not gate.matches("::ffff:198.51.100.7", ["198.51.100.0/24"], "ip_address")


def test_an_eligible_client_written_another_way_waits_for_a_person(tmp_path):
    result = judged(connect(tmp_path), "rate_limit_logins", f"::ffff:{ATTACKER}", {"per_minute": 3}, 300)
    assert result["outcome"] == "approval" and any("eligible clients" in reason for reason in result["reasons"]), result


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
    assert set(by_action) == {"continue_monitoring", "rate_limit_logins", "disable_account",
                              "gather_evidence", "watch_closer", "wait_for_evidence", "escalate"}  # OPT-1
    limit = by_action["rate_limit_logins"]
    assert (limit["target"], limit["targets"], limit["parameters"], limit["duration_seconds"]) == (
        ATTACKER, [ATTACKER], {"per_minute": 3}, 300)
    assert limit["preconditions_hold"] and limit["would_stop_observed_activity"] and len(limit["supporting_event_ids"]) == 6
    assert by_action["disable_account"]["target"] == "dana" and by_action["disable_account"]["duration_seconds"] is None


# ----- the whole agent -----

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
    # The app lifts the limit itself after five minutes, with no instance involved.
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
    """A target the evidence doesn't name never becomes a proposal (Response's own checks): trusted code
    answers instead, for approval (Z1a)."""
    tick(s.browser, s.app)
    s.choice.update(action="rate_limit_logins", target=OTHER)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    held = s.browser.get("/api/response").json()
    assert held["proposal"]["target"] == ATTACKER and held["proposal"]["selected_by"] == "application"
    assert held["operator_choice"] is None and s.system.limits == {}


def test_an_action_that_never_runs_automatically_is_not_explained_by_the_automatic_limits(tmp_path):
    """Found live with the range (section L): a block's wait named an eligible-client list and an automatic limit
    of 0, neither of which applies to an action that always needs approval."""
    result = judged(connect(tmp_path), "disable_account", "dana", {}, None)
    assert result["outcome"] == "approval" and result["reasons"] == ["disable_account always needs your approval"]
