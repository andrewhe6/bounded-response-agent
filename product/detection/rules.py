"""Detection rules as reviewed data (decision D16): a generic evaluator over a connector's rule pack.

A rule pack is a list of rule records, tried in order against one event; the first rule that fires
names the flag. One record:

    {"id": "R2", "kind": "alert", "title": "an upload on a flow the baseline doesn't approve",
     "match": {"event_type": "network_connection", "source_asset": "gateway"},
     "check": "flow_unapproved",
     "summary": "{detail.process}'s upload to {detail.destination} {outcome_text}; ..."}

- `match` compares event fields, named by dotted paths into the event, with one value or a list of
  values. Types count: `false` matches only a boolean.
- `check`, optional, names one of the connector's checks. Given the event and the baseline view, a
  check returns None when the reviewed baseline expects the event (the rule doesn't fire) or a short
  reason (it fires). Without a check, a match fires.
- `summary` fills `{path}` from the event (cut to 60 characters, or `{path|80}`), `{reason}` from
  the check, and the connector's computed fields (`{outcome_text}` and the like).

The rule pack is data: the reviewed baseline holds the one that runs, and a connector ships the same
pack as its default for when the reference is unavailable, so detection fails toward review. The
checks and computed fields stay code, named, so a pack can only combine what the connector offers.
A match is never proof of malicious intent: a flag only asks for an analysis.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Mapping, Sequence

KINDS = ("alert", "info")
RULE_KEYS = {"id", "kind", "title", "match", "summary"}
OPTIONAL_KEYS = {"check"}
ID = re.compile(r"^[A-Z][0-9]{1,2}$")
PATH = re.compile(r"^[a-z_]{1,40}(\.[a-z_]{1,40})?$")
PLACEHOLDER = re.compile(r"\{([a-z_]{1,40}(?:\.[a-z_]{1,40})?)(?:\|([0-9]{1,3}))?\}")
MAX_RULES, MAX_MATCH, MAX_VALUES, MAX_TEXT = 24, 6, 8, 240

Check = Callable[[Mapping[str, Any], Any], "str | None"]


def text(value: Any, limit: int = 60) -> str:
    """A field from untrusted evidence, cut short for a log line."""
    return str(value)[:limit] if value is not None else "?"


def lookup(event: Mapping[str, Any], path: str) -> Any:
    value: Any = event
    for part in path.split("."):
        if type(value) is not dict:
            return None
        value = value.get(part)
    return value


def same(value: Any, expected: Any) -> bool:
    return type(value) is type(expected) and value == expected


def _scalar(value: Any) -> bool:
    return (type(value) is str and 0 < len(value) <= 80) or type(value) in (bool, int)


class RulePack:
    """A validated rule pack over one connector's checks and computed fields."""

    def __init__(self, rules: Sequence[Mapping[str, Any]], checks: Mapping[str, Check],
                 fields: Callable[[Mapping[str, Any]], Mapping[str, str]], field_names: Sequence[str]) -> None:
        self.checks, self.fields, self.field_names = dict(checks), fields, frozenset(field_names)
        if type(rules) not in (list, tuple) or not 1 <= len(rules) <= MAX_RULES:
            raise ValueError("A rule pack holds 1 to 24 rules.")
        for rule in rules:
            self._validate(rule)
        self.rules = tuple(dict(rule) for rule in rules)

    def _validate(self, rule: Any) -> None:
        if type(rule) is not dict or not RULE_KEYS <= set(rule) or set(rule) - RULE_KEYS - OPTIONAL_KEYS:
            raise ValueError("A rule has missing or unknown fields.")
        if type(rule["id"]) is not str or not ID.fullmatch(rule["id"]) or rule["kind"] not in KINDS:
            raise ValueError("A rule needs an ID like R2 and a kind, alert or info.")
        for key in ("title", "summary"):
            if type(rule[key]) is not str or not 0 < len(rule[key]) <= MAX_TEXT:
                raise ValueError(f"A rule's {key} must be 1-240 characters.")
        match = rule["match"]
        if type(match) is not dict or not 1 <= len(match) <= MAX_MATCH or "event_type" not in match:
            raise ValueError("A rule matches an event type and at most five more fields.")
        for path, expected in match.items():
            values = expected if type(expected) is list else [expected]
            if (not PATH.fullmatch(path) or not 1 <= len(values) <= MAX_VALUES
                    or not all(_scalar(value) for value in values)):
                raise ValueError(f"A rule's match on {path} is malformed.")
        if "check" in rule and rule["check"] not in self.checks:
            raise ValueError(f"A rule names a check the connector doesn't offer: {rule['check']}.")
        for name, _limit in PLACEHOLDER.findall(rule["summary"]):
            if name == "reason" and "check" not in rule:
                raise ValueError("Only a rule with a check can say its reason.")
        stripped = PLACEHOLDER.sub("", rule["summary"])
        if "{" in stripped or "}" in stripped:
            raise ValueError("A rule's summary has a malformed placeholder.")

    @property
    def titles(self) -> dict[str, str]:
        """Each rule ID with its first title, in the pack's order."""
        titles: dict[str, str] = {}
        for rule in self.rules:
            titles.setdefault(rule["id"], rule["title"])
        return titles

    def classify(self, event: Mapping[str, Any], view: Any) -> tuple[str, str, str] | None:
        """The rule an event matches, as (rule ID, kind, summary), or None."""
        for rule in self.rules:
            if not all(any(same(lookup(event, path), value) for value in (expected if type(expected) is list
                                                                           else [expected]))
                       for path, expected in rule["match"].items()):
                continue
            reason = None
            if "check" in rule:
                reason = self.checks[rule["check"]](event, view)
                if reason is None:
                    continue
            return rule["id"], rule["kind"], self.render(rule["summary"], event, reason)
        return None

    def render(self, summary: str, event: Mapping[str, Any], reason: str | None) -> str:
        computed = self.fields(event)

        def fill(found: re.Match) -> str:
            name, limit = found[1], int(found[2] or 60)
            if name == "reason":
                return reason or ""
            if name in self.field_names:
                return computed.get(name, "")
            return text(lookup(event, name), limit)

        return PLACEHOLDER.sub(fill, summary)
