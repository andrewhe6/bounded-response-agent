"""The comparison: the shape every connector's comparison follows, and a declarative engine
that computes it from reviewed data (O7).

Response's comparison is trusted code's account of every possible response, computed from one
capture before any model reads it. The core reads every option through the same fields:

- `action`, `target`: the registered action and its exact target.
- `disruption_rank`: lower is less disruptive; monitoring is the lowest.
- `preconditions_hold`, `failed_preconditions`: whether its own checks pass now, and which failed.
- `executable`: whether this build can run it.
- `would_stop_observed_activity`, `leaves_open`: whether it would stop every suspicious flow it
  could, and what it leaves open.
- `supporting_event_ids`: the transfers a control proposal must cite.
- `enables`: the next step it makes possible (a two-step plan), or None.
- `affected_functions`, `mission_disruption`, `could_stop`: the business cost, in words.

The comparison as a whole has `candidates`, `mission` (with `mission_supported`),
`full_run_in_window`, `change_records` and `uncertainties`. The engine's also has `history` (what the
capture covers of its window, D45) and `changes_visible` (no approved change can have been recorded
before what the capture holds): an automatic action needs the whole window and both.

**What the watch carried over (D48).** A capture may hold, frozen and bound by its digest, what the
server carried over from earlier in the run. `answered`: verified controls whose follow-up found their
unit contained; a unit whose events all came before one is left out (nothing has flagged it since), and
`answered` lists what was. `earlier`: the run's approved changes and its counts of requests and receipts,
kept by the watch from every event of the run, so that a change older than the window still covers its
activity.

**The declarative engine (`Model`).** A connector that knows its system through data (the contract
connector, from a reviewed manifest) hands the engine:

- *units*: how suspicious activity groups into what a control stops (flows of host, process,
  account and destination, say): which events make one, which fields they carry, how a
  missing field is filled (from an earlier event, else the baseline), which units the baseline
  approves, which approved ones an alert anomaly names anyway, and which other events accompany
  a unit's attempts (its *companions*: a process starting before it uploads);
- each *action's effect*: the units it stops (a match on their fields), whether it needs a
  suspicious unit to stop, what it requires of the other controls (a two-step plan's first step
  enables it), and how its exact target shows in the events;
- the *mission* (which services and controls it needs) and each *business function* (what it needs
  to work, and how a move to a backup shows), as predicates over the control state;
- *covering changes*: recorded, approved changes whose scope and bound cover every request.

A state is `{"controls": {action: in effect}, "services": {service: available}, "healthy": bool}`;
a state predicate is `{"control": name}`, `{"service": name}`, `{"healthy": true}`, `not`, `any`,
`all`. The engine never selects an action and never infers intent: it predicts what each control
would stop and cost, from the capture, and changes nothing.

**A pinned map (S5, decision D28).** With `context["map"]`, a map a person reviewed and pinned
(product/flowmap.py), its business functions stand in for the manifest's of the same name: each
works while its services are available and no control that may cut one of its flows is in effect.
Each option's rank then moves by what the map changes in its business cost (a map that agrees
with the manifest changes none), and each keeps the manifest's as `manifest_rank`; bounded
autonomy's least-disruptive check must hold by both rankings. An unreviewed map never reaches the engine.
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any, Callable, Mapping, Sequence

from product.detection.predicates import predicate as event_predicate
from product.detection.rules import PATH, lookup, same
from product.flowgraph import may_match

NAME = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
State = Mapping[str, Any]
# What a capture covers of its window (D45): every event of the run; every event of the window, of a
# longer run; only the window's newest events, because the system no longer holds its oldest; or
# not enough to say.
MAX_CHANGES = 32  # approved changes the watch keeps of one run (Z5c)
ANSWERED = ("Activity that a verified control stopped, and that its follow-up found contained, is left out: nothing has "
            "flagged it since.")
WHOLE_RUN, WHOLE_WINDOW, PART_WINDOW, INCOMPLETE = "whole_run", "whole_window", "part_window", "incomplete"
HISTORY_LIMITS = {
    WHOLE_WINDOW: ("Earlier run activity is outside the window; it isn't compared.",),
    PART_WINDOW: ("The system no longer holds the window's oldest events, so activity there can't be compared; a "
                  "control needs your approval.",),
    INCOMPLETE: ("The event history is incomplete, so no control is eligible.",)}


def history_of(events: Sequence[Mapping[str, Any]], context: Mapping[str, Any]) -> str:
    """What the capture covers of its window, as the connector says (`context["history"]`). A
    connector that doesn't say needs the whole run in the window."""
    held = context.get("history")
    if held in (WHOLE_RUN, WHOLE_WINDOW, PART_WINDOW, INCOMPLETE):
        return held
    return WHOLE_RUN if len(events) == context["latest_sequence"] else INCOMPLETE


def less_disruptive_eligible(checked: Mapping[str, Any], chosen: str, rank: str = "disruption_rank") -> list[str]:
    """Eligible, executable options that would stop the activity and rank below the chosen action.
    `rank` may name the manifest's own order (`manifest_rank`, S5) where a pinned map reordered them."""
    def place(item: Mapping[str, Any]) -> Any:
        return item.get(rank, item["disruption_rank"])
    mine = place(next(item for item in checked["candidates"] if item["action"] == chosen))
    return [item["action"] for item in checked["candidates"]
            if item["preconditions_hold"] and item["executable"] and item["would_stop_observed_activity"]
            and place(item) < mine]


# S5: how much each business function's interruption weighs when a pinned map ranks the options.
CRITICALITY_WEIGHT = {"mission": 3, "business": 2, "supporting": 1}


# ----- predicates over a control state -----

def state_predicate(spec: Any, depth: int = 0) -> Callable[[State], bool]:
    """A validated predicate over a state. ValueError if it is outside the language."""
    if depth > 6 or type(spec) is not dict or len(spec) != 1:
        raise ValueError("A state predicate is control, service, healthy, not, any or all.")
    (kind, body), = spec.items()
    if kind in {"any", "all"}:
        if type(body) is not list or not 1 <= len(body) <= 8:
            raise ValueError(f"{kind} combines 1 to 8 state predicates.")
        parts = [state_predicate(item, depth + 1) for item in body]
        return (lambda state: any(part(state) for part in parts)) if kind == "any" else (
            lambda state: all(part(state) for part in parts))
    if kind == "not":
        inner = state_predicate(body, depth + 1)
        return lambda state: not inner(state)
    if kind == "healthy" and body is True:
        return lambda state: state.get("healthy") is True
    if kind in {"control", "service"} and type(body) is str and NAME.fullmatch(body):
        part = "controls" if kind == "control" else "services"
        return lambda state: (state.get(part) or {}).get(body) is True
    raise ValueError(f"Unknown state predicate {kind!r}.")


def _match(spec: Any, key: str) -> dict[str, Any]:
    """An event match: dotted paths with one value or a list of values."""
    if type(spec) is not dict or not 1 <= len(spec) <= 6 or not all(type(path) is str and PATH.fullmatch(path)
                                                                   for path in spec):
        raise ValueError(f"{key} is a match of 1 to 6 event paths.")
    return dict(spec)


def matches(event: Mapping[str, Any], match: Mapping[str, Any]) -> bool:
    return all(any(same(lookup(event, path), value) for value in (expected if type(expected) is list else [expected]))
               for path, expected in match.items())


def _unknown(text: Any, fallback: str) -> str:
    return fallback if text is None else str(text)


class Model:
    """One system's comparison model, validated once from its reviewed data."""

    def __init__(self, spec: Mapping[str, Any], actions: Sequence[Mapping[str, Any]], *, monitoring: str,
                 policy_id: str) -> None:
        if type(spec) is not dict:
            raise ValueError("comparison is an object.")
        allowed = {"units", "mission", "supported", "functions", "changes", "requests", "completed", "receipts",
                   "names", "uncertainties", "limitation"}
        if set(spec) - allowed or not {"units", "mission"} <= set(spec):
            raise ValueError("comparison has units and mission, and at most functions, changes, requests, "
                             "completed, receipts, names, supported, uncertainties and limitation.")
        self.monitoring, self.policy_id = monitoring, policy_id
        self._units(spec["units"])
        self.mission = state_predicate(spec["mission"])
        self.supported = state_predicate(spec.get("supported", {"healthy": True}))
        self.functions = {}
        for name, body in (spec.get("functions") or {}).items():
            if not NAME.fullmatch(name) or type(body) is not dict or set(body) - {"works", "moved"} or "works" not in body:
                raise ValueError(f"Function {name} has works and, optionally, moved.")
            moved = body.get("moved")
            if moved is not None and (type(moved) is not dict or set(moved) != {"before", "after", "effect"}
                                      or not NAME.fullmatch(str(moved["effect"]).replace("_", "-"))):
                raise ValueError(f"Function {name}'s move has before, after and an effect name.")
            self.functions[name] = (state_predicate(body["works"]), moved and (
                state_predicate(moved["before"]), state_predicate(moved["after"]), moved["effect"]))
        names = spec.get("names") or {}
        if set(names) - {"suspicious", "covered"}:
            raise ValueError("names has suspicious and covered.")
        self.suspicious_name = names.get("suspicious", "suspicious_activity_observed")
        self.covered_name = names.get("covered", "no_covering_change")
        self.requests = _match(spec["requests"], "requests") if "requests" in spec else None
        self.completed = _match(spec["completed"], "completed") if "completed" in spec else None
        self.receipts = _match(spec["receipts"], "receipts") if "receipts" in spec else None
        self.changes = self._changes(spec["changes"]) if "changes" in spec else None
        self.uncertainties = list(spec.get("uncertainties") or [])
        self.limitation = spec.get("limitation", "A prediction from the system's reviewed model, not an observation; "
                                                 "the Execution agent verifies with fresh evidence.")
        self.actions = [{"name": monitoring, "target": "", "rank": 0, "executable": True, "stops": [],
                         "needs_suspicious": False, "requires": None, "target_observed": None, "repair": None,
                         "could_stop": "No behavior is stopped.", "mission_disruption": "No additional disruption."}]
        for action in actions:
            self.actions.append(self._action(action))
        self.by_name = {action["name"]: action for action in self.actions}

    # ----- validation -----

    def _units(self, units: Any) -> None:
        if type(units) is not dict or set(units) - {"fields", "from", "enrich", "approved", "anomalies", "label",
                                                     "unknown", "companions"} or not {"fields", "from"} <= set(units):
            raise ValueError("units has fields and from, and at most enrich, approved, anomalies, label, unknown "
                             "and companions.")
        fields = units["fields"]
        if type(fields) is not list or not 1 <= len(fields) <= 6 or not all(type(f) is str and NAME.fullmatch(f)
                                                                            for f in fields):
            raise ValueError("units.fields names 1 to 6 fields.")
        sources = units["from"] if type(units["from"]) is list else [units["from"]]
        self.unit_fields = list(fields)
        self.sources = []
        for source in sources[:4]:
            if type(source) is not dict or set(source) != {"match", "fields"} or type(source["fields"]) is not dict:
                raise ValueError("units.from has a match and the fields it reads.")
            paths = dict(source["fields"])
            if not set(paths) <= set(fields) or not all(
                    (type(p) is str and PATH.fullmatch(p)) or (type(p) is dict and set(p) == {"value"})
                    for p in paths.values()):
                raise ValueError("units.from.fields maps unit fields to event paths or {value}.")
            self.sources.append((_match(source["match"], "units.from.match"), paths))
        if not self.sources or len(units["from"] if type(units["from"]) is list else [1]) > 4:
            raise ValueError("units.from is 1 to 4 sources.")
        self.filled = set().union(*(set(paths) for _, paths in self.sources))
        self.enrich = {}
        for name, body in (units.get("enrich") or {}).items():
            if name not in fields or name in self.filled or type(body) is not dict or set(body) - {"events",
                                                                                                    "baseline"}:
                raise ValueError(f"units.enrich.{name} fills a unit field from events, else the baseline.")
            events, table = body.get("events"), body.get("baseline")
            if events is not None and (type(events) is not dict or set(events) != {"match", "key", "value"}):
                raise ValueError(f"units.enrich.{name}.events has match, key and value.")
            if table is not None and (type(table) is not dict or set(table) != {"table", "key", "value"}):
                raise ValueError(f"units.enrich.{name}.baseline has table, key and value.")
            if events is not None:
                _match(events["match"], "enrich match")
            self.enrich[name] = (events, table)
        approved = units.get("approved")
        if approved is not None and (type(approved) is not dict or set(approved) != {"table", "fields"}
                                     or not set(approved["fields"]) <= set(fields)):
            raise ValueError("units.approved names a baseline table and the unit fields it lists.")
        self.approved = approved
        anomalies = units.get("anomalies")
        if anomalies is not None:
            named = anomalies.get("fields") if type(anomalies) is dict else None
            named = {field: field for field in named} if type(named) is list else named
            if (set(anomalies) != {"series", "labels", "fields"} or type(named) is not dict
                    or not set(named) <= set(fields)):
                raise ValueError("units.anomalies names the series, the labels that must match and the unit fields "
                                 "(a list, or unit field -> label).")
            anomalies = {**anomalies, "fields": named}
        self.anomalies = anomalies
        # Events that accompany a unit's attempts without being attempts themselves (a process
        # starting, say): a match and the unit fields they carry. The watch counts one as part of a
        # echo when the same batch holds an attempt of that unit Bounded Response's control denied.
        self.companions = []
        companions = units.get("companions", [])
        if type(companions) is not list or len(companions) > 4:
            raise ValueError("units.companions is at most 4 matches with the unit fields they carry.")
        for item in companions:
            if (type(item) is not dict or set(item) != {"match", "fields"} or type(item["fields"]) is not dict
                    or not item["fields"] or not set(item["fields"]) <= set(fields)
                    or not all(type(path) is str and PATH.fullmatch(path) for path in item["fields"].values())):
                raise ValueError("A unit companion has a match and the unit fields it carries, as event paths.")
            self.companions.append((_match(item["match"], "units.companions.match"), dict(item["fields"])))
        self.label = units.get("label", " / ".join("{" + f + "}" for f in fields))
        self.unknown = units.get("unknown", "unknown")

    def _action(self, action: Mapping[str, Any]) -> dict[str, Any]:
        stops = action.get("stops", [])
        if type(stops) is not list or len(stops) > 4 or any(
                type(item) is not dict or not item or not set(item) <= set(self.unit_fields) for item in stops):
            raise ValueError(f"{action['name']}.stops lists at most 4 matches on unit fields.")
        requires = action.get("requires")
        if requires is not None and (type(requires) is not dict or set(requires) - {"when", "name", "enabled_by"}
                                     or not {"when", "name"} <= set(requires)):
            raise ValueError(f"{action['name']}.requires has when, name and, optionally, enabled_by.")
        observed = action.get("target_observed")
        if observed not in (None, "units") and not (type(observed) is dict and set(observed) == {"match"}):
            raise ValueError(f"{action['name']}.target_observed is units or a match.")
        repair = action["kind"] == "repair"
        return {"name": action["name"], "target": action["target"], "rank": None if repair else action["disruption"],
                "executable": action["executable"], "stops": stops,
                "needs_suspicious": bool(action.get("needs_suspicious", not repair)),
                "requires": requires and {**requires, "check": state_predicate(requires["when"])},
                "target_observed": (_match(observed["match"], "target_observed") if type(observed) is dict
                                    else observed),
                "repair": action["target"] if repair else None, "could_stop": action["could_stop"],
                "mission_disruption": action["mission_disruption"]}

    def _changes(self, spec: Any) -> dict[str, Any]:
        keys = {"match", "approved", "run_path", "fixed", "scope", "bound", "limitation"}
        if type(spec) is not dict or set(spec) != keys:
            raise ValueError("changes has match, approved, run_path, fixed, scope, bound and limitation.")
        bound = spec["bound"]
        if (type(bound) is not dict or set(bound) != {"path", "max", "of"} or type(bound["max"]) is not int
                or not set(bound["of"]) <= {"requests", "receipts"}):
            raise ValueError("changes.bound has a path, a max and what it counts (requests, receipts).")
        return {"match": _match(spec["match"], "changes.match"), "approved": event_predicate(spec["approved"]),
                "run_path": spec["run_path"],
                "fixed": {name: (body["path"], body["value"]) for name, body in spec["fixed"].items()},
                "scope": dict(spec["scope"]), "bound": bound, "limitation": spec["limitation"]}

    # ----- units -----

    def approved_rows(self, baseline: Any) -> list[tuple]:
        """The baseline's approved units, as tuples of the approved table's fields."""
        baseline = baseline if type(baseline) is dict else {}
        if self.approved is None:
            return []
        return [tuple(row.get(field) for field in self.approved["fields"])
                for row in baseline.get(self.approved["table"]) or [] if type(row) is dict]

    def approves(self, values: Mapping[str, Any], rows: Sequence[tuple]) -> bool:
        """Whether an approved row agrees with every approved field these values know (a metered
        flow may not know them all); False when they know none."""
        if self.approved is None:
            return False
        known = [(index, values.get(field)) for index, field in enumerate(self.approved["fields"])
                 if values.get(field) is not None]
        return bool(known) and any(all(row[index] == value for index, value in known) for row in rows)

    def units(self, events: Sequence[Mapping[str, Any]], baseline: Any, anomalies: Any) -> list[dict[str, Any]]:
        """The run's suspicious units, in order of first use, each with its events."""
        units: dict[tuple, dict[str, Any]] = {}
        for event, values, approved, flagged in self.walk(events, baseline, anomalies):
            if approved and not flagged:
                continue
            unit = units.setdefault(tuple(values.get(field) for field in self.unit_fields),
                                    {**{field: values.get(field) for field in self.unit_fields}, "event_ids": []})
            unit["event_ids"].append(event["event_id"])
        return list(units.values())

    def walk(self, events: Sequence[Mapping[str, Any]], baseline: Any, anomalies: Any = None):
        """Every event a unit comes from, in order, as (event, its unit's values, whether the
        baseline approves the unit, whether an alert anomaly names it). The flow graph (S1) reads
        them all; `units` keeps the suspicious ones."""
        baseline = baseline if type(baseline) is dict else {}
        approved = set(self.approved_rows(baseline))
        flagged = set()
        if self.anomalies is not None:
            for anomaly in anomalies or ():
                labels = anomaly.get("labels") if type(anomaly) is dict else None
                if (type(labels) is dict and anomaly.get("kind") == "alert" and anomaly.get("series")
                        in self.anomalies["series"] and all(labels.get(k) == v for k, v in
                                                           self.anomalies["labels"].items())):
                    flagged.add(tuple(labels.get(label) for label in self.anomalies["fields"].values()))
        seen: dict[str, dict[tuple, Any]] = {name: {} for name in self.enrich}
        for event in events:
            for name, (source, _) in self.enrich.items():
                if source is not None and matches(event, source["match"]):
                    value = lookup(event, source["value"])
                    if type(value) is str:
                        seen[name][tuple(lookup(event, path) for path in source["key"].values())] = value
            source = next((paths for match, paths in self.sources if matches(event, match)), None)
            if source is None:
                continue
            values = {name: path["value"] if type(path) is dict else lookup(event, path) for name, path in source.items()}
            is_approved = (self.approved is not None
                           and tuple(values.get(field) for field in self.approved["fields"]) in approved)
            is_flagged = (self.anomalies is not None
                          and tuple(values.get(field) for field in self.anomalies["fields"]) in flagged)
            for name, (source, table) in self.enrich.items():
                found = seen[name].get(tuple(values.get(field) for field in source["key"])) if source else None
                if not found and table is not None:
                    rows = [row for row in baseline.get(table["table"]) or [] if type(row) is dict and all(
                        row.get(column) == values.get(field) for field, column in table["key"].items())]
                    found = rows[-1].get(table["value"]) if rows else None
                values[name] = found or None
            yield event, {field: values.get(field) for field in self.unit_fields}, is_approved, is_flagged

    def unit_label(self, unit: Mapping[str, Any]) -> str:
        return re.sub(r"\{([a-z_]+)\}", lambda found: _unknown(unit.get(found[1]), self.unknown), self.label)

    def stops(self, name: str, unit: Mapping[str, Any]) -> bool:
        return any(all(unit.get(field) == value for field, value in item.items())
                   for item in self.by_name[name]["stops"])

    def open_under(self, unit: Mapping[str, Any], state: State) -> bool:
        return not any((state.get("controls") or {}).get(action["name"]) is True and self.stops(action["name"], unit)
                       for action in self.actions)

    # ----- predictions -----

    def simulate(self, name: Any, state: State | None, units: Any = None) -> dict[str, Any]:
        """Predict the state and the mission after one action, and, given the run's units, which
        stay open. It changes nothing."""
        action = self.by_name.get(name) if type(name) is str else None
        if action is None:
            return {"status": "limitation", "action": name if type(name) is str else None, "target": None,
                    "limitations": ["Unknown action: no prediction is made."]}
        if state is None:
            return {"status": "limitation", "action": name, "target": action["target"],
                    "limitations": ["The control state is incomplete or malformed."]}
        after = deepcopy(dict(state))
        if action["repair"] is not None:
            after.setdefault("services", {})[action["repair"]] = True
        elif name != self.monitoring:
            after.setdefault("controls", {})[name] = True
        result = {"status": "ok", "action": name, "target": action["target"],
                  "already_in_effect": name != self.monitoring and after == dict(state),
                  "state_before": dict(state), "state_after": after,
                  "mission_requirement_met": self.mission(after), "limitations": [self.limitation]}
        if units is not None:
            outcomes = [{"flow": self.unit_label(unit), "event_ids": list(unit["event_ids"][:12]),
                         "open_before": self.open_under(unit, state), "open_after": self.open_under(unit, after)}
                        for unit in units]
            result["flows"] = outcomes
            result["stops_observed_flows"] = (any(item["open_before"] for item in outcomes)
                                              and not any(item["open_after"] for item in outcomes))
        return result

    def mapped(self, reviewed: Mapping[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """S5: a pinned map's business functions as this model's own, with their dependency records.
        A function works while the services it needs are available (those the system reports) and
        no control in effect may cut one of its flows (an action's `stops` matching the flow, where
        a key the flow lacks counts as a match); a function the manifest also models keeps its move
        to a backup. The map's functions replace the manifest's of the same name, so a person's
        reviewed map can show an option more or less disruptive than the manifest said."""
        flows = {item["id"]: item["fields"] for item in reviewed.get("flows") or []}
        functions, records = {}, []
        for item in reviewed.get("functions") or []:
            values = [flows[flow] for flow in item.get("flows") or [] if flow in flows]
            cutters = tuple(action["name"] for action in self.actions[1:] if action["repair"] is None and any(
                may_match(stop, fields) for stop in action["stops"] for fields in values))
            services = tuple(item.get("services") or ())

            def works(state: State, services: tuple = services, cutters: tuple = cutters) -> bool:
                known = state.get("services") or {}
                return (all(known[name] is True for name in services if name in known)
                        and not any((state.get("controls") or {}).get(name) is True for name in cutters))
            moved = (self.functions.get(item["function"]) or (None, None))[1]
            functions[item["function"]] = (works, moved, "map")
            records.append({"id": "DEP-MAP-" + item["function"].upper(), "function": item["function"],
                            "criticality": item["criticality"]})
        return functions, records

    def _effective(self, dependencies: Any, reviewed: Mapping[str, Any] | None) -> tuple[dict[str, Any], Any]:
        """The functions and dependency records a comparison uses: the manifest's, or with a pinned
        map's in place of the ones it names."""
        if not reviewed:
            return self.functions, dependencies
        functions, records = self.mapped(reviewed)
        if type(dependencies) is list:
            dependencies = [record for record in dependencies
                            if not (type(record) is dict and record.get("function") in functions)] + records
        return {**self.functions, **functions}, dependencies

    def impact(self, name: Any, state: State | None, dependencies: Any,
               reviewed: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Each business function's effect from one action: interrupted, moved, none, or unknown.
        With a pinned map (`reviewed`, S5), its functions stand in for the manifest's."""
        prediction = self.simulate(name, state)
        if prediction["status"] != "ok":
            return prediction
        functions, dependencies = self._effective(dependencies, reviewed)
        if (type(dependencies) is not list or not dependencies
                or any(type(record) is not dict or not {"id", "function", "criticality"} <= set(record)
                       for record in dependencies)):
            return {"status": "limitation", "action": name, "target": prediction["target"],
                    "limitations": ["The mission dependency records are missing or malformed."]}
        before, after = prediction["state_before"], prediction["state_after"]
        affected, limitations = [], list(prediction["limitations"])
        for record in dependencies:
            model = functions.get(record["function"])
            if model is None:
                effect = None
                limitations.append(f"No impact model for function {str(record['function'])[:60]}; effect unknown.")
            else:
                works, moved = model[0], model[1]
                if len(model) > 2 and moved and moved[1](after):
                    # A mapped function on its backup no longer needs the primary's flows.
                    effect = moved[2] if moved[0](before) else "none"
                elif works(before) and not works(after):
                    effect = "interrupted"
                elif moved and moved[0](before) and moved[1](after):
                    effect = moved[2]
                else:
                    effect = "none"
            affected.append({"id": record["id"], "function": record["function"],
                             "criticality": record["criticality"], "effect": effect})
        return {"status": "ok", "action": name, "target": prediction["target"],
                "disruption_rank": self.by_name[name]["rank"], "dependencies": affected,
                "mission_requirement_met": prediction["mission_requirement_met"], "limitations": limitations}

    # ----- the comparison -----

    def carry(self, notes: Any, scan: Mapping[str, Any]) -> dict[str, Any] | None:
        """Z5c: what the watch keeps of a run from each scan's new events, every one seen once and in order:
        its approved changes, and how many requests and receipts. `complete` is lost for good with an event
        unseen, and then nothing is carried over. None when the model has no approved changes."""
        if self.changes is None:
            return None
        run = scan["run_id"]
        notes = deepcopy(notes) if type(notes) is dict and notes.get("run_id") == run else {
            "run_id": run, "complete": True, "through": 0, "requests": 0, "receipts": 0, "changes": []}
        for event in scan["new"]:
            if event["sequence"] <= notes["through"]:
                continue
            if event["sequence"] != notes["through"] + 1:
                notes["complete"] = False
            notes["through"] = event["sequence"]
            notes["requests"] += self.requests is not None and matches(event, self.requests)
            notes["receipts"] += self.receipts is not None and matches(event, self.receipts)
            if matches(event, self.changes["match"]):
                notes["changes"].append(event)
        if scan.get("gap") or scan.get("complete") is False or len(notes["changes"]) > MAX_CHANGES:
            notes["complete"], notes["changes"] = False, notes["changes"][-MAX_CHANGES:]
        return notes

    def _earlier(self, events: Sequence[Mapping[str, Any]], context: Mapping[str, Any]) -> dict[str, Any] | None:
        """The watch's record of the run, when it covers everything before these events; else None."""
        notes = context.get("earlier")
        if type(notes) is not dict or notes.get("complete") is not True or not events:
            return None
        return notes if notes["through"] >= events[0]["sequence"] - 1 else None

    def _change_records(self, events: Sequence[Mapping[str, Any]], context: Mapping[str, Any],
                        requests: list, receipts: list, full_run: bool) -> list[dict[str, Any]]:
        spec, records = self.changes, []
        if spec is None:
            return records
        counted, notes = {"requests": len(requests), "receipts": len(receipts)}, self._earlier(events, context)
        before: list[Mapping[str, Any]] = []
        if notes is not None and not full_run:  # Z5c: the whole run's, as the watch counted it
            counted = {"requests": notes["requests"] + sum(1 for event in requests if event["sequence"] > notes["through"]),
                       "receipts": notes["receipts"] + sum(1 for event in receipts if event["sequence"] > notes["through"])}
            before = [event for event in notes["changes"] if event["sequence"] < events[0]["sequence"]]
            full_run = True
        for event in [*before, *events]:
            if not matches(event, spec["match"]):
                continue
            record = event.get("detail") or {}
            run = lookup(event, spec["run_path"])
            checks = {"approved": spec["approved"](event, {}), "run": run == context.get("run_id")}
            for name, (path, value) in spec["fixed"].items():
                checks[name] = lookup(event, path) == value
            checks["observed_request_scope"] = bool(requests) and all(
                all((context.get("run_id") if request_path == "$run" else lookup(request, request_path))
                    == lookup(event, record_path) for request_path, record_path in spec["scope"].items())
                for request in requests)
            bound = lookup(event, spec["bound"]["path"])
            checks["request_bound"] = (full_run and type(bound) is int and 0 < bound <= spec["bound"]["max"]
                                       and max(counted[kind] for kind in spec["bound"]["of"]) <= bound)
            records.append({"event_id": event["event_id"], "record": record, "checks": checks,
                            "scope_supported": all(checks.values()), "limitation": spec["limitation"]})
        return records

    def _failed(self, action: Mapping[str, Any], prediction: Mapping[str, Any], state: State, stopped: list,
                covered: bool, held: str, supported: bool) -> list[str]:
        if action["name"] == self.monitoring:
            return []
        failed = []
        if held == INCOMPLETE:
            failed.append("complete_run_history")
        if not supported:
            failed.append("mission_healthy")
        if prediction.get("already_in_effect"):
            failed.append("not_already_in_effect")
        if action["needs_suspicious"]:
            if not stopped:
                failed.append(self.suspicious_name)
            if covered:
                failed.append(self.covered_name)
        if action["requires"] is not None and not action["requires"]["check"](state):
            failed.append(action["requires"]["name"])
        return failed

    def compare(self, events: Sequence[Mapping[str, Any]], baseline: Mapping[str, Any], context: Mapping[str, Any]
                ) -> dict[str, Any]:
        """The comparison of every option on one capture.

        `context` has the state (`state`, or None when the control state is unavailable), the run
        (`run_id`, `latest_sequence`), what the capture covers of its window (`history`), the mission
        dependency records (`dependencies`), the frozen anomalies, and the system's `controls` as read
        (shown as is)."""
        state = context.get("state")
        full_run, held = len(events) == context["latest_sequence"], history_of(events, context)
        units, answered = self._answered(self.units(events, baseline, context.get("anomalies")), events, context)
        earlier = self._earlier(events, context) if not full_run else None
        requests = [e for e in events if self.requests is not None and matches(e, self.requests)]
        completed = [e for e in requests if self.completed is not None and matches(e, self.completed)]
        receipts = [e for e in events if self.receipts is not None and matches(e, self.receipts)]
        changes = self._change_records(events, context, requests, receipts, full_run)
        covered = any(change["scope_supported"] for change in changes)
        supported = state is not None and self.supported(state)
        dependencies = context.get("dependencies") or []
        reviewed = context.get("map")  # S5: a pinned map, or None
        candidates = []
        for action in [self.actions[0], *sorted((item for item in self.actions[1:] if item["repair"] is None),
                                                key=lambda item: item["rank"])]:
            name = action["name"]
            prediction = self.simulate(name, state)
            impact = self.impact(name, state, dependencies, reviewed)
            outcomes = self.simulate(name, state, units).get("flows", []) if prediction["status"] == "ok" else []
            stopped = [unit for unit, item in zip(units, outcomes) if item["open_before"] and not item["open_after"]]
            scoped = [unit for unit in units if name != self.monitoring and self.stops(name, unit)]
            failed = (self._failed(action, prediction, state, stopped, covered, held, supported)
                      if prediction["status"] == "ok" else ["control_state_available"])
            observed = action["target_observed"]
            candidates.append({
                "action": name, "target": action["target"], "disruption_rank": action["rank"],
                "exact_target_observed": (None if name == self.monitoring or observed is None else bool(scoped)
                                          if observed == "units" else any(matches(e, observed) for e in events)),
                "supporting_event_ids": ([event_id for unit in stopped for event_id in unit["event_ids"]]
                                         if action["needs_suspicious"] else []),
                "stops_flows": [self.unit_label(unit) for unit in stopped],
                "leaves_open": [item["flow"] for item in outcomes if item["open_after"]],
                "would_stop_observed_activity": bool(outcomes) and any(item["open_before"] for item in outcomes)
                                                and not any(item["open_after"] for item in outcomes),
                "enables": None, "mission_requirement_met": prediction.get("mission_requirement_met"),
                "affected_functions": [{"id": item["id"], "function": item["function"], "effect": item["effect"]}
                                       for item in impact.get("dependencies", []) if item["effect"] != "none"],
                "preconditions_hold": not failed, "failed_preconditions": failed,
                "executable": action["executable"], "could_stop": action["could_stop"],
                "mission_disruption": action["mission_disruption"],
                "limitations": impact.get("limitations", [])[:3]})
        self._plans(candidates)
        mapped = None
        if reviewed:
            _, effective = self._effective(dependencies, reviewed)

            def criticality(records: Any) -> dict[str, Any]:
                return ({str(record.get("function")): record.get("criticality") for record in records
                         if type(record) is dict} if type(records) is list else {})
            plain = {item["action"]: [hit for hit in self.impact(item["action"], state, dependencies).get(
                "dependencies", []) if hit["effect"] != "none"] for item in candidates}
            self._rank(candidates, criticality(effective), plain, criticality(dependencies))
            mapped = {"reviewed_on": reviewed.get("reviewed_on"),
                      "functions": [item["function"] for item in reviewed.get("functions") or []]}
        return {"policy_id": self.policy_id, "provisional": True, **({"map": mapped} if mapped else {}),
                "mission": {"mission_supported": supported}, "controls": context.get("controls"),
                "completed_request_ids": [e["event_id"] for e in completed],
                "suspicious_flows": [{**{field: unit[field] for field in self.unit_fields},
                                      "event_ids": list(unit["event_ids"][:12])} for unit in units],
                "suspicious_request_ids": [event_id for unit in units for event_id in unit["event_ids"]],
                "denied_or_failed_request_ids": [e["event_id"] for e in requests if e not in completed],
                "receipt_ids": [e["event_id"] for e in receipts], "change_records": changes,
                "request_count": len(requests), "full_run_in_window": full_run, "history": held,
                "changes_visible": full_run or self.changes is None or earlier is not None, "answered": answered,
                "candidates": candidates,
                # A reviewed model with no uncertainties of its own still names the one every prediction has.
                "uncertainties": [*(self.uncertainties or [self.limitation]), *([] if full_run else [
                    "Earlier run activity is outside the window; its approved changes and request counts are the "
                    "watch's own record of the run." if earlier is not None and self.changes is not None else
                    "Earlier run activity is outside the window; a run-wide request bound cannot be confirmed."]),
                    *([ANSWERED] if answered else []),
                    *(HISTORY_LIMITS[held] if held == PART_WINDOW else ()),
                    *([] if not mapped else [
                        f"Business functions and disruption ranks follow the map a person reviewed on "
                        f"{mapped['reviewed_on']}; each option keeps the manifest's order as its manifest_rank."])]}

    def _answered(self, units: list[dict[str, Any]], events: Sequence[Mapping[str, Any]], context: Mapping[str, Any]
                  ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Z5f: the units still to answer, and those left out: every event of theirs came before a verified
        control that stopped them, whose follow-up found them contained."""
        records = [item for item in context.get("answered") or () if item["action"] in self.by_name]
        number = {event["event_id"]: event["sequence"] for event in events} if records else {}
        left, out = [], []
        for unit in units:
            record = next((item for item in records if self.stops(item["action"], unit)
                           and all(number[event_id] < item["sequence"] for event_id in unit["event_ids"])), None)
            if record is None:
                left.append(unit)
            else:
                out.append({"action": record["action"], "target": self.by_name[record["action"]]["target"],
                            "unit": self.unit_label(unit), "control_event_id": record["control_event_id"],
                            "event_ids": list(unit["event_ids"][:12])})
        return left, out

    @staticmethod
    def _rank(candidates: list[dict[str, Any]], criticality: Mapping[str, Any], plain: Mapping[str, Any],
              reviewed_criticality: Mapping[str, Any]) -> None:
        """S5: with a pinned map, each option's rank moves by what the map changes in its business
        cost: the weight of the functions it interrupts by the map, less their weight by the
        manifest alone (mission 3, business 2, supporting 1; an unknown effect weighs like an
        interruption, a move to a backup 1). A map that agrees with the manifest changes no rank;
        ties keep the manifest's order, which each option keeps as `manifest_rank`."""
        def cost(affected: Any, weights: Mapping[str, Any]) -> int:
            return sum(CRITICALITY_WEIGHT.get(weights.get(hit["function"]), 2)
                       if hit["effect"] in ("interrupted", None) else 1 for hit in affected)
        ranked = sorted((item for item in candidates if item["disruption_rank"] != 0), key=lambda item: (
            item["disruption_rank"] + cost(item["affected_functions"], criticality)
            - cost(plain.get(item["action"], []), reviewed_criticality), item["disruption_rank"]))
        for position, item in enumerate(ranked, 1):
            item["manifest_rank"], item["disruption_rank"] = item["disruption_rank"], position

    def _plans(self, candidates: list[dict[str, Any]]) -> None:
        """A two-step plan: the first step enables the second when only the second would stop every
        suspicious unit, its requirement is all that stops it now, and no lighter action would do."""
        by_name = {item["action"]: item for item in candidates}
        for action in self.actions:
            requires = action["requires"]
            if not requires or not requires.get("enabled_by") or requires["enabled_by"] not in by_name:
                continue
            second, first = by_name[action["name"]], by_name[requires["enabled_by"]]
            if (second["would_stop_observed_activity"] and second["failed_preconditions"] == [requires["name"]]
                    and first["preconditions_hold"] and first["executable"]
                    and not any(item["would_stop_observed_activity"] and item["preconditions_hold"]
                                and item["executable"] for item in candidates
                                if item["action"] not in (second["action"], first["action"]))):
                first["enables"] = second["action"]
