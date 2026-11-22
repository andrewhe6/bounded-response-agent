"""The portal's flow graph, and a Mapper reply that names it."""

from __future__ import annotations
from portal_fixture import start_portal
from portal_fixture import tick as portal_tick
from product import flowgraph


def portal_graph(tmp_path, monkeypatch, attack="rogue-upload"):
    env = start_portal(tmp_path, monkeypatch)
    env.portal.routine()
    portal_tick(env, 2)
    if attack:
        env.portal.attack(attack)
    scan = env.connector.scanner().scan(env.connector.client)
    graph = flowgraph.build("contract/portal", scan["run_id"],
                            env.connector.flow_evidence(scan["events"], scan["metrics"]))
    return env, graph


def flow_ids(graph, **match):
    return [edge["id"] for edge in graph["edges"] if edge["kind"] == "flow"
            and all(edge["fields"].get(key) == value for key, value in match.items())]


def naming(graph, **changes):
    sync = flow_ids(graph, process="partner-sync")
    reads = flow_ids(graph, process="read")
    worker = next(node["id"] for node in graph["nodes"] if node["name"] == "sync-worker")
    data = {"functions": [
        {"function": "partner-sync", "label": "Partner sync", "criticality": "business", "nodes": [worker],
         "flows": sync, "reason": "The sync worker uploads the shared folder to the partner."},
        {"function": "document-reading", "label": "Document reading", "criticality": "mission", "nodes": [],
         "flows": reads, "reason": "Staff read documents through portal-api."}],
        "routine_flows": sync + reads,
        "unsure": [{"ids": flow_ids(graph, process="share-helper")[:1],
                    "note": "share-helper's uploads match no known function."}],
        "summary": "Reads and the partner sync are the portal's routine work."}
    data.update(changes)
    return data
