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
- `threshold`, optional (revision 9, Q10b), makes the rule count repeats: `{"count": 5, "seconds": 60,
  "by": "detail.address"}` fires at the event that brings the matching events of one group (the
  value at `by`) within `seconds` to `count`, and then not again for that group until the window
  has passed. Its summary may say `{repeat_count}` and `{repeat_seconds}`. Counting goes by event ID
  and event time, so judging an event twice (the dashboard looks again) counts nothing twice.

A pack may also include a standard rule by name (`{"standard": "repeated_failed_logins"}`, with an
optional `threshold` of its own): reviewed detection for the agent contract's standard event types
(a `login`), the same for every source that reports them (`STANDARD_RULES`).

A threshold may count distinct values instead (T7): `"distinct": "detail.address"` fires when one
group's matching events within `seconds` hold `count` different addresses (one account tried from
many). `after`, optional (T7), fires a rule only when the event follows repeated others: `{"count": 3,
"seconds": 600, "match": {"outcome": ["denied", "failed"]}, "by": ["detail.user", "detail.address"]}`
fires at an event (a sign-in that succeeded, say) that `count` events of the same type matching `match`,
with the same value at one of the `by` paths, came before within `seconds`. Its summary may say
`{preceded_count}` and `{preceded_seconds}`. Every event judged is remembered for it, whichever rule
names its flag.

`except`, optional (USE-5, D76), lists up to 20 exact matches the reviewed baseline expects, each like `match`
but of one value a field (one to eight fields): an event that matches one is never flagged by this rule, and never
counts toward its threshold. A person adds one only through the review (D27), from a suggestion the dashboard makes
of flags marked expected; a standard rule's entry may carry its own.

`techniques`, optional (section T, D50), lists the ATT&CK techniques of the vetted subset
(product/techniques.py) that a match is consistent with, or `[]` for an explicit none; a rule without
it isn't reviewed for techniques yet. A standard rule carries its own. A tag is evidence to weigh,
never proof of intent and never authority: it changes no flag, action, tier or grant.

The rule pack is data: the reviewed baseline holds the one that runs, and a connector ships the same
pack as its default for when the reference is unavailable, so detection fails toward review. The
checks and computed fields stay code, named, so a pack can only combine what the connector offers.
A match is never proof of malicious intent: a flag only asks for an analysis.
"""

from __future__ import annotations

import re
from collections import OrderedDict
from datetime import datetime, timedelta
from typing import Any, Callable, Mapping, Sequence

from product.techniques import tags as technique_tags

KINDS = ("alert", "info")
RULE_KEYS = {"id", "kind", "title", "match", "summary"}
OPTIONAL_KEYS = {"check", "threshold", "techniques", "after", "except"}
MAX_EXCEPT, MAX_EXCEPT_FIELDS = 20, 8  # USE-5 (D76): a rule's reviewed exceptions, each an exact match
ID = re.compile(r"^[A-Z][0-9]{1,2}$")
PATH = re.compile(r"^[a-z_]{1,40}(\.[a-z_]{1,40})?$")
PLACEHOLDER = re.compile(r"\{([a-z_]{1,40}(?:\.[a-z_]{1,40})?)(?:\|([0-9]{1,3}))?\}")
MAX_RULES, MAX_MATCH, MAX_VALUES, MAX_TEXT = 24, 6, 8, 240
MAX_GROUPS, MAX_KEPT = 256, 1000          # a threshold rule's groups, and the events it keeps per group
HORIZON = timedelta(hours=1)              # how long a group keeps its events: longer than any capture's window

# OPT-5b (D82): watch closer. For a reviewed time, the threshold rules count the flagged units' groups (an address, a
# client, an account) against a lower count: `percent` of the rule's own, at least 2. It holds only for events whose
# own time falls between `since` and `until`, so judging an event again gives the same answer (a capture's comparison
# is computed again before a grant), and it ends by itself. One instance serves one system (D22), so the table is the
# process's; the watch sets it and clears it.
CLOSER: dict[str, tuple[int, datetime, datetime]] = {}


def watch_closer(values: Sequence[str], percent: int, since: datetime, until: datetime) -> None:
    """Lower the thresholds for these group values between two moments (OPT-5b); percent is 50 to 100."""
    if not 50 <= percent <= 100 or until <= since:
        raise ValueError("Watch closer lowers a threshold to 50 to 100 percent, for a time that ends.")
    for value in values:
        if _scalar(value):
            CLOSER[str(value)] = (percent, since, until)


def closer_end(values: Sequence[str] | None = None) -> None:
    """End watching closer, for these values or all."""
    for value in list(CLOSER) if values is None else [str(item) for item in values]:
        CLOSER.pop(value, None)


def _closer_count(count: int, value: str, moment: datetime) -> int:
    held = CLOSER.get(value)
    if held is None or not held[1] <= moment < held[2]:
        return count
    return max(2, -(-count * held[0] // 100))
REPEAT_FIELDS = ("repeat_count", "repeat_seconds")
PRECEDED_FIELDS = ("preceded_count", "preceded_seconds")

# The standard rules (revision 9, Q10b, D32): reviewed detection for the agent contract's standard
# event types, which a pack includes by name instead of copying, so one rule reads every source that
# reports the event. The S IDs are theirs.
STANDARD_RULES: dict[str, dict[str, Any]] = {
    "repeated_failed_logins": {
        "id": "S1", "kind": "alert", "title": "repeated failed sign-ins from one address",
        "match": {"event_type": "login", "outcome": ["denied", "failed"]},
        "threshold": {"count": 5, "seconds": 60, "by": "detail.address"},
        "summary": "{repeat_count} failed sign-ins from {detail.address} within {repeat_seconds} seconds on "
                   "{source_asset}, the latest as {detail.user}",
        "techniques": ["T1110"]},
    # T7: a sign-in that succeeds after repeated failures of the same account or from the same address.
    "success_after_failures": {
        "id": "S2", "kind": "alert", "title": "a sign-in that succeeded after repeated failures",
        "match": {"event_type": "login", "outcome": "allowed"},
        "after": {"count": 3, "seconds": 600, "match": {"outcome": ["denied", "failed"]},
                  "by": ["detail.user", "detail.address"]},
        "summary": "a sign-in as {detail.user} from {detail.address} succeeded on {source_asset} after "
                   "{preceded_count} failed sign-ins within {preceded_seconds} seconds",
        "techniques": ["T1110", "T1078"]},
    # T7: one account tried from many addresses, which S1 can't see because it counts by address.
    "one_account_many_addresses": {
        "id": "S3", "kind": "alert", "title": "one account's failed sign-ins from many addresses",
        "match": {"event_type": "login", "outcome": ["denied", "failed"]},
        "threshold": {"count": 4, "seconds": 300, "by": "detail.user", "distinct": "detail.address"},
        "summary": "failed sign-ins as {detail.user} from {repeat_count} addresses within {repeat_seconds} seconds "
                   "on {source_asset}, the latest from {detail.address}",
        "techniques": ["T1110"]},
    # T7: one client's repeated refused or failed web requests (an adapter's `http_request` events).
    "repeated_refused_requests": {
        "id": "S4", "kind": "alert", "title": "one client's repeated refused or failed requests",
        "match": {"event_type": "http_request", "outcome": ["denied", "failed"]},
        "threshold": {"count": 20, "seconds": 60, "by": "detail.client"},
        "summary": "{repeat_count} refused or failed requests from {detail.client} within {repeat_seconds} seconds "
                   "on {source_asset}, the latest {detail.method} {detail.path|80}",
        "techniques": ["T1595.003", "T1190", "T1110"]},
}
STANDARD_IDS = frozenset(rule["id"] for rule in STANDARD_RULES.values())


def standard(rule: Any) -> Any:
    """A pack entry with a standard rule's name, as the rule it names; any other entry unchanged."""
    if type(rule) is not dict or "standard" not in rule:
        return rule
    if set(rule) - {"standard", "threshold", "except"} or rule["standard"] not in STANDARD_RULES:
        raise ValueError(f"A standard rule entry names one of {', '.join(STANDARD_RULES)}, and may set its threshold "
                         "and its exceptions.")
    return {**STANDARD_RULES[rule["standard"]], **{key: rule[key] for key in ("threshold", "except") if key in rule}}


def _moment(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")) if type(value) is str else None
    except ValueError:
        return None


class _Repeats:
    """One threshold rule's counts: each group's matching events, by event ID and time, at most
    MAX_GROUPS groups (the least recently seen goes first), each kept for an hour. The answer for an
    event depends on the events in the window that ends at its time, never on the order events
    were judged in, and every event a group fired at fires again when judged again (a capture's
    comparison is computed again before a grant: Q12)."""

    def __init__(self, threshold: Mapping[str, Any]) -> None:
        self.count, self.by, self.distinct = threshold["count"], threshold["by"], threshold.get("distinct")
        self.window = timedelta(seconds=threshold["seconds"])
        self.groups: OrderedDict[str, dict[str, datetime]] = OrderedDict()
        self.values: dict[str, dict[str, str]] = {}         # T7: group -> event -> its distinct value
        self.fired: dict[str, dict[str, datetime]] = {}     # group -> the events it fired at, and when

    def judge(self, event: Mapping[str, Any]) -> int | None:
        """How many events of the group fall in the window if this event fires the rule; else None."""
        key, moment, event_id = lookup(event, self.by), _moment(event.get("timestamp")), event.get("event_id")
        if not _scalar(key) or moment is None or type(event_id) is not str:
            return None  # an event that can't be grouped or placed in time is never counted
        value = lookup(event, self.distinct) if self.distinct else None
        if self.distinct and not _scalar(value):
            return None  # nothing to count as distinct
        name = str(key)
        group = self.groups.pop(name, {})
        group[event_id] = moment
        self.groups[name] = group
        if self.distinct:
            self.values.setdefault(name, {})[event_id] = str(value)
        while len(self.groups) > MAX_GROUPS:
            gone = self.groups.popitem(last=False)[0]
            self.fired.pop(gone, None)
            self.values.pop(gone, None)
        newest = max(group.values())
        horizon = max(HORIZON, 2 * self.window)
        for old in [item for item, when in group.items() if when <= newest - horizon]:
            del group[old]
        while len(group) > MAX_KEPT:
            del group[min(group, key=group.__getitem__)]
        if self.distinct:
            values = self.values.get(name, {})
            for old in [item for item in values if item not in group]:
                del values[old]
            within = len({values[item] for item, when in group.items() if moment - self.window < when <= moment
                          and item in values})
        else:
            within = sum(1 for when in group.values() if moment - self.window < when <= moment)
        fired = self.fired.setdefault(name, {})
        if event_id in fired:
            return within
        if within < _closer_count(self.count, name, moment) or any(abs(moment - when) < self.window for when in fired.values()):
            return None
        fired[event_id] = moment
        for old in [item for item, when in fired.items() if when <= newest - horizon]:
            del fired[old]
        return within

class _Preceded:
    """T7: a rule's `after`: the events of the same type that match `after.match`, remembered by each `by`
    path's value (every event judged, whichever rule names its flag), and how many came before an event
    within `seconds`. Like `_Repeats`, it goes by event ID and time, so judging an event twice counts nothing
    twice, and at most MAX_GROUPS values per path are kept, for an hour."""

    def __init__(self, event_type: Any, after: Mapping[str, Any]) -> None:
        self.event_type, self.match = event_type, dict(after["match"])
        self.count, self.by = after["count"], tuple(after["by"])
        self.window = timedelta(seconds=after["seconds"])
        self.seen: dict[str, OrderedDict[str, dict[str, datetime]]] = {path: OrderedDict() for path in self.by}

    def remember(self, event: Mapping[str, Any]) -> None:
        moment, event_id = _moment(event.get("timestamp")), event.get("event_id")
        if moment is None or type(event_id) is not str or not _matches(event, {"event_type": self.event_type,
                                                                               **self.match}):
            return
        for path in self.by:
            value = lookup(event, path)
            if not _scalar(value):
                continue
            groups = self.seen[path]
            group = groups.pop(str(value), {})
            group[event_id] = moment
            for old in [item for item, when in group.items() if when <= moment - max(HORIZON, 2 * self.window)]:
                del group[old]
            while len(group) > MAX_KEPT:
                del group[min(group, key=group.__getitem__)]
            groups[str(value)] = group
            while len(groups) > MAX_GROUPS:
                groups.popitem(last=False)

    def judge(self, event: Mapping[str, Any]) -> int | None:
        """How many matching events came before this one within the window, at the `by` path where most
        did, if that is at least `count`; else None."""
        moment = _moment(event.get("timestamp"))
        if moment is None:
            return None
        best, needed = 0, self.count
        for path in self.by:
            value = lookup(event, path)
            if not _scalar(value):
                continue
            group = self.seen[path].get(str(value)) or {}
            best = max(best, sum(1 for when in group.values() if moment - self.window <= when <= moment))
            needed = min(needed, _closer_count(self.count, str(value), moment))
        return best if best >= needed else None


def _matches(event: Mapping[str, Any], match: Mapping[str, Any]) -> bool:
    return all(any(same(lookup(event, path), value) for value in (expected if type(expected) is list else [expected]))
               for path, expected in match.items())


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
        if any(type(rule) is dict and "standard" not in rule and rule.get("id") in STANDARD_IDS for rule in rules):
            raise ValueError(f"Rule IDs {', '.join(sorted(STANDARD_IDS))} are the standard rules'.")
        rules = [standard(rule) for rule in rules]
        for rule in rules:
            self._validate(rule)
        self.rules = tuple(dict(rule) for rule in rules)
        self.repeats = tuple(_Repeats(rule["threshold"]) if "threshold" in rule else None for rule in self.rules)
        self.preceded = tuple(_Preceded(rule["match"]["event_type"], rule["after"]) if "after" in rule else None
                              for rule in self.rules)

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
        exceptions = rule.get("except")
        if exceptions is not None and (
                type(exceptions) is not list or not 1 <= len(exceptions) <= MAX_EXCEPT
                or not all(type(item) is dict and 1 <= len(item) <= MAX_EXCEPT_FIELDS
                           and all(type(path) is str and PATH.fullmatch(path) and _scalar(value)
                                   for path, value in item.items()) for item in exceptions)):
            raise ValueError(f"A rule's except lists 1 to {MAX_EXCEPT} exact matches of 1 to {MAX_EXCEPT_FIELDS} fields each.")
        if "techniques" in rule:
            technique_tags(rule["techniques"], where=f"Rule {rule['id']}")
        if "check" in rule and rule["check"] not in self.checks:
            raise ValueError(f"A rule names a check the connector doesn't offer: {rule['check']}.")
        threshold = rule.get("threshold")
        if threshold is not None and (
                type(threshold) is not dict or set(threshold) - {"distinct"} != {"count", "seconds", "by"}
                or ("distinct" in threshold and (type(threshold["distinct"]) is not str
                                                 or not PATH.fullmatch(threshold["distinct"])))
                or type(threshold["count"]) is not int or not 2 <= threshold["count"] <= 1000
                or type(threshold["seconds"]) is not int or not 1 <= threshold["seconds"] <= 86400
                or type(threshold["by"]) is not str or not PATH.fullmatch(threshold["by"])):
            raise ValueError("A rule's threshold counts 2 to 1000 matching events of one group (an event path) "
                             "within 1 to 86400 seconds, or their distinct values at one path.")
        after = rule.get("after")
        if after is not None and (
                type(after) is not dict or set(after) != {"count", "seconds", "match", "by"} or threshold is not None
                or type(after["count"]) is not int or not 2 <= after["count"] <= 1000
                or type(after["seconds"]) is not int or not 1 <= after["seconds"] <= 86400
                or type(after["match"]) is not dict or not 1 <= len(after["match"]) <= 4 or "event_type" in after["match"]
                or not all(PATH.fullmatch(path) and all(_scalar(value) for value in (expected if type(expected) is list
                                                                                      else [expected]))
                           for path, expected in after["match"].items())
                or type(after["by"]) is not list or not 1 <= len(after["by"]) <= 3
                or not all(type(path) is str and PATH.fullmatch(path) for path in after["by"])):
            raise ValueError("A rule's after counts 2 to 1000 earlier events of its type that match 1 to 4 fields, "
                             "by 1 to 3 event paths, within 1 to 86400 seconds; a rule has a threshold or an after.")
        for name, _limit in PLACEHOLDER.findall(rule["summary"]):
            if name == "reason" and "check" not in rule:
                raise ValueError("Only a rule with a check can say its reason.")
            if name in REPEAT_FIELDS and threshold is None:
                raise ValueError("Only a rule with a threshold can say how many repeats it counted.")
            if name in PRECEDED_FIELDS and after is None:
                raise ValueError("Only a rule with an after can say how many events came before.")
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

    @property
    def techniques(self) -> dict[str, tuple[str, ...] | None]:
        """Each rule ID with the techniques its first entry lists: a tuple (empty for an explicit none),
        or None where the rule isn't reviewed for techniques."""
        found: dict[str, tuple[str, ...] | None] = {}
        for rule in self.rules:
            found.setdefault(rule["id"], tuple(rule["techniques"]) if "techniques" in rule else None)
        return found

    def classify(self, event: Mapping[str, Any], view: Any) -> tuple[str, str, str] | None:
        """The rule an event matches, as (rule ID, kind, summary), or None. A threshold rule that
        matches but hasn't reached its count lets the next rules judge the event."""
        for preceded in self.preceded:
            if preceded is not None:
                preceded.remember(event)
        for rule, repeats, preceded in zip(self.rules, self.repeats, self.preceded):
            if not _matches(event, rule["match"]):
                continue
            if any(_matches(event, item) for item in rule.get("except") or ()):  # USE-5: the baseline expects it
                continue
            reason = None
            if "check" in rule:
                reason = self.checks[rule["check"]](event, view)
                if reason is None:
                    continue
            extra: dict[str, str] = {}
            if repeats is not None:
                counted = repeats.judge(event)
                if counted is None:
                    continue
                extra = {"repeat_count": str(counted), "repeat_seconds": str(rule["threshold"]["seconds"])}
            if preceded is not None:
                before = preceded.judge(event)
                if before is None:
                    continue
                extra = {"preceded_count": str(before), "preceded_seconds": str(rule["after"]["seconds"])}
            return rule["id"], rule["kind"], self.render(rule["summary"], event, reason, extra)
        return None

    def render(self, summary: str, event: Mapping[str, Any], reason: str | None,
               extra: Mapping[str, str] | None = None) -> str:
        computed = self.fields(event)
        extra = extra or {}

        def fill(found: re.Match) -> str:
            name, limit = found[1], int(found[2] or 60)
            if name == "reason":
                return reason or ""
            if name in extra:
                return extra[name]
            if name in self.field_names:
                return computed.get(name, "")
            return text(lookup(event, name), limit)

        return PLACEHOLDER.sub(fill, summary)
