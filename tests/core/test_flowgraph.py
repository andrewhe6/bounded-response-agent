"""S1: the flow graph, built by code from a connector's evidence (decision D28).

The graph is generic (product/flowgraph.py): its keys are the connector's own words, its IDs are
stable digests, it is bounded and says what it dropped, and a value from the system that isn't a
short printable name is left out. The warehouse lab (its own connector), the document portal and
the notes service (the contract connector) and the kiosk all give evidence it builds from; the
watch keeps the run's graph from its scans and stores it, and a restarted watch continues it.
"""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from fake_connector import FEED, PAUSE, KioskConnector, KioskSystem
from integrations.contract.runtime import RuntimeReader
from integrations.warehouse.connector import WarehouseConnector
from lab_fixture import start_lab, tick
from portal_fixture import start_portal
from portal_fixture import tick as portal_tick
from product import flowgraph
from product import watch as watch_loop
from product.agent_store import AgentStore
from product.flowgraph import FlowGraph, check_evidence, may_match

T0 = datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)


def evidence(flows=(), **changes):
    data = {"fields": ["till", "user", "destination"], "source": "till", "target": "destination",
            "flows": list(flows), "scopes": {PAUSE: [{"destination": FEED}]}}
    data.update(changes)
    return data


def flow(till="till-1", user="clerk", destination=FEED, count=1, approved=True, suspicious=False, ids=(), at=None):
    return {"fields": {"till": till, "user": user, "destination": destination}, "count": count,
            "first": at, "last": at, "event_ids": list(ids), "approved": approved, "suspicious": suspicious}


def edges(graph, kind="flow"):
    return [edge for edge in graph["edges"] if edge["kind"] == kind]


# ----- the graph itself -----

def test_the_graph_uses_the_connectors_keys_and_stable_ids():
    first = flowgraph.build("kiosk", "run-1", evidence([flow(ids=["ksk-00001"]),
                                                        flow(destination="paste.example.test", approved=False,
                                                             suspicious=True, ids=["ksk-00002"])],
                                                       external=["paste.example.test"]))
    assert {node["kind"] for node in first["nodes"]} == {"till", "user", "destination"}
    assert "host" not in json.dumps(first)
    second = flowgraph.build("kiosk", "run-2", evidence([flow(destination="paste.example.test", approved=False,
                                                              suspicious=True)], external=["paste.example.test"]))
    shared = {edge["id"] for edge in edges(first)} & {edge["id"] for edge in edges(second)}
    assert len(shared) == 1, "the same flow has the same ID in another run"
    upload = next(edge for edge in edges(first) if edge["suspicious"])
    assert upload["label"] == "till-1/clerk > paste.example.test" and upload["event_ids"] == ["ksk-00002"]
    assert next(node for node in first["nodes"] if node["id"] == upload["to"])["external"] is True
    assert upload["via"] == [flowgraph.node_id("user", "clerk")]
    assert first["scopes"] == {PAUSE: [{"destination": FEED}]}
    assert first["digest"] != second["digest"]
    assert flowgraph.build("kiosk", "run-1", evidence([flow(ids=["ksk-00001"]),
                                                       flow(destination="paste.example.test", approved=False,
                                                            suspicious=True, ids=["ksk-00002"])],
                                                      external=["paste.example.test"]))["digest"] == first["digest"]


def test_event_flows_add_up_and_metered_ones_join_the_flows_they_may_be():
    graph = FlowGraph("kiosk", "run-1")
    graph.observe(evidence([flow(count=2, ids=["ksk-00001", "ksk-00002"], at="2026-11-19T12:00:01+00:00")]))
    graph.observe(evidence([flow(count=1, ids=["ksk-00003"], at="2026-11-19T12:00:09+00:00")],
                           metered=[{"fields": {"till": "till-1", "user": None, "destination": FEED},
                                     "series": "sales_total", "value": 7, "approved": True, "suspicious": False},
                                    {"fields": {"till": "till-2", "user": None, "destination": FEED},
                                     "series": "sales_total", "value": 3, "approved": True, "suspicious": False}]))
    snapshot = graph.snapshot()
    sales = {edge["fields"]["till"]: edge for edge in edges(snapshot)}
    assert sales["till-1"]["count"] == 3 and sales["till-1"]["event_ids"] == ["ksk-00001", "ksk-00002", "ksk-00003"]
    assert (sales["till-1"]["first"], sales["till-1"]["last"]) == ("2026-11-19T12:00:01+00:00",
                                                                   "2026-11-19T12:00:09+00:00")
    assert sales["till-1"]["origins"] == ["events", "counters"] and sales["till-1"]["metered"] == {"sales_total": 7}
    # A metered flow no event shows is its own edge, its unknown key left unknown.
    assert sales["till-2"]["origins"] == ["counters"] and sales["till-2"]["fields"]["user"] is None
    assert sales["till-2"]["via"] == [] and sales["till-2"]["count"] == 0
    # The latest counters replace the earlier ones; None (not read) keeps them.
    graph.observe(evidence([], metered=None))
    assert {edge["fields"]["till"] for edge in edges(graph.snapshot())} == {"till-1", "till-2"}
    graph.observe(evidence([], metered=[]))
    assert {edge["fields"]["till"] for edge in edges(graph.snapshot())} == {"till-1"}


def test_a_malformed_evidence_is_refused_and_an_untrusted_value_left_out():
    with pytest.raises(ValueError):
        check_evidence({"fields": ["till"], "source": "till", "target": "till", "flows": []})
    with pytest.raises(ValueError):
        check_evidence(evidence(scopes={"Pause Feed!": []}))
    with pytest.raises(ValueError):
        check_evidence(evidence([{"fields": {"till": "till-1"}, "count": "many", "approved": True, "suspicious": False}]))
    graph = flowgraph.build("kiosk", "run-1", evidence([flow(destination="x" * 500), flow(user="bad\nname"),
                                                        flow()]))
    assert len(edges(graph)) == 1
    assert any("2 observation(s)" in item for item in graph["limitations"])


def test_the_graph_is_bounded_and_keeps_the_suspicious_and_approved_flows_first():
    many = [flow(till=f"till-{index:03d}", user=None, approved=False, count=index) for index in range(400)]
    many += [flow(till="till-x", user=None, destination="paste.example.test", approved=False, suspicious=True),
             flow(till="till-y", user=None, approved=True)]
    graph = FlowGraph("kiosk", "run-1")
    graph.observe(evidence(many))
    snapshot = graph.snapshot()
    kept = edges(snapshot)
    assert len(kept) <= flowgraph.MAX_EDGES and len(snapshot["nodes"]) <= flowgraph.MAX_NODES
    assert {"till-x", "till-y"} <= {edge["fields"]["till"] for edge in kept}
    assert snapshot["truncated"]["edges"] > 0 and any("bounded" in item for item in snapshot["limitations"])
    graph.observe(evidence([flow(till=f"till-late-{index}", user=None) for index in range(100)]))
    assert graph.untracked == len(many) + 100 - flowgraph.MAX_TRACKED


def test_a_scope_may_match_an_unknown_key():
    assert may_match({"destination": FEED}, {"till": "till-1", "destination": FEED})
    assert may_match({"user": "clerk"}, {"till": "till-1", "user": None})
    assert not may_match({"user": "clerk"}, {"till": "till-1", "user": "stranger"})


def test_a_stored_graph_restores_and_keeps_adding():
    graph = FlowGraph("kiosk", "run-1")
    graph.observe(evidence([flow(count=2, ids=["ksk-00001"])], external=["paste.example.test"]))
    store = AgentStore.in_memory()
    assert store.save_graph(graph.snapshot())
    restored = FlowGraph.restore(store.load_graph("run-1"))
    restored.observe(evidence([flow(count=1, ids=["ksk-00009"])]))
    sale = edges(restored.snapshot())[0]
    assert sale["count"] == 3 and sale["event_ids"] == ["ksk-00001", "ksk-00009"]
    for run in range(6):
        store.save_graph({**graph.snapshot(), "run_id": f"run-{run + 2}"})
    assert store.load_graph("run-1") is None and store.load_graph()["run_id"] == "run-7"
    assert FlowGraph.restore({"graph_version": 99}) is None


# ----- the connectors' evidence -----

def test_the_warehouse_lab_shows_its_flows_from_events_and_counters(tmp_path, monkeypatch):
    _service, labs, request = start_lab(tmp_path, monkeypatch)
    run = labs["orders"].reset()["run_id"]
    tick(labs, 3)
    for activity in ("orders", "helper", "reconcile"):
        labs["orders"].operator("/operator/step", {"run_id": run, "activity": activity})
    connector = WarehouseConnector()
    scan = connector.scanner().scan(lambda path: request("http://orders:8000" + path))
    graph = flowgraph.build("warehouse", run, connector.flow_evidence(scan["events"], scan["metrics"]))
    by_label = {edge["label"]: edge for edge in edges(graph)}
    helper = by_label["workstation-07/warehouse-helper/svc-warehouse-helper > archive.example.test"]
    assert helper["suspicious"] and not helper["approved"] and helper["event_ids"]
    assert helper["origins"] == ["events", "counters"]
    reconciler = by_label["workstation-07/inventory-reconciler/svc-reconciler > archive.example.test"]
    assert reconciler["approved"] and not reconciler["suspicious"]
    # Ambient orders on lane B are metered only: a flow with no event.
    lane_b = by_label["workstation-08/fulfillment-client/warehouse-operator > order-service"]
    assert lane_b["approved"] and lane_b["origins"] == ["counters"] and lane_b["event_ids"] == []
    archive = next(node for node in graph["nodes"] if node["name"] == "archive.example.test")
    assert archive["external"] is True
    assert graph["scopes"]["restrict_network_flow"] == [{"host": "workstation-07", "process": "warehouse-helper",
                                                         "destination": "archive.example.test"}]


def test_the_portal_shows_its_flows_through_the_contract_connector(tmp_path, monkeypatch):
    env = start_portal(tmp_path, monkeypatch)
    env.portal.routine()
    portal_tick(env, 2)
    env.portal.attack("rogue-upload")
    scan = env.connector.scanner().scan(env.connector.client)
    graph = flowgraph.build("contract/portal", scan["run_id"],
                            env.connector.flow_evidence(scan["events"], scan["metrics"], scan.get("runtime")))
    flows = edges(graph)
    helper = [edge for edge in flows if edge["fields"]["process"] == "share-helper"]
    assert helper and all(edge["suspicious"] and not edge["approved"] for edge in helper)
    sync = [edge for edge in flows if edge["fields"]["process"] == "partner-sync"]
    assert sync and all(edge["approved"] and not edge["suspicious"] for edge in sync)
    assert graph["source"] == "host" and graph["target"] == "destination"
    partner = next(node for node in graph["nodes"] if node["name"] == "partner.example.test")
    assert partner["external"] is True
    assert set(graph["scopes"]) == {"restrict_helper_flow", "revoke_reporting_key", "block_partner_destination",
                                    "set_read_only", "rate_limit_partner_sync", "rotate_key"}
    # No probe Bounded Response sent is a flow.
    assert not any("probe" in json.dumps(edge["fields"]) for edge in flows)


def test_an_opted_in_project_adds_its_services_networks(monkeypatch):
    ids = ["a" * 12, "b" * 12]
    inspect = [{"Config": {"Labels": {"bounded-response.agent": "read"}}, "State": {"Status": "running"},
                "RestartCount": 0, "NetworkSettings": {"Networks": {"portal_app": {}, "portal_mgmt": {}}}},
               {"Config": {"Labels": {"bounded-response.agent": "read"}}, "State": {"Status": "running"},
                "RestartCount": 0, "NetworkSettings": {"Networks": {"portal_app": {}, "bad name!": {}}}}]

    def runner(command, timeout=30):
        if command[:2] == ["docker", "compose"]:
            output = "\n".join(json.dumps({"ID": item, "Service": name}) for item, name in zip(ids, ("portal-api",
                                                                                                  "sync-worker")))
        elif command[1] == "inspect":
            output = json.dumps(inspect)
        elif command[1] == "stats":
            output = ""
        else:
            output = json.dumps({"Name": "desktop-linux", "Endpoint": "npipe:////./pipe/docker_engine"})
        return subprocess.CompletedProcess(command, 0, stdout=output, stderr="")
    monkeypatch.setattr("integrations.contract.docker_local.refusal", lambda run: None)
    services = RuntimeReader("portal", runner).read()
    assert services["portal-api"]["networks"] == ["portal_app", "portal_mgmt"]
    assert services["sync-worker"]["networks"] == ["portal_app"]
    kiosk_free = {"fields": ["host", "destination"], "source": "host", "target": "destination",
                  "flows": [{"fields": {"host": "portal-api", "destination": "projects"}, "count": 1,
                             "approved": True, "suspicious": False}],
                  "entities": [{"kind": "service", "name": name} for name in services],
                  "links": [{"kind": "network", "from": {"kind": "service", "name": name},
                             "to": {"kind": "network", "name": network}}
                            for name, item in services.items() for network in item["networks"]]}
    graph = flowgraph.build("contract/portal", "run-1", kiosk_free)
    api = next(node for node in graph["nodes"] if node["name"] == "portal-api")
    assert api["kind"] == "host" and api["service"] is True, "a service is the source node of its name"
    assert len(edges(graph, "network")) == 3


# ----- the watch keeps the run's graph -----

def stages():
    idle = {"status": "idle", "message": "", "api_rounds": 0}
    return {"analysis_running": False, "generation": 0, "investigation": {**idle, "risk_level": None},
            "response": {**idle, "action": None, "target": None, "proposal_id": None},
            "executor": {**idle, "id": None}, "rollback": {**idle, "id": None, "candidates": []},
            "agent_controls": {}, "mission_failed": False}


def test_the_watch_keeps_and_stores_the_runs_graph_and_a_restart_continues_it():
    system = KioskSystem()
    system.emit("sale", "till-1")
    system.emit("upload", "till-1", destination="paste.example.test")
    store = AgentStore.in_memory()
    clock = SimpleNamespace(now=T0)

    def make():
        async def start():
            return True
        return watch_loop.Watch(connector=KioskConnector(system), stages=stages, start_analysis=start,
                                clock=lambda: clock.now, store=store)
    watch = make()
    import asyncio
    asyncio.run(watch.tick())
    snapshot = watch.graph.snapshot()
    assert {edge["fields"]["destination"] for edge in edges(snapshot)} == {FEED, "paste.example.test"}
    assert store.load_graph(system.run_id)["digest"] == snapshot["digest"]
    system.emit("sale", "till-1")
    clock.now += timedelta(seconds=31)
    restarted = make()
    asyncio.run(restarted.tick())
    sale = next(edge for edge in edges(restarted.graph.snapshot()) if edge["fields"]["destination"] == FEED)
    assert sale["count"] == 2, "the restarted watch continued the stored graph"
