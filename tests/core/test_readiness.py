"""USE-2: why an instance isn't watching, analyzing or acting, and the one command that fixes each (product/readiness.py)."""

from __future__ import annotations

from product import readiness


def keys(facts, **options):
    return [(item.key, item.stops) for item in readiness.blockers(facts, "shop", **options)]


def test_nothing_keeps_a_ready_instance_from_acting():
    ready = {"running": True, "disabled": False, "watch_on": True, "problem": None, "model": True, "calls_used": 3,
             "calls_cap": 60, "pin_problem": None, "control_token": True, "mode": "bounded_autonomy",
             "write_block": None, "chain_broken": [], "automatic_used": 0, "automatic_limit": 2}
    assert readiness.blockers(ready, "shop") == []
    assert readiness.summary([]) == ""


def test_each_reason_names_the_stage_it_stops_and_one_fix():
    found = readiness.blockers({"running": False, "disabled": True, "watch_on": False, "model": False,
                                "pin_problem": "The shop manifest or its reference changed since the local lock: ...",
                                "control_token": False, "mode": "observe_only", "chain_broken": ["audit (line 4)"]},
                               "shop")
    fixes = {item.key: item.fix for item in found}
    assert fixes == {"not_running": "bounded-agent start shop", "disabled": "bounded-agent enable shop",
                     "watch_off": "bounded-agent watch shop on", "no_model": "bounded-agent setup",
                     "edited": "bounded-agent review shop", "no_control_token": "bounded-agent identities shop",
                     "observe_only": "bounded-agent mode shop approval",
                     "chain": "bounded-agent history shop --reseal (once you have looked at what changed)"}
    assert [item.stops for item in found] == sorted((item.stops for item in found), key=readiness.STAGES.index)
    assert readiness.summary(found).startswith("not watching: its instance isn't running") and "(and 7 more)" in \
        readiness.summary(found)


def test_an_unreachable_system_names_the_command_that_starts_it():
    start = "docker compose -p shop -f compose.yaml -f compose.identities.yaml up -d"
    (unreachable,) = readiness.blockers({"problem": "unreachable"}, "shop", start=start)
    assert (unreachable.key, unreachable.stops, unreachable.fix) == ("unreachable", "watching", start)
    (unknown,) = readiness.blockers({"problem": "unreachable"}, "shop")
    assert "verify-system shop" in unknown.fix
    (refused,) = readiness.blockers({"problem": "unauthorized"}, "shop", start=start)
    assert refused.key == "tokens" and "tokens aren't mounted" in refused.words and refused.fix == start
    assert keys({"problem": "incompatible"}) == [("incompatible", "watching")]
    assert keys({"problem": "no_run"}) == [("no_run", "watching")]
    assert keys({"problem": "odd_kind"}) == [("read", "watching")]


def test_the_mode_the_budgets_and_the_lease():
    assert keys({"mode": "approval_only"}) == [("approval_only", "acting automatically")]
    assert keys({"calls_used": 60, "calls_cap": 60, "calls_free_at": "2026-12-04T10:15:00+00:00"}) == [
        ("budget", "analyzing")]
    (budget,) = readiness.blockers({"calls_used": 61, "calls_cap": 60, "calls_free_at": "2026-12-04T10:15:00+00:00"},
                                   "shop")
    assert "until 10:15 UTC" in budget.words and budget.fix == "bounded-agent usage shop"
    assert keys({"mode": "bounded_autonomy", "automatic_used": 2, "automatic_limit": 2}) == [
        ("automatic_budget", "acting automatically")]
    assert keys({"mode": "approval_only", "automatic_used": 2, "automatic_limit": 2}) == [
        ("approval_only", "acting automatically")]  # its budget doesn't matter while nothing runs automatically
    assert keys({"write_block": "lease"}) == [("lease", "acting")]
    assert keys({"write_block": "reconciling"}) == [("reconciling", "acting")]
    assert keys({"write_block": "no_store"}) == [("no_store", "acting")]
    assert keys({"headless": False}) == [("headless", "analyzing")]


def test_a_spent_day_says_when_it_frees_and_what_raises_it():
    """FINAL-02 (D85): today's model budget, spent, stops every analysis until 00:00 UTC; the reason says so, with
    the settings that raise it. One that isn't spent is no reason."""
    today = {"day": "2026-12-07", "known": True, "calls": 100, "call_limit": 100, "tokens": 412_000,
             "token_limit": 1_000_000, "spent": True, "frees_at": "2026-12-08T00:00:00+00:00"}
    (day,) = readiness.blockers({"day_budget": today}, "shop")
    assert (day.key, day.stops) == ("day_budget", "analyzing")
    assert day.words == ("today's model budget is spent (100 of 100 calls, 412,000 of 1,000,000 tokens): flags are "
                         "kept, and no model is called until 00:00 UTC")
    assert day.fix == ("wait for 00:00 UTC, or raise model_calls_per_day or model_tokens_per_day in the [watch] table "
                       "of its integrations.toml, then bounded-agent stop shop and bounded-agent start shop")
    assert keys({"day_budget": {**today, "spent": False, "calls": 12}}) == []
    (unread,) = readiness.blockers({"day_budget": {**today, "known": False, "calls": None, "tokens": None}}, "shop")
    assert "can't be read" in unread.words and unread.fix == "bounded-agent check shop"


def test_a_manifest_that_ships_is_pinned_by_a_pull_request_and_one_without_controls_only_recommends():
    (shipped,) = readiness.blockers({"pin_problem": "The portal manifest or its reference isn't pinned in manifests/"
                                                    "lock.json: Bounded Response observes only.", "shipped": True},
                                    "portal")
    assert shipped.key == "unpinned" and "pull request" in shipped.fix
    (bare,) = readiness.blockers({"no_actions": True, "control_token": False}, "shop")
    assert bare.key == "no_actions" and "recommends" in bare.words


def test_a_system_whose_mission_is_unmet_holds_its_flags():
    """USE-4's live check: nginx answered, but its mission was unmet, and the flag waited with no reason shown."""
    (unhealthy,) = readiness.blockers({"unhealthy": True}, "shop")
    assert (unhealthy.key, unhealthy.stops) == ("unhealthy", "analyzing")
    assert "waits until it recovers" in unhealthy.words and unhealthy.fix.endswith("bounded-agent verify-system shop")
    assert keys({"unhealthy": False}) == []
