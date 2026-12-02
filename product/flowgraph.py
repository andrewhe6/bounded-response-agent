"""The flow graph (S1, decision D28): a system's services, the flows between them and to the
outside, built by code from a connector's evidence, with no model.

A connector reports what its events, counters and container runtime show
(`Connector.flow_evidence`), in the system's own entity keys, which the core never interprets:

- `fields`: the keys a flow carries (a host, a process, an account and a destination, say), with
  `source` and `target` naming the key a flow starts at and the one it reaches;
- `flows`: flows its events show, each with its keys' values, an event count, first and last times,
  up to 12 event IDs, whether the reviewed baseline approves it and whether the connector counts it
  as suspicious activity (what a control would target). Event flows add up scan after scan;
- `metered`: flows its counters show (a series, its labels as keys, its total), or None when the
  counters weren't read. The latest metered flows replace the earlier ones;
- `entities` (services and the like) and `links` (a service on a container network, from `docker
  inspect`), or None when they weren't read; `external`: the targets outside the system;
- `scopes`: which flows each forward action would cut, as matches on the keys;
- `limitations`: what the connector couldn't tell.

The graph has a node for each value of each key (its `kind` is the key's name; a service merges
into the source node of the same name), a flow edge from each flow's source node to its target
node (`via` names the nodes of its other keys) and a link edge for each link. A metered flow joins
every event flow it may be (equal or unknown on each key) and otherwise becomes its own edge with
its unknown keys left None. Node and edge IDs are digests of what they name, so a map pinned from
one run's graph names the same flows in the next. A graph is bounded (160 nodes, 320 edges: the
suspicious and approved flows first, then the busiest) and says what it dropped.

Nothing here reads the system, calls a model or changes anything.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from product.integration import served_system

GRAPH_VERSION = 1
MAX_NODES, MAX_EDGES = 160, 320
MAX_TRACKED = 480          # event flows one graph accumulates; more are counted, not kept
MAX_FLOWS_IN = 2000        # observations in one evidence
MAX_NAME = 120
MAX_EVENT_IDS = 12
MAX_METERED_SERIES = 4
KEY = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
ACTION = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
NODE_ID = re.compile(r"^N-[0-9A-F]{10}$")
EDGE_ID = re.compile(r"^E-[0-9A-F]{10}$")
EVENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
SERIES = re.compile(r"^[A-Za-z_][A-Za-z0-9_:.]{0,63}$")
TIME = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.+\-Z]{8,32}$")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
EVIDENCE_KEYS = {"fields", "source", "target", "flows", "metered", "entities", "links", "external", "scopes",
                 "limitations"}
FLOW_KEYS = {"fields", "count", "first", "last", "event_ids", "approved", "suspicious"}
METERED_KEYS = {"fields", "series", "value", "approved", "suspicious"}


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def node_id(kind: str, name: str) -> str:
    return "N-" + _digest(["node", kind, name])[:10].upper()


def flow_id(fields: Mapping[str, Any]) -> str:
    return "E-" + _digest(["flow", dict(fields)])[:10].upper()


def link_id(kind: str, first: str, second: str) -> str:
    return "E-" + _digest(["link", kind, first, second])[:10].upper()


def may_match(match: Mapping[str, Any], fields: Mapping[str, Any]) -> bool:
    """Whether a flow with these values may be one `match` names: each key it names is equal, or
    unknown in the flow. Unknown counts as a match, so a cut that can't be ruled out is one."""
    return all(fields.get(key) in (None, value) for key, value in match.items())


def flow_label(fields: Mapping[str, Any], order: Sequence[str], source: str, target: str) -> str:
    """A flow in words: its source, its other keys, then its target ("?" where unknown)."""
    def word(key: str) -> str:
        value = fields.get(key)
        return "?" if value is None else str(value)[:60]
    middle = [word(key) for key in order if key not in (source, target)]
    return "/".join([word(source), *middle]) + f" > {word(target)}"


def _name(value: Any) -> str | None:
    """An entity's value from the system: a short printable string, or None (unknown)."""
    if value is None:
        return None
    if type(value) is not str or not 1 <= len(value) <= MAX_NAME or CONTROL.search(value):
        raise ValueError("bad name")
    return value


def _time(value: Any) -> str | None:
    if value is None:
        return None
    if type(value) is not str or not TIME.fullmatch(value):
        raise ValueError("bad time")
    return value


def _entity(value: Any) -> tuple[str, str]:
    if type(value) is not dict or set(value) != {"kind", "name"} or type(value["kind"]) is not str \
            or not KEY.fullmatch(value["kind"]):
        raise ValueError("bad entity")
    name = _name(value["name"])
    if name is None:
        raise ValueError("bad entity")
    return value["kind"], name


def check_evidence(evidence: Any) -> dict[str, Any]:
    """A connector's flow evidence, validated and normalized. Its shape is the connector's code,
    so a wrong shape raises ValueError; a value from the system that isn't a short printable name
    only drops that observation, which `limitations` counts."""
    if type(evidence) is not dict or set(evidence) - EVIDENCE_KEYS or not {"fields", "source", "target",
                                                                           "flows"} <= set(evidence):
        raise ValueError("Flow evidence has fields, source, target and flows, and at most metered, entities, "
                         "links, external, scopes and limitations.")
    fields = evidence["fields"]
    if (type(fields) is not list or not 2 <= len(fields) <= 6 or len(set(fields)) != len(fields)
            or not all(type(key) is str and KEY.fullmatch(key) for key in fields)):
        raise ValueError("Flow evidence names 2 to 6 distinct entity keys.")
    source, target = evidence["source"], evidence["target"]
    if source not in fields or target not in fields or source == target:
        raise ValueError("A flow's source and target are two of its keys.")
    dropped = 0

    def values(raw: Any) -> dict[str, str | None]:
        if type(raw) is not dict or not set(raw) <= set(fields):
            raise ValueError("A flow's values are keyed by the evidence's fields.")
        result = {key: _name(raw.get(key)) for key in fields}
        if result[source] is None and result[target] is None:
            raise ValueError("bad flow")
        return result

    flows = []
    for raw in evidence["flows"] if type(evidence["flows"]) is list else []:
        if type(raw) is not dict or set(raw) - FLOW_KEYS or not {"fields", "count", "approved",
                                                                  "suspicious"} <= set(raw):
            raise ValueError("An event flow has fields, count, approved and suspicious, and optionally first, last "
                             "and event_ids.")
        if type(raw["count"]) is not int or raw["count"] < 0 or type(raw["approved"]) is not bool \
                or type(raw["suspicious"]) is not bool:
            raise ValueError("An event flow's count is a whole number, and approved and suspicious are booleans.")
        try:
            ids = raw.get("event_ids") or []
            if type(ids) is not list or not all(type(item) is str and EVENT_ID.fullmatch(item) for item in ids):
                raise ValueError("bad ids")
            flows.append({"fields": values(raw["fields"]), "count": raw["count"], "first": _time(raw.get("first")),
                          "last": _time(raw.get("last")), "event_ids": list(dict.fromkeys(ids))[:MAX_EVENT_IDS],
                          "approved": raw["approved"], "suspicious": raw["suspicious"]})
        except ValueError:
            dropped += 1
    if type(evidence["flows"]) is not list or len(evidence["flows"]) > MAX_FLOWS_IN:
        raise ValueError(f"Flow evidence holds a list of at most {MAX_FLOWS_IN} event flows.")
    metered = evidence.get("metered")
    if metered is not None:
        if type(metered) is not list or len(metered) > MAX_FLOWS_IN:
            raise ValueError("Metered flows are a list, or None when the counters weren't read.")
        kept: list[dict[str, Any]] = []
        for raw in metered:
            if type(raw) is not dict or set(raw) != METERED_KEYS or type(raw["series"]) is not str \
                    or not SERIES.fullmatch(raw["series"]) or type(raw["approved"]) is not bool \
                    or type(raw["suspicious"]) is not bool or type(raw["value"]) not in (int, float) \
                    or raw["value"] != raw["value"] or raw["value"] < 0:
                raise ValueError("A metered flow has fields, series, value, approved and suspicious.")
            try:
                kept.append({"fields": values(raw["fields"]), "series": raw["series"], "value": raw["value"],
                             "approved": raw["approved"], "suspicious": raw["suspicious"]})
            except ValueError:
                dropped += 1
        metered = kept
    entities = evidence.get("entities")
    if entities is not None:
        if type(entities) is not list or len(entities) > 64:
            raise ValueError("Entities are a list of at most 64, or None when they weren't read.")
        named: list[tuple[str, str]] = []
        for raw in entities:
            try:
                named.append(_entity(raw))
            except ValueError:
                dropped += 1
        entities = named
    links = evidence.get("links")
    if links is not None:
        if type(links) is not list or len(links) > 128:
            raise ValueError("Links are a list of at most 128, or None when they weren't read.")
        linked: list[tuple[str, tuple[str, str], tuple[str, str]]] = []
        for raw in links:
            if type(raw) is not dict or set(raw) != {"kind", "from", "to"} or type(raw["kind"]) is not str \
                    or not KEY.fullmatch(raw["kind"]):
                raise ValueError("A link has a kind, from and to.")
            try:
                linked.append((raw["kind"], _entity(raw["from"]), _entity(raw["to"])))
            except ValueError:
                dropped += 1
        links = linked
    external = evidence.get("external") or []
    if type(external) is not list or len(external) > 64:
        raise ValueError("External names at most 64 targets.")
    external_names = set()
    for item in external:
        try:
            if _name(item) is not None:
                external_names.add(item)
        except ValueError:
            dropped += 1
    scopes = evidence.get("scopes") or {}
    if type(scopes) is not dict or len(scopes) > 24:
        raise ValueError("Scopes map at most 24 actions to what they cut.")
    for action, matches in scopes.items():
        if (type(action) is not str or not ACTION.fullmatch(action) or type(matches) is not list or len(matches) > 4
                or any(type(match) is not dict or not match or not set(match) <= set(fields)
                       or not all(type(value) is str and 1 <= len(value) <= MAX_NAME for value in match.values())
                       for match in matches)):
            raise ValueError("Each action's scope is at most 4 matches on the evidence's keys.")
    limitations = evidence.get("limitations") or []
    if type(limitations) is not list or len(limitations) > 6 or not all(
            type(item) is str and 1 <= len(item) <= 240 for item in limitations):
        raise ValueError("Limitations are at most 6 short sentences.")
    limitations = list(limitations)
    if dropped:
        limitations.append(f"{dropped} observation(s) with a missing, over-long or unprintable value were left out.")
    return {"fields": list(fields), "source": source, "target": target, "flows": flows, "metered": metered,
            "entities": entities, "links": links, "external": external_names,
            "scopes": {action: [dict(match) for match in matches] for action, matches in scopes.items()},
            "limitations": limitations}


class Tally:
    """Event flows added up by their keys, as a connector builds its evidence from many events."""

    def __init__(self) -> None:
        self._flows: dict[tuple, dict[str, Any]] = {}

    def add(self, fields: Mapping[str, Any], *, event_id: Any = None, at: Any = None, approved: bool,
            suspicious: bool) -> None:
        key = tuple(sorted(fields.items(), key=lambda item: item[0]))
        flow = self._flows.setdefault(key, {"fields": dict(fields), "count": 0, "first": None, "last": None,
                                            "event_ids": [], "approved": approved, "suspicious": False})
        flow["count"] += 1
        if type(at) is str and TIME.fullmatch(at):
            flow["first"], flow["last"] = _earlier(flow["first"], at), _later(flow["last"], at)
        if type(event_id) is str and EVENT_ID.fullmatch(event_id) and len(flow["event_ids"]) < MAX_EVENT_IDS:
            flow["event_ids"].append(event_id)
        flow["approved"] = approved
        flow["suspicious"] = flow["suspicious"] or suspicious

    def flows(self) -> list[dict[str, Any]]:
        return [dict(flow) for flow in self._flows.values()][:MAX_FLOWS_IN]


def _earlier(first: str | None, second: str | None) -> str | None:
    return min(item for item in (first, second) if item) if (first or second) else None


def _later(first: str | None, second: str | None) -> str | None:
    return max(item for item in (first, second) if item) if (first or second) else None


class FlowGraph:
    """One run's flow graph, accumulated from a connector's evidence (scan after scan, or one capture)."""

    def __init__(self, system: str, run_id: str | None = None) -> None:
        self.system, self.run_id = system, run_id
        self.shape: tuple | None = None          # (fields, source, target)
        self.flows: dict[tuple, dict[str, Any]] = {}
        self.metered: list[dict[str, Any]] = []
        self.entities: list[tuple[str, str]] = []
        self.links: list[tuple[str, tuple[str, str], tuple[str, str]]] = []
        self.external: set[str] = set()
        self.scopes: dict[str, list[dict[str, str]]] = {}
        self.limitations: list[str] = []
        self.untracked = 0                        # event flows past MAX_TRACKED
        self.updated_at: str | None = None

    def observe(self, evidence: Any, *, at: datetime | None = None) -> bool:
        """Add one evidence: event flows add up; metered flows, entities and links replace the
        earlier ones when the evidence has them. Whether the graph changed; ValueError for a
        malformed evidence, which changes nothing."""
        data = check_evidence(evidence)
        shape = (tuple(data["fields"]), data["source"], data["target"])
        if self.shape is not None and shape != self.shape:
            raise ValueError("The flow evidence's entity keys changed within one run.")
        before = self._key()
        self.shape = shape
        for flow in data["flows"]:
            key = tuple(flow["fields"][field] for field in shape[0])
            kept = self.flows.get(key)
            if kept is None:
                if len(self.flows) >= MAX_TRACKED:
                    self.untracked += 1
                    continue
                self.flows[key] = {**flow, "event_ids": list(flow["event_ids"])}
                continue
            kept["count"] += flow["count"]
            kept["first"], kept["last"] = _earlier(kept["first"], flow["first"]), _later(kept["last"], flow["last"])
            kept["event_ids"] = list(dict.fromkeys(kept["event_ids"] + flow["event_ids"]))[:MAX_EVENT_IDS]
            kept["approved"] = flow["approved"]
            kept["suspicious"] = kept["suspicious"] or flow["suspicious"]
        if data["metered"] is not None:
            self.metered = data["metered"]
        if data["entities"] is not None:
            self.entities = data["entities"]
        if data["links"] is not None:
            self.links = data["links"]
        self.external |= data["external"]
        self.scopes = data["scopes"] or self.scopes
        self.limitations = data["limitations"]
        changed = self._key() != before
        if changed or self.updated_at is None:
            self.updated_at = (at or datetime.now(timezone.utc)).isoformat()
        return changed

    def _key(self) -> str:
        return _digest([sorted((list(key), flow["count"], flow["suspicious"], flow["approved"])
                               for key, flow in self.flows.items()),
                        [[item["series"], item["fields"], item["value"]] for item in self.metered],
                        sorted(self.entities), sorted(json.dumps(link) for link in self.links), sorted(self.external)])

    # ----- the bounded view -----

    def snapshot(self) -> dict[str, Any]:
        """The graph as stored, shown and handed to the Mapper agent: bounded, with stable IDs and a digest."""
        fields, source, target = self.shape or ((), "", "")
        nodes: dict[str, dict[str, Any]] = {}
        services = {name for kind, name in self.entities if kind == "service"}

        def node(kind: str, name: str) -> str:
            if kind == "service" and source:
                kind = source  # a service is the source node of the same name
            identifier = node_id(kind, name)
            if identifier not in nodes:
                nodes[identifier] = {"id": identifier, "kind": kind, "name": name,
                                     "service": kind == source and name in services,
                                     "external": kind == target and name in self.external}
            return identifier

        edges: dict[str, dict[str, Any]] = {}
        for flow in self.flows.values():
            values = flow["fields"]
            edge = {"id": flow_id(values), "kind": "flow",
                    "label": flow_label(values, fields, source, target), "fields": dict(values),
                    "count": flow["count"], "first": flow["first"], "last": flow["last"],
                    "event_ids": list(flow["event_ids"]), "origins": ["events"], "metered": {},
                    "approved": flow["approved"], "suspicious": flow["suspicious"]}
            edges[edge["id"]] = edge
        for item in self.metered:
            matched = [edge for edge in edges.values() if edge["kind"] == "flow" and "events" in edge["origins"]
                       and all(value is None or edge["fields"].get(key) == value
                               for key, value in item["fields"].items())]
            if not matched:
                values = item["fields"]
                identifier = flow_id(values)
                edge = edges.get(identifier) or {
                    "id": identifier, "kind": "flow", "label": flow_label(values, fields, source, target),
                    "fields": dict(values), "count": 0, "first": None, "last": None, "event_ids": [],
                    "origins": [], "metered": {}, "approved": item["approved"], "suspicious": item["suspicious"]}
                edges[identifier] = edge
                matched = [edge]
            for edge in matched:
                if "counters" not in edge["origins"]:
                    edge["origins"].append("counters")
                if len(edge["metered"]) < MAX_METERED_SERIES or item["series"] in edge["metered"]:
                    edge["metered"][item["series"]] = edge["metered"].get(item["series"], 0) + item["value"]
                if edge["origins"] == ["counters"]:
                    edge["approved"] = edge["approved"] and item["approved"]
                    edge["suspicious"] = edge["suspicious"] or item["suspicious"]
        flows = sorted(edges.values(), key=lambda edge: (not edge["suspicious"], not edge["approved"],
                                                         -edge["count"], -sum(edge["metered"].values()), edge["id"]))
        dropped_edges = max(0, len(flows) - MAX_EDGES)
        flows = flows[:MAX_EDGES]
        for edge in flows:
            values = edge["fields"]
            edge["from"] = node(source, values[source]) if values.get(source) is not None else None
            edge["to"] = node(target, values[target]) if values.get(target) is not None else None
            edge["via"] = [node(key, values[key]) for key in fields
                           if key not in (source, target) and values.get(key) is not None]
        for kind, name in self.entities:
            node(kind, name)
        links: list[dict[str, Any]] = []
        for kind, first, second in self.links:
            if len(flows) + len(links) >= MAX_EDGES:
                dropped_edges += 1
                continue
            start, end = node(*first), node(*second)
            links.append({"id": link_id(kind, start, end), "kind": kind, "from": start, "to": end,
                          "label": f"{first[1]} on {second[1]}" if kind == "network" else f"{first[1]} {kind} {second[1]}"})
        kept_edges = flows + list({link["id"]: link for link in links}.values())
        # A node ranks with the first (most important) edge that uses it; one no edge uses comes last.
        rank: dict[str, int] = {}
        for index, edge in enumerate(kept_edges):
            for item in (edge["from"], edge["to"], *edge.get("via", ())):
                if item:
                    rank.setdefault(item, index)
        ordered = sorted(nodes.values(), key=lambda item: (rank.get(item["id"], len(kept_edges)), item["kind"],
                                                           item["name"]))
        dropped_nodes = max(0, len(ordered) - MAX_NODES)
        kept_nodes = ordered[:MAX_NODES]
        known = {item["id"] for item in kept_nodes}
        reachable = [edge for edge in kept_edges
                     if all(item is None or item in known for item in (edge["from"], edge["to"], *edge.get("via", ())))]
        dropped_edges += len(kept_edges) - len(reachable)
        kept_edges = reachable
        limitations = list(self.limitations)
        if self.untracked:
            limitations.append(f"{self.untracked} later flow observation(s) past the graph's {MAX_TRACKED} tracked "
                               "flows were counted, not kept.")
        if dropped_nodes or dropped_edges:
            limitations.append(f"The graph is bounded: {dropped_nodes} node(s) and {dropped_edges} edge(s) were left "
                               "out (suspicious and approved flows first, then the busiest, are kept).")
        body = {"graph_version": GRAPH_VERSION, "system": self.system, "run_id": self.run_id,
                "fields": list(fields), "source": source, "target": target,
                "nodes": sorted(kept_nodes, key=lambda item: (item["kind"], item["name"])),
                "edges": sorted(kept_edges, key=lambda edge: (edge["kind"] != "flow", edge["id"])),
                "scopes": {action: [dict(match) for match in matches] for action, matches in sorted(self.scopes.items())},
                "truncated": {"nodes": dropped_nodes, "edges": dropped_edges + self.untracked},
                "limitations": limitations[:8]}
        return {**body, "updated_at": self.updated_at, "digest": _digest(body)}

    @classmethod
    def restore(cls, snapshot: Any) -> "FlowGraph | None":
        """A graph from a stored snapshot, to keep adding to after a restart; None if it isn't one."""
        try:
            if type(snapshot) is not dict or snapshot.get("graph_version") != GRAPH_VERSION:
                return None
            graph = cls(snapshot["system"], snapshot["run_id"])
            fields, source, target = snapshot["fields"], snapshot["source"], snapshot["target"]
            graph.shape = (tuple(fields), source, target)
            nodes = {item["id"]: item for item in snapshot["nodes"]}
            for edge in snapshot["edges"]:
                if edge["kind"] == "flow" and "events" in edge["origins"]:
                    graph.flows[tuple(edge["fields"].get(key) for key in fields)] = {
                        "fields": dict(edge["fields"]), "count": edge["count"], "first": edge["first"],
                        "last": edge["last"], "event_ids": list(edge["event_ids"]), "approved": edge["approved"],
                        "suspicious": edge["suspicious"]}
                elif edge["kind"] == "flow":
                    for series, value in edge["metered"].items():
                        graph.metered.append({"fields": dict(edge["fields"]), "series": series, "value": value,
                                              "approved": edge["approved"], "suspicious": edge["suspicious"]})
                else:
                    first, second = nodes[edge["from"]], nodes[edge["to"]]
                    graph.links.append((edge["kind"], (first["kind"], first["name"]), (second["kind"], second["name"])))
            graph.entities = [("service", item["name"]) for item in snapshot["nodes"] if item.get("service")]
            graph.external = {item["name"] for item in snapshot["nodes"] if item.get("external")}
            graph.scopes = {action: list(matches) for action, matches in snapshot["scopes"].items()}
            graph.limitations = [item for item in snapshot["limitations"] if "bounded" not in item
                                 and "tracked" not in item][:6]
            graph.updated_at = snapshot.get("updated_at")
            return graph
        except (KeyError, TypeError, AttributeError, ValueError):
            return None


def build(system: str, run_id: str | None, evidence: Any) -> dict[str, Any]:
    """One evidence's graph, as a snapshot."""
    graph = FlowGraph(system, run_id)
    graph.observe(evidence)
    return graph.snapshot()


def from_capture(connector: Any, capture: Any, metrics: Any = None, runtime: Any = None) -> dict[str, Any]:
    """The graph of one capture: the events it holds (bound by the capture's digest), with
    the latest counters and container reads the watch saw. ValueError if the connector can't say."""
    return build(served_system(connector), capture.run_id,
                 connector.flow_evidence(capture.data["events"], metrics, runtime))


def summary(graph: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """What the dashboard shows of a graph: its size, run and digest, never its events."""
    if not graph:
        return None
    flows = [edge for edge in graph["edges"] if edge["kind"] == "flow"]
    return {"run_id": graph.get("run_id"), "updated_at": graph.get("updated_at"), "digest": graph.get("digest"),
            "nodes": len(graph["nodes"]), "flows": len(flows), "links": len(graph["edges"]) - len(flows),
            "approved": sum(1 for edge in flows if edge["approved"]),
            "suspicious": sum(1 for edge in flows if edge["suspicious"]),
            "truncated": graph.get("truncated"), "limitations": list(graph.get("limitations") or [])}
