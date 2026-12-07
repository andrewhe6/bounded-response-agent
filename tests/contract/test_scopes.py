"""The scope of a response (OPT-4): a manifest says each action's scope in a few words, and a wider one names the
narrower action of the same control it widens; the comparison lists the narrower first."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from integrations.contract import manifest as manifests

ROOT = Path(__file__).resolve().parents[2]


def shipped(system):
    return json.loads((ROOT / "manifests" / system / "manifest.json").read_text(encoding="utf-8"))


def named(data, name):
    return next(action for action in data["actions"] if action["name"] == name)


@pytest.mark.parametrize("system, narrow, wide", [("warehouse", "restrict_network_flow", "block_one_destination"),
                                                  ("portal", "restrict_helper_flow", "block_partner_destination")])
def test_the_shipped_manifests_offer_one_flow_and_the_whole_destination(system, narrow, wide):
    data = shipped(system)
    manifests.validate(data)
    assert named(data, narrow)["scope"] == "one flow" and "same_as" not in named(data, narrow)
    assert named(data, wide)["scope"] == "whole destination" and named(data, wide)["same_as"] == narrow


@pytest.mark.parametrize("change", [
    lambda d: named(d, "block_one_destination").update(scope="The Whole Destination!"),   # a few lowercase words
    lambda d: named(d, "block_one_destination").update(scope=3),
    lambda d: named(d, "block_one_destination").pop("scope"),                            # same_as needs a scope
    lambda d: named(d, "block_one_destination").update(same_as="no_such_action"),
    lambda d: named(d, "block_one_destination").update(same_as="block_one_destination"),  # never itself
    lambda d: named(d, "block_one_destination").update(same_as="allow_network_flow"),     # a reversal isn't one
    lambda d: named(d, "restrict_network_flow").pop("scope"),                            # the narrower has a scope
    lambda d: named(d, "restrict_network_flow").update(same_as="block_one_destination"),  # one step, no chain
    lambda d: named(d, "restrict_network_flow").update(disruption=9),                    # never ranked wider
])
def test_a_scope_that_does_not_say_what_it_widens_is_refused(change):
    data = copy.deepcopy(shipped("warehouse"))
    change(data)
    with pytest.raises(ValueError):
        manifests.validate(data)
