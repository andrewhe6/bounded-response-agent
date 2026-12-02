"""The predictions of a comparison (CODE-4, from product/comparison.py): what each action would leave of the system's
state and flows, and what it would cost the business functions, by the manifest and by a pinned map."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

from product.flowgraph import may_match
from product.comparison_state import ModelState, State


class ModelPredictions(ModelState):
    """What the model predicts of an action: the state after it, and the functions it interrupts."""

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
        functions: dict[str, Any] = {}
        records: list[Any] = []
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
