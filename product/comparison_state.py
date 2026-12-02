"""What every part of the comparison's engine reads (CODE-4, from product/comparison.py): predicates over a control
state, event matches, and what the model holds once its reviewed data is validated."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Callable, Mapping

from product.detection.rules import PATH, lookup, same


NAME = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
State = Mapping[str, Any]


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


def _number(event: Mapping[str, Any]) -> int:
    return event["sequence"]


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


class ModelState:
    """What `Model` holds once it has validated its reviewed data (product/comparison.py), declared for the type
    checker so that each part of the model (its units, its predictions) reads it typed. Nothing here runs."""

    monitoring: str
    mission: Callable[[State], bool]
    # Each business function's predicate, and where it moves to (before, after, its effect's name), if it can.
    functions: dict[str, tuple[Callable[[State], bool], Any]]
    limitation: str
    actions: list[dict[str, Any]]
    by_name: dict[str, dict[str, Any]]
    unit_fields: list[str]
    sources: list[tuple[dict[str, Any], dict[str, Any]]]
    enrich: dict[str, tuple[Any, Any]]
    approved: dict[str, Any] | None
    anomalies: dict[str, Any] | None
    label: str
    unknown: str

    if TYPE_CHECKING:
        def open_under(self, unit: Mapping[str, Any], state: State) -> bool: ...
        def unit_label(self, unit: Mapping[str, Any]) -> str: ...
