"""S6: when the Mapper agent runs, and the drift the System tab shows (decision D28).

The overview carries the run's flow graph (kept by the watch from its scans), the pinned map and the
drift between them. The Mapper agent runs only when the operator asks (`POST /api/map/start`), never on a
scan; its draft lands beside the system's other drafts in the private folder, its
calls are recorded in the model ledger, and the audit says so. Q2's attach command hasn't merged, so
mapping on attach waits for it.
"""

from __future__ import annotations

import json

from fakes import FakeModel, final, settings
from portal_fixture import tick as portal_tick
from product import flowgraph, mapper
from product.investigation import RunBudget
from dashboard import tick
from portal_dashboard import ROWS
from portal_dashboard import p  # noqa: F401 - a fixture
from webapp import deps


def naming_for(graph):
    flows = [edge for edge in graph["edges"] if edge["kind"] == "flow" and not edge["suspicious"]]
    sync = [edge["id"] for edge in flows if edge["fields"].get("process") == "partner-sync"]
    reads = [edge["id"] for edge in flows if edge["fields"].get("process") == "read"]
    return {"functions": [
        {"function": "partner-sync", "label": "Partner sync", "criticality": "business", "nodes": [], "flows": sync,
         "reason": "The sync worker uploads the shared folder to the partner."},
        {"function": "document-reading", "label": "Document reading", "criticality": "mission", "nodes": [],
         "flows": reads, "reason": "Staff read documents."}],
        "routine_flows": sync + reads, "unsure": [], "summary": "Reads and the partner sync."}


def fake_mapper(calls):
    async def run(client, progress=None, budget=None):
        calls.append("mapper")
        graph = mapper.maps.get(client.map_id)["graph"]
        return await mapper.MapperRunner(FakeModel(final(naming_for(graph))), client, settings(), progress,
                                         budget or RunBudget(mapper.MAPPER_CALLS, mapper.MAPPER_TOKENS)).run()
    return run


def test_the_overview_shows_the_runs_graph_the_pinned_map_and_the_drift(p):
    portal_tick(p.env, 3)
    p.portal.routine()
    tick(p.browser, p.app)
    view = p.browser.get("/api/overview").json()["flowmap"]
    assert view["graph"]["flows"] > 0 and view["graph"]["run_id"] == p.portal.contract.run_id
    assert view["pinned"]["status"] == "pinned" and "Partner sync" in view["pinned"]["functions"]
    assert view["drift"]["pinned"] is True and type(view["drift"]["offer"]) is bool
    assert view["mapper"]["status"] == "idle" and view["mapper"]["running"] is False


def test_the_mapper_runs_on_demand_never_on_a_scan_and_drafts_beside_the_other_drafts(p, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(deps, "run_live_mapper", fake_mapper(calls))
    monkeypatch.setenv("BRA_CONFIG_DIR", str(tmp_path / "conf"))
    portal_tick(p.env, 3)
    p.portal.routine()
    for _ in range(3):
        tick(p.browser, p.app)
    assert calls == [], "the Mapper agent never runs on a scan"
    assert p.browser.post("/api/map/start", json={"map": "yes"}).status_code == 400
    response = p.browser.post("/api/map/start", json={"map": True})
    assert response.status_code == 202
    p.browser.portal.call(lambda: p.app.state.mapper_task)
    view = p.browser.get("/api/map").json()
    assert calls == ["mapper"] and view["mapper"]["status"] == "completed", view["mapper"]
    assert [item["function"] for item in view["mapper"]["functions"]] == ["partner-sync", "document-reading"]
    assert view["mapper"]["usage"]["calls"] == 1 and view["mapper"]["usage"]["call_limit"] == 4
    draft = json.loads((tmp_path / "conf" / "drafts" / "portal" / "map.json").read_text(encoding="utf-8"))
    assert draft["draft"] is True and draft["system"] == "portal"
    assert (tmp_path / "conf" / "drafts" / "portal" / "MAP-TODO.md").is_file()
    assert draft["differences"]["reference"]["missed"] == ["scheduled-reports", "staff-uploads"]
    assert p.app.state.watch.ledger.used(p.app.state.watch.clock()) >= 1, "the model ledger keeps the Mapper agent's call"
    assert "map_drafted" in p.browser.get("/api/audit").text
    assert p.browser.post("/api/map/start", json={"map": True}).status_code == 202  # again, on demand
    p.browser.portal.call(lambda: p.app.state.mapper_task)


def test_a_map_route_needs_the_token(p):
    assert p.browser.get("/api/map", headers={"X-Dashboard-Token": "wrong"}).status_code == 403
    assert p.browser.post("/api/map/start", json={"map": True}, headers={"X-Dashboard-Token": "wrong"}).status_code \
        == 403


def test_drift_names_what_the_pinned_map_lacks(p, monkeypatch):
    portal_tick(p.env, 3)
    p.portal.routine()
    tick(p.browser, p.app)
    graph = p.app.state.watch.graph.snapshot()
    flows = [edge for edge in graph["edges"] if edge["kind"] == "flow" and not edge["suspicious"]]
    pinned = {"reviewed_on": "2026-11-20", "keys": graph["fields"], "functions": [],
              "flows": [{"id": edge["id"], "fields": edge["fields"]} for edge in flows]}
    monkeypatch.setattr(p.env.connector, "pinned_map", lambda: {"status": "pinned", "map": pinned, "digest": "t",
                                                                 "detail": "pinned by the test"})
    covered = p.browser.get("/api/overview").json()["flowmap"]
    assert covered["drift"] == {"pinned": True, "flows": 0, "nodes": 0, "flow_labels": [], "node_names": [],
                                "offer": False}
    assert covered["pinned"]["reviewed_on"] == "2026-11-20"
    p.portal.attack(ROWS["PRT-05"]["step"])  # key-reporting reads every folder: suspicious, not drift
    portal_tick(p.env, 2)
    tick(p.browser, p.app)
    after = p.browser.get("/api/overview").json()["flowmap"]["drift"]
    suspicious = {edge["label"] for edge in p.app.state.watch.graph.snapshot()["edges"]
                  if edge["kind"] == "flow" and edge["suspicious"]}
    assert suspicious and not suspicious & set(after["flow_labels"])
    assert flowgraph.summary(None) is None
