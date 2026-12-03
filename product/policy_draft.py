"""A policy editor that only drafts (task DASH-8): what a person may change of a system's pinned response policy from
the page or `bounded-agent policy <system>`, checked against the code's own limits, and the difference it makes.

Only these can change: the automatic limits (how many automatic actions in a window, the window, the cooldown, the
review date, and each eligible action's automatic duration and targets), the protected targets, which eligible kinds
may run automatically, and the rules whose flag may contain first (D73). Nothing past the code's own limits can be
set: an action that the code registry (`AUTONOMY_ELIGIBLE`) doesn't list, or that the policy doesn't already ask
approval for, never becomes eligible; the reference store's bounds hold; an automatic duration stays within its hard
limit and, for a rate limit, five minutes. The result is a draft: only `bounded-agent review <system>` pins it.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from product.reference_store import AUTONOMY_LIMITS

RATE_LIMIT_MAX = 300   # D23, D33: a rate limit runs automatically for at most five minutes
MAX_PROTECTED = 20
RULE = re.compile(r"^[A-Z][0-9]{1,2}$")
TARGET = re.compile(r"^[A-Za-z0-9:][A-Za-z0-9._@:/*-]{0,63}$")
FIELDS = ("max_per_window", "window_seconds", "cooldown_seconds", "review_due", "eligible_actions",
          "contain_first_rules", "protected", "automatic")


def editable(policy: dict[str, Any], catalog: Any) -> dict[str, Any]:
    """What the editor shows: the pinned policy's editable values, and the choices the code allows."""
    autonomy = policy.get("autonomy") or {}
    limits = policy.get("limits") or {}
    automatic = {name: {key: value for key, value in (entry.get("automatic") or {}).items()
                        if key in ("max_duration_seconds", "targets")}
                 for name, entry in (limits.get("actions") or {}).items() if entry.get("automatic")}
    return {"max_per_window": autonomy.get("max_per_window"), "window_seconds": autonomy.get("window_seconds"),
            "cooldown_seconds": autonomy.get("cooldown_seconds"), "review_due": autonomy.get("review_due"),
            "eligible_actions": list(autonomy.get("eligible_actions") or []),
            "contain_first_rules": list(autonomy.get("contain_first_rules") or []),
            "protected": {kind: list(values) for kind, values in (limits.get("protected") or {}).items()},
            "automatic": automatic,
            "choices": {"eligible_actions": eligible_choices(policy, catalog),
                        "bounds": {key: list(bounds) for key, bounds in AUTONOMY_LIMITS.items() if key != "max_in_flight"}}}


def eligible_choices(policy: dict[str, Any], catalog: Any) -> list[str]:
    """The actions that may be made automatic: in the code registry, and already asking approval in this policy."""
    asked = set(policy.get("approval_required_for") or [])
    return sorted(name for name in getattr(catalog, "AUTONOMY_ELIGIBLE", ()) if name in asked)


def _whole(value: Any, low: int, high: int, name: str) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} is a whole number from {low} to {high}")
    return value


def apply(policy: dict[str, Any], changes: dict[str, Any], catalog: Any) -> dict[str, Any]:
    """The policy with the changes, or ValueError naming the first one past the code's limits."""
    if type(changes) is not dict or set(changes) - set(FIELDS):
        raise ValueError(f"only these can change: {', '.join(FIELDS)}")
    drafted = copy.deepcopy(policy)
    autonomy = drafted.setdefault("autonomy", {})
    for key in ("max_per_window", "window_seconds", "cooldown_seconds"):
        if key in changes:
            low, high = AUTONOMY_LIMITS[key]
            autonomy[key] = _whole(changes[key], low, high, key)
    if "review_due" in changes:
        if type(changes["review_due"]) is not str or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", changes["review_due"]):
            raise ValueError("review_due is a date, YYYY-MM-DD")
        autonomy["review_due"] = changes["review_due"]
    if "eligible_actions" in changes:
        chosen, allowed = changes["eligible_actions"], set(eligible_choices(policy, catalog))
        if type(chosen) is not list or len(chosen) > 4 or len(set(chosen)) != len(chosen) or not set(chosen) <= allowed:
            raise ValueError("eligible_actions names only actions the code allows to run automatically: "
                             + (", ".join(sorted(allowed)) or "none here"))
        autonomy["eligible_actions"] = list(chosen)
    if "contain_first_rules" in changes:
        rules = changes["contain_first_rules"]
        if (type(rules) is not list or len(rules) > 8 or len(set(rules)) != len(rules)
                or not all(type(rule) is str and RULE.fullmatch(rule) for rule in rules)):
            raise ValueError("contain_first_rules names at most 8 distinct rule IDs, such as S1")
        if rules:
            autonomy["contain_first_rules"] = list(rules)
        else:
            autonomy.pop("contain_first_rules", None)
    limits = drafted.setdefault("limits", {})
    if "protected" in changes:
        given = changes["protected"]
        if type(given) is not dict or not all(
                type(kind) is str and re.fullmatch(r"[a-z_]{1,20}", kind) and type(values) is list
                and len(values) <= MAX_PROTECTED and all(type(item) is str and TARGET.fullmatch(item) for item in values)
                for kind, values in given.items()):
            raise ValueError(f"protected names, for each target type, at most {MAX_PROTECTED} targets")
        limits["protected"] = {kind: list(values) for kind, values in given.items()}
    if "automatic" in changes:
        given, actions = changes["automatic"], limits.setdefault("actions", {})
        if type(given) is not dict:
            raise ValueError("automatic names, for each action, its automatic duration and targets")
        for name, entry in given.items():
            if name not in actions or "automatic" not in actions[name] or type(entry) is not dict \
                    or set(entry) - {"max_duration_seconds", "targets"}:
                raise ValueError(f"{name} has no automatic limits to change")
            current = actions[name]["automatic"]
            if "max_duration_seconds" in entry:
                hard = (actions[name].get("hard") or {}).get("max_duration_seconds") or 86400
                ceiling = min(hard, RATE_LIMIT_MAX) if getattr(catalog.forward(name), "kind", None) == "rate_limit" \
                    or name.startswith("rate_limit") else hard
                current["max_duration_seconds"] = _whole(entry["max_duration_seconds"], 1, ceiling,
                                                         f"{name}'s automatic duration")
            if "targets" in entry:
                targets = entry["targets"]
                if type(targets) is not list or not 0 < len(targets) <= MAX_PROTECTED or not all(
                        type(item) is str and TARGET.fullmatch(item) for item in targets):
                    raise ValueError(f"{name}'s automatic targets are 1 to {MAX_PROTECTED} patterns")
                current["targets"] = list(targets)
    return drafted


def difference(pinned: dict[str, Any], drafted: dict[str, Any]) -> list[str]:
    """What the draft changes, one line for each editable value that differs."""
    before, after = editable(pinned, None), editable(drafted, None)
    lines = []
    for key in FIELDS:
        if before.get(key) != after.get(key):
            lines.append(f"{key}: {before.get(key)!r} -> {after.get(key)!r}")
    return lines
