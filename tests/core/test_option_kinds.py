"""The kinds of option (OPT-1, decision D31): every option of a comparison is observe, control, repair or escalate,
from what it is and never from the model, and the core's own options are offered only where the pinned policy lists
them with their limits."""

from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from integrations.warehouse import actions as warehouse_actions
from product import option_kinds
from product.response_check import ResponsePolicyError, _validate_proposal
from product.response_shape import response_schema

LIMITS = {"watch_closer": {"max_seconds": 1800, "default_seconds": 900, "threshold_percent": 50, "scan_seconds": 2},
          "wait_for_evidence": {"max_seconds": 3600, "default_seconds": 900},
          "gather_evidence": {"per_incident": 1, "window_factor": 2, "paging_factor": 2}}


def policy(*core, limits=LIMITS):
    return {"id": "POL", "allowed_actions": ["continue_monitoring", "restrict_network_flow", *core],
            "approval_required_for": ["restrict_network_flow"], "observe_limits": copy.deepcopy(limits)}


def test_each_option_s_kind_comes_from_the_registry_or_the_core():
    assert option_kinds.category("continue_monitoring", warehouse_actions) == "observe"
    assert option_kinds.category("restrict_network_flow", warehouse_actions) == "control"
    assert option_kinds.category("restart_order_service", warehouse_actions) == "repair"
    assert option_kinds.category("watch_closer", warehouse_actions) == "observe"
    assert option_kinds.category("escalate", warehouse_actions) == "escalate"
    assert option_kinds.category("no_such_action", warehouse_actions) is None
    assert option_kinds.changes_nothing("gather_evidence") and option_kinds.changes_nothing("continue_monitoring")
    assert not option_kinds.changes_nothing("restrict_network_flow", warehouse_actions)


def test_annotate_adds_the_kinds_and_the_core_options_after_monitoring_and_is_stable():
    comparison = {"suspicious_flows": [{"host": "h"}], "candidates": [
        {"action": "continue_monitoring", "leaves_open": ["flow-1"]},
        {"action": "restrict_network_flow", "leaves_open": []},
        {"action": "block_one_destination", "leaves_open": []}]}
    once = option_kinds.annotate(copy.deepcopy(comparison), warehouse_actions, warehouse_actions.SCOPES)
    twice = option_kinds.annotate(copy.deepcopy(once), warehouse_actions, warehouse_actions.SCOPES)
    assert once == twice  # a comparison computed again before a grant is the same
    assert [item["action"] for item in once["candidates"]] == [
        "continue_monitoring", "gather_evidence", "watch_closer", "wait_for_evidence", "escalate",
        "restrict_network_flow", "block_one_destination"]
    by_name = {item["action"]: item for item in once["candidates"]}
    assert by_name["restrict_network_flow"]["category"] == "control"
    assert by_name["watch_closer"]["leaves_open"] == ["flow-1"] and by_name["watch_closer"]["preconditions_hold"]
    assert not any(item["would_stop_observed_activity"] for item in once["candidates"] if option_kinds.core(item["action"]))


def test_with_nothing_to_answer_only_escalation_s_preconditions_hold():
    found = option_kinds.annotate({"candidates": [{"action": "continue_monitoring"}]}, warehouse_actions)
    held = {item["action"]: item["preconditions_hold"] for item in found["candidates"] if option_kinds.core(item["action"])}
    assert held == {"gather_evidence": False, "watch_closer": False, "wait_for_evidence": False, "escalate": True}


def test_the_policy_offers_a_core_option_only_with_its_limits_and_never_for_approval():
    comparison = option_kinds.annotate({"suspicious_flows": [{}], "candidates": [{"action": "continue_monitoring"}]},
                                       warehouse_actions)
    assert option_kinds.offered(comparison, policy()) == []  # a policy written before them offers none
    assert option_kinds.offered(comparison, policy("watch_closer", "escalate")) == ["watch_closer", "escalate"]
    wide = copy.deepcopy(LIMITS)
    wide["watch_closer"]["max_seconds"] = 7200  # past the widest any policy may set
    assert option_kinds.offered(comparison, policy("watch_closer", limits=wide)) == []
    assert not option_kinds.policy_ok({**policy("escalate"), "approval_required_for": ["escalate"]})
    assert option_kinds.limits(policy(), "watch_closer")["threshold_percent"] == 50
    assert warehouse_actions.policy_covers({**policy("escalate", "watch_closer"),
                                            "allowed_actions": [*warehouse_actions_allowed(), "escalate",
                                                                "watch_closer"],
                                            "approval_required_for": warehouse_actions_allowed()[1:]})


def warehouse_actions_allowed():
    return ["continue_monitoring", *[name for name, entry in warehouse_actions.REGISTRY.items()
                                     if name != "continue_monitoring" and entry.executable]]


def profile():
    return SimpleNamespace(actions=("continue_monitoring", "restrict_network_flow"), mode="warehouse",
                           monitoring_action="continue_monitoring", catalog=warehouse_actions, policy_id="POL",
                           baseline_id="BASE", needs_suspicious_transfer=(), plan_next_options=(),
                           plan_next_rule="plan_next is null.", refuse_action=lambda action, comparison: None,
                           saved_options=[])


def reply(action, duration=None, **more):
    import json
    return json.dumps({"action": action, "target": "", "rationale": {
        "stops": "Nothing yet.", "stops_event_ids": [], "leaves_open": "", "why_this_option": "Read more first."},
        "other_options": [{"action": "restrict_network_flow", "would_stop": "The flow.", "why_not": "Not sure yet."},
                          {"action": "continue_monitoring", "would_stop": "Nothing.", "why_not": "Too passive."}],
        "mission_impact": "None.", "open_questions": [{"question": "Is it routine?", "settled_by": "More events."}],
        "preconditions": ["None."], "event_ids": ["EVT-1"], "reference_ids": ["POL", "BASE"],
        "duration_seconds": duration, **more})


def check(raw, pol, core=(), unavailable=None):
    comparison = option_kinds.annotate({"suspicious_flows": [{}], "candidates": [
        {"action": "continue_monitoring", "preconditions_hold": True},
        {"action": "restrict_network_flow", "preconditions_hold": True}]}, warehouse_actions)
    return _validate_proposal(raw, events=[{"event_id": "EVT-1"}], references={"POL", "BASE"}, context={},
                              policy=pol, comparison=comparison, profile=profile(), core=core,
                              unavailable=unavailable)


def test_a_core_option_is_checked_like_any_pick_with_its_duration_within_the_policy():
    pol = policy("watch_closer", "gather_evidence", "escalate")
    made = check(reply("watch_closer"), pol, core=("watch_closer", "gather_evidence", "escalate"))
    assert made["duration_seconds"] == 900 and made["parameters"] == {}
    assert check(reply("watch_closer", 1800), pol, core=("watch_closer",))["duration_seconds"] == 1800
    with pytest.raises(ResponsePolicyError, match="60 to 1800"):
        check(reply("watch_closer", 7200), pol, core=("watch_closer",))
    with pytest.raises(ResponsePolicyError, match="no duration"):
        check(reply("escalate", 600), pol, core=("escalate",))
    with pytest.raises(ResponsePolicyError, match="isn't available now"):
        check(reply("gather_evidence"), pol, core=("gather_evidence",),
              unavailable={"gather_evidence": "evidence was gathered once in this incident"})
    # Not offered (the policy lists none): not a pick
    with pytest.raises(ResponsePolicyError, match="not policy-allowed"):
        check(reply("watch_closer"), policy(), core=())


def test_the_schema_lists_the_offered_core_options():
    schema = response_schema(profile(), ("escalate",))
    assert schema["properties"]["action"]["enum"] == ["continue_monitoring", "restrict_network_flow", "escalate"]


def test_the_wider_scope_comes_right_after_the_narrower_once_whatever_the_order():
    """OPT-4: the same control at a wider scope follows the narrower option it widens, once, even when the narrower
    one has several targets; everything else keeps its place."""
    comparison = {"suspicious_flows": [{"host": "h"}], "candidates": [
        {"action": "continue_monitoring"},
        {"action": "block_one_destination"},
        {"action": "disable_account"},
        {"action": "restrict_network_flow", "target": "a"},
        {"action": "restrict_network_flow", "target": "b"}]}
    found = option_kinds.annotate(comparison, warehouse_actions, warehouse_actions.SCOPES)
    controls = [(item["action"], item.get("target")) for item in found["candidates"]
                if not option_kinds.core(item["action"]) and item["action"] != "continue_monitoring"]
    assert controls == [("disable_account", None), ("restrict_network_flow", "a"), ("restrict_network_flow", "b"),
                        ("block_one_destination", None)]
    by_name = {item["action"]: item for item in found["candidates"]}
    assert by_name["block_one_destination"]["scope"] == "whole destination"
    assert by_name["block_one_destination"]["same_as"] == "restrict_network_flow"
    assert by_name["restrict_network_flow"]["scope"] == "one flow" and "scope" not in by_name["disable_account"]


def test_without_the_narrower_option_the_wider_keeps_its_place():
    candidates = [{"action": "block_one_destination", "same_as": "restrict_network_flow"}, {"action": "x"}]
    assert option_kinds.narrowest_first(list(candidates)) == candidates
