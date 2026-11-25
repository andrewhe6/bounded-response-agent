"""S5: a pinned map in the comparison (decision D28), through O7's engine.

A pinned map's business functions stand in for the manifest's of the same name, so it drives which
functions each option interrupts and the options' disruption ranks; each option keeps the manifest's
order as `manifest_rank`, and bounded autonomy's least-disruptive check must hold under both. A map
that agrees with the reviewed reference changes nothing about the portal's options; one that knows
more changes the least disruptive option where it should. An unpinned map never reaches the engine,
so it changes nothing; only S4's caution comes from it.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone

import pytest

from portal_fixture import start_portal
from portal_fixture import tick as portal_tick
from product import autonomy, flowgraph
from product.comparison import Model, less_disruptive_eligible
from product.flowgraph import flow_id

MONITORING = "continue_monitoring"
# Two controls that both stop the unit: `cut_destination` (the manifest's lighter) also cuts the
# ledger's flow to the same destination, which the manifest's reviewer didn't know of.
SPEC = {"units": {"fields": ["host", "process", "destination"],
                  "from": {"match": {"event_type": "upload"},
                           "fields": {"host": "source_asset", "process": "detail.process",
                                      "destination": "detail.destination"}},
                  "approved": {"table": "flows", "fields": ["host", "process", "destination"]}},
        "mission": {"healthy": True},
        "functions": {"ledger": {"works": {"healthy": True}}, "intake": {"works": {"not": {"control": "isolate_box"}}}}}
ACTIONS = [
    {"name": "cut_destination", "kind": "block_destination", "target": "vault.example.test", "disruption": 1,
     "executable": True, "could_stop": "every upload to the vault", "mission_disruption": "none known",
     "stops": [{"destination": "vault.example.test"}], "target_observed": "units"},
    {"name": "isolate_box", "kind": "isolate_host", "target": "box-2", "disruption": 2, "executable": True,
     "could_stop": "everything on box-2", "mission_disruption": "intake from box-2 stops",
     "stops": [{"host": "box-2"}], "target_observed": "units"},
]
BASELINE = {"flows": [{"host": "box-1", "process": "ledger-sync", "destination": "vault.example.test"}]}
EVENTS = [{"event_id": "evt-000001", "sequence": 1, "event_type": "upload", "source_asset": "box-2",
           "outcome": "observed", "detail": {"process": "dumper", "destination": "vault.example.test"}}]
DEPENDENCIES = [{"id": "DEP-LEDGER", "function": "ledger", "criticality": "business"},
                {"id": "DEP-INTAKE", "function": "intake", "criticality": "business"}]
LEDGER_FLOW = {"host": "box-1", "process": "ledger-sync", "destination": "vault.example.test"}
STATE = {"controls": {"cut_destination": False, "isolate_box": False}, "services": {}, "healthy": True}


def reviewed(criticality="mission"):
    return {"map_version": 1, "system": "box", "reviewed_on": "2026-11-20",
            "flows": [{"id": flow_id(LEDGER_FLOW), "fields": dict(LEDGER_FLOW), "routine": True,
                       "functions": ["ledger"]}],
            "functions": [{"function": "ledger", "label": "Ledger", "criticality": criticality,
                           "flows": [flow_id(LEDGER_FLOW)], "services": [], "description": "The ledger sync."}]}


def compare(pinned=None):
    model = Model(deepcopy(SPEC), deepcopy(ACTIONS), monitoring=MONITORING, policy_id="POL-BOX")
    return model.compare(EVENTS, BASELINE, {"state": deepcopy(STATE), "run_id": "run-1", "latest_sequence": 1,
                                             "dependencies": deepcopy(DEPENDENCIES), "map": pinned})


def by_action(checked):
    return {item["action"]: item for item in checked["candidates"]}


def test_without_a_map_the_manifest_ranks_the_options():
    checked = by_action(compare())
    assert checked["cut_destination"]["disruption_rank"] == 1 and checked["cut_destination"]["affected_functions"] == []
    assert "manifest_rank" not in checked["cut_destination"] and "map" not in compare()
    assert less_disruptive_eligible(compare(), "isolate_box") == ["cut_destination"]


def test_a_pinned_map_changes_the_least_disruptive_option_where_it_should():
    checked = compare(reviewed())
    options = by_action(checked)
    assert options["cut_destination"]["affected_functions"] == [
        {"id": "DEP-MAP-LEDGER", "function": "ledger", "effect": "interrupted"}]
    assert (options["isolate_box"]["disruption_rank"], options["cut_destination"]["disruption_rank"]) == (1, 2)
    assert (options["isolate_box"]["manifest_rank"], options["cut_destination"]["manifest_rank"]) == (2, 1)
    assert less_disruptive_eligible(checked, "cut_destination") == ["isolate_box"]
    assert less_disruptive_eligible(checked, "isolate_box") == []
    assert checked["map"] == {"reviewed_on": "2026-11-20", "functions": ["ledger"]}
    assert any("2026-11-20" in line for line in checked["uncertainties"])


def test_a_pinned_map_can_also_show_an_option_lighter_than_the_manifest_said():
    # The manifest says isolating box-2 stops intake; a map whose intake needs no flow from box-2 says
    # it doesn't. A person reviewed and pinned it, so the comparison follows it both ways.
    pinned = reviewed()
    pinned["functions"].append({"function": "intake", "label": "Intake", "criticality": "business", "flows": [],
                                "services": [], "description": "Intake runs elsewhere."})
    options = by_action(compare(pinned))
    assert options["isolate_box"]["affected_functions"] == []


def test_autonomy_must_hold_under_both_orders():
    checked = compare(reviewed())
    catalog = type("Catalog", (), {"AUTONOMY_ELIGIBLE": frozenset({"isolate_box"}),
                                   "forward": staticmethod(lambda name: object())})
    policy = {"autonomy": {"eligible_actions": ["isolate_box"], "max_in_flight": 1, "max_per_window": 3,
                           "window_seconds": 900, "cooldown_seconds": 60, "review_due": "2099-01-01"}}
    result = autonomy.gate(mode=autonomy.ON, store_available=True, policy=policy, policy_pinned=True,
                  proposal={"action": "isolate_box", "observed_comparison": checked,
                            "flow_review": {"status": "ok", "options": {"isolate_box": {"flows": []}}}},
                  report={"risk_level": "needs_review"}, current=True, executing=False, ledger=[],
                  now=datetime(2026, 11, 20, tzinfo=timezone.utc), catalog=catalog,
                  history={"recorded": True, "caution": None})
    failed = [item for item in result["checks"] if not item["passed"]]
    assert [item["check"] for item in failed] == ["least_disruptive"]
    assert "cut_destination" in failed[0]["detail"], "the manifest's lighter option still counts"


# ----- the portal, with a map that agrees with its reviewed reference -----

def portal_map(env, criticality=None):
    """A reviewed portal map with the reference's four functions and the flows each needs."""
    scan = env.connector.scanner().scan(env.connector.client)
    graph = flowgraph.build("contract/portal", scan["run_id"], env.connector.flow_evidence(scan["events"]))
    flows = [edge for edge in graph["edges"] if edge["kind"] == "flow" and not edge["suspicious"]]

    def ids(**match):
        return [edge["id"] for edge in flows if all(edge["fields"].get(key) == value for key, value in match.items())]
    staff_reads = [flow for flow in ids(host="portal-api", process="read") if flow not in ids(account="key-reporting")]
    functions = [
        ("document-reading", "mission", staff_reads),
        ("staff-uploads", "business", ids(host="portal-api", process="upload")),
        ("partner-sync", "business", ids(process="partner-sync")),
        ("scheduled-reports", "business", ids(account="key-reporting"))]
    return {"map_version": 1, "system": "portal", "reviewed_on": "2026-11-20",
            "flows": [{"id": edge["id"], "fields": edge["fields"], "routine": True, "functions": []} for edge in flows],
            "functions": [{"function": name, "label": name, "criticality": (criticality or {}).get(name, level),
                           "flows": found, "services": [], "description": name} for name, level, found in functions]}


@pytest.mark.parametrize("attack", ["rogue-upload", "key-scrape", "double-exfil", "mass-overwrite"])
def test_a_map_that_agrees_with_the_reference_changes_no_portal_option(tmp_path, monkeypatch, attack):
    env = start_portal(tmp_path, monkeypatch)
    env.portal.routine()
    portal_tick(env, 2)
    pinned = portal_map(env)
    env.portal.attack(attack)
    connector = env.connector
    events = connector.client.events_after(0, env.portal.contract.run_id)["events"]
    baseline = connector._baseline(connector.references())
    context = {"controls": connector.client.read("/controls"), "health": connector.client.read("/health"),
               "run_id": env.portal.contract.run_id, "latest_sequence": len(events),
               "mission_dependencies": [connector.references().lookup("mission_dependencies", identifier)["record"]
                                        for identifier in connector.references().catalog()["ids"][
                                            "mission_dependencies"]]}
    plain = connector.comparison(events, baseline, context)
    monkeypatch.setattr(connector, "reviewed_map", pinned)
    mapped = connector.comparison(events, baseline, context)
    for before, after in zip(plain["candidates"], mapped["candidates"]):
        assert before["action"] == after["action"]
        assert after["disruption_rank"] == before["disruption_rank"], (attack, after["action"])
        assert {item["function"]: item["effect"] for item in after["affected_functions"]} == {
            item["function"]: item["effect"] for item in before["affected_functions"]}, (attack, after["action"])


@pytest.mark.parametrize("activity", ["helper", "bulk", "stager", "drop", "siphon"])
def test_the_pinned_warehouse_map_keeps_the_manifests_ranks(tmp_path, monkeypatch, activity):
    # The committed warehouse map (manifests/warehouse/map.json) agrees with the reviewed reference on
    # the two functions it names, so no option's business cost or rank changes. The live check found
    # that an earlier ranking rule reordered them anyway (docs/releases/S-mapper.md).
    from warehouse_adapter_fixture import start_adapted_lab
    lab = start_adapted_lab(tmp_path, monkeypatch)
    run = lab.labs["orders"].reset()["run_id"]
    lab.labs["orders"].operator("/operator/step", {"run_id": run, "activity": activity})
    connector = lab.connector
    assert connector.reviewed_map is not None, "the committed map is pinned"
    events = connector.client.events_after(0, run)["events"]
    baseline = connector._baseline(connector.references())
    references = connector.references()
    context = {"controls": connector.client.read("/controls"), "health": connector.client.read("/health"),
               "run_id": run, "latest_sequence": len(events),
               "mission_dependencies": [references.lookup("mission_dependencies", identifier)["record"]
                                        for identifier in references.catalog()["ids"]["mission_dependencies"]]}
    mapped = connector.comparison(events, baseline, context)
    monkeypatch.setattr(connector, "reviewed_map", None)
    plain = connector.comparison(events, baseline, context)
    for before, after in zip(plain["candidates"], mapped["candidates"]):
        assert after["disruption_rank"] == before["disruption_rank"], (activity, after["action"])
        assert {item["function"]: item["effect"] for item in after["affected_functions"]} == {
            item["function"]: item["effect"] for item in before["affected_functions"]}, (activity, after["action"])
