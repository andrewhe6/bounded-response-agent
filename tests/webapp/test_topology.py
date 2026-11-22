"""The warehouse map as the connector draws it (N9): each control as an overlay, the flagged hosts and
paths, and the preview of approving a proposal. The dashboard draws whatever this returns."""

from __future__ import annotations

import pytest

from fake_connector import KioskConnector
from integrations.warehouse import topology
from integrations.warehouse.connector import WarehouseConnector

OPEN = {"destination": {"name": "archive.example.test", "blocked": False},
        "flow": {"id": "workstation-07/warehouse-helper>archive.example.test", "restricted": False},
        "account": {"id": "svc-warehouse-helper", "enabled": True},
        "workstation": {"id": "workstation-07", "connected": True},
        "order_intake": {"active": "workstation-07"}}


def view(controls=None, *, down=None, flagged=(), proposal=None, effect=None, components=None):
    scan = {"controls": {**OPEN, **(controls or {})}, "service_down_event": down}
    return topology.map_view(scan=scan, components=components, flagged=list(flagged), proposal=proposal,
                             effect=effect, orders_per_minute=40)


def test_the_topology_is_the_labs_parts_and_paths():
    drawn = WarehouseConnector().topology()
    assert drawn["title"] == "Warehouse map" and drawn["view_box"] == "0 0 960 400"
    assert set(drawn["nodes"]) == set(topology.NODES) and drawn["nodes"]["drop.example.test"]["external"] is True
    edges = {edge["id"]: edge for edge in drawn["edges"]}
    assert all(edge["from"] in drawn["nodes"] and edge["to"] in drawn["nodes"] for edge in drawn["edges"])
    assert edges["uploads"] == {"id": "uploads", "from": "workstation-07", "to": "gateway", "label": "uploads",
                                "sides": "rl"}
    assert [item["key"] for item in drawn["legend"]] == ["flow", "flagged", "limited", "stopped", "preview"]


def test_each_control_shows_as_an_overlay():
    calm = view()["now"]
    assert calm["edges"]["lane-a"]["classes"] == ["active"] and calm["edges"]["lane-a-backup"]["classes"] == ["idle"]
    assert calm["summary"] == "No control is in effect. Lane A orders come from workstation 07. 40 orders per minute."
    blocked = view({"destination": {"name": "archive.example.test", "blocked": True}})["now"]
    assert blocked["edges"]["to-archive"] == {"classes": ["stopped"], "label": "blocked"}
    restricted = view({"flow": {**OPEN["flow"], "restricted": True}})["now"]
    assert restricted["edges"]["uploads"] == {"classes": ["limited"], "label": "helper's archive flow restricted"}
    disabled = view({"account": {"id": "svc-warehouse-helper", "enabled": False}})["now"]
    assert disabled["nodes"]["workstation-08"]["badges"] == ["label sync account disabled"]
    isolated = view({"workstation": {"id": "workstation-07", "connected": False},
                     "order_intake": {"active": "backup-station-01"}})["now"]
    assert "isolated" in isolated["nodes"]["workstation-07"]["classes"]
    assert isolated["edges"]["lane-a"]["classes"] == ["idle"] and isolated["edges"]["lane-a-backup"]["classes"] == ["active"]
    assert isolated["edges"]["uploads"] == {"classes": ["stopped"], "label": "isolated"}
    assert "workstation 07 is isolated. Lane A orders come from the backup station." in isolated["summary"]
    down = view(down="evt-000009")["now"]
    assert down["nodes"]["order-service"]["classes"] == ["down"] and "The order service is down." in down["summary"]


def test_flagged_hosts_and_paths_come_from_the_flags_and_the_proposal_flows():
    drawn = view(flagged=[{"event_id": "evt-000004", "rule": "R1", "host": "workstation-07", "destination": None},
                          {"event_id": None, "anomaly_id": "ANOM-1", "rule": "A4", "host": "workstation-07",
                           "destination": "archive.example.test"}],
                 proposal={"observed_comparison": {"suspicious_flows": [
                     {"host": "workstation-07", "process": "warehouse-helper", "destination": "drop.example.test"}]}})["now"]
    assert "flagged" in drawn["nodes"]["workstation-07"]["classes"]
    assert "flagged" in drawn["nodes"]["drop.example.test"]["classes"]
    assert "flagged" in drawn["edges"]["to-drop"]["classes"] and "flagged" in drawn["edges"]["uploads"]["classes"]
    assert "flagged" in drawn["edges"]["to-archive"]["classes"]  # the anomaly's flow
    assert drawn["summary"].startswith("Flagged: Workstation 07, archive.example.test, drop.example.test.")


def test_the_preview_marks_only_what_approving_would_change():
    after = {**OPEN, "destination": {"name": "archive.example.test", "blocked": True}}
    drawn = view(effect={"action": "block_one_destination", "controls_after": after})
    assert drawn["caption"] == "If you approve: Block archive.example.test"
    assert drawn["after"]["edges"]["to-archive"] == {"classes": ["stopped", "preview"], "label": "blocked"}
    assert "preview" not in drawn["after"]["edges"]["lane-a"]["classes"]
    assert drawn["after"]["summary"].startswith("Preview of approving Block archive.example.test.")
    assert view()["after"] is None and view()["caption"] is None


def test_the_counts_come_from_the_business_traffic():
    drawn = view(components={"workstation-07": {"orders": 12, "reconciliations": 4, "stopped": 2},
                             "gateway": {"forwarded": 9, "denied": 0}})["now"]
    assert drawn["nodes"]["workstation-07"]["counts"] == ["12 orders", "4 reconciles · 2 refused"]
    assert drawn["nodes"]["gateway"]["counts"] == ["9 forwarded", "0 denied"]
    assert drawn["nodes"]["inventory"]["counts"] == []


@pytest.mark.parametrize("connector", [WarehouseConnector(), KioskConnector()], ids=["warehouse", "kiosk"])
def test_every_connector_draws_a_consistent_map(connector):
    drawn = connector.topology()
    state = connector.map_view(scan=None, components=None, flagged=[], proposal=None, effect=None,
                               business_per_minute=None)
    assert {"title", "view_box", "node_size", "nodes", "edges", "legend"} <= set(drawn)
    assert set(state) == {"now", "after", "caption"} and state["after"] is None
    assert set(state["now"]["nodes"]) <= set(drawn["nodes"])
    assert set(state["now"]["edges"]) <= {edge["id"] for edge in drawn["edges"]}
    assert type(state["now"]["summary"]) is str and state["now"]["summary"]
