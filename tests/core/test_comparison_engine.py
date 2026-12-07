"""The declarative comparison engine (O7, product/comparison.py) reproduces the warehouse's coded one.

The warehouse's model as reviewed data (tests/support/warehouse_model.py) runs through the engine on every
recorded run W01-W09, under every control state a run can be in, with and without the reviewed
mission dependencies and with anomaly-flagged flows; the options, flows, requests and change
records it computes equal the warehouse comparison's. tests/warehouse/test_matrix.py checks the same on every
matrix row, at each Response the dashboard runs.
"""

from __future__ import annotations

import itertools
from copy import deepcopy

import pytest

from integrations.warehouse.response import comparison, mission_dependencies
from integrations.warehouse.reference import WarehouseReferenceStore
from product.comparison import Model, state_predicate
from warehouse_reads import default_controls
from warehouse_model import ACTIONS, COMPARISON, decisive, generic_comparison
from comparison_cases import CASES, control_states

REFERENCES = WarehouseReferenceStore()
BASELINE = REFERENCES.lookup("baselines", "BASE-WH-ORDERS")["record"]


@pytest.mark.parametrize("label,events,health,rules", CASES, ids=[case[0] for case in CASES])
def test_the_engine_reproduces_the_warehouse_comparison_on_every_recorded_run(label, events, health, rules):
    run, checked = health["run_id"], 0
    dependencies = mission_dependencies(REFERENCES)
    flows = {(e.get("workstation_id"), e["detail"].get("process"), e["detail"].get("destination"))
             for e in events["events"] if e["event_type"] == "network_connection"}
    anomalies = [None, [{"kind": "alert", "series": "gateway_bytes_total",
                         "labels": {"host": host, "process": process, "destination": destination, "outcome": "observed",
                                    "account": "x"}} for host, process, destination in sorted(flows, key=str)]]
    for controls, deps, flagged in itertools.product(list(control_states(run)), (dependencies, []), anomalies):
        context = {"latest_sequence": events["latest_sequence"], "run_id": run, "health": health, "rules": rules,
                   "controls": controls, "mission_dependencies": deps, "anomalies": flagged}
        expected = decisive(comparison(events["events"], BASELINE, deepcopy(context)))
        assert decisive(generic_comparison(events["events"], BASELINE, context)) == expected, (label, controls)
        checked += 1
    assert checked == 64


def test_a_window_without_the_full_run_and_an_unavailable_state():
    label, events, health, rules = next(case for case in CASES if case[0].startswith("W02"))
    context = {"latest_sequence": events["latest_sequence"] + 5, "run_id": health["run_id"], "health": health,
               "rules": rules, "controls": default_controls(health["run_id"]), "mission_dependencies": []}
    assert decisive(generic_comparison(events["events"], BASELINE, context)) == decisive(
        comparison(events["events"], BASELINE, context))
    broken = {**context, "controls": {"run_id": health["run_id"]}}
    generic = generic_comparison(events["events"], BASELINE, broken)
    assert all(item["failed_preconditions"] == ["control_state_available"]
               for item in generic["candidates"][1:] if item["category"] == "control")


def test_the_engine_refuses_a_model_outside_its_language():
    for change in (lambda c: c.update(code="x"), lambda c: c["units"].update(fields=[]),
                   lambda c: c["functions"].update({"x": {"works": {"exec": "x"}}}),
                   lambda c: c["changes"]["bound"].update(of=["writes"]),
                   # A companion carries unit fields, as event paths, and nothing else (O15e).
                   lambda c: c["units"].update(companions=[{"match": {"event_type": "process_start"},
                                                             "fields": {"planet": "detail.process"}}]),
                   lambda c: c["units"].update(companions=[{"match": {"event_type": "process_start"},
                                                             "fields": {"process": {"value": "x"}}}]),
                   lambda c: c["units"].update(companions=[{"match": {}, "fields": {"process": "detail.process"}}])):
        broken = deepcopy(COMPARISON)
        change(broken)
        with pytest.raises(ValueError):
            Model(broken, ACTIONS, monitoring="continue_monitoring", policy_id="POL-X")
    with pytest.raises(ValueError):
        Model(COMPARISON, [{**ACTIONS[0], "stops": [{"planet": "x"}]}], monitoring="continue_monitoring",
              policy_id="POL-X")
    holds = state_predicate({"all": [{"control": "a"}, {"not": {"service": "s"}}, {"healthy": True}]})
    assert holds({"controls": {"a": True}, "services": {"s": False}, "healthy": True})
    assert not holds({"controls": {"a": True}, "services": {"s": True}, "healthy": True})
