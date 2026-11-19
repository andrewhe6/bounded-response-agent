"""Declarative detection (O6): a manifest's checks, computed fields and counters, with no code.

The predicate library expresses the warehouse's three coded checks exactly: the warehouse's rule
pack, evaluated with them, flags every recorded event W01-W09, every contract example (each attack
variant's shape) and every edge case with the same rule, kind and summary as the warehouse's
Python checks. Over the notes service, the connector flags from its manifest alone.
"""

from __future__ import annotations

import asyncio

import pytest

from contract_fixture import connected
from integrations.contract.detection import Detection, check, counters, predicate
from integrations.warehouse import actions, rules
from integrations.warehouse.impact import BaselineView
from integrations.warehouse.watch import classify, reviewed_baseline
from test_detection_rules import edge_events, recorded_events

# The warehouse's checks (integrations/warehouse/rules.py), as reviewed data.
WAREHOUSE_CHECKS = {
    "process_unexpected": {"cases": [
        {"when": {"equals": {"path": "detail.approved_status", "value": "unknown"}}, "reason": "its approval is unknown"},
        {"when": {"not": {"row": {"baseline": "processes", "fields": {
            "host": "source_asset", "process": "detail.process", "approval": {"value": "approved"}}}}},
         "reason": "the baseline doesn't list it"},
        {"when": {"all": [{"present": "detail.account"}, {"not": {"row": {"baseline": "processes", "fields": {
            "host": "source_asset", "process": "detail.process", "account": "detail.account"}}}}]},
         "reason": "the baseline doesn't expect that account"}]},
    "flow_unapproved": {"cases": [
        {"when": {"not": {"row": {"baseline": "approved_flows", "fields": {
            "host": "workstation_id", "process": "detail.process", "destination": "detail.destination"}}}},
         "reason": "the baseline doesn't approve that path"}]},
    "read_unallowed": {"cases": [
        {"when": {"not": {"all": [
            {"in": {"path": "detail.process", "baseline": "inventory_reads.readers"}},
            {"equals": {"path": "detail.table", "baseline": "inventory_reads.table"}},
            {"not": {"equals": {"path": "detail.query", "value": "bulk_export"}}},
            {"at_most": {"path": "detail.rows", "baseline": "inventory_reads.max_rows"}}]}},
         "reason": "the baseline doesn't allow that read"}]},
}
WAREHOUSE_COMPUTED = {
    "as_account": {"format": {"path": "detail.account", "text": " as {value}", "default": ""}},
    "outcome_text": {"map": {"path": "outcome", "values": {"observed": "went through",
                                                           "denied": "was denied at the gateway"}, "default": "failed"}},
    "action_label": {"label": {"path": "detail.action"}},
}


@pytest.mark.parametrize("baseline", ["reviewed", None], ids=["reviewed_baseline", "no_baseline"])
def test_the_warehouse_pack_evaluates_identically_through_the_predicate_library(baseline):
    record = reviewed_baseline() if baseline else None
    generic = Detection({"checks": WAREHOUSE_CHECKS, "computed": WAREHOUSE_COMPUTED, "rules": rules.DEFAULT_RULES},
                        actions.label)
    view = BaselineView(record)
    events = recorded_events() + edge_events()
    assert len(events) > 300
    flagged = 0
    for event in events:
        expected = classify(event, view)
        assert generic.classify(event, record) == expected, event
        flagged += expected is not None
    assert flagged > 50


def test_the_predicates_and_their_validation():
    event = {"event_type": "x", "source_asset": "a", "outcome": "observed",
             "detail": {"rows": 5, "process": "p", "account": None, "flag": True}}
    view = {"limit": {"rows": 5}, "readers": ["p", "q"], "table": [{"host": "a", "process": "p"}], "one": 1}
    holds = lambda spec: predicate(spec)(event, view)  # noqa: E731
    assert holds({"at_most": {"path": "detail.rows", "baseline": "limit.rows"}})
    assert not holds({"at_most": {"path": "detail.rows", "value": 4}})
    assert not holds({"at_most": {"path": "detail.process", "value": 9}})  # not an integer: over any bound
    assert holds({"in": {"path": "detail.process", "baseline": "readers"}})
    assert not holds({"in": {"path": "detail.flag", "baseline": "one"}})
    assert holds({"row": {"baseline": "table", "fields": {"host": "source_asset", "process": "detail.process"}}})
    assert not holds({"row": {"baseline": "table", "fields": {"host": {"value": "b"}}}})
    assert holds({"equals": {"path": "detail.flag", "value": True}}) and not holds({"equals": {"path": "detail.rows",
                                                                                              "value": True}})
    assert not holds({"present": "detail.account"}) and holds({"any": [{"present": "detail.rows"}, {"present": "x"}]})
    assert holds({"not": {"all": [{"present": "detail.rows"}, {"present": "detail.account"}]}})
    assert check({"cases": [{"when": {"present": "detail.account"}, "reason": "a"},
                            {"when": {"present": "detail.rows"}, "reason": "b"}]})(event, view) == "b"
    for bad in ({"exec": "rm"}, {"equals": {"path": "detail.rows"}}, {"equals": {"path": "x", "value": [1]}},
                {"row": {"baseline": "table", "fields": {}}}, {"any": []}, {"present": "a.b.c"},
                {"not": {"not": {"not": {"not": {"not": {"not": {"not": {"present": "x"}}}}}}}}):
        with pytest.raises(ValueError):
            predicate(bad)
    with pytest.raises(ValueError):
        counters({"scope": {"bytes": {"new": True}}})


def test_the_notes_service_is_flagged_from_its_manifest_alone(tmp_path):
    env = connected(tmp_path)
    connector = env.connector
    baseline = connector.reviewed_baseline()
    env.notes.export(1024)                                            # approved: no flag
    env.notes.export(4096, destination="elsewhere.example.test")      # outside the baseline
    env.notes.read("key-guest")                                        # a key the baseline doesn't list
    events = connector.scanner().scan(connector.reader())["new"]
    flags = [connector.classify(event, connector.baseline_view(baseline)) for event in events]
    assert flags[0] is None
    assert flags[1] == ("N1", "alert", "export-job's upload to elsewhere.example.test went through; the baseline "
                                       "doesn't approve that path")
    assert flags[2] == ("N2", "alert", "a request with key-guest went through; the baseline doesn't list that key")
    assert connector.metric_scope()["bytes_out"].new is True and connector.metric_ignore() == {"outcome": ("denied", "failed")}
    assert connector.describe_series("bytes_out", {"source": "exporter", "destination": "x.example.test"}) == (
        "uploads from exporter to x.example.test", "bytes")
    assert connector.metric_limits(baseline)[0]["id"] == "L1"


def test_the_generic_watch_flags_a_contract_system_and_starts_one_analysis(tmp_path):
    from product import watch as watch_loop
    from test_product_boundary import Stages

    env = connected(tmp_path)
    stages = Stages()
    watch = watch_loop.Watch(connector=env.connector, stages=stages, start_analysis=stages.start,
                             reader=env.connector.reader(), baseline=env.connector.reviewed_baseline)
    watch.seen()
    asyncio.run(watch.tick())
    env.notes.export(4096, destination="elsewhere.example.test")
    watch.seen()
    asyncio.run(watch.tick())
    assert [item["rule"] for item in watch.pending] == ["N1"]
