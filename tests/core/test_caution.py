"""S4: caution before review (decision D28).

A flow in the graph that neither the reviewed baseline approves nor a pinned map covers, besides the
suspicious activity an option targets, is listed under every option that may cut it ("May interrupt
an unreviewed flow"), and bounded autonomy refuses those options (the gate's `flows_reviewed`). The
review sits beside the comparison and never changes it, so nothing unreviewed makes an option more
permissive; without a graph the gate fails closed. A pinned map that covers the flow lifts the
caution, and a draft never does.
"""

from __future__ import annotations

from copy import deepcopy

import pytest

from fake_connector import FEED, PAUSE
from portal_fixture import tick as portal_tick
from product import autonomy, flowgraph, flowmap
from contract_dashboard import analyze, approve
from dashboard import log
from portal_dashboard import ROWS
from portal_dashboard import p  # noqa: F401 - a fixture

HELPER = "restrict_helper_flow"


def kiosk_graph(*extra, metered=None):
    flows = [{"fields": {"till": "till-1", "destination": FEED}, "count": 3, "approved": True, "suspicious": False},
             {"fields": {"till": "till-1", "destination": "paste.example.test"}, "count": 1, "approved": False,
              "suspicious": True}, *extra]
    return flowgraph.build("kiosk", "run-1", {"fields": ["till", "destination"], "source": "till",
                                              "target": "destination", "flows": flows, "metered": metered,
                                              "scopes": {PAUSE: [{"destination": FEED}],
                                                         "block_paste": [{"destination": "paste.example.test"}]}})


def comparison(*actions):
    return {"candidates": [{"action": "continue_monitoring"}, *({"action": name} for name in actions)]}


def test_only_an_unreviewed_flow_besides_the_target_is_listed():
    graph = kiosk_graph({"fields": {"till": "till-9", "destination": FEED}, "count": 2, "approved": False,
                         "suspicious": False})
    review = flowmap.review(comparison(PAUSE, "block_paste"), graph)
    assert review["status"] == "ok" and review["unreviewed"] == 1
    assert review["options"][PAUSE]["flows"] == ["till-9 > sales-feed"]
    assert review["options"][PAUSE]["note"] == "May interrupt an unreviewed flow: till-9 > sales-feed."
    # The suspicious upload is what the block targets; the approved sales are reviewed; monitoring cuts nothing.
    assert review["options"]["block_paste"]["flows"] == [] and review["options"]["continue_monitoring"]["flows"] == []


def test_a_metered_flow_no_event_shows_is_unreviewed_and_may_be_cut_through_an_unknown_key():
    graph = kiosk_graph(metered=[{"fields": {"till": None, "destination": FEED}, "series": "sales_total",
                                  "value": 4, "approved": False, "suspicious": False}])
    # A metered flow with an unknown till joins the event flow it may be: nothing new is unreviewed.
    assert flowmap.review(comparison(PAUSE), graph)["options"][PAUSE]["flows"] == []
    lone = kiosk_graph(metered=[{"fields": {"till": "till-7", "destination": FEED}, "series": "sales_total",
                                 "value": 4, "approved": False, "suspicious": False}])
    assert flowmap.review(comparison(PAUSE), lone)["options"][PAUSE]["flows"] == ["till-7 > sales-feed"]


def test_a_pinned_map_covers_a_flow_and_without_a_graph_the_review_says_so():
    extra = {"fields": {"till": "till-9", "destination": FEED}, "count": 2, "approved": False, "suspicious": False}
    graph = kiosk_graph(extra)
    covered = {"reviewed_on": "2026-11-20", "flows": [{"id": flowgraph.flow_id(extra["fields"])}]}
    review = flowmap.review(comparison(PAUSE), graph, covered)
    assert review["options"][PAUSE]["flows"] == [] and review["pinned_map"] == {"reviewed_on": "2026-11-20",
                                                                                "flows": 1}
    missing = flowmap.review(comparison(PAUSE), None)
    assert missing["status"] == "unavailable" and missing["options"] == {}


def test_a_reviewed_flow_covers_an_observed_one_whose_key_a_counter_left_unknown():
    lone = kiosk_graph(metered=[{"fields": {"till": "till-7", "destination": FEED}, "series": "sales_total",
                                 "value": 4, "approved": False, "suspicious": False}])
    edge = next(item for item in lone["edges"] if item["fields"]["till"] == "till-7")
    edge["fields"] = {**edge["fields"], "destination": None}  # a counter that names only the till
    filled = {"reviewed_on": "2026-11-20", "flows": [{"id": "E-0000000000", "fields": {"till": "till-7",
                                                                                      "destination": FEED}}]}
    assert flowmap.covers(filled, edge)
    other = {"reviewed_on": "2026-11-20", "flows": [{"id": "E-0000000000", "fields": {"till": "till-8",
                                                                                     "destination": FEED}}]}
    assert not flowmap.covers(other, edge) and not flowmap.covers(None, edge)


def test_the_review_never_changes_the_comparison():
    before = {"candidates": [{"action": PAUSE, "disruption_rank": 1, "limitations": ["x"]}], "uncertainties": []}
    after = deepcopy(before)
    flowmap.review(after, kiosk_graph({"fields": {"till": "till-9", "destination": FEED}, "count": 1,
                                       "approved": False, "suspicious": False}))
    assert after == before


EARLIER = {"fields": {"till": "till-9", "destination": FEED}, "count": 2, "approved": False, "suspicious": False}


def test_a_flow_seen_hours_ago_adds_caution_too():
    """Z5d: the capture holds the window's flows; the watch's graph holds the run's."""
    capture, run = kiosk_graph(), kiosk_graph(EARLIER)
    alone = flowmap.review(comparison(PAUSE), capture)
    assert alone["options"][PAUSE]["flows"] == [] and alone["whole_run"] is False
    both = flowmap.review(comparison(PAUSE), capture, None, run)
    assert both["options"][PAUSE]["flows"] == ["till-9 > sales-feed"] and both["whole_run"] is True
    covered = {"reviewed_on": "2026-11-20", "flows": [{"id": flowgraph.flow_id(EARLIER["fields"])}]}
    assert flowmap.review(comparison(PAUSE), capture, covered, run)["options"][PAUSE]["flows"] == []


def test_another_runs_graph_says_nothing_and_the_capture_decides_the_flows_it_holds():
    other = {**kiosk_graph(EARLIER), "run_id": "run-0"}
    assert flowmap.review(comparison(PAUSE), kiosk_graph(), None, other)["whole_run"] is False
    assert flowmap.review(comparison(PAUSE), kiosk_graph(), None, other)["options"][PAUSE]["flows"] == []
    approved = kiosk_graph({**EARLIER, "approved": True})  # the capture's newer baseline approves it now
    assert flowmap.review(comparison(PAUSE), approved, None, kiosk_graph(EARLIER))["options"][PAUSE]["flows"] == []
    assert flowmap.review(comparison(PAUSE), None, None, kiosk_graph(EARLIER))["status"] == "unavailable"


# ----- through the portal's dashboard: the gate refuses, a person may approve, a pinned map lifts it -----

def collateral(env, monkeypatch, account="svc-mirror"):
    """The counters show share-helper uploading to the partner as another account, which no event
    shows: a flow the restriction may cut besides the uploads it targets, that nobody reviewed."""
    original = env.connector.flow_evidence

    def evidence(events, metrics=None, runtime=None):
        found = original(events, metrics, runtime)
        found["metered"] = [*(found.get("metered") or []), {
            "fields": {"host": "sync-worker", "process": "share-helper", "account": account,
                       "destination": "partner.example.test"},
            "series": "upload_bytes", "value": 2048, "approved": False, "suspicious": False}]
        return found
    monkeypatch.setattr(env.connector, "flow_evidence", evidence)
    return flowgraph.flow_id({"host": "sync-worker", "process": "share-helper", "account": account,
                              "destination": "partner.example.test"})


def test_an_unreviewed_flow_makes_the_restriction_wait_for_a_person(p, monkeypatch):
    collateral(p.env, monkeypatch)
    portal_tick(p.env, 3)
    p.portal.attack(ROWS["PRT-03"]["step"])
    overview = analyze(p)
    proposal = overview["response"]["proposal"]
    assert proposal["action"] == HELPER
    option = proposal["flow_review"]["options"][HELPER]
    assert option["flows"] == ["sync-worker/share-helper/svc-mirror > partner.example.test"]
    assert overview["execution"]["status"] != "verified" and p.portal.restricted is False
    assert any("not automatic" in line and "may interrupt an unreviewed flow" in line
               for line in log(p.browser, "wait")), log(p.browser)  # DASH-12: a YOUR TURN line
    execution = approve(p)  # a person may still approve it
    assert execution["status"] == "verified" and execution["authorized_by"] == "operator"


def test_an_unreviewed_flow_of_an_hour_ago_makes_it_wait_too(p, monkeypatch):
    real, seen = p.env.connector.flow_evidence, {"earlier": True}

    def evidence(*args):
        found = real(*args)
        if seen["earlier"]:  # an upload as another account, in events the capture no longer holds
            found["flows"] = [*found["flows"], {
                "fields": {"host": "sync-worker", "process": "share-helper", "account": "svc-mirror",
                           "destination": "partner.example.test"},
                "count": 1, "event_ids": [], "first": None, "last": None, "approved": False, "suspicious": False}]
        return found
    monkeypatch.setattr(p.env.connector, "flow_evidence", evidence)
    portal_tick(p.env, 3)
    analyze(p)  # the watch's graph sees the flow
    seen["earlier"] = False
    p.portal.attack(ROWS["PRT-03"]["step"])
    overview = analyze(p)
    assert overview["response"]["proposal"]["flow_review"]["options"][HELPER]["flows"] == [
        "sync-worker/share-helper/svc-mirror > partner.example.test"]
    assert overview["execution"]["status"] != "verified" and p.portal.restricted is False


def test_a_pinned_map_that_covers_the_flow_lets_autonomy_act(p, monkeypatch):
    flow = collateral(p.env, monkeypatch)
    reviewed = {"reviewed_on": "2026-11-20", "flows": [{"id": flow}]}
    monkeypatch.setattr(p.env.connector, "pinned_map", lambda: {"status": "pinned", "map": reviewed,
                                                                 "digest": "test", "detail": "pinned by the test"})
    portal_tick(p.env, 3)
    p.portal.attack(ROWS["PRT-03"]["step"])
    overview = analyze(p)
    assert overview["response"]["proposal"]["flow_review"]["options"][HELPER]["flows"] == []
    assert overview["execution"]["status"] == "verified" and overview["execution"]["authorized_by"] == "policy"


@pytest.mark.parametrize("status", ["unpinned", "invalid", "none"])
def test_a_draft_or_unpinned_map_never_lifts_the_caution(p, monkeypatch, status):
    flow = collateral(p.env, monkeypatch)
    monkeypatch.setattr(p.env.connector, "pinned_map", lambda: {
        "status": status, "map": None, "digest": None, "detail": "not pinned",
        "draft": {"flows": [{"id": flow}]}})
    portal_tick(p.env, 3)
    p.portal.attack(ROWS["PRT-03"]["step"])
    overview = analyze(p)
    assert overview["response"]["proposal"]["flow_review"]["options"][HELPER]["flows"]
    assert overview["execution"]["status"] != "verified"


def test_the_gate_check_order_and_its_reason():
    assert autonomy.CHECKS.index("flows_reviewed") == autonomy.CHECKS.index("least_disruptive") + 1
