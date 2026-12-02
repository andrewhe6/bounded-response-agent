"""Declarative detection for contract systems (O6): a manifest's checks, computed fields and counters.

The detection rules themselves are reviewed data already (decision D16): a rule pack in the
reviewed baseline (`detection_rules`), evaluated by product/detection/rules.py, with the manifest's
`rules` as the default when the reference has none. A rule may name a *check*; for the warehouse a
check is code, for a contract system it is data here, combined from the predicate library in
product/detection/predicates.py:

- `{"equals": {"path": "detail.query", "value": "bulk_export"}}`, or `"baseline": "inventory_reads.table"`;
- `{"in": {"path": "detail.process", "baseline": "inventory_reads.readers"}}`: the value is in a
  baseline list;
- `{"row": {"baseline": "approved_flows", "fields": {"host": "detail.host", "approval": {"value": "approved"}}}}`:
  some row of a baseline table has all these fields;
- `{"at_most": {"path": "detail.rows", "baseline": "inventory_reads.max_rows"}}` (or `"value"`): an
  integer within a bound;
- `{"present": "detail.account"}`, and `not`, `any`, `all`.

A check is `{"cases": [{"when": <predicate>, "reason": "..."}, ...]}`: the first case that holds
gives the reason the rule fires; none holding means the baseline expects the event. Without a
baseline nothing is in it, so detection fails toward review. Paths into an event and into the
baseline are dotted. A count of matching events in a window is a rule's `threshold`, and the
standard rules (repeated failed sign-ins) are included by name (product/detection/rules.py, Q10b);
a learned rate or a reviewed limit over the system's counters is the anomaly detector's job (A1,
A2), configured here too.

Computed summary fields: `{"map": {"path", "values", "default"}}`, `{"format": {"path", "text",
"default"}}` (`{value}` in `text`) and `{"label": {"path"}}` (an action's label).
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from product.detection.anomaly import SeriesRule
from product.detection.predicates import MAX_CHECKS, NAME, check, predicate  # noqa: F401 - predicate is re-exported
from product.detection.rules import PATH, RulePack, lookup, text
from product.techniques import limit_tags, tags as technique_tags


def checks(spec: Any) -> dict[str, Callable[[Mapping[str, Any], Any], str | None]]:
    if type(spec) is not dict or len(spec) > MAX_CHECKS or not all(NAME.fullmatch(name) for name in spec):
        raise ValueError(f"checks names at most {MAX_CHECKS} checks.")
    return {name: check(body) for name, body in spec.items()}


def computed(spec: Any, label: Callable[[Any], str]) -> tuple[Callable[[Mapping[str, Any]], dict[str, str]], tuple[str, ...]]:
    """The computed summary fields and their names."""
    if type(spec) is not dict or len(spec) > 8 or not all(NAME.fullmatch(name) for name in spec):
        raise ValueError("computed names at most 8 fields.")
    makers: dict[str, Callable[[Mapping[str, Any]], str]] = {}
    value: Any  # one field's specification, as the manifest gives it
    for name, body in spec.items():
        kind, value = next(iter(body.items())) if type(body) is dict and len(body) == 1 else (None, None)
        path = value.get("path") if type(value) is dict else None
        if type(path) is not str or not PATH.fullmatch(path):
            raise ValueError(f"Computed field {name} needs an event path.")
        if kind == "map" and set(value) == {"path", "values", "default"} and type(value["values"]) is dict \
                and all(type(item) is str and len(item) <= 80 for item in (*value["values"].values(), value["default"])):
            makers[name] = (lambda v: lambda event: v["values"].get(lookup(event, v["path"]), v["default"]))(value)
        elif kind == "format" and set(value) == {"path", "text", "default"} and type(value["text"]) is str \
                and type(value["default"]) is str and "{value}" in value["text"] and len(value["text"]) <= 80:
            makers[name] = (lambda v: lambda event: v["default"] if lookup(event, v["path"]) is None
                            else v["text"].replace("{value}", text(lookup(event, v["path"]))))(value)
        elif kind == "label" and set(value) == {"path"}:
            makers[name] = (lambda v: lambda event: label(lookup(event, v["path"])))(value)
        else:
            raise ValueError(f"Computed field {name} is a map, a format or a label.")
    return (lambda event: {name: make(event) for name, make in makers.items()}), tuple(makers)


def counters(spec: Any) -> tuple[dict[str, SeriesRule], dict[str, tuple[str, ...]], dict[str, dict[str, str]]]:
    """The anomaly detector's view of the counters: the scope, the labels to ignore, the wording."""
    if type(spec) is not dict or set(spec) - {"scope", "ignore", "describe"}:
        raise ValueError("counters has scope, ignore and describe.")
    scope = {}
    for series, rule in (spec.get("scope") or {}).items():
        if (not NAME.fullmatch(series) or type(rule) is not dict
                or set(rule) - {"techniques"} != {"new", "spike_floor", "drop_floor"}
                or type(rule["new"]) is not bool or any(rule[key] is not None and (type(rule[key]) not in (int, float)
                                                                                     or rule[key] < 0)
                                                        for key in ("spike_floor", "drop_floor"))):
            raise ValueError(f"counters.scope.{series} has new, spike_floor and drop_floor, and may list techniques.")
        scope[series] = SeriesRule(new=rule["new"], spike_floor=None if rule["spike_floor"] is None
                                   else float(rule["spike_floor"]),
                                   drop_floor=None if rule["drop_floor"] is None else float(rule["drop_floor"]),
                                   techniques=technique_tags(rule["techniques"], where=f"counters.scope.{series}")
                                   if "techniques" in rule else None)
    ignore = {}
    for label_name, values in (spec.get("ignore") or {}).items():
        if not NAME.fullmatch(label_name) or type(values) is not list or not all(type(v) is str for v in values):
            raise ValueError("counters.ignore maps a label to the values that mark a control's effect.")
        ignore[label_name] = tuple(values)
    describe = {}
    for series, body in (spec.get("describe") or {}).items():
        if (not NAME.fullmatch(series) or type(body) is not dict or set(body) != {"text", "unit"}
                or type(body["text"]) is not str or len(body["text"]) > 120 or not NAME.fullmatch(str(body["unit"]))):
            raise ValueError(f"counters.describe.{series} has a text and a unit.")
        describe[series] = dict(body)
    return scope, ignore, describe


def describe_series(describe: Mapping[str, Mapping[str, str]], name: str, labels: Mapping[str, str]) -> tuple[str, str]:
    body = describe.get(name)
    if body is None:
        return name, "counts"
    words = re.sub(r"\{([a-z][a-z0-9_]{0,39})\}", lambda found: text(labels.get(found[1]), 60), body["text"])
    return words, body["unit"]


class Detection:
    """One manifest's detection: its checks, computed fields, default pack and counters."""

    def __init__(self, data: Mapping[str, Any], label: Callable[[Any], str]) -> None:
        self.checks = checks(data.get("checks", {}))
        self.fields, self.field_names = computed(data.get("computed", {}), label)
        self.default = RulePack(data["rules"], self.checks, self.fields, self.field_names) if data.get("rules") else None
        self.scope, self.ignore, self.describe = counters(data.get("counters", {}))
        self._compiled: dict[str, RulePack] = {}

    def pack(self, baseline: Any) -> RulePack | None:
        """The reviewed baseline's rule pack, compiled once per content; else the manifest's default.
        A pack that doesn't validate falls back to the default: detection never goes silent."""
        rules = baseline.get("detection_rules") if type(baseline) is dict else None
        if not rules:
            return self.default
        key = json.dumps(rules, sort_keys=True)
        if key not in self._compiled:
            try:
                compiled = RulePack(rules, self.checks, self.fields, self.field_names)
            except ValueError:
                return self.default
            self._compiled = {key: compiled}
        return self._compiled[key]

    def classify(self, event: Mapping[str, Any], baseline: Any) -> tuple[str, str, str] | None:
        pack = self.pack(baseline)
        return pack.classify(event, baseline if type(baseline) is dict else {}) if pack is not None else None

    def techniques(self, baseline: Any) -> dict[str, dict[str, tuple[str, ...] | None]]:
        """Section T (D50): the techniques each rule, counted series and reviewed limit lists (None: not
        reviewed for techniques; (): an explicit none)."""
        pack = self.pack(baseline)
        limits = baseline.get("metric_limits") if type(baseline) is dict else None
        return {"rules": pack.techniques if pack is not None else {},
                "series": {name: rule.techniques for name, rule in self.scope.items()},
                "limits": limit_tags(limits)}
