"""A policy editor that only drafts (DASH-8): what can change, the code's limits that can't be passed, the draft the
instance writes beside the pinned policy, `bounded-agent policy`, and the review that alone pins it."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from bounded_agent import terminal_views
from product import policy_draft
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for

POLICY = {"id": "POL-X", "approval_required_for": ["rate_limit_logins", "disable_account", "block_client"],
          "autonomy": {"eligible_actions": ["rate_limit_logins"], "max_in_flight": 1, "max_per_window": 5,
                       "window_seconds": 900, "cooldown_seconds": 0, "review_due": "2027-05-20"},
          "limits": {"protected": {"client": ["127.0.0.1"]},
                     "actions": {"rate_limit_logins": {"automatic": {"targets": ["198.51.100.0/24"], "max_duration_seconds": 300},
                                                       "hard": {"max_duration_seconds": 3600}}}}}
CATALOG = SimpleNamespace(AUTONOMY_ELIGIBLE=frozenset({"rate_limit_logins", "restrict_network_flow"}),
                          forward=lambda name: SimpleNamespace(kind="rate_limit" if name.startswith("rate") else "other"))


def test_what_can_change_and_the_difference_it_makes():
    drafted = policy_draft.apply(POLICY, {"max_per_window": 3, "cooldown_seconds": 60, "contain_first_rules": ["S1"],
                                          "protected": {"client": ["127.0.0.1", "::1"]},
                                          "automatic": {"rate_limit_logins": {"max_duration_seconds": 120}}}, CATALOG)
    assert drafted["autonomy"]["max_per_window"] == 3 and drafted["autonomy"]["contain_first_rules"] == ["S1"]
    assert drafted["limits"]["actions"]["rate_limit_logins"]["automatic"]["max_duration_seconds"] == 120
    assert POLICY["autonomy"]["max_per_window"] == 5  # the pinned one is untouched
    lines = policy_draft.difference(POLICY, drafted)
    assert "max_per_window: 5 -> 3" in lines and any(line.startswith("protected:") for line in lines)
    assert policy_draft.editable(POLICY, CATALOG)["choices"]["eligible_actions"] == ["rate_limit_logins"]


@pytest.mark.parametrize("changes", [
    {"eligible_actions": ["disable_account"]},           # the code never lets it run automatically
    {"eligible_actions": ["restrict_network_flow"]},     # eligible by code, but this policy never asks approval for it
    {"automatic": {"rate_limit_logins": {"max_duration_seconds": 301}}},  # past five minutes for a rate limit
    {"automatic": {"block_client": {"max_duration_seconds": 10}}},        # no automatic limits to change
    {"max_per_window": 11}, {"window_seconds": 59}, {"cooldown_seconds": 3601}, {"review_due": "soon"},
    {"contain_first_rules": ["rule-1"]}, {"protected": {"client": ["<script>"]}}, {"max_in_flight": 2}, {"anything": 1},
])
def test_nothing_past_the_codes_own_limits_can_be_set(changes):
    with pytest.raises(ValueError):
        policy_draft.apply(POLICY, changes, CATALOG)


def test_the_instance_writes_a_draft_and_bounded_agent_policy_sets_and_shows_it(s, tmp_path):
    where = tmp_path / "policy.draft.json"
    s.env.connector.policy_draft_path = lambda: where
    view = s.browser.get("/api/policy").json()
    assert view["available"] is True and view["editable"]["eligible_actions"] == ["rate_limit_logins"]
    refused = s.browser.post("/api/policy", json={"changes": {"eligible_actions": ["disable_account"]}})
    assert refused.status_code == 400 and not where.exists()
    said = []
    assert terminal_views.policy("signin", ["max_per_window=2", "protected.client=127.0.0.1,::1,203.0.113.9"],
                                 say=said.append, agent=agent_for(s)) == 0
    drafted = json.loads(where.read_text(encoding="utf-8"))
    assert drafted["autonomy"]["max_per_window"] == 2 and "203.0.113.9" in drafted["limits"]["protected"]["client"]
    assert any(line.startswith("  max_per_window: 5 -> 2") for line in said)
    # The pinned policy, which the gate and the automatic checks read, is unchanged: only a review pins a draft.
    assert s.env.connector.pinned_policy(s.env.connector.references())["autonomy"]["max_per_window"] == 5
    s.env.connector.policy_draft_path = lambda: None  # a manifest this build ships: nothing is drafted here
    assert s.browser.post("/api/policy", json={"changes": {"max_per_window": 1}}).status_code == 400
