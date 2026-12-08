"""One policy gate for every action request (revision 9, Q11, decisions D33 and D34).

An action request names an operation, a target, its parameters and, for a temporary control, a
duration, with the evidence it rests on; whoever made it (the Response agent, the operator or the
policy), trusted code judges it here before any connector sees it. The gate is pure: the server
hands it the connector's catalog, the reviewed policy, the requests already applied and the time.

Four outcomes:

- `recommendation`: no connector here declares the operation. It is saved for a person to review
  and never sent.
- `denied`: the reviewed policy doesn't allow it, the target is one the action can't take or the
  policy protects, a parameter or duration is outside a hard limit, the same target was acted on
  too often, or a plan's combined impact is too great. Recorded with the reason.
- `automatic`: it fits the policy's automatic limits (for the demo, a rate limit on one eligible
  test client for at most five minutes) and its action is eligible for bounded autonomy in both
  the code and the policy. It still has to pass every check of bounded autonomy's own gate
  (product/autonomy.py) before a policy grant; otherwise it waits for approval.
- `approval`: anything else allowed: a person approves the exact request, and the gate runs again
  before it does.

The policy's `limits` (all optional):

    {"protected": {"client": ["127.0.0.1", "10.0.0.0/8"], "account": ["admin"]},
     "actions": {"rate_limit_logins": {
         "automatic": {"targets": ["198.51.100.0/24"], "max_duration_seconds": 300,
                       "parameters": {"per_minute": {"minimum": 1, "maximum": 10}}},
         "hard": {"max_duration_seconds": 3600, "max_per_target": {"count": 3, "window_seconds": 900}}}},
     "plans": {"automatic_steps": 1, "max_disruption": 6}}

A target pattern is an exact target, an address range (`198.51.100.0/24`, for an `ip_address`
target) or a prefix ending in `*` (`demo-*`, for an `identifier`). Nothing here makes a request
more permissive than the policy: what the policy doesn't name automatic needs a person.
"""

from __future__ import annotations

import ipaddress
import re
from datetime import datetime, timedelta
from typing import Any, Iterable, Mapping

from product import autonomy
from product.comparison import PART_WINDOW

OUTCOMES = ("automatic", "approval", "denied", "recommendation")
NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
PATTERN = re.compile(r"^[A-Za-z0-9:][A-Za-z0-9._@:/*-]{0,63}$")
MAX_PATTERNS = 32
# D46: a request that isn't the Response agent's own pick waits for a person whatever its limits.
CHOSEN = {"trusted_code": "trusted code chose it, so it needs your approval",
          "operator": "you chose it, so it waits for your approval"}
# Who chose a proposal's option, by its `selected_by`, when the Response agent didn't (D46).
SELECTED_BY: dict[Any, str] = {"application": "trusted_code", "operator": "operator"}


def _patterns(value: Any) -> bool:
    return (type(value) is list and len(value) <= MAX_PATTERNS
            and all(type(item) is str and PATTERN.fullmatch(item) for item in value))


def _bounds(value: Any) -> bool:
    return (type(value) is dict and len(value) <= 4 and all(
        NAME.fullmatch(name) and type(item) is dict and set(item) == {"minimum", "maximum"}
        and all(type(item[key]) is int for key in item) and 0 <= item["minimum"] <= item["maximum"] <= 1000000
        for name, item in value.items()))


def valid_limits(value: Any) -> bool:
    """The shape of a policy's `limits` (the reference store refuses a policy without it)."""
    if type(value) is not dict or set(value) - {"protected", "actions", "plans"}:
        return False
    protected = value.get("protected", {})
    if type(protected) is not dict or not all(NAME.fullmatch(key) and _patterns(item) for key, item in protected.items()):
        return False
    actions = value.get("actions", {})
    if type(actions) is not dict or len(actions) > 20:
        return False
    for name, rules in actions.items():
        if not NAME.fullmatch(name) or type(rules) is not dict or set(rules) - {"automatic", "hard"}:
            return False
        automatic, hard = rules.get("automatic", {}), rules.get("hard", {})
        if (type(automatic) is not dict or set(automatic) - {"targets", "max_duration_seconds", "parameters"}
                or ("targets" in automatic and not _patterns(automatic["targets"]))
                or ("parameters" in automatic and not _bounds(automatic["parameters"]))):
            return False
        if type(hard) is not dict or set(hard) - {"max_duration_seconds", "max_per_target"}:
            return False
        for limit in (automatic.get("max_duration_seconds"), hard.get("max_duration_seconds")):
            if limit is not None and (type(limit) is not int or not 1 <= limit <= 86400):
                return False
        repeat = hard.get("max_per_target")
        if repeat is not None and (type(repeat) is not dict or set(repeat) != {"count", "window_seconds"}
                                   or type(repeat["count"]) is not int or not 1 <= repeat["count"] <= 100
                                   or type(repeat["window_seconds"]) is not int
                                   or not 60 <= repeat["window_seconds"] <= 86400):
            return False
    plans = value.get("plans", {})
    return (type(plans) is dict and not set(plans) - {"automatic_steps", "max_disruption"}
            and all(type(plans[key]) is int for key in plans)
            and 1 <= plans.get("automatic_steps", 1) <= 4 and 1 <= plans.get("max_disruption", 36) <= 36)


def matches(target: str, patterns: Iterable[str], target_format: str | None) -> bool:
    """Whether `target` is one of `patterns`: equal, inside an address range, or under a prefix."""
    for pattern in patterns:
        if pattern == target:
            return True
        if pattern.endswith("*") and target_format == "identifier" and target.startswith(pattern[:-1]):
            return True
        if "/" in pattern and target_format == "ip_address":
            try:
                if ipaddress.ip_address(target) in ipaddress.ip_network(pattern, strict=False):
                    return True
            except ValueError:
                continue
    return False


def is_protected(target: str, patterns: Iterable[str], target_format: str | None) -> bool:
    """Whether a protected pattern names `target`, written any way the system may read it the same (FINAL-08): an IPv4
    address also as its IPv4-mapped IPv6 form (`::ffff:192.0.2.10`), and an identifier in any case (`Admin`). Only a
    protection reads it so: an automatic target still matches exactly, so another spelling waits for a person."""
    patterns = list(patterns)
    if matches(target, patterns, target_format):
        return True
    if target_format == "ip_address":
        try:
            mapped = ipaddress.ip_address(target)
        except ValueError:
            return False
        inner = mapped.ipv4_mapped if isinstance(mapped, ipaddress.IPv6Address) else None
        return inner is not None and matches(str(inner), patterns, target_format)
    if target_format == "identifier":
        return matches(target.casefold(), [pattern.casefold() for pattern in patterns], target_format)
    return False


def _outcome(outcome: str, reasons: list[str], **fields: Any) -> dict[str, Any]:
    return {"outcome": outcome, "reason": reasons[0] if reasons else "", "reasons": reasons, **fields}


def judge(request: Mapping[str, Any], *, catalog: Any, policy: Any, history: Iterable[Mapping[str, Any]] = (),
          now: datetime, steps: int = 1, plan_disruption: int | None = None, own_option: bool = False,
          chosen_by: str | None = None, contain_first: str | None = None) -> dict[str, Any]:
    """The gate's outcome for one request: {"outcome", "reason", "reasons"}.

    `history` holds the requests already applied, each {"operation", "target", "at"} (ISO time);
    `steps` and `plan_disruption` describe the plan the request belongs to; `own_option` marks a
    request from an option the Response agent made itself, which never runs without a person the
    first time (D35); `chosen_by` marks one that isn't the Response agent's own pick (`trusted_code`,
    D46, or the `operator`), which never runs without a person at all, except trusted code's pick for a flag of a
    reviewed rule that the policy names for contain first (`contain_first`, D73), judged as any other request.
    A change with no undo (D74) always waits for a person, and is denied as trusted code's pick and on a real system.
    """
    operation, target = request.get("operation"), request.get("target")
    entry = catalog.forward(operation) if type(operation) is str else None
    if entry is None or getattr(entry, "repair", False):
        return _outcome("recommendation", [f"no connector of this system declares {str(operation)[:40]!s}: it is "
                                           "saved for you to review, and never sent"])
    if type(policy) is not dict:
        return _outcome("denied", ["the reviewed policy is unavailable"])
    if operation not in (policy.get("allowed_actions") or []):
        return _outcome("denied", [f"the reviewed policy doesn't allow {operation}"])
    consented = policy.get("consented_actions")  # a real system's (REAL-1b, D78): what its owner agreed to
    if consented is not None and operation not in consented:
        return _outcome("denied", [f"the owner of this real system hasn't agreed that {operation} may change it"])
    target_ok = getattr(catalog, "target_ok", None)
    if type(target) is not str or not (target_ok(operation, target) if target_ok else target == entry.target):
        return _outcome("denied", [f"{str(target)[:60]} isn't a target {operation} takes"])
    declared_limits = policy.get("limits")
    limits: dict[str, Any] = declared_limits if type(declared_limits) is dict else {}
    rules = (limits.get("actions") or {}).get(operation) or {}
    automatic_rules, hard = rules.get("automatic") or {}, rules.get("hard") or {}
    targeting = getattr(entry, "targeting", None)
    target_format = targeting["target_format"] if targeting else None
    parameters = request.get("parameters") or {}
    duration = request.get("duration_seconds")
    if targeting is not None:
        protected = (limits.get("protected") or {}).get(targeting["target_type"]) or []
        if is_protected(target, protected, target_format):
            return _outcome("denied", [f"{target} is a protected {targeting['target_type']}"])
        declared = targeting["parameters"]
        if type(parameters) is not dict or set(parameters) != set(declared) or any(
                type(value) is not int or not declared[name]["minimum"] <= value <= declared[name]["maximum"]
                for name, value in parameters.items()):
            return _outcome("denied", [f"the parameters aren't {operation}'s, within its bounds"])
        longest = targeting.get("max_duration_seconds")
        if longest is None:
            if duration is not None:
                return _outcome("denied", [f"{operation} isn't temporary, so it takes no duration"])
        elif type(duration) is not int or not 1 <= duration <= longest:
            return _outcome("denied", [f"{operation} lasts 1 to {longest} seconds"])
        elif hard.get("max_duration_seconds") is not None and duration > hard["max_duration_seconds"]:
            return _outcome("denied", [f"{duration} seconds is over the hard limit of "
                                       f"{hard['max_duration_seconds']} for {operation}"])
    elif parameters or duration is not None:
        return _outcome("denied", [f"{operation} has an exact target and takes no parameters or duration"])
    # OPT-2 (D81): an exact control the system holds for a set time, from its pinned manifest, and then lifts itself
    held = getattr(entry, "duration", None) if targeting is None else None
    if type(held) is int and hard.get("max_duration_seconds") is not None and held > hard["max_duration_seconds"]:
        return _outcome("denied", [f"{operation} lasts {held} seconds, over the hard limit of "
                                   f"{hard['max_duration_seconds']}"])
    if getattr(entry, "container", None) is not None and (consented is not None or chosen_by == "trusted_code"):
        # OPT-3 (D80): a container-level control is a person's or the Response agent's choice, never on a real system
        return _outcome("denied", [f"{operation} is a container-level control: never trusted code's pick, nor on a "
                                   "real system"])
    permanent = getattr(entry, "permanent", None)  # OPT-7 (D74): a change with no undo
    if permanent and consented is not None:
        return _outcome("denied", [f"{operation} can't be undone, and a real system never takes a change with no undo"])
    if permanent and chosen_by == "trusted_code":
        return _outcome("denied", [f"{operation} can't be undone, so trusted code never picks it, nor contain first"])
    repeat = hard.get("max_per_target")
    if repeat is not None:
        since = now - timedelta(seconds=repeat["window_seconds"])
        done = 0
        for item in history:
            try:
                when = datetime.fromisoformat(str(item.get("at")))
            except ValueError:
                continue
            if item.get("operation") == operation and item.get("target") == target and when >= since:
                done += 1
        if done >= repeat["count"]:
            return _outcome("denied", [f"{operation} already acted on {target} {done} time(s) in the last "
                                       f"{repeat['window_seconds'] // 60} minutes, its hard limit"])
    plans = limits.get("plans") or {}
    if plan_disruption is not None and plan_disruption > plans.get("max_disruption", 36):
        return _outcome("denied", [f"the plan's combined disruption {plan_disruption} is over the policy's "
                                   f"{plans.get('max_disruption')}"])
    # Automatic: every condition the policy names for it holds; anything it doesn't name needs a person.
    why_not: list[str] = []
    eligible = operation in autonomy.eligible_actions(policy, catalog)
    if permanent:
        why_not.append(f"{operation} can't be undone, so it always needs your approval and your acknowledgement")
    elif getattr(entry, "container", None) is not None:
        why_not.append(f"{operation} is a container-level control, which always needs your approval")
    elif not eligible:
        why_not.append(f"{operation} always needs your approval")
    if own_option:
        why_not.append("an option the Response agent made itself needs your approval the first time")
    if chosen_by == "trusted_code" and contain_first is not None and contain_first in autonomy.contain_rules(policy):
        chosen_by = None  # D73: contain first, with trusted code's pick, within the same limits
    if chosen_by in CHOSEN:
        why_not.append(CHOSEN[chosen_by])
    if steps > plans.get("automatic_steps", 1):
        why_not.append(f"a plan of {steps} steps needs your approval")
    # The automatic limits explain a wait only for an action that may run automatically at all (found live with
    # the range, section L: a block was said to be "longer than the automatic limit of 0").
    if type(held) is int and eligible and held > automatic_rules.get("max_duration_seconds", 0):
        why_not.append(f"{held} seconds is longer than the automatic limit of "
                       f"{automatic_rules.get('max_duration_seconds', 0)}")
    if targeting is not None and eligible:
        if not matches(target, automatic_rules.get("targets") or [], target_format):
            why_not.append(f"{target} isn't one of the policy's eligible {targeting['target_type']}s")
        if duration is not None and duration > automatic_rules.get("max_duration_seconds", 0):
            why_not.append(f"{duration} seconds is longer than the automatic limit of "
                           f"{automatic_rules.get('max_duration_seconds', 0)}")
        bounds = automatic_rules.get("parameters") or {}
        if any(name not in bounds or not bounds[name]["minimum"] <= value <= bounds[name]["maximum"]
               for name, value in parameters.items()):
            why_not.append("its parameters are outside the automatic limits")
    if why_not:
        return _outcome("approval", why_not)
    return _outcome("automatic", [f"{operation} on {target} fits the policy's automatic limits"])


def protected(policy: Any, entry: Any, target: str) -> bool:
    """Whether the policy protects this target of a targeted action: the gate denies it."""
    targeting = getattr(entry, "targeting", None)
    declared = policy.get("limits") if type(policy) is dict else None
    limits: dict[str, Any] = declared if type(declared) is dict else {}
    return targeting is not None and is_protected(target, (limits.get("protected") or {}).get(targeting["target_type"])
                                                  or [], targeting["target_format"])


def why_waiting(proposal: Mapping[str, Any], judged: Any = None) -> list[str]:
    """Why a request waits for a person, as every place that lists it says: the gate's reasons or, for
    one within the automatic limits, the automatic check that failed (`judged`); and that the system
    no longer holds the whole window of evidence (D45), when it doesn't."""
    result, declined = proposal.get("gate") or {}, (judged or {}).get("reason")
    reasons = list(result.get("reasons") or [])
    if result.get("outcome") == "automatic" and declined:
        reasons = [f"within the automatic limits, but {declined}"]
    if ((proposal.get("observed_comparison") or {}).get("history") == PART_WINDOW
            and not any(autonomy.PART_EVIDENCE in line for line in reasons)):
        reasons.append(autonomy.PART_EVIDENCE)
    return reasons


def request(proposal: Mapping[str, Any], connector_id: str) -> dict[str, Any]:
    """The shared action request a proposal makes (Q11a): what is asked, of which connector, on what
    evidence. Its action ID is the operation ID the system sees, so a retry changes nothing twice."""
    return {"action_id": proposal.get("action_id"), "connector": connector_id, "operation": proposal.get("action"),
            "target": proposal.get("target"), "parameters": dict(proposal.get("parameters") or {}),
            "duration_seconds": proposal.get("duration_seconds"),
            "evidence": {"digest": proposal.get("evidence_digest"), "event_ids": list(proposal.get("event_ids") or []),
                         "anomaly_ids": list(proposal.get("anomaly_ids") or [])},
            "proposal_id": proposal.get("proposal_id"), "plan_id": proposal.get("plan_id"),
            "step": proposal.get("step")}


def plan_context(proposal: Mapping[str, Any]) -> dict[str, Any]:
    """What the gate needs to know of the plan a proposal belongs to (Q13): how many steps, their
    combined disruption, whether the Response agent made the option itself (its own plan's later
    steps too, until a person pins it as a listed option), and who chose it when the Response agent
    didn't (D46)."""
    listed = proposal.get("steps")
    steps: list[Any] = listed if type(listed) is list else []
    return {"steps": max(1, len(steps)),
            "plan_disruption": sum(int(step.get("disruption") or 0) for step in steps) if steps else None,
            "own_option": proposal.get("option") == "own" or proposal.get("plan_own") is True,
            "chosen_by": SELECTED_BY.get(proposal.get("selected_by")),
            "contain_first": proposal.get("contain_first") if type(proposal.get("contain_first")) is str else None}
