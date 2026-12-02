"""The units of a comparison (CODE-4, from product/comparison.py): how suspicious activity groups into what a control
stops, from the events and the baseline, and which of them each action stops."""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from product.detection.rules import lookup
from product.comparison_state import ModelState, State, _unknown, matches


class ModelUnits(ModelState):
    """What the model knows of units: the rows the baseline approves, the units the events make, and which an
    action stops."""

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
