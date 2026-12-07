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

**What the watch carried over (D48, product/carried.py).** A unit already answered is left out, and
`answered` lists what was; a change older than the window still covers its activity.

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

**Where the engine is (CODE-4).** `Model` is here: it validates its reviewed data and computes the comparison. Its
units are `comparison_units.py`, its predictions `comparison_predictions.py`, and what every part reads (predicates
over a control state, event matches, the model's validated data, declared for the type checker)
`comparison_state.py`.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from product import carried
from product.detection.predicates import predicate as event_predicate
from product.detection.rules import PATH, lookup
# The engine's shared language, the units and the predictions are in modules of their own (CODE-4).
from product.comparison_predictions import ModelPredictions
from product.comparison_state import NAME, State, _match, _number, matches, state_predicate
from product.comparison_units import ModelUnits

# What a capture covers of its window (D45): every event of the run; every event of the window, of a
# longer run; only the window's newest events, because the system no longer holds its oldest; or
# not enough to say.
EARLIER_UNSEEN = "Earlier run activity is outside the window; a run-wide request bound cannot be confirmed."
EARLIER_KEPT = ("Earlier run activity is outside the window; its approved changes and request counts are the watch's "
                "own record of the run.")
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


def less_disruptive_eligible(checked: Mapping[str, Any], chosen: Any, rank: str = "disruption_rank") -> list[str]:
    """Eligible, executable options that would stop the activity and rank below the chosen action.
    `rank` may name the manifest's own order (`manifest_rank`, S5) where a pinned map reordered them."""
    def place(item: Mapping[str, Any]) -> Any:
        return item.get(rank, item["disruption_rank"])
    mine = place(next(item for item in checked["candidates"] if item["action"] == chosen))
    return [item["action"] for item in checked["candidates"]
            if item["preconditions_hold"] and item["executable"] and item["would_stop_observed_activity"]
            and place(item) < mine]


# S5: how much each business function's interruption weighs when a pinned map ranks the options.
CRITICALITY_WEIGHT: dict[Any, int] = {"mission": 3, "business": 2, "supporting": 1}


# ----- predicates over a control state -----


class Model(ModelUnits, ModelPredictions):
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
        self.actions: list[dict[str, Any]] = [{"name": monitoring, "target": "", "rank": 0, "executable": True, "stops": [],
                         "needs_suspicious": False, "requires": None, "target_observed": None, "repair": None,
                         "could_stop": "No behavior is stopped.", "mission_disruption": "No additional disruption."}]
        for action in actions:
            self.actions.append(self._action(action))
        self.by_name: dict[str, dict[str, Any]] = {action["name"]: action for action in self.actions}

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

    # ----- the comparison -----

    def carry(self, notes: Any, scan: Mapping[str, Any]) -> dict[str, Any] | None:
        """Z5c: what the watch keeps of a run from each scan (product/carried.py); None when the model has
        no approved changes."""
        changes = self.changes
        if changes is None:
            return None
        return carried.add(notes, scan, number=_number, change=lambda event: matches(event, changes["match"]),
                           request=lambda event: self.requests is not None and matches(event, self.requests),
                           receipt=lambda event: self.receipts is not None and matches(event, self.receipts))

    def _change_records(self, events: Sequence[Mapping[str, Any]], context: Mapping[str, Any],
                        requests: list, receipts: list, full_run: bool) -> list[dict[str, Any]]:
        spec = self.changes
        records: list[dict[str, Any]] = []
        if spec is None:
            return records
        counted, notes = {"requests": len(requests), "receipts": len(receipts)}, carried.before(
            context.get("earlier"), events, _number)
        before: list[Mapping[str, Any]] = []
        if notes is not None and not full_run:  # Z5c: the whole run's, as the watch counted it
            counted = carried.counted(notes, requests, receipts, _number)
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
        state: Any = context.get("state")
        full_run, held = len(events) == context["latest_sequence"], history_of(events, context)
        # FIX-15: Bounded Response's own control and probe events are no activity: no unit is made of them
        mine = set(context.get("own") or ())
        activity = [event for event in events if event.get("event_id") not in mine] if mine else events
        units, answered = self._answered(self.units(activity, baseline, context.get("anomalies")), events, context)
        earlier = carried.before(context.get("earlier"), events, _number) if not full_run else None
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
                    EARLIER_KEPT if earlier is not None and self.changes is not None else EARLIER_UNSEEN]),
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
        interruption, a move to a backup 1). A map that agrees with the manifest changes no rank, and
        options of the same cost keep one rank (OPT-2: a system may offer several at one disruption);
        ties keep the manifest's order, which each option keeps as `manifest_rank`."""
        def cost(affected: Any, weights: Mapping[str, Any]) -> int:
            return sum(CRITICALITY_WEIGHT.get(weights.get(hit["function"]), 2)
                       if hit["effect"] in ("interrupted", None) else 1 for hit in affected)
        def key(item: dict[str, Any]) -> int:
            return int(item["disruption_rank"] + cost(item["affected_functions"], criticality)
                       - cost(plain.get(item["action"], []), reviewed_criticality))
        keyed = sorted(((key(item), item) for item in candidates if item["disruption_rank"] != 0),
                       key=lambda pair: (pair[0], pair[1]["disruption_rank"]))
        moved = any(value != item["disruption_rank"] for value, item in keyed)
        rank, last = 0, None
        for value, item in keyed:
            if value != last:  # a new cost: the next rank
                rank, last = rank + 1, value
            item["manifest_rank"] = item["disruption_rank"]
            if moved:
                item["disruption_rank"] = rank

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
