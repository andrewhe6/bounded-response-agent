"""What happened to a warehouse operation a stopped server left unsettled (N7, decision D17).

Bounded Response records each control, undo and repair before it dispatches it (product/operations.py).
If the server stops before the operation is settled, the next server asks `lookup`, which reads
the lab (read-only, never writing) and says whether each recorded write took effect: the lab's own
control event for it, after the event sequence it was dispatched at, and the control state now. A
write that can't be established either way is `unknown`, never assumed.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping

from integrations.warehouse import actions
from integrations.warehouse.adapter import events_path, gapless, read_run_events, validate_controls
from integrations.warehouse.executor import control_source, in_effect
from integrations.warehouse.impact import EFFECTS


def effect(action: str, events: list[dict[str, Any]], after: int) -> str | None:
    """The lab's own control event for `action` after event `after`, if there is exactly one."""
    entry = actions.REGISTRY.get(action)
    if entry is None:
        return None
    found = [e for e in events if int(e["event_id"][4:]) > after and e["event_type"] == "control_changed"
             and e["source_asset"] == control_source(action) and e["outcome"] == "observed"
             and e["detail"] == {"action": action, "target": entry.target}]
    return found[0]["event_id"] if len(found) == 1 else None


def lookup(reader: Callable[[str], dict], operation: Mapping[str, Any]) -> dict[str, Any]:
    """{"verdict": applied | reversed | not_applied | unknown, "detail", "control_event_id", "in_effect"}.

    Raises ValueError or OSError when the lab can't be read now: the caller tries again later
    rather than settle the operation on a guess.
    """
    run, steps = operation.get("run_id"), operation.get("dispatches") or []
    first = actions.REGISTRY.get(steps[0].get("action")) if steps and type(steps[0]) is dict else None
    if type(run) is not str or first is None:
        return {"verdict": "unknown", "detail": "the record names no registered write to look for",
                "control_event_id": None, "in_effect": None}
    ready = reader("/ready")
    if type(ready) is not dict or ready.get("run_id") != run:
        return {"verdict": "unknown", "detail": "the lab has started another run since; the operation's run "
                                                "can no longer be read", "control_event_id": None, "in_effect": None}
    data = read_run_events(lambda after: reader(events_path(after)))
    controls = validate_controls(reader("/controls"), run)
    # Every event since the write was dispatched is needed; older ones may have left the lab's log (D48).
    if data.get("run_id") != run or not gapless(data) or data["dropped_events"] > int(steps[0]["sequence"]):
        return {"verdict": "unknown", "detail": "the lab's event history is incomplete", "control_event_id": None,
                "in_effect": None}
    events = data["events"]
    applied = effect(first.name, events, int(steps[0]["sequence"]))
    holds = in_effect(first.name, controls) if first.name in EFFECTS else None  # a repair shows in /health
    if applied is None:
        if holds:
            return {"verdict": "unknown", "detail": f"{first.name} is in effect, but no event of the lab ties it to "
                                                    "this operation", "control_event_id": None, "in_effect": True}
        return {"verdict": "not_applied", "detail": f"the lab shows no {first.name} after it was dispatched",
                "control_event_id": None, "in_effect": False if holds is not None else None}
    reversal = next((step for step in steps[1:] if type(step) is dict
                     and actions.REGISTRY.get(step.get("action")) is not None
                     and actions.REGISTRY[step["action"]].reverses == first.name), None)
    if reversal is not None and effect(reversal["action"], events, int(reversal["sequence"])):
        return {"verdict": "reversed", "detail": f"{first.name} took effect ({applied}) and its own rollback "
                                                 f"{reversal['action']} reversed it", "control_event_id": applied,
                "in_effect": holds}
    return {"verdict": "applied", "detail": f"{first.name} took effect ({applied}) but was never verified"
            + ("" if holds is not False else "; it is no longer in effect"),
            "control_event_id": applied, "in_effect": holds}
