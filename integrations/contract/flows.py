"""A contract system's flows, as the core's flow graph reads them (S1, product/flowgraph.py).

Everything comes from the reviewed manifest's comparison model (O7), so a system needs no code:

- a flow is a unit: the model's unit fields are the graph's keys, the first the flow's source and
  the last its target (a host and a destination, say). Every event a unit comes from is a flow
  observation, the approved ones too; Bounded Response's own probes are already outside the model's unit
  sources;
- the baseline's approved table says which flows it approves; an event flow it doesn't approve, or
  that an alert anomaly names, is suspicious: a unit the comparison's controls target;
- the counters the model names for its anomalies (`units.anomalies`: the series, the labels that must
  match, and which label is which unit field) meter flows, which join the event flows they may be;
- with an opted-in Compose project (O10), the services and the networks each is attached to, from
  the read-only `docker inspect` the runtime reader already runs (D21);
- the reviewed reference's assets of an external kind are the targets outside the system;
- each forward action's `stops` is what it would cut.

A manifest with no comparison model (attach's draft has none until a reviewer adds one) still has the
flows its standard events show (Q24): each `login` is a flow from the address it came from to the
service that reported it, none approved by a baseline, a refused or failed one suspicious; so the
Mapper agent can map a drafted system from what it already holds.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from product.comparison import Model
from product.flowgraph import Tally


def external_names(references: Any) -> list[str]:
    """The reviewed reference's assets of an external kind, by name."""
    names = []
    try:
        catalog = references.catalog()
        for identifier in (catalog.get("ids") or {}).get("assets", [])[:64]:
            found = references.lookup("assets", identifier)
            record = found.get("record") if found.get("status") == "ok" else None
            if (type(record) is dict and "external" in str(record.get("kind", ""))
                    and type(record.get("name")) is str):
                names.append(record["name"])
    except (AttributeError, KeyError, TypeError, ValueError, OSError):
        return names
    return names


def evidence(model: Model | None, baseline: Any, references: Any, events: Sequence[Mapping[str, Any]],
             metrics: Mapping[str, Any] | None, runtime: Mapping[str, Any] | None) -> dict[str, Any]:
    links = entities = None
    if type(runtime) is dict:
        entities, links = [], []
        for service, item in sorted(runtime.items())[:64]:
            entities.append({"kind": "service", "name": service})
            for network in (item.get("networks") or [] if type(item) is dict else [])[:8]:
                links.append({"kind": "network", "from": {"kind": "service", "name": service},
                              "to": {"kind": "network", "name": network}})
    if model is None:
        tally = Tally()
        for event in events:
            given = event.get("detail")
            detail: dict[str, Any] = given if type(given) is dict else {}
            if (event.get("event_type") == "login" and type(detail.get("address")) is str
                    and type(event.get("source_asset")) is str):
                tally.add({"source": detail["address"], "target": event["source_asset"]},
                          event_id=event.get("event_id"), at=event.get("timestamp"), approved=False,
                          suspicious=event.get("outcome") in ("denied", "failed"))
        flows = tally.flows()
        return {"fields": ["source", "target"], "source": "source", "target": "target", "flows": flows,
                "entities": entities, "links": links[:128] if links else links,
                "limitations": ["The manifest has no comparison model: its flows are its standard events' "
                                "(each sign-in, from its address to the service), none approved by a baseline."
                                if flows else "The manifest has no comparison model, so it names no flows."]}
    fields = list(model.unit_fields)
    if len(fields) < 2:
        fields = [*fields, "target"]
    tally = Tally()
    for event, values, approved, flagged in model.walk(events, baseline):
        tally.add({field: values.get(field) for field in fields}, event_id=event.get("event_id"),
                  at=event.get("timestamp"), approved=approved, suspicious=flagged or not approved)
    metered = None
    if type(metrics) is dict and type(metrics.get("series")) is list:
        metered = []
        spec: dict[str, Any] = model.anomalies or {}
        rows = model.approved_rows(baseline)
        for series in metrics["series"] if model.anomalies is not None else []:
            if (type(series) is not dict or series.get("name") not in spec["series"]
                    or type(series.get("labels")) is not dict or type(series.get("value")) not in (int, float)
                    or series["value"] <= 0
                    or any(series["labels"].get(key) != value for key, value in spec["labels"].items())):
                continue
            values = {field: series["labels"].get(label) for field, label in spec["fields"].items()}
            values = {field: values.get(field) if type(values.get(field)) is str else None for field in fields}
            # A metered flow joins the event flows it may be; one no event shows is no unit the
            # comparison targets, so it is never suspicious here: unapproved, it is unreviewed (S4).
            metered.append({"fields": values, "series": series["name"], "value": series["value"],
                            "approved": model.approves(values, rows), "suspicious": False})
    return {"fields": fields, "source": fields[0], "target": fields[-1], "flows": tally.flows(),
            "metered": metered, "entities": entities, "links": links[:128] if links else links,
            "external": external_names(references)[:64],
            "scopes": {action["name"]: [dict(match) for match in action["stops"]]
                       for action in model.actions[1:] if action["repair"] is None}}
