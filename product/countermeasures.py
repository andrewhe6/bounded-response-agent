"""Countermeasures (section T, T4 and T8; decisions D50 and D51): what each option counters, and the plans
trusted code works out from what was seen.

Beside the comparison, never inside it, trusted code says, from the vetted subset of ATT&CK and D3FEND
(product/techniques.py):

- **the techniques**: what the reviewed rules tagged the flags as consistent with, then the Investigation
  agent's hypotheses (techniques no rule tagged), each marked as which;
- **each option's countermeasures**: the D3FEND techniques its action applies (the manifest's `d3fend`, or
  its kind's), and the techniques it counters, counters only in part (a kind that only limits, such as a
  rate limit) or leaves open;
- **plans** (D51): at most four, of the operations the system declares, on targets the evidence names: the
  same operation on each target (when one target alone leaves the others open), a further step if the
  activity goes on (when the least disruptive one only limits it), and steps that together counter every
  technique seen (when no one option does);
- **what is missing**: for a technique no option counters, the D3FEND techniques that would, which this
  system doesn't offer: recommendations for a person, never sent.

None of it is authority. It changes no option, rank, tier, check or grant; trusted code's own pick (D46)
never reads it. A plan is a suggestion: the Response agent may propose it, change it or ignore it, and
whatever it proposes is its own option, which the Policy Gate never lets run without a person the first
time (D35). A plan over the policy's combined disruption, a protected target, and an operation the system
doesn't declare are never in one.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

from product import techniques
from product.gate import protected

MAX_PLANS, MAX_STEPS, MAX_MISSING, MISSING_EACH = 4, 4, 4, 3
ESCALATE_WITHIN = 300      # seconds: a further step runs only if the activity goes on this long
MISSING_TACTICS = ("Harden", "Evict", "Isolate", "Restore")
NOTE = ("Trusted code worked this out from the vetted subset of ATT&CK and D3FEND: which techniques each option "
        "counters, counters only in part or leaves open, and plans of this system's declared operations that "
        "counter them. A technique is evidence to weigh, never proof; a hypothesis is weaker than a tag. A plan is "
        "a suggestion, never an approval: proposing one makes it your own option, which needs the operator's "
        "approval the first time. A countermeasure under missing is one this system doesn't offer; it is never "
        "sent.")


def applied(profile: Any, action: str) -> dict[str, Any]:
    """The D3FEND techniques an action applies, and why it counters only in part (or None)."""
    reader = getattr(profile, "applies", None)
    try:
        found = reader(action) if reader is not None else None
    except (ValueError, KeyError, TypeError, AttributeError):
        found = None
    if (type(found) is not dict or type(found.get("d3fend")) is not list
            or not all(type(item) is str for item in found["d3fend"])):
        return {"d3fend": [], "partial": None}
    partial = found.get("partial")
    return {"d3fend": list(found["d3fend"])[:techniques.MAX_TAGS], "partial": partial if type(partial) is str else None}


def techniques_of(seen: Iterable[Mapping[str, Any]], report: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """The techniques a response is weighed against: the rules' tags first, then the hypotheses."""
    vetted = techniques.knowledge()
    out: dict[str, dict[str, Any]] = {}
    for item in seen:
        if type(item) is dict and vetted is not None and vetted.is_attack(item.get("id")):
            out[item["id"]] = {"id": item["id"], "name": vetted.name(item["id"]), "basis": "tag",
                               "from": list(item.get("from") or [])[:6], "event_ids": list(item.get("event_ids") or [])[:12]}
    for item in (report or {}).get("techniques") or []:
        if type(item) is dict and vetted is not None and vetted.is_attack(item.get("id")) and item["id"] not in out:
            out[item["id"]] = {"id": item["id"], "name": vetted.name(item["id"]), "basis": "hypothesis",
                               "from": ["the Investigation agent"], "event_ids": list(item.get("event_ids") or [])[:12],
                               "why": str(item.get("why") or "")[:300]}
    return list(out.values())[:techniques.MAX_SEEN]


def _parameters(candidate: Mapping[str, Any]) -> list[dict[str, Any]]:
    given = candidate.get("parameters")
    values: dict[str, Any] = given if type(given) is dict else {}
    return [{"name": name, "value": value} for name, value in sorted(values.items()) if type(value) is int]


def _step(candidate: Mapping[str, Any], target: str, when: str, within: int | None = None) -> dict[str, Any]:
    return {"operation": candidate["action"], "target": target, "parameters": _parameters(candidate),
            "duration_seconds": candidate.get("duration_seconds"), "when": when, "within_seconds": within}


def _targets(candidate: Mapping[str, Any], policy: Any, profile: Any) -> list[str]:
    """The targets the evidence names for an option, its own first, none the policy protects."""
    entry = profile.catalog.forward(candidate["action"]) if getattr(profile, "catalog", None) is not None else None
    named = [candidate.get("target") or "", *(candidate.get("targets") or [])]
    out = []
    for target in named:
        if type(target) is str and target and target not in out and not (
                entry is not None and protected(policy, entry, target)):
            out.append(target)
    return out


def _plan(kind: str, steps: list[dict[str, Any]], options: Mapping[str, Any], ids: list[str],
          found: list[dict[str, Any]], ranks: Mapping[str, int], why: str) -> dict[str, Any]:
    counters, in_part = set(), set()
    for step in steps:
        option = options[step["operation"]]
        counters |= set(option["counters"])
        in_part |= set(option["in_part"])
    in_part -= counters
    hypotheses = {item["id"] for item in found if item["basis"] == "hypothesis"}
    covered = counters | in_part
    return {"kind": kind, "steps": steps,
            "counters": [item for item in ids if item in counters], "in_part": [item for item in ids if item in in_part],
            "leaves_open": [item for item in ids if item not in covered],
            "disruption": sum(ranks.get(step["operation"], 0) for step in steps),
            "basis": "tags and hypotheses" if covered & hypotheses else "tags", "why": why[:300],
            "needs_approval": "a plan you propose is your own option: the operator approves it the first time"}


def _together(usable: Sequence[Mapping[str, Any]], options: Mapping[str, Any], ids: list[str],
              ranks: Mapping[str, int]) -> list[Mapping[str, Any]]:
    """Two to four options that together counter the most techniques seen, in full, at the least combined
    disruption: when no one option counters them all, or when only one heavier than each of the steps does.
    Least disruptive step first; [] when no such set is better than one option."""
    from itertools import combinations

    def full(group: Iterable[Mapping[str, Any]]) -> set[str]:
        return set().union(*(set(options[item["action"]]["counters"]) for item in group)) & set(ids)

    singles = [item for item in usable if full([item]) == set(ids)]
    heaviest = min((ranks.get(item["action"], 0) for item in singles), default=None)
    best, key = [], None
    for size in range(2, MAX_STEPS + 1):
        for group in combinations(usable, size):
            if len({item["action"] for item in group}) < size and not all(item.get("target_type") for item in group):
                continue
            if heaviest is not None and any(ranks.get(item["action"], 0) >= heaviest for item in group):
                continue
            covered = full(group)
            if any(not (set(options[item["action"]]["counters"]) & set(ids)) for item in group):
                continue  # every step counters something
            score = (-len(covered), sum(ranks.get(item["action"], 0) for item in group), size)
            if key is None or score < key:
                best, key = list(group), score
    if not best or (heaviest is None and len(full(best)) <= max((len(full([item])) for item in usable), default=0)):
        return []
    return sorted(best, key=lambda item: (ranks.get(item["action"], 0), item["action"]))


def derive(comparison: Mapping[str, Any], options: Mapping[str, Any], found: list[dict[str, Any]], profile: Any,
           policy: Any) -> list[dict[str, Any]]:
    """At most four plans of declared operations, on targets the evidence names, that counter what was seen."""
    ids = [item["id"] for item in found]
    monitoring = getattr(profile, "monitoring_action", None)
    candidates = [item for item in comparison.get("candidates") or [] if type(item) is dict]
    ranks = {item["action"]: int(item.get("disruption_rank") or 0) for item in candidates if "action" in item}
    usable = sorted((item for item in candidates
                     if item.get("action") in options and item["action"] != monitoring
                     and item.get("executable") is True and item.get("preconditions_hold") is True
                     and _targets(item, policy, profile)
                     and (options[item["action"]]["counters"] or options[item["action"]]["in_part"])),
                    key=lambda item: (ranks.get(item["action"], 0), item["action"]))
    plans: list[dict[str, Any]] = []
    together = _together(usable[:8], options, ids, ranks)
    if together:
        steps = [_step(item, _targets(item, policy, profile)[0], "now" if index == 0 else "after")
                 for index, item in enumerate(together)]
        covered = set().union(*(set(options[item["action"]]["counters"]) for item in together))
        plans.append(_plan("together", steps, options, ids, found, ranks,
                           "Lighter steps that together counter " + techniques.label_list(i for i in ids if i in covered)
                           + ", where no one option does, or only a heavier one."))
    # The same operation on each target the evidence names, when one target alone leaves the others open.
    for item in usable:
        targets = _targets(item, policy, profile)
        if len(targets) >= 2 and item.get("target_type"):
            steps = [_step(item, target, "now" if index == 0 else "after")
                     for index, target in enumerate(targets[:MAX_STEPS])]
            more = len(targets) - MAX_STEPS
            plans.append(_plan("each_target", steps, options, ids, found, ranks,
                               f"{item['action']} on each {item['target_type']} the evidence names, one after another: "
                               "one alone leaves the others open."
                               + (f" {more} more stay open past four steps." if more > 0 else "")))
    # A further step if the activity goes on, when the least disruptive one only limits it.
    for item in usable:
        option = options[item["action"]]
        if not option["in_part"] or option["counters"]:
            continue
        stronger = [other for other in usable if other is not item
                    and set(options[other["action"]]["counters"]) & set(option["in_part"])
                    and ranks.get(other["action"], 0) >= ranks.get(item["action"], 0)]
        same = [other for other in stronger if _targets(other, policy, profile)[0] == _targets(item, policy, profile)[0]]
        if not (same or stronger):
            continue
        further = (same or stronger)[0]
        steps = [_step(item, _targets(item, policy, profile)[0], "now"),
                 _step(further, _targets(further, policy, profile)[0], "if_continues", ESCALATE_WITHIN)]
        plans.append(_plan("further_if_continues", steps, options, ids, found, ranks,
                           f"{item['action']} first, the least disruptive, though {option['partial'] or 'it only limits'}; "
                           f"{further['action']} only if the activity goes on within {ESCALATE_WITHIN // 60} minutes."))
    limit = ((policy.get("limits") or {}).get("plans") or {}).get("max_disruption", 36) if type(policy) is dict else 36
    out: list[dict[str, Any]] = []
    seen: set[tuple[tuple[Any, Any, Any], ...]] = set()
    for plan in plans:
        key = tuple((step["operation"], step["target"], step["when"]) for step in plan["steps"])
        if key in seen or plan["disruption"] > limit:
            continue
        seen.add(key)
        out.append({"plan_id": f"PLAN-{len(out) + 1}", **plan})
    return out[:MAX_PLANS]


def missing(found: list[dict[str, Any]], options: Mapping[str, Any]) -> list[dict[str, Any]]:
    """For each technique seen, the D3FEND techniques that counter it and that no declared operation applies:
    reviewed ones first, then by tactic (harden, evict, isolate, restore). Recommendations for a person, never
    sent; `countered` says whether an option the system offers counters the technique already."""
    vetted = techniques.knowledge()
    if vetted is None:
        return []
    offered = {d3 for option in options.values() for d3 in option["d3fend"]}
    out = []
    for item in found:
        could = [entry for entry in vetted.countermeasures(item["id"])
                 if entry["tactic"] in MISSING_TACTICS and entry["id"] not in offered]
        could.sort(key=lambda entry: (entry["source"] != "reviewed", MISSING_TACTICS.index(entry["tactic"]), entry["id"]))
        if could:
            out.append({"technique": item["id"], "name": item["name"],
                        "countered": any(item["id"] in option["counters"] for option in options.values()),
                        "countermeasures": [{"id": entry["id"], "name": entry["name"], "tactic": entry["tactic"]}
                                            for entry in could[:MISSING_EACH]]})
    return out[:MAX_MISSING]


def view(comparison: Mapping[str, Any], seen: Iterable[Mapping[str, Any]], report: Mapping[str, Any] | None,
         profile: Any, policy: Any) -> dict[str, Any] | None:
    """The countermeasures beside one comparison, or None when the vetted subset can't be read."""
    vetted = techniques.knowledge()
    if vetted is None:
        return None
    found = techniques_of(seen, report)
    ids = [item["id"] for item in found]
    options = {}
    for candidate in comparison.get("candidates") or []:
        if type(candidate) is not dict or type(candidate.get("action")) is not str:
            continue
        action = candidate["action"]
        applies = applied(profile, action)
        coverage = vetted.coverage(applies["d3fend"], ids, applies["partial"])
        options[action] = {"d3fend": applies["d3fend"], "partial": applies["partial"], **coverage}
    return {"note": NOTE, "release": f"ATT&CK {vetted.attack_release}, D3FEND {vetted.d3fend_release}",
            "techniques": found, "options": options,
            "plans": derive(comparison, options, found, profile, policy) if ids else [],
            "missing": missing(found, options)}


def matching_plan(view_: Mapping[str, Any] | None, steps: list[dict[str, Any]]) -> str | None:
    """The derived plan an own option follows step for step (operation, target, timing), if any."""
    if not view_ or not steps:
        return None
    wanted = [(step.get("operation"), step.get("target"), step.get("when"), step.get("within_seconds")) for step in steps]
    for plan in view_.get("plans") or []:
        if [(step["operation"], step["target"], step["when"], step["within_seconds"]) for step in plan["steps"]] == wanted:
            return plan["plan_id"]
    return None


def lines(proposal: Mapping[str, Any]) -> list[str]:
    """The countermeasures of one proposal in a few lines, as the inbox, the terminal and the hub say them."""
    found = proposal.get("techniques") if type(proposal.get("techniques")) is dict else None
    if not found or not found.get("techniques"):
        return []
    out = ["consistent with: " + "; ".join(
        f"{item['id']} {item['name']} ({'hypothesis' if item['basis'] == 'hypothesis' else ', '.join(item['from'])})"
        for item in found["techniques"])]
    steps = proposal.get("steps") or []
    if len(steps) > 1:
        out.append(("plan " + (f"{proposal['derived_plan']}, worked out from D3FEND" if proposal.get("derived_plan")
                               else "the Response agent made") + ": "
                    + ", then ".join(f"{step['operation']} {step['target']}" for step in steps)))
        plan = next((item for item in found.get("plans") or [] if item.get("plan_id") == proposal.get("derived_plan")), None)
        if plan:
            out.append(f"it counters {', '.join(plan['counters']) or 'nothing in full'}"
                       + (f"; in part {', '.join(plan['in_part'])}" if plan["in_part"] else "")
                       + (f"; leaves open {', '.join(plan['leaves_open'])}" if plan["leaves_open"] else ""))
    else:
        option = (found.get("options") or {}).get(proposal.get("action")) or {}
        if option:
            out.append(f"it counters {', '.join(option.get('counters') or []) or 'nothing in full'}"
                       + (f"; in part {', '.join(option['in_part'])}" if option.get("in_part") else "")
                       + (f"; leaves open {', '.join(option['leaves_open'])}" if option.get("leaves_open") else ""))
    missing_ = [f"{entry['id']} {entry['name']}" for item in found.get("missing") or [] for entry in item["countermeasures"]]
    if missing_:
        out.append("not offered here: " + ", ".join(list(dict.fromkeys(missing_))[:4]))
    return out[:4]
