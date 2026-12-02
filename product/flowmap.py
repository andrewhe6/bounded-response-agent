"""A system's map (S3, decision D28): the Mapper agent's draft, and the reviewed map a person pins.

The Mapper agent names a flow graph (product/mapper.py); code turns that into a *draft* beside the
system's other drafts in the private folder (`drafts/<system>/map.json`, with
`MAP-TODO.md`): the business functions with the flows and services each depends on, which flows
are routine, the entity groupings (which nodes serve which function), the map the dashboard can
draw, the functions as mission-dependency records (`DEP`), what the Mapper agent wasn't sure of, a TODO
list, and the differences from the pinned map and from the reviewed reference. Flows the graph
counted as suspicious are left out of a draft, with a note: a map describes the system's own work.

A draft never counts. A person reviews it, removes its draft-only parts, dates it and pins it like
any reference change: `manifests/<system>/map.json` beside the manifest, its digest in
`manifests/lock.json` (Q4's local lock, once merged, is the other way). `validate_map` checks a
reviewed map strictly: an unknown key (a draft's), a flow whose ID isn't the digest of its keys, a
function citing a flow the map lacks, or a scenario word is refused. Nothing here reads the
system, calls a model or changes anything; a map grants nothing.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from product.flowgraph import EDGE_ID, KEY, MAX_NAME, flow_id, may_match, node_id

MAP_VERSION = 1
MAP_KEYS = {"map_version", "system", "reviewed_on", "drafted_from", "keys", "flows", "functions", "groups",
            "topology"}
DRAFT_KEYS = {"draft", "drafted_at", "dependencies", "unsure", "summary", "left_out", "todo", "differences"}
SYSTEM = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
FUNCTION = re.compile(r"^[a-z][a-z0-9-]{0,39}$")
CRITICALITY = ("mission", "business", "supporting")
SCENARIO_WORDS = re.compile(r"\b(scenarios?|attacks?|answer[_ ]key|expected[_ ]answers?)\b", re.IGNORECASE)
MAX_MAP_FLOWS, MAX_MAP_FUNCTIONS, MAX_GROUPS = 320, 16, 160
NODE_SIZE, COLUMN, ROW = (150, 60), 240, 90
MAX_DRAWN_NODES, MAX_DRAWN_EDGES = 24, 32


def _text(value: Any, limit: int) -> bool:
    return type(value) is str and 1 <= len(value) <= limit and not re.search(r"[\x00-\x1f\x7f]", value)


def _topology(value: Any) -> None:
    """The map the dashboard draws, as a manifest's `map`: at most 24 nodes and 32 edges."""
    if type(value) is not dict or set(value) != {"title", "view_box", "node_size", "nodes", "edges", "legend"}:
        raise ValueError("A map's topology has title, view_box, node_size, nodes, edges and legend.")
    nodes = value["nodes"]
    if type(nodes) is not dict or not 1 <= len(nodes) <= MAX_DRAWN_NODES or any(
            type(node) is not dict or set(node) != {"label", "x", "y", "external"} or type(node["external"]) is not bool
            or not _text(node["label"], 60)
            or any(type(node[key]) is not int or not 0 <= node[key] <= 2000 for key in ("x", "y"))
            for node in nodes.values()):
        raise ValueError("A drawn node has a label, integer x and y, and external.")
    edges = value["edges"]
    if type(edges) is not list or len(edges) > MAX_DRAWN_EDGES or any(
            type(edge) is not dict or set(edge) != {"id", "from", "to", "label", "sides"}
            or edge["from"] not in nodes or edge["to"] not in nodes
            or not re.fullmatch(r"[lrtb]{2}", str(edge["sides"])) for edge in edges):
        raise ValueError("A drawn edge joins two drawn nodes.")


def validate_map(data: Any) -> dict[str, Any]:
    """A reviewed map, strictly checked; ValueError says what is wrong. A draft isn't one."""
    if type(data) is not dict:
        raise ValueError("A map is a JSON object.")
    if set(data) & DRAFT_KEYS:
        raise ValueError("This is a draft: review it, remove its draft-only parts (" + ", ".join(
            sorted(set(data) & DRAFT_KEYS)) + ") and date it before it is pinned.")
    if set(data) != MAP_KEYS:
        raise ValueError("A map has " + ", ".join(sorted(MAP_KEYS)) + ".")
    if data["map_version"] != MAP_VERSION or type(data["system"]) is not str or not SYSTEM.fullmatch(data["system"]):
        raise ValueError("A map has map_version 1 and its system's name.")
    try:
        date.fromisoformat(data["reviewed_on"])
    except (TypeError, ValueError):
        raise ValueError("A map's reviewed_on is the date a person reviewed it (YYYY-MM-DD).") from None
    source = data["drafted_from"]
    if type(source) is not dict or set(source) != {"run_id", "graph_digest", "model"} or not all(
            value is None or _text(value, 128) for value in source.values()):
        raise ValueError("A map's drafted_from has run_id, graph_digest and model (or null).")
    keys = data["keys"]
    if (type(keys) is not list or not 2 <= len(keys) <= 6 or len(set(keys)) != len(keys)
            or not all(type(key) is str and KEY.fullmatch(key) for key in keys)):
        raise ValueError("A map's keys are its system's 2 to 6 entity keys.")
    functions = data["functions"]
    if type(functions) is not list or len(functions) > MAX_MAP_FUNCTIONS:
        raise ValueError(f"A map has at most {MAX_MAP_FUNCTIONS} functions.")
    names = set()
    for item in functions:
        if (type(item) is not dict or set(item) != {"function", "label", "criticality", "flows", "services",
                                                     "description"}
                or type(item["function"]) is not str or not FUNCTION.fullmatch(item["function"])
                or item["function"] in names or item["criticality"] not in CRITICALITY
                or not _text(item["label"], 60) or not _text(item["description"], 400)
                or type(item["services"]) is not list or len(item["services"]) > 16
                or not all(_text(name, MAX_NAME) for name in item["services"])
                or type(item["flows"]) is not list or len(item["flows"]) > 60
                or not all(type(flow) is str and EDGE_ID.fullmatch(flow) for flow in item["flows"])):
            raise ValueError("A map function has a unique function name, a label, a criticality (mission, business "
                             "or supporting), its flows' IDs, the services it needs and a description.")
        names.add(item["function"])
    flows = data["flows"]
    if type(flows) is not list or len(flows) > MAX_MAP_FLOWS:
        raise ValueError(f"A map has at most {MAX_MAP_FLOWS} flows.")
    ids = set()
    for item in flows:
        if (type(item) is not dict or set(item) != {"id", "fields", "routine", "functions"}
                or type(item["fields"]) is not dict or set(item["fields"]) != set(keys)
                or not all(value is None or _text(value, MAX_NAME) for value in item["fields"].values())
                or type(item["routine"]) is not bool or type(item["functions"]) is not list
                or not set(item["functions"]) <= names):
            raise ValueError("A map flow has its ID, a value (or null) for each key, routine, and the functions it "
                             "serves.")
        if item["id"] != flow_id({key: item["fields"][key] for key in keys}) or item["id"] in ids:
            raise ValueError(f"Map flow {str(item['id'])[:16]} isn't the digest of its keys' values.")
        ids.add(item["id"])
    for item in functions:
        if not set(item["flows"]) <= ids:
            raise ValueError(f"Function {item['function']} names a flow the map doesn't have.")
    groups = data["groups"]
    if type(groups) is not list or len(groups) > MAX_GROUPS or any(
            type(item) is not dict or set(item) != {"node", "kind", "name", "functions"}
            or type(item["kind"]) is not str or not KEY.fullmatch(item["kind"]) or not _text(item["name"], MAX_NAME)
            or item["node"] != node_id(item["kind"], item["name"]) or type(item["functions"]) is not list
            or not set(item["functions"]) <= names for item in groups):
        raise ValueError("A map group names a node (by its kind and name) and the functions it serves.")
    _topology(data["topology"])
    if SCENARIO_WORDS.search(json.dumps(data, ensure_ascii=False)):
        raise ValueError("A map names no scenario, attack or expected answer.")
    return data


# ----- caution before review (S4) -----

UNREVIEWED = "May interrupt an unreviewed flow"
MAX_NAMED = 6


def covered_flows(reviewed: Mapping[str, Any] | None) -> set[str]:
    """The flows a pinned map reviewed: whatever it says of them, a person looked."""
    return {item["id"] for item in (reviewed or {}).get("flows", [])}


def covers(reviewed: Mapping[str, Any] | None, edge: Mapping[str, Any]) -> bool:
    """Whether a pinned map reviewed this graph flow: the same flow, or one that agrees with every
    key the observed flow knows (a counter may not name an account the reviewer filled in)."""
    if not reviewed:
        return False
    if edge["id"] in covered_flows(reviewed):
        return True
    known = {key: value for key, value in edge["fields"].items() if value is not None}
    return any(all((item.get("fields") or {}).get(key) == value for key, value in known.items())
               for item in reviewed.get("flows", []))


def review(comparison: Mapping[str, Any], graph: Mapping[str, Any] | None,
           reviewed: Mapping[str, Any] | None = None, run: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Caution before review (S4): for each option of a comparison, the flows it may cut
    besides the suspicious activity it targets that neither the reviewed baseline approves nor a
    pinned map covers ("May interrupt an unreviewed flow"). Bounded autonomy refuses such an option
    (product/autonomy.py); a person may still approve it. The review sits beside the comparison
    (Response's prompt and proposal carry both) and changes nothing in it, so the connector's own
    recomputation of the comparison still matches. Only caution comes from it. Without a graph it
    says so, and the gate fails closed. `graph` holds the capture's flows; `run`, the watch's own graph of
    the same run, adds those seen before the capture's first event (Z5d)."""
    if graph is None:
        return {"status": "unavailable", "graph_digest": None, "pinned_map": None, "options": {}, "unreviewed": None,
                "limitation": "The flow graph is unavailable, so the flows each option would cut are unknown."}
    covered = covered_flows(reviewed)
    by_id = {edge["id"]: edge for edge in graph["edges"] if edge["kind"] == "flow"}
    earlier = run is not None and run.get("run_id") == graph.get("run_id")
    for edge in run["edges"] if run is not None and earlier else ():
        if edge["kind"] == "flow":
            by_id.setdefault(edge["id"], edge)  # what the capture says of a flow it holds stands
    flows = list(by_id.values())
    options: dict[str, Any] = {}
    unreviewed_total: set[str] = set()
    for candidate in comparison.get("candidates") or []:
        action = candidate.get("action")
        scope = graph.get("scopes", {}).get(action, [])
        cut = [edge for edge in flows if any(may_match(match, edge["fields"]) for match in scope)]
        mine = [edge for edge in cut if not edge["suspicious"] and not edge["approved"] and not covers(reviewed, edge)]
        options[action] = {"flows": [edge["label"] for edge in mine][:MAX_NAMED],
                           "ids": [edge["id"] for edge in mine][:MAX_NAMED * 4],
                           "note": (f"{UNREVIEWED}: " + "; ".join(edge["label"] for edge in mine[:3])
                                    + (f" and {len(mine) - 3} more" if len(mine) > 3 else "") + ".") if mine else None}
        unreviewed_total.update(edge["id"] for edge in mine)
    return {"status": "ok", "graph_digest": graph.get("digest"), "flows": len(flows), "whole_run": earlier,
            "pinned_map": {"reviewed_on": reviewed["reviewed_on"], "flows": len(covered)} if reviewed else None,
            "options": options, "unreviewed": len(unreviewed_total),
            "limitation": "Flows from the system's events and counters; an option's cut is predicted from its "
                          "reviewed scope, and a flow neither the baseline nor a pinned map covers only adds caution."}


# ----- drift (S6) -----

def drift(graph: Mapping[str, Any] | None, reviewed: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """What the run's graph shows that the pinned map lacks: its flows (the suspicious ones are the
    watch's to flag, not drift) and the nodes they reach. None without a graph; without a pinned map,
    every such flow is new. Model-free: the Mapper agent never runs on a scan, it is only offered again."""
    if not graph:
        return None
    flows = [edge for edge in graph["edges"] if edge["kind"] == "flow" and not edge["suspicious"]]
    keys = list((reviewed or {}).get("keys") or graph["fields"])
    known_nodes = {node_id(key, (item.get("fields") or {})[key]) for item in (reviewed or {}).get("flows", [])
                   for key in keys if (item.get("fields") or {}).get(key) is not None}
    new_flows = [edge for edge in flows if not covers(reviewed, edge)]
    used = {node for edge in flows for node in (edge["from"], edge["to"], *edge.get("via", ())) if node}
    new_nodes = [node for node in graph["nodes"] if node["id"] in used and node["id"] not in known_nodes]
    return {"pinned": bool(reviewed), "flows": len(new_flows), "nodes": len(new_nodes),
            "flow_labels": [edge["label"] for edge in new_flows][:8],
            "node_names": [f"{node['kind']} {node['name']}" for node in new_nodes][:8],
            "offer": bool(new_flows or new_nodes)}


# ----- the draft -----

def layout(graph: Mapping[str, Any], flows: Sequence[Mapping[str, Any]], functions: Sequence[Mapping[str, Any]],
           title: str) -> dict[str, Any]:
    """A drawing of the kept flows: sources in the first column, internal targets in the second,
    external ones in the third, with one path per source and target, labeled with the functions
    it serves (or its flows' other keys). Bounded to 24 nodes and 32 paths, busiest first."""
    source, target = graph["source"], graph["target"]
    external = {node["name"] for node in graph["nodes"] if node.get("external")}
    serves: dict[str, list[str]] = {}
    for item in functions:
        for flow in item["flows"]:
            serves.setdefault(flow, []).append(item["label"])
    counts = {edge["id"]: edge["count"] + sum(edge["metered"].values()) for edge in graph["edges"]
              if edge["kind"] == "flow"}
    pairs: dict[tuple[str, str], dict[str, Any]] = {}
    for flow in sorted(flows, key=lambda item: -counts.get(item["id"], 0)):
        start, end = flow["fields"].get(source), flow["fields"].get(target)
        if start is None or end is None:
            continue
        pair = pairs.setdefault((start, end), {"labels": [], "others": []})
        pair["labels"] += [label for label in serves.get(flow["id"], []) if label not in pair["labels"]]
        other = "/".join(str(value) for key, value in flow["fields"].items() if key not in (source, target) and value)
        if other and other not in pair["others"]:
            pair["others"].append(other)
    columns: dict[str, int] = {}
    for start, end in pairs:
        columns.setdefault(start, 0)
    for start, end in pairs:
        columns.setdefault(end, 2 if end in external else 1)
    names = list(columns)[:MAX_DRAWN_NODES]
    ids = {name: f"n{index}" for index, name in enumerate(names, 1)}
    rows = {0: 0, 1: 0, 2: 0}
    nodes = {}
    for name in names:
        column = columns[name]
        nodes[ids[name]] = {"label": name[:60], "x": 20 + column * COLUMN, "y": 20 + rows[column] * ROW,
                            "external": name in external}
        rows[column] += 1
    edges: list[dict[str, Any]] = []
    for (start, end), pair in pairs.items():
        if start in ids and end in ids and len(edges) < MAX_DRAWN_EDGES:
            words = ", ".join(pair["labels"]) or ", ".join(pair["others"][:2]) or "flow"
            edges.append({"id": f"f{len(edges) + 1}", "from": ids[start], "to": ids[end], "label": words[:40],
                          "sides": "rl" if columns[start] < columns[end] else "lr" if columns[start] > columns[end]
                          else "bt"})
    if not nodes:
        nodes = {"n1": {"label": "no flow yet", "x": 20, "y": 20, "external": False}}
    width = 20 + (max(columns.values(), default=0) + 1) * COLUMN
    height = 20 + max(max(rows.values()), 1) * ROW
    return {"title": title[:60], "view_box": f"0 0 {min(width, 2000)} {min(height, 2000)}",
            "node_size": list(NODE_SIZE), "nodes": nodes, "edges": edges, "legend": [{"key": "flow", "label": "Flows"}]}


def differences(proposed: Mapping[str, Any], pinned: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """What a draft adds to, removes from and changes in the pinned map; None without one."""
    if not pinned:
        return None
    mine = {item["function"]: item for item in proposed["functions"]}
    theirs = {item["function"]: item for item in pinned["functions"]}
    changed = sorted(name for name in set(mine) & set(theirs)
                     if (mine[name]["criticality"], sorted(mine[name]["flows"])) != (
                         theirs[name]["criticality"], sorted(theirs[name]["flows"])))
    flows, pinned_flows = {item["id"] for item in proposed["flows"]}, {item["id"] for item in pinned["flows"]}
    return {"functions_added": sorted(set(mine) - set(theirs)), "functions_removed": sorted(set(theirs) - set(mine)),
            "functions_changed": changed, "flows_added": sorted(flows - pinned_flows),
            "flows_removed": sorted(pinned_flows - flows)}


def against_reference(proposed: Mapping[str, Any], dependencies: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The draft's functions beside the reviewed reference's mission dependencies: which it found,
    missed and added, and where it judged a function's criticality differently."""
    reviewed = {str(item.get("function")): str(item.get("criticality")) for item in dependencies
                if type(item) is dict and item.get("function")}
    drafted = {item["function"]: item["criticality"] for item in proposed["functions"]}
    found = sorted(set(reviewed) & set(drafted))
    return {"found": found, "missed": sorted(set(reviewed) - set(drafted)), "added": sorted(set(drafted) - set(reviewed)),
            "criticality_differs": [name for name in found if reviewed[name] != drafted[name]]}


def draft(graph: Mapping[str, Any], naming: Mapping[str, Any], *, system: str, title: str,
          known_functions: Sequence[str] = (), pinned: Mapping[str, Any] | None = None,
          dependencies: Sequence[Mapping[str, Any]] = (), now: datetime | None = None) -> dict[str, Any]:
    """The Mapper agent's naming of a graph as a draft map, with its TODO list. Never pinned by this."""
    keys, source, target = list(graph["fields"]), graph["source"], graph["target"]
    by_id = {edge["id"]: edge for edge in graph["edges"]}
    nodes = {node["id"]: node for node in graph["nodes"]}
    flows = [edge for edge in graph["edges"] if edge["kind"] == "flow"]
    suspicious = {edge["id"] for edge in flows if edge["suspicious"]}
    kept = [edge for edge in flows if not edge["suspicious"]]
    kept_ids = {edge["id"] for edge in kept}
    routine = set(naming["routine_flows"]) & kept_ids
    functions, left_out, todo = [], [], []
    for item in naming["functions"]:
        mine = [flow for flow in item["flows"] if flow in kept_ids]
        dropped = [flow for flow in item["flows"] if flow in suspicious]
        services = sorted({nodes[node]["name"] for node in item["nodes"] if nodes.get(node, {}).get("service")}
                          | {by_id[flow]["fields"].get(source) for flow in mine
                             if nodes.get(by_id[flow]["from"] or "", {}).get("service")} - {None})
        functions.append({"function": item["function"], "label": item["label"], "criticality": item["criticality"],
                          "flows": mine, "services": services[:16], "description": item["reason"][:400]})
        for flow in dropped:
            left_out.append({"id": flow, "label": by_id[flow]["label"],
                             "reason": f"suspicious when drafted; the Mapper agent put it under {item['function']}"})
    for flow in sorted(suspicious - {item["id"] for item in left_out}):
        left_out.append({"id": flow, "label": by_id[flow]["label"], "reason": "suspicious when drafted"})
    serving: dict[str, list[str]] = {}
    for item in functions:
        for flow in item["flows"]:
            serving.setdefault(flow, []).append(item["function"])
    map_flows = [{"id": edge["id"], "fields": {key: edge["fields"].get(key) for key in keys},
                  "routine": edge["id"] in routine, "functions": serving.get(edge["id"], [])} for edge in kept]
    grouped: dict[str, set[str]] = {}
    for item, named in zip(functions, naming["functions"]):
        members = set(node for node in named["nodes"] if node in nodes)
        for flow in item["flows"]:
            edge = by_id[flow]
            members |= {node for node in (edge["from"], edge["to"], *edge.get("via", ())) if node}
        for node in members:
            grouped.setdefault(node, set()).add(item["function"])
    groups = [{"node": node, "kind": nodes[node]["kind"], "name": nodes[node]["name"],
               "functions": sorted(grouped[node])} for node in sorted(grouped, key=lambda item: (
                   nodes[item]["kind"], nodes[item]["name"]))][:MAX_GROUPS]
    proposed = {"map_version": MAP_VERSION, "system": system, "reviewed_on": None,
                "drafted_from": {"run_id": graph.get("run_id"), "graph_digest": graph.get("digest"),
                                 "model": naming.get("model")},
                "keys": keys, "flows": map_flows[:MAX_MAP_FLOWS], "functions": functions[:MAX_MAP_FUNCTIONS],
                "groups": groups, "topology": layout(graph, map_flows, functions, title)}
    known = set(known_functions)
    for item in functions:
        if item["function"] not in known:
            todo.append(f"New function {item['function']} ({item['label']}): add it to the manifest's functions and "
                        "labels, or fold it into a known one.")
        if not item["flows"]:
            todo.append(f"Function {item['function']} names no flow: add the flows it needs, or remove it.")
    for name in sorted(known - {item["function"] for item in functions}):
        todo.append(f"The Mapper agent named no flow for the known function {name}: add its flows, or say why it has none.")
    todo.append("Check each function's criticality: the Mapper agent judged it from the graph alone.")
    todo.append("List the services each function needs, as the system's health names them (the draft lists only "
                "those the container runtime showed).")
    for edge in kept:
        if edge["id"] not in routine and edge["id"] not in serving:
            todo.append(f"Say what the flow {edge['label']} is for, or leave it out of the map.")
    for item in naming["unsure"]:
        todo.append(f"The Mapper agent wasn't sure: {item['note']} ({', '.join(item['ids'][:4])})")
    if left_out:
        todo.append("Suspicious flows were left out; add one back only if it is the system's own routine work.")
    todo.append("Then remove the draft-only parts (draft, drafted_at, dependencies, unsure, summary, left_out, todo, "
                "differences), set reviewed_on, save it as map.json beside the manifest and pin its digest.")
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    dependency_records = [{"id": "DEP-MAP-" + item["function"].upper(), "function": item["function"],
                           "criticality": item["criticality"],
                           "depends_on": sorted({by_id[flow]["fields"].get(source) or "?" for flow in item["flows"]}
                                                | {by_id[flow]["fields"].get(target) or "?" for flow in item["flows"]}),
                           "description": item["description"]} for item in functions]
    return {**proposed, "draft": True, "drafted_at": stamp, "dependencies": dependency_records,
            "unsure": list(naming["unsure"]), "summary": naming["summary"], "left_out": left_out[:40],
            "todo": todo[:60], "differences": {"pinned_map": differences(proposed, pinned),
                                               "reference": against_reference(proposed, dependencies)}}


TODO_HEADER = """# The {system} map: a draft

The Mapper agent drafted this map from the flow graph of run {run}. It is untrusted: until a person
reviews it and pins it beside the manifest, Bounded Response only adds caution for flows no reviewed map
covers, and nothing here changes a comparison. To pin it, work through this list in `map.json`:

"""


def write_draft(folder: Path, draft_map: Mapping[str, Any]) -> Path:
    """Write the draft and its TODO list into the system's drafts folder; the draft's path."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "map.json"
    path.write_text(json.dumps(draft_map, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    lines = [TODO_HEADER.format(system=draft_map["system"], run=str(draft_map["drafted_from"]["run_id"])[:8] + "…")]
    lines += [f"- [ ] {item}\n" for item in draft_map["todo"]]
    (folder / "MAP-TODO.md").write_text("".join(lines), encoding="utf-8", newline="\n")
    return path


def summary(draft_map: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """What the dashboard shows of a draft or a map: never its file path."""
    if not draft_map:
        return None
    return {"system": draft_map.get("system"), "drafted_at": draft_map.get("drafted_at"),
            "reviewed_on": draft_map.get("reviewed_on"), "functions": [
                {"function": item["function"], "label": item["label"], "criticality": item["criticality"],
                 "flows": len(item["flows"])} for item in draft_map.get("functions", [])],
            "flows": len(draft_map.get("flows", [])), "todo": list(draft_map.get("todo", []))[:20],
            "differences": draft_map.get("differences"), "summary": draft_map.get("summary"),
            "left_out": len(draft_map.get("left_out", []))}
