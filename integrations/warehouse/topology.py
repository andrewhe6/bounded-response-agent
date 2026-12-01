"""The warehouse lab as the dashboard draws it (N9): its services, the paths between them, live
counts from its business traffic, and what each control and flag does to them.

The dashboard draws whatever the connector gives it (`topology` once, `map_view` with every
overview), so this is the one place that knows the lab's layout and what its controls look like.
A preview of approving a proposal uses the same function on the controls the simulation predicts,
and marks what would change. Nothing here reads the lab or changes anything.
"""

from __future__ import annotations

import json
from typing import Any, Mapping

from integrations.warehouse import actions

DESTINATION, DROP = actions.DESTINATION, "drop.example.test"
WORKSTATION, BACKUP = "workstation-07", "backup-station-01"

# Three rows: order intake on top, workstation-07's paths in the middle, reporting below. No two
# paths cross. Coordinates are in the view box; every node is NODE_SIZE.
VIEW_BOX = "0 0 960 400"
NODE_SIZE = (152, 66)
NODES: dict[str, dict[str, Any]] = {
    "workstation-08": {"label": "Workstation 08", "x": 20, "y": 20},
    "order-service": {"label": "Order service", "x": 280, "y": 20},
    BACKUP: {"label": "Backup station", "x": 540, "y": 20},
    "inventory": {"label": "Inventory", "x": 20, "y": 165},
    WORKSTATION: {"label": "Workstation 07", "x": 280, "y": 165},
    "gateway": {"label": "Gateway", "x": 540, "y": 165},
    DESTINATION: {"label": DESTINATION, "x": 790, "y": 100, "external": True},
    DROP: {"label": DROP, "x": 790, "y": 235, "external": True},
    "reporting": {"label": "Reporting", "x": 280, "y": 310},
}
# (id, from, to, label, the side each end leaves from: l(eft), r(ight), t(op), b(ottom))
EDGES = (
    ("lane-b", "workstation-08", "order-service", "lane B", "rl"),
    ("lane-a-backup", BACKUP, "order-service", "lane A (backup)", "lr"),
    ("lane-a", WORKSTATION, "order-service", "lane A", "tb"),
    ("stock-reads", WORKSTATION, "inventory", "stock reads", "lr"),
    ("uploads", WORKSTATION, "gateway", "uploads", "rl"),
    ("to-archive", "gateway", DESTINATION, "", "rl"),
    ("to-drop", "gateway", DROP, "", "rl"),
    ("report-reads", "reporting", "inventory", "report reads", "lb"),
    ("report-uploads", "reporting", "gateway", "report uploads", "rb"),
)
LEGEND = (("flow", "Normal traffic"), ("flagged", "Flagged"), ("limited", "Restricted"), ("stopped", "Stopped"),
          ("preview", "Changes if you approve"))


def topology() -> dict[str, Any]:
    """The map's fixed parts, for the dashboard to draw."""
    return {"title": "Warehouse map", "view_box": VIEW_BOX, "node_size": list(NODE_SIZE),
            "nodes": {name: {"label": node["label"], "x": node["x"], "y": node["y"],
                             "external": bool(node.get("external"))} for name, node in NODES.items()},
            "edges": [{"id": edge, "from": start, "to": end, "label": label, "sides": sides}
                      for edge, start, end, label, sides in EDGES],
            "legend": [{"key": key, "label": label} for key, label in LEGEND]}


def counts(name: str, components: Mapping[str, Any] | None) -> list[str]:
    """A node's counters from the lab's business traffic (GET /components), at most two short lines."""
    c = (components or {}).get(name)
    if not isinstance(c, Mapping):
        return []
    if name == WORKSTATION:
        return [f"{c.get('orders')} orders", f"{c.get('reconciliations')} reconciles"
                + (f" · {c['stopped']} refused" if c.get("stopped") else "")]
    if name == BACKUP:
        return [f"{c.get('orders')} orders"]
    if name == "workstation-08":
        return [f"{c.get('orders')} orders", f"{c.get('label_syncs')} label syncs"
                + (f" · {c['label_syncs_denied']} denied" if c.get("label_syncs_denied") else "")]
    if name == "order-service":
        return [f"{c.get('accepted')} accepted", f"{c.get('failed')} failed"]
    if name == "inventory":
        return [f"{c.get('reservations')} reserved", f"{c.get('reads')} reads"]
    if name == "reporting":
        return [f"{c.get('reports')} reports", f"{c.get('uploads')} sent"
                + (f" · {c['uploads_denied']} denied" if c.get("uploads_denied") else "")]
    if name == "gateway":
        return [f"{c.get('forwarded')} forwarded", f"{c.get('denied')} denied"]
    return [f"{c.get('received')} received"]


def flagged_sets(flagged: list[Mapping[str, Any]], proposal: Mapping[str, Any] | None) -> tuple[set[str], set[str]]:
    """The hosts, destinations and paths that the flagged rows and the proposal's suspicious flows touch."""
    hosts: set[str] = set()
    edges: set[str] = set()
    flows = [*flagged, *(((proposal or {}).get("observed_comparison") or {}).get("suspicious_flows") or [])]
    for flow in flows:
        if not isinstance(flow, Mapping):
            continue
        host, destination = flow.get("host"), flow.get("destination")
        if host in NODES:
            hosts.add(host)
        if destination in NODES:
            hosts.add(destination)
            if host == WORKSTATION:
                edges.add("uploads")
            edges.add("to-drop" if destination == DROP else "to-archive" if destination == DESTINATION else "")
        elif host == WORKSTATION and flow.get("rule") == "R3":
            edges.add("stock-reads")
    edges.discard("")
    return hosts, edges


def layout(controls: Mapping[str, Any] | None, *, components: Any = None, flagged: list | None = None,
           proposal: Mapping[str, Any] | None = None, service_down: bool = False) -> dict[str, Any]:
    """Every node's counts, classes and badges and every path's classes and label, under these controls."""
    c = controls or {}
    blocked = bool((c.get("destination") or {}).get("blocked"))
    restricted = bool((c.get("flow") or {}).get("restricted"))
    disabled = (c.get("account") or {}).get("enabled") is False
    isolated = (c.get("workstation") or {}).get("connected") is False
    on_backup = (c.get("order_intake") or {}).get("active") == BACKUP
    hosts, flagged_edges = flagged_sets(flagged or [], proposal)
    nodes = {name: {"counts": counts(name, components), "classes": [], "badges": []} for name in NODES}
    for name, node in NODES.items():
        if node.get("external"):
            nodes[name]["classes"].append("external")
        if name in hosts:
            nodes[name]["classes"].append("flagged")
    if isolated:
        nodes[WORKSTATION]["classes"].append("isolated")
        nodes[WORKSTATION]["badges"].append("isolated")
    if disabled:
        nodes[WORKSTATION]["badges"].append("helper account disabled")
        nodes["workstation-08"]["badges"].append("label sync account disabled")
    if on_backup:
        nodes[BACKUP]["badges"].append("lane A intake here")
    if service_down:
        nodes["order-service"]["classes"].append("down")
        nodes["order-service"]["badges"].append("unavailable")
    edges: dict[str, dict[str, Any]] = {edge: {"classes": [], "label": label}
                                        for edge, _start, _end, label, _sides in EDGES}
    edges["lane-a"]["classes"].append("idle" if on_backup else "stopped" if isolated else "active")
    if isolated and not on_backup:
        edges["lane-a"]["label"] = "lane A stopped"
    edges["lane-a-backup"]["classes"].append("active" if on_backup else "idle")
    edges["lane-b"]["classes"].append("active")
    if isolated:
        for edge in ("stock-reads", "uploads"):
            edges[edge]["classes"].append("stopped")
            edges[edge]["label"] = "isolated"
    elif restricted:
        edges["uploads"]["classes"].append("limited")
        edges["uploads"]["label"] = "helper's archive flow restricted"
    if blocked:
        edges["to-archive"]["classes"].append("stopped")
        edges["to-archive"]["label"] = "blocked"
    for edge in flagged_edges:
        edges[edge]["classes"].append("flagged")
    return {"nodes": nodes, "edges": edges,
            "state": {"blocked": blocked, "restricted": restricted, "disabled": disabled, "isolated": isolated,
                      "on_backup": on_backup, "down": service_down}}


def rate(value: float) -> str:
    return f"{value:.0f}" if value == int(value) else f"{value:.1f}"


def summarize(model: Mapping[str, Any], orders_per_minute: Any) -> str:
    st = model["state"]
    parts = []
    flagged = [NODES[name]["label"] for name, node in model["nodes"].items() if "flagged" in node["classes"]]
    if flagged:
        parts.append(f"Flagged: {', '.join(flagged)}.")
    if st["down"]:
        parts.append("The order service is down.")
    controls = [text for on, text in ((st["restricted"], "the helper's archive flow is restricted"),
                                      (st["blocked"], f"{DESTINATION} is blocked"),
                                      (st["disabled"], "svc-warehouse-helper is disabled"),
                                      (st["isolated"], "workstation 07 is isolated")) if on]
    parts.append(f"In effect: {'; '.join(controls)}." if controls else "No control is in effect.")
    parts.append(f"Lane A orders come from {'the backup station' if st['on_backup'] else 'workstation 07'}.")
    if isinstance(orders_per_minute, (int, float)) and not isinstance(orders_per_minute, bool):
        parts.append(f"{rate(orders_per_minute)} orders per minute.")
    return " ".join(parts)


def _same(a: Any, b: Any) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def map_view(*, scan: Mapping[str, Any] | None, components: Any, flagged: list, proposal: Mapping[str, Any] | None,
             effect: Mapping[str, Any] | None, orders_per_minute: Any) -> dict[str, Any]:
    """The map now and, when a proposal waits, after approving it: {"now", "after", "caption"}."""
    scan = scan or {}
    down = bool(scan.get("service_down_event"))
    now = layout(scan.get("controls"), components=components, flagged=flagged, proposal=proposal, service_down=down)
    view: dict[str, Any] = {"now": {"nodes": now["nodes"], "edges": now["edges"],
                                    "summary": summarize(now, orders_per_minute)},
            "after": None, "caption": None}
    if not effect or not isinstance(effect.get("controls_after"), Mapping):
        return view
    after = layout(effect["controls_after"], components=components, flagged=flagged, proposal=proposal,
                   service_down=down)
    for name, node in after["nodes"].items():
        if not _same(node["badges"], now["nodes"][name]["badges"]) or not _same(node["classes"],
                                                                                 now["nodes"][name]["classes"]):
            node["classes"].append("preview")
    for name, edge in after["edges"].items():
        if not _same(edge, now["edges"][name]):
            edge["classes"].append("preview")
    label = actions.label(effect.get("action"))
    label = label[:1].upper() + label[1:]
    view["after"] = {"nodes": after["nodes"], "edges": after["edges"],
                     "summary": f"Preview of approving {label}. {summarize(after, orders_per_minute)}"}
    view["caption"] = f"If you approve: {label}"
    return view
