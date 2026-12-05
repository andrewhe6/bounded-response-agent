"""What is carried over from earlier in a run (decision D48): frozen into a capture and bound by its digest.

- `answered` (Z5f): verified controls whose follow-up found their unit contained. A unit whose events all
  came before such a control is left out of the comparison, until something flags it again.
- `run` (Z5c): the watch's own record of the run, from every event of it seen once and in order: its
  approved changes, and how many requests and receipts. A change older than the window then still
  covers its activity. The record is lost for the run with one event unseen, and then nothing is
  carried over.
- `own` (FIX-15): the events of this run that Bounded Response's own controls and the Execution agent's probes
  made, as the executor named them (FIX-2): never the whole window a write nobody named left out. They are
  not activity: the techniques a capture's flags are consistent with, the comparison's units and flagged
  targets leave them out, and the model is told which they are. Present only when there are some, so a
  capture without them binds the digest it always did.

Nothing here reads a system or judges anything: the server keeps both, the connector's comparison uses
them, and the grant checks compute that comparison again from what the capture froze.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from typing import Any, Callable, Mapping, Sequence, TypeVar

EVENT_ID = re.compile(r"^[a-z][a-z0-9]{1,7}-[0-9]{6,12}$")
MAX_ANSWERED = 64
MAX_CHANGES = 32  # approved changes kept of one run
MAX_OWN = 256  # Bounded Response's own events a capture names, the newest
Event = TypeVar("Event", bound=Mapping[str, Any])
NOTHING: dict[str, Any] = {"answered": [], "run": None}


def frozen(carried: Any, run_id: str) -> dict[str, Any]:
    """What a capture freezes of this run, of the right shape, as plain data. A malformed record, or one
    of another run, is left out."""
    carried = carried if type(carried) is dict else {}
    answered = [{"action": item["action"], "target": item["target"], "control_event_id": item["control_event_id"],
                 "sequence": int(item["control_event_id"].rsplit("-", 1)[1])}
                for item in carried.get("answered") or () if type(item) is dict and item.get("run_id") == run_id
                and all(type(item.get(key)) is str for key in ("action", "target", "control_event_id"))
                and EVENT_ID.fullmatch(item["control_event_id"])]
    run = carried.get("run")
    whole = (type(run) is dict and run.get("run_id") == run_id and run.get("complete") is True
             and all(type(run.get(key)) is int for key in ("through", "requests", "receipts"))
             and type(run.get("changes")) is list)
    result: dict[str, Any] = {"answered": answered[-MAX_ANSWERED:], "run": json.loads(json.dumps(run)) if whole else None}
    own = carried.get("own")
    named = sorted({item for item in own.get("events") or () if type(item) is str and EVENT_ID.fullmatch(item)},
                   key=lambda item: (int(item.rsplit("-", 1)[1]), item))         if type(own) is dict and own.get("run_id") == run_id and type(own.get("events")) is list else []
    if named:
        result["own"] = named[-MAX_OWN:]
    return result


def own(carried: Any) -> frozenset[str]:
    """FIX-15: the events a capture froze as Bounded Response's own."""
    named = carried.get("own") if type(carried) is dict else None
    return frozenset(item for item in named or () if type(item) is str)


def activity(events: Sequence[Event], carried: Any) -> list[Event]:
    """FIX-15: a capture's events without Bounded Response's own, which are no activity."""
    mine = own(carried)
    return [event for event in events if event.get("event_id") not in mine] if mine else list(events)


def add(notes: Any, scan: Mapping[str, Any], *, number: Callable[[Mapping[str, Any]], int],
        request: Callable[[Mapping[str, Any]], bool], receipt: Callable[[Mapping[str, Any]], bool],
        change: Callable[[Mapping[str, Any]], bool]) -> dict[str, Any]:
    """The run's record after one scan's new events; another run starts a new one."""
    run = scan["run_id"]
    notes = deepcopy(notes) if type(notes) is dict and notes.get("run_id") == run else {
        "run_id": run, "complete": True, "through": 0, "requests": 0, "receipts": 0, "changes": []}
    for event in scan["new"]:
        at = number(event)
        if at <= notes["through"]:
            continue
        if at != notes["through"] + 1:
            notes["complete"] = False
        notes["through"] = at
        notes["requests"] += bool(request(event))
        notes["receipts"] += bool(receipt(event))
        if change(event):
            notes["changes"].append(event)
    if scan.get("gap") or scan.get("complete") is False or len(notes["changes"]) > MAX_CHANGES:
        notes["complete"], notes["changes"] = False, notes["changes"][-MAX_CHANGES:]
    return notes


def before(notes: Any, events: Sequence[Mapping[str, Any]], number: Callable[[Mapping[str, Any]], int]
           ) -> dict[str, Any] | None:
    """The record, when it covers everything before these events; else None."""
    if type(notes) is not dict or notes.get("complete") is not True or not events:
        return None
    return notes if notes["through"] >= number(events[0]) - 1 else None


def counted(notes: Mapping[str, Any], requests: Sequence[Mapping[str, Any]], receipts: Sequence[Mapping[str, Any]],
            number: Callable[[Mapping[str, Any]], int]) -> dict[str, int]:
    """The whole run's requests and receipts: the record's, and the window's newer ones."""
    return {"requests": notes["requests"] + sum(1 for event in requests if number(event) > notes["through"]),
            "receipts": notes["receipts"] + sum(1 for event in receipts if number(event) > notes["through"])}
