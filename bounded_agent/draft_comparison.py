"""A drafted comparison (FIX-3): what the draft proposes for a system's comparison, from what the system declares.

A drafted manifest had no comparison, so after the review a control with one exact target was never proposed
until someone wrote one by hand. The draft now proposes one, all of it from the system's own answers:

- **Units** from the fields its activity carries: each control's exact target, split at `/`, `>`, commas and
  spaces, names values; the event fields that hold those values in the recent allowed events (`source_asset` as
  `asset`, `detail.<name>` as `<name>`) are the units' first fields, and the event types that carry them their
  sources. The flow-like ones come first: those whose events show the most parts of the controls' targets, a control
  the draft can't place included. The other fields they share follow, the most flow-like type's first.
- **What each control stops**, from its exact target: the unit whose fields hold every part of it. A control whose
  target the recent events don't show, or show in more than one field, stops nothing listed, and says why; so does a
  kind whose target isn't the activity it stops (`degrade`, `failover`, `repair`).
- **The mission** from `/health` (the system healthy), each **business function** the capabilities list (working
  while the system is healthy: which control costs which function is for the reviewer), and a counter whose labels
  name unit fields as the anomaly that makes an approved unit suspicious again.
- **The approved units**: the units the recent events show, at most `MAX_APPROVED`, as the baseline's
  `approved_units`.

It is written beside the draft as `comparison.draft.json`, with what it would have proposed on those events: for
each unit, the least disruptive control that stops it. Nothing counts until a person confirms it: the review shows
it as a part of its own and asks (`comparison`, default no); only then does it go into the manifest and the
reference, which are pinned with the rest. The engine (product/comparison.py) validates it as drafted.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from product.comparison import Model
from product.detection.rules import PATH

FILE = "comparison.draft.json"
TABLE = "approved_units"
MAX_APPROVED, MAX_FIELDS, MAX_SOURCES = 50, 6, 4
# Kinds whose exact target names the activity they stop; the others act on a service or a whole system.
ACTIVITY_KINDS = frozenset({"restrict_flow", "block_destination", "revoke_credential", "disable_account",
                            "isolate_host", "rate_limit", "block_client", "end_sessions", "reset_credential",
                            "quarantine_file"})
SKIP_TYPES = {"health_condition", "control_changed"}  # a service's health, and every control's own record
NOT_FIELDS = {"event_id", "timestamp", "event_type", "outcome", "sequence", "run_id", "deployment_id"}
PARTS = re.compile(r"[/>,\s]+")
MONITORING = "continue_monitoring"
UNCERTAINTIES = [
    "A drafted comparison: its units, what each control stops and the approved units come from the system's recent "
    "events, confirmed by a reviewer, not from knowledge of the system.",
    "Which business function a control costs isn't known to the draft: each works while the system is healthy.",
]


def _field(path: str) -> str:
    return "asset" if path == "source_asset" else path.split(".", 1)[1]


def _values(event: dict[str, Any]) -> list[tuple[str, str]]:
    """An event's string values that may name what a control acts on, with their paths."""
    found = [("source_asset", event.get("source_asset"))]
    found += [(f"detail.{key}", value) for key, value in (event.get("detail") or {}).items() if key not in NOT_FIELDS]
    return [(path, value) for path, value in found
            if PATH.fullmatch(path) and type(value) is str and 0 < len(value) <= 200]


def event_kinds(allowed: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """For each event type: how many allowed events, every path any of them carries, the paths every one of them
    carries, each with the values seen there, and every value seen."""
    kinds: dict[str, dict[str, Any]] = {}
    for event in allowed:
        values = dict(_values(event))
        kind = kinds.get(event["event_type"])
        if kind is None:
            kinds[event["event_type"]] = {"count": 1, "any": set(values), "values": set(values.values()),
                                          "every": {path: {value} for path, value in values.items()}}
            continue
        kind["count"] += 1
        kind["any"].update(values)
        kind["values"].update(values.values())
        kind["every"] = {path: seen | {values[path]} for path, seen in kind["every"].items() if path in values}
    return kinds


def drafted(actions: list[dict[str, Any]], events: list[dict[str, Any]], *, functions: list[dict[str, Any]],
            counters: list[dict[str, Any]], policy_id: str) -> dict[str, Any]:
    """The drafted comparison for these (drafted, untargeted) actions on these recent events. Its `comparison` is
    None when no control's target shows in them; `not_drafted` says, for each control, why it stops nothing listed."""
    allowed = [event for event in events if type(event) is dict and event.get("outcome") == "allowed"
               and event.get("event_type") not in SKIP_TYPES]
    places: dict[str, set[str]] = {}
    for event in allowed:
        for path, value in _values(event):
            places.setdefault(value, set()).add(path)
    fixed = [action for action in actions if "target_type" not in action]
    stops: dict[str, dict[str, str]] = {}
    paths: dict[str, str] = {}  # each unit field's event path
    not_drafted: dict[str, str] = {}
    for action in fixed:
        name, parts = action["name"], [part for part in PARTS.split(action["target"]) if part]
        if action["kind"] not in ACTIVITY_KINDS:
            not_drafted[name] = f"a {action['kind'].replace('_', ' ')} acts on {action['target']}, not on activity"
            continue
        unseen = [part for part in parts if part not in places]
        double = [part for part in parts if len(places.get(part, ())) > 1]
        if not parts or unseen or double:
            not_drafted[name] = (f"no recent event carries {unseen[0]}" if unseen else
                                 f"{double[0]} is in more than one field ({', '.join(sorted(places[double[0]]))})"
                                 if double else "its target names nothing")
            continue
        stop: dict[str, str] = {}
        for part in parts:
            path = next(iter(places[part]))
            field = _field(path)
            if stop.get(field, part) != part or paths.get(field, path) != path:
                break
            stop[field] = part
        else:
            stops[name] = stop
            paths.update({_field(next(iter(places[part]))): next(iter(places[part])) for part in parts})
            continue
        not_drafted[name] = "two parts of its target are in the same field"
    fields = list(dict.fromkeys(field for stop in stops.values() for field in stop))  # as the targets name them
    if len(fields) > MAX_FIELDS:
        fields = fields[:MAX_FIELDS]
        for name in [name for name, stop in stops.items() if not set(stop) <= set(fields)]:
            del stops[name]
            not_drafted[name] = f"the units have at most {MAX_FIELDS} fields"
    result: dict[str, Any] = {"events": len(events), "comparison": None, "effects": {}, "approved": [],
                              "not_drafted": not_drafted, "preview": []}
    if not stops:
        return result
    kinds = event_kinds(allowed)
    targeted = {paths[field] for field in fields}
    # How flow-like each type is: how many parts of the activity controls' targets its events show.
    parts_of = [part for action in fixed if action["kind"] in ACTIVITY_KINDS
                for part in PARTS.split(action["target"]) if part]
    flowing = {name: sum(part in kind["values"] for part in parts_of) for name, kind in kinds.items()}
    ranked = sorted(((flowing[name], kind["count"], name) for name, kind in kinds.items()
                     if targeted & kind["any"]), reverse=True)
    chosen = [name for _, _, name in ranked][:MAX_SOURCES]
    # The other fields the chosen event types share, so a unit tells new activity from approved activity: the most
    # flow-like type's first, then those more types carry; never one that tells nearly every event apart (an ID).
    extra: dict[str, tuple[int, int, str]] = {}
    for name in chosen:
        kind = kinds[name]
        for path, seen in kind["every"].items():
            field = _field(path)
            if path in targeted or paths.get(field, path) != path or len(seen) > max(8, kind["count"] // 2):
                continue
            carrying = sum(path in kinds[other]["every"] for other in chosen)
            extra[field] = min(extra.get(field, (0, 0, "")), (-flowing[name], -carrying, field))
            paths[field] = path
    fields += sorted(extra, key=extra.__getitem__)[:MAX_FIELDS - len(fields)]
    sources = [{"match": {"event_type": name, "outcome": "allowed"},
                "fields": {field: paths[field] for field in fields
                           if paths[field] in (kinds[name]["any"] if paths[field] in targeted else kinds[name]["every"])}}
               for name in chosen]
    units: dict[str, Any] = {"fields": fields, "from": sources, "approved": {"table": TABLE, "fields": fields},
                             "unknown": "-"}
    anomalies = [item for item in counters if set(fields) & set(item.get("labels") or [])]
    if anomalies:
        named = sorted(set(fields) & set(anomalies[0]["labels"]))
        series = [item["series"] for item in anomalies if set(named) <= set(item["labels"])]
        outcome = all("outcome" in item["labels"] for item in anomalies if item["series"] in series)
        units["anomalies"] = {"series": series, "labels": {"outcome": "allowed"} if outcome else {}, "fields": named}
    spec = {"units": units, "mission": {"healthy": True},
            "functions": {item["id"]: {"works": {"healthy": True}} for item in functions},
            "uncertainties": list(UNCERTAINTIES)}
    effects = {name: {"stops": [stop], "target_observed": "units"} for name, stop in stops.items()}
    model = Model(spec, [{**action, **effects.get(action["name"], {})} for action in fixed], monitoring=MONITORING,
                  policy_id=policy_id)
    shown: dict[tuple, list[Any]] = {}
    for _, values, _, _ in model.walk(allowed, {}):
        shown.setdefault(tuple(values.get(field) for field in fields), [values, 0])[1] += 1
    order = sorted(shown.values(), key=lambda item: -item[1])
    for values, count in order:
        stopping = sorted((action["rank"], action["name"]) for action in model.actions[1:]
                          if action["rank"] is not None and model.stops(action["name"], values))
        result["preview"].append({"unit": model.unit_label(values), "events": count,
                                  "proposed": stopping[0][1] if stopping else MONITORING,
                                  "stopped_by": [name for _, name in stopping]})
    result.update(comparison=spec, effects=effects,
                  approved=[{field: values.get(field) for field in fields} for values, _ in order[:MAX_APPROVED]])
    return result


def write(folder: Path, found: dict[str, Any] | None) -> None:
    """The drafted comparison beside the draft; a stale one is removed when the draft found none."""
    path = folder / FILE
    if found is None:
        return
    if found.get("comparison") is None:
        path.unlink(missing_ok=True)
        return
    path.write_text(json.dumps(found, indent=2) + "\n", encoding="utf-8", newline="\n")


def todo_line(found: dict[str, Any] | None) -> str:
    """What the reviewer's TODO list says of the drafted comparison."""
    if found is None:
        return "None was drafted."
    if not found.get("events"):
        return "The draft could read no recent event, so it drafted none."
    if found.get("comparison") is None:
        return (f"The draft drafted none: no control's target shows in the {found['events']} recent events "
                "the system holds.")
    return (f"The draft drafted one from the {found['events']} recent events, in `{FILE}`: the review shows it and "
            "asks; nothing counts until you confirm it.")


def read(folder: Path) -> dict[str, Any] | None:
    """The drafted comparison beside a manifest, or None."""
    path = folder / FILE
    if not path.is_file():
        return None
    found = json.loads(path.read_text(encoding="utf-8"))
    if type(found) is not dict or type(found.get("comparison")) is not dict:
        raise ValueError(f"{FILE} isn't a drafted comparison.")
    return found


def describe(found: dict[str, Any]) -> list[str]:
    """The drafted comparison as the review shows it: units, what each control stops, the approved units and what
    it would have proposed on the recent events."""
    units = found["comparison"]["units"]
    lines = [f"Units by: {', '.join(units['fields'])}, from "
             f"{', '.join(source['match']['event_type'] for source in units['from'])} events"]
    lines += [f"{name} stops " + ", ".join(f"{field} {value}" for field, value in effect["stops"][0].items())
              for name, effect in sorted(found["effects"].items())]
    lines += [f"{name}: nothing listed ({reason})" for name, reason in sorted(found["not_drafted"].items())]
    if "anomalies" in units:
        lines.append(f"An approved unit is suspicious again when {', '.join(units['anomalies']['series'])} spikes")
    preview = found["preview"]
    lines.append(f"Approved as ordinary: the {len(found['approved'])} unit(s) the {found['events']} recent events show"
                 + (f" ({len(preview) - len(found['approved'])} more aren't)" if len(preview) > len(found["approved"])
                    else ""))
    lines.append("Had a unit been suspicious, what it would have proposed on those events:")
    lines += [f"  {item['unit']} ({item['events']} event(s)): {item['proposed']}" for item in preview[:12]]
    if len(preview) > 12:
        lines.append(f"  and {len(preview) - 12} more unit(s)")
    return lines


def apply(manifest: dict[str, Any], reference: dict[str, Any], found: dict[str, Any]
          ) -> tuple[dict[str, Any], dict[str, Any]]:
    """Copies of the manifest and reference with the confirmed comparison: the comparison and each control's
    effect in the manifest, the approved units in the manifest's baseline."""
    manifest, reference = json.loads(json.dumps(manifest)), json.loads(json.dumps(reference))
    manifest["comparison"] = found["comparison"]
    for action in manifest["actions"]:
        if action["name"] in found["effects"] and "target_type" not in action:
            action.update(found["effects"][action["name"]])
    baseline = next(item for item in reference["baselines"] if item["id"] == manifest["reference"]["baseline_id"])
    baseline[TABLE] = list(found["approved"])
    return manifest, reference
