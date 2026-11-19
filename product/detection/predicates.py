"""A small predicate library over one event and a reviewed baseline (O6, O7): reviewed data, no code.

A predicate is one JSON object:

- `{"equals": {"path": "detail.query", "value": "bulk_export"}}`, or `"baseline": "inventory_reads.table"`;
- `{"in": {"path": "detail.process", "baseline": "inventory_reads.readers"}}`: the value is in a
  baseline list;
- `{"row": {"baseline": "approved_flows", "fields": {"host": "detail.host", "approval": {"value": "approved"}}}}`:
  some row of a baseline table has all these fields;
- `{"at_most": {"path": "detail.rows", "baseline": "inventory_reads.max_rows"}}` (or `"value"`): an
  integer within a bound;
- `{"present": "detail.account"}`, and `not`, `any`, `all`.

Paths into the event and into the baseline are dotted; without a baseline nothing is in it.
`check` makes ordered cases with reasons of them. The contract connector's detection
(integrations/contract/detection.py) and the declarative comparison (product/comparison.py) use it.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from product.detection.rules import PATH, lookup, same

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


