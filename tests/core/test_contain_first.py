"""Contain first (decision D73, task SPEED-5), on a real dashboard over the in-process sign-in app.

A flag of a reviewed rule that the pinned policy names (`contain_first_rules`) is contained as soon as it is raised:
trusted code's pick from the comparison, judged by the Policy Gate and run under a policy grant after every
automatic check but the Investigation agent's assessment, with no model called. The analysis that follows answers
the same flags. A policy that names no rule, Approval only, a protected target and an ineligible pick all send
nothing and leave no request waiting.
"""

from __future__ import annotations

import pytest

from dashboard import tick
from product import autonomy
from product.reference_store import _autonomy
from signin_dashboard import ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture

RULE = "S1"  # repeated failed sign-ins from one address (a standard rule)


@pytest.fixture
def named(s, monkeypatch):
    """The pinned policy, with its reviewed rule S1 named for contain first."""
    original = s.env.connector.pinned_policy

    def with_rule(references):
        policy = original(references)
        return {**policy, "autonomy": {**policy["autonomy"], "contain_first_rules": [RULE]}} if policy else policy
    monkeypatch.setattr(s.env.connector, "pinned_policy", with_rule)
    return s


def scan(s):
    s.browser.get("/api/watch")
    s.browser.portal.call(s.app.state.watch.tick)
    task = getattr(s.app.state, "executor_task", None)
    if task is not None and not task.done():
        s.browser.portal.call(lambda: task)


def test_a_named_rules_flag_is_contained_before_any_model_then_analyzed(named):
    s = named
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    scan(s)  # the flag, and at once its containment
    assert s.calls == [] and s.system.limits == {ATTACKER: 3}  # no model was called
    incident = s.browser.get("/api/incidents").json()["incidents"][0]
    kinds = [item["kind"] for item in s.browser.get(f"/api/incidents/{incident['incident_id']}").json()["timeline"]]
    assert "contain_first" in kinds and "authorized" in kinds and "verified" in kinds
    assert "contained" in incident["timing_summary"]["stages"]
    checks = {item["check"] for item in s.browser.get("/api/response").json()["autonomy"]["checks"]}
    assert "contain_first" in checks and "investigation_needs_review" not in checks
    record = s.app.state.store.decisions()[0]
    assert record["selected_by"] == "trusted_code" and record["answer"]["by"] == "policy"
    scan(s)  # the analysis that follows: here the control's follow-up, which keeps it, undoes it or proposes more
    assert s.calls[:1] == ["investigation"]
    log = [entry["text"] for entry in s.browser.get("/api/watch").json()["log"]]
    assert any("follow-up" in line for line in log)


def test_a_policy_that_names_no_rule_never_contains_first(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    scan(s)
    assert s.system.limits == {} and s.app.state.watch.status == "settling"


def test_approval_only_prevents_it_and_leaves_nothing_waiting(named):
    s = named
    s.browser.post("/api/autonomy", json={"mode": "approval_only"})
    assert s.app.state.dashboard.autonomy_mode != autonomy.ON
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    scan(s)
    assert s.calls == [] and s.system.limits == {}
    assert s.app.state.store.requests() == []


def test_a_pick_that_may_not_run_automatically_sends_nothing(named, monkeypatch):
    s = named
    monkeypatch.setattr(autonomy, "eligible_actions", lambda policy, catalog: [])
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    scan(s)
    assert s.system.limits == {} and s.calls == []
    assert s.browser.get("/api/response").json()["proposal"] is None  # no request left waiting
    log = [entry["text"] for entry in s.browser.get("/api/watch").json()["log"]]
    assert any("contain first: nothing sent for rule S1" in line for line in log)


def test_the_policy_may_name_at_most_eight_distinct_rules():
    base = {"eligible_actions": ["rate_limit_logins"], "max_in_flight": 1, "max_per_window": 5,
            "window_seconds": 900, "cooldown_seconds": 0, "review_due": "2027-05-20"}
    assert _autonomy(base) and _autonomy({**base, "contain_first_rules": ["S1", "R2"]})
    for bad in (["S1", "S1"], ["rule"], [f"R{n}" for n in range(9)], "S1"):
        assert not _autonomy({**base, "contain_first_rules": bad}), bad


def test_never_at_a_protected_target(named):
    s = named
    tick(s.browser, s.app)
    s.system.failures("127.0.0.1", 6)  # the health checker's address, which the policy protects
    scan(s)
    assert s.system.limits == {} and s.calls == []
