"""Declarative detection for contract systems (O6): a manifest's checks, computed fields and counters.

The detection rules themselves are reviewed data already (decision D16): a rule pack in the
reviewed baseline (`detection_rules`), evaluated by product/detection/rules.py, with the manifest's
`rules` as the default when the reference has none. A rule may name a *check*; for the warehouse a
check is code, for a contract system it is data here, combined from a small predicate library:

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
baseline are dotted. What a stateful check would add (a value first seen, a count in a window) is
the anomaly detector's job over the system's counters (A1, A2), configured here too.

Computed summary fields: `{"map": {"path", "values", "default"}}`, `{"format": {"path", "text",
"default"}}` (`{value}` in `text`) and `{"label": {"path"}}` (an action's label).
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from product.detection.anomaly import SeriesRule
from product.detection.rules import PATH, RulePack, lookup, same, text

NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
BASELINE_PATH = re.compile(r"^[a-z][a-z0-9_]{0,39}(\.[a-z][a-z0-9_]{0,39})?$")
MAX_CHECKS, MAX_CASES, MAX_DEPTH, MAX_ITEMS = 16, 6, 6, 8
Predicate = Callable[[Mapping[str, Any], Any], bool]


def _scalar(value: Any) -> bool:
    return value is None or type(value) in (bool, int) or (type(value) is str and len(value) <= 80)


def _baseline(view: Any, path: str) -> Any:
    return lookup(view if type(view) is dict else {}, path)


def predicate(spec: Any, depth: int = 0) -> Predicate:
    """A validated predicate over (event, baseline). ValueError if it is outside the library."""
    if depth > MAX_DEPTH or type(spec) is not dict or len(spec) != 1:
        raise ValueError("A predicate is one of equals, in, row, at_most, present, not, any or all.")
    (kind, body), = spec.items()
    if kind in {"any", "all"}:
        if type(body) is not list or not 1 <= len(body) <= MAX_ITEMS:
            raise ValueError(f"{kind} combines 1 to {MAX_ITEMS} predicates.")
        parts = [predicate(item, depth + 1) for item in body]
        combine = any if kind == "any" else all
        return lambda event, view: combine(part(event, view) for part in parts)
    if kind == "not":
        inner = predicate(body, depth + 1)
        return lambda event, view: not inner(event, view)
    if kind == "present":
        if type(body) is not str or not PATH.fullmatch(body):
            raise ValueError("present names one event path.")
        return lambda event, view: lookup(event, body) is not None
    if type(body) is not dict:
        raise ValueError(f"{kind} takes an object.")
    if kind == "row":
        fields = body.get("fields")
        if (set(body) != {"baseline", "fields"} or not BASELINE_PATH.fullmatch(str(body["baseline"]))
                or type(fields) is not dict or not 1 <= len(fields) <= 6):
            raise ValueError("row names a baseline table and 1 to 6 fields.")
        wanted: dict[str, tuple[str, Any]] = {}
        for column, source in fields.items():
            if not NAME.fullmatch(column):
                raise ValueError("A row field is a short lowercase name.")
            if type(source) is str and PATH.fullmatch(source):
                wanted[column] = ("path", source)
            elif type(source) is dict and set(source) == {"value"} and _scalar(source["value"]):
                wanted[column] = ("value", source["value"])
            else:
                raise ValueError("A row field is an event path or a {value}.")
        table = body["baseline"]

        def row(event: Mapping[str, Any], view: Any) -> bool:
            rows = _baseline(view, table)
            values = {column: lookup(event, source) if how == "path" else source
                      for column, (how, source) in wanted.items()}
            return type(rows) is list and any(type(item) is dict and all(
                same(item.get(column), value) for column, value in values.items()) for item in rows)
        return row
    path = body.get("path")
    if type(path) is not str or not PATH.fullmatch(path):
        raise ValueError(f"{kind} names one event path.")
    source = set(body) - {"path"}
    if source == {"value"} and _scalar(body["value"]):
        bound = lambda view: body["value"]  # noqa: E731
    elif source == {"baseline"} and BASELINE_PATH.fullmatch(str(body["baseline"])):
        bound = lambda view: _baseline(view, body["baseline"])  # noqa: E731
    else:
        raise ValueError(f"{kind} compares with one value or one baseline path.")
    if kind == "equals":
        return lambda event, view: lookup(event, path) == bound(view) and (
            "value" not in body or same(lookup(event, path), body["value"]))
    if kind == "in":
        return lambda event, view: type(bound(view)) is list and any(
            same(lookup(event, path), item) for item in bound(view))
    if kind == "at_most":
        def at_most(event: Mapping[str, Any], view: Any) -> bool:
            value, limit = lookup(event, path), bound(view)
            limit = limit if type(limit) is int else 0
            return type(value) is int and value <= limit
        return at_most
    raise ValueError(f"Unknown predicate {kind!r}.")


def check(spec: Any) -> Callable[[Mapping[str, Any], Any], str | None]:
    """A named check: the reason of the first case that holds, or None."""
    cases = spec.get("cases") if type(spec) is dict and set(spec) == {"cases"} else None
    if type(cases) is not list or not 1 <= len(cases) <= MAX_CASES:
        raise ValueError(f"A check is {{\"cases\": [...]}} with 1 to {MAX_CASES} cases.")
    compiled = []
    for case in cases:
        if (type(case) is not dict or set(case) != {"when", "reason"} or type(case["reason"]) is not str
                or not 0 < len(case["reason"]) <= 120):
            raise ValueError("A case has a predicate (when) and a reason of at most 120 characters.")
        compiled.append((predicate(case["when"]), case["reason"]))

    def run(event: Mapping[str, Any], view: Any) -> str | None:
        for holds, reason in compiled:
            if holds(event, view):
                return reason
        return None
    return run


def checks(spec: Any) -> dict[str, Callable[[Mapping[str, Any], Any], str | None]]:
    if type(spec) is not dict or len(spec) > MAX_CHECKS or not all(NAME.fullmatch(name) for name in spec):
        raise ValueError(f"checks names at most {MAX_CHECKS} checks.")
    return {name: check(body) for name, body in spec.items()}


def computed(spec: Any, label: Callable[[Any], str]) -> tuple[Callable[[Mapping[str, Any]], dict[str, str]], tuple[str, ...]]:
    """The computed summary fields and their names."""
    if type(spec) is not dict or len(spec) > 8 or not all(NAME.fullmatch(name) for name in spec):
        raise ValueError("computed names at most 8 fields.")
    makers: dict[str, Callable[[Mapping[str, Any]], str]] = {}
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
        if (not NAME.fullmatch(series) or type(rule) is not dict or set(rule) != {"new", "spike_floor", "drop_floor"}
                or type(rule["new"]) is not bool or any(rule[key] is not None and (type(rule[key]) not in (int, float)
                                                                                     or rule[key] < 0)
                                                        for key in ("spike_floor", "drop_floor"))):
            raise ValueError(f"counters.scope.{series} has new, spike_floor and drop_floor.")
        scope[series] = SeriesRule(new=rule["new"], spike_floor=None if rule["spike_floor"] is None
                                   else float(rule["spike_floor"]),
                                   drop_floor=None if rule["drop_floor"] is None else float(rule["drop_floor"]))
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
