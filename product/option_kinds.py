"""The kinds of option (OPT-1, decision D31): what each option of a comparison is, whatever system it comes from.

Every option is one of four kinds, its `category`:

- **observe**: it changes nothing in the system. Continued monitoring, and the core's own observe options (OPT-5):
  gather evidence, watch closer, and wait with a deadline. Each changes only what Bounded Response reads and when.
- **control**: a forward action the system declares, with its reversal (or, decision D74, the reason it has none).
- **repair**: an action that brings a failed service back; it has no reversal.
- **escalate**: mark the incident for a person, with the reason, and stop proposing (OPT-5c).

The kind comes from what the option is, never from the model: a system's action is a control or a repair as its
reviewed manifest or registry says, and the core options are the core's. Whether an option may be picked, and with
whose authorization, comes from the pinned policy (D34): a control or a repair is in its `approval_required_for`;
an observe option or escalation never is, runs on the pick and changes nothing in the system, within the limits the
policy's `observe_limits` sets.

The core options exist in every comparison (`annotate`), but are offered to the Response agent only where the pinned
policy lists them (`offered`), so a policy written before them offers none. Nothing here selects an option, issues a
grant or changes anything: it names and checks.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any, Iterable, Mapping

OBSERVE, CONTROL, REPAIR, ESCALATE = "observe", "control", "repair", "escalate"
CATEGORIES = (OBSERVE, CONTROL, REPAIR, ESCALATE)
MONITORING = "continue_monitoring"  # every registry's name for continued monitoring

# The core's own options (OPT-5): an observe option or escalation, in the order the comparison lists them.
GATHER, CLOSER, WAIT, ESCALATION = "gather_evidence", "watch_closer", "wait_for_evidence", "escalate"
CORE: dict[str, str] = {GATHER: OBSERVE, CLOSER: OBSERVE, WAIT: OBSERVE, ESCALATION: ESCALATE}
LABELS = {MONITORING: "keep monitoring", GATHER: "gather more evidence", CLOSER: "watch closer",
          WAIT: "wait for new evidence", ESCALATION: "escalate to a person"}
CATEGORY_LABELS = {OBSERVE: "Observe", CONTROL: "Control", REPAIR: "Repair", ESCALATE: "Escalate"}

# What each core option does, in the comparison's words (could_stop, mission_disruption).
WORDS: dict[str, tuple[str, str]] = {
    GATHER: ("Nothing: it reads a wider window and more of the evidence, then the analysis runs again.",
             "None: it only reads."),
    CLOSER: ("Nothing now: for a reviewed time, the flagged units' rule thresholds are lowered, so less activity "
             "flags them; it ends by itself.", "None: only Bounded Response's own detection changes."),
    WAIT: ("Nothing now: the decision waits until a deadline or new evidence, then the analysis runs again.",
           "None, while the activity it leaves open goes on."),
    ESCALATION: ("Nothing: it marks the incident for a person, with the reason, and Bounded Response stops "
                 "proposing for it.", "None: a person decides."),
}

# The policy's limits for each observe option (`observe_limits`), and the widest any policy may set (OPT-5,
# Person A's answer of 2026-12-06): watch closer at most 30 minutes, thresholds at most halved, a scan at least every
# 2 seconds; a wait at most 60 minutes; evidence gathered once per incident, its window and paging at most doubled.
LIMIT_KEYS: dict[str, dict[str, tuple[int, int]]] = {
    CLOSER: {"max_seconds": (60, 1800), "default_seconds": (60, 1800), "threshold_percent": (50, 100),
             "scan_seconds": (2, 30)},
    WAIT: {"max_seconds": (60, 3600), "default_seconds": (60, 3600)},
    GATHER: {"per_incident": (1, 1), "window_factor": (1, 2), "paging_factor": (1, 2)},
}
# OPT-5a: the most events one read of the evidence returns: 100, and deeper (at most the policy's paging factor
# times) for an analysis that answers a gather of evidence, set for its task alone.
READ_LIMIT: ContextVar[int] = ContextVar("read_limit", default=100)
# OPT-5a: that analysis also reads the container runtime once, where the system's project already opted in to D21's
# read-only reads (its `bounded-response.agent=read` label); nowhere else.
RUNTIME_READ: ContextVar[bool] = ContextVar("runtime_read", default=False)


def category(action: Any, catalog: Any) -> str | None:
    """An option's kind: from the core for its own options and monitoring, else from the registry (a repair, or a
    forward control). None for a name the registry doesn't know."""
    if action == MONITORING or action == getattr(catalog, "MONITORING", None):
        return OBSERVE
    if type(action) is str and action in CORE:
        return CORE[action]
    entry = getattr(catalog, "REGISTRY", {}).get(action) if type(action) is str else None
    if entry is None:
        return None
    if getattr(entry, "repair", False):
        return REPAIR
    return CONTROL


def changes_nothing(action: Any, catalog: Any = None) -> bool:
    """True for an option that changes nothing in the system: continued monitoring and the core's options. It never
    needs a grant, the Policy Gate never judges it as an action request, and nothing is sent."""
    return action == MONITORING or action == getattr(catalog, "MONITORING", MONITORING) or (
        type(action) is str and action in CORE)


def core(action: Any) -> bool:
    """One of the core's own options (OPT-5), not monitoring."""
    return type(action) is str and action in CORE


def default_limits() -> dict[str, dict[str, int]]:
    """The limits a drafted policy gives the core's options (D82), within the widest: watch closer at most 30 minutes
    (15 by default), thresholds halved, a scan every 2 seconds; a wait at most 60 minutes (15 by default); evidence
    gathered once per incident, its window and paging doubled."""
    return {CLOSER: {"max_seconds": 1800, "default_seconds": 900, "threshold_percent": 50, "scan_seconds": 2},
            WAIT: {"max_seconds": 3600, "default_seconds": 900},
            GATHER: {"per_incident": 1, "window_factor": 2, "paging_factor": 2}}


def label(action: Any) -> str | None:
    """The plain words for monitoring or a core option, else None."""
    return LABELS.get(action) if type(action) is str else None


def limits(policy: Any, action: str) -> dict[str, int] | None:
    """The pinned policy's limits for one observe option, validated; None when the policy sets none or sets them
    wrongly (the option is then not offered). Escalation needs none."""
    if action not in LIMIT_KEYS or type(policy) is not dict:
        return None
    found = (policy.get("observe_limits") or {}).get(action) if type(policy.get("observe_limits")) is dict else None
    keys = LIMIT_KEYS[action]
    if type(found) is not dict or set(found) != set(keys):
        return None
    for key, (low, high) in keys.items():
        if type(found[key]) is not int or not low <= found[key] <= high:
            return None
    if "default_seconds" in found and found["default_seconds"] > found["max_seconds"]:
        return None
    return dict(found)


def policy_ok(policy: Any) -> bool:
    """A policy's core options are well formed: none needs approval, and each observe option it allows has its limits.
    A policy that lists none is fine."""
    if type(policy) is not dict:
        return False
    allowed = policy.get("allowed_actions") or []
    approval = policy.get("approval_required_for") or []
    if type(allowed) is not list or type(approval) is not list or any(name in CORE for name in approval):
        return False
    return all(name == ESCALATION or limits(policy, name) is not None for name in allowed if name in CORE)


def offered(comparison: Mapping[str, Any], policy: Any) -> list[str]:
    """The core options the Response agent may pick on this comparison: those the comparison holds and the pinned
    policy allows, with their limits."""
    if not policy_ok(policy):
        return []
    allowed = set(policy.get("allowed_actions") or [])
    held = {item.get("action") for item in comparison.get("candidates") or () if type(item) is dict}
    return [name for name in CORE if name in allowed and name in held]


def core_candidate(action: str, units: int, leaves_open: list[Any]) -> dict[str, Any]:
    """A core option as a comparison option, with every field the others have: it stops nothing, costs nothing in the
    system, and leaves open what monitoring leaves open. Its preconditions hold whenever there is activity to answer;
    escalation's always hold."""
    could_stop, disruption = WORDS[action]
    failed = [] if units or action == ESCALATION else ["suspicious_activity_observed"]
    return {"action": action, "target": "", "disruption_rank": 0, "category": CORE[action],
            "exact_target_observed": None, "supporting_event_ids": [], "stops_flows": [],
            "leaves_open": list(leaves_open), "would_stop_observed_activity": False, "enables": None,
            "mission_requirement_met": None, "affected_functions": [], "preconditions_hold": not failed,
            "failed_preconditions": failed, "executable": True, "could_stop": could_stop,
            "mission_disruption": disruption, "limitations": []}


def annotate(comparison: dict[str, Any], catalog: Any, scopes: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Each option's kind (`category`), and its scope where the system declares one (OPT-4: `scope`, and `same_as`,
    the narrower option it widens); then the core's own options, after monitoring. Deterministic from the comparison
    and the registry, so a comparison computed again before a grant is the same. `comparison` is changed and
    returned."""
    candidates = [item for item in comparison.get("candidates") or [] if not core(item.get("action"))]
    for item in candidates:
        item["category"] = category(item.get("action"), catalog) or CONTROL
        scope = (scopes or {}).get(item.get("action"))
        if scope:
            item["scope"], item["same_as"] = scope.get("scope"), scope.get("same_as")
    candidates = narrowest_first(candidates)
    units = len(comparison.get("suspicious_flows") or ()) or len(comparison.get("suspicious_request_ids") or ())
    units = units or sum(1 for item in candidates if item.get("targets") or item.get("supporting_event_ids"))
    monitoring = next((item for item in candidates if item.get("action") == MONITORING), None)
    left = list((monitoring or {}).get("leaves_open") or ())
    at = candidates.index(monitoring) + 1 if monitoring is not None else 0
    comparison["candidates"] = [*candidates[:at], *(core_candidate(name, units, left) for name in CORE),
                                *candidates[at:]]
    return comparison


def narrowest_first(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """OPT-4: the same control at a wider scope comes right after the narrower option it widens (`same_as`), whatever
    the order before (after the last option of the narrower control, when it has several targets); everything else
    keeps its place."""
    present = {item.get("action") for item in candidates}
    held = [item for item in candidates if item.get("same_as") in present and item.get("same_as") != item.get("action")]
    if not held:
        return candidates
    rest = [item for item in candidates if not any(item is other for other in held)]
    last = {item.get("action"): index for index, item in enumerate(rest)}
    placed: list[dict[str, Any]] = []
    for index, item in enumerate(rest):
        placed.append(item)
        if last[item.get("action")] == index:
            placed += [other for other in held if other.get("same_as") == item.get("action")]
    return placed


def kinds_view(candidates: Iterable[Mapping[str, Any]]) -> dict[str, list[str]]:
    """The options of a comparison by kind, for a reader: {category: [action, ...]}."""
    found: dict[str, list[str]] = {name: [] for name in CATEGORIES}
    for item in candidates:
        found.setdefault(str(item.get("category") or CONTROL), []).append(str(item.get("action")))
    return found
