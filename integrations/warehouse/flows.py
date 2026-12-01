"""The warehouse lab's flows, as the core's flow graph reads them (S1, product/flowgraph.py).

A flow is a host, a process, the account it runs as, and a destination, as in the comparison
(impact.py). The lab shows them three ways (contract 3.1.0):

- events: a workstation's completed connection to order-service, a completed gateway upload to an
  external destination, and an inventory read (`db_query`, its destination the table it read);
- counters: `gateway_bytes_total` (each upload flow, by its labels), `orders_total` (each station's
  accepted orders, which fulfillment-client submits to order-service) and
  `inventory_rows_read_total` (each reader of the stock table). Ambient work is metered this way,
  never logged;
- the reviewed baseline: which flows and readers it approves, and which account a process runs as.

An event flow is suspicious when it is an external upload or an inventory read the baseline doesn't
approve (what the comparison's suspicious flows and rule R3 look at); a flow only the counters show
is never suspicious by itself. Denied and failed attempts are a control's effect, not a flow that
ran, so they are left out. Each forward action's scope is the flows it would cut, as in the
warehouse's agent-contract manifest.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from integrations.warehouse import actions
from integrations.warehouse.impact import HELPER, WORKSTATION, BaselineView
from product.flowgraph import Tally

FIELDS = ["host", "process", "account", "destination"]
EXTERNAL = (actions.DESTINATION, "drop.example.test")
CLIENT = "fulfillment-client"
SCOPES = {
    "restrict_network_flow": [{"host": WORKSTATION, "process": HELPER, "destination": actions.DESTINATION}],
    "block_one_destination": [{"destination": actions.DESTINATION}],
    "disable_account": [{"account": actions.ACCOUNT}],
    "activate_backup": [],
    "isolate_workstation": [{"host": WORKSTATION}],
}


def _approved_read(view: BaselineView, process: Any) -> bool:
    return process in view.readers


def evidence(events: Sequence[Mapping[str, Any]], metrics: Mapping[str, Any] | None,
             baseline: Any) -> dict[str, Any]:
    view = baseline if isinstance(baseline, BaselineView) else BaselineView(baseline)
    started: dict[tuple[Any, Any], str] = {}
    tally = Tally()

    def account(host: Any, process: Any) -> Any:
        return started.get((host, process)) or view.account(host, process)

    for event in events:
        detail = event.get("detail") or {}
        kind, outcome = event.get("event_type"), event.get("outcome")
        if kind == "process_start" and type(detail.get("account")) is str:
            started[(event.get("source_asset"), detail.get("process"))] = detail["account"]
            continue
        values = None
        if kind == "network_connection" and outcome == "observed" and detail.get("connection") == "completed":
            host, process, destination = event.get("workstation_id"), detail.get("process"), detail.get("destination")
            approved = (host, process, destination) in view.flows
            values = {"host": host, "process": process, "account": account(host, process), "destination": destination}
            suspicious = destination in EXTERNAL and not approved
        elif kind == "db_query" and outcome == "observed":
            host, process = detail.get("host"), detail.get("process")
            approved = _approved_read(view, process)
            values = {"host": host, "process": process, "account": detail.get("account") or account(host, process),
                      "destination": detail.get("table")}
            suspicious = not approved
        if values is not None and values["host"] and values["destination"]:
            tally.add(values, event_id=event.get("event_id"), at=event.get("timestamp"), approved=approved,
                      suspicious=suspicious)
    metered = None
    if type(metrics) is dict and type(metrics.get("series")) is list:
        metered = []
        for series in metrics["series"]:
            if type(series) is not dict or type(series.get("labels")) is not dict:
                continue
            name, labels, value = series.get("name"), series["labels"], series.get("value")
            if type(value) not in (int, float) or value is None or value <= 0:
                continue
            if name == "gateway_bytes_total" and labels.get("outcome") == "observed":
                host, process, destination = labels.get("host"), labels.get("process"), labels.get("destination")
                approved = (host, process, destination) in view.flows
                values = {"host": host, "process": process,
                          "account": labels.get("account") or view.account(host, process), "destination": destination}
                suspicious = destination in EXTERNAL and not approved
            elif name == "orders_total" and labels.get("outcome") == "accepted":
                host = labels.get("station")
                values = {"host": host, "process": CLIENT, "account": view.account(host, CLIENT),
                          "destination": actions.ORDER_SERVICE}
                approved, suspicious = (host, CLIENT, actions.ORDER_SERVICE) in view.flows, False
            elif name == "inventory_rows_read_total":
                host, process = labels.get("host"), labels.get("process")
                approved = _approved_read(view, process)
                values = {"host": host, "process": process,
                          "account": labels.get("account") or view.account(host, process),
                          "destination": view.table or "stock"}
                suspicious = not approved
            else:
                continue
            if values["host"] and values["destination"]:
                # Only events make the flows a control targets: a metered flow is never suspicious
                # by itself, and unapproved it is unreviewed (S4).
                metered.append({"fields": values, "series": name, "value": value, "approved": approved,
                                "suspicious": False})
    return {"fields": list(FIELDS), "source": "host", "target": "destination", "flows": tally.flows(),
            "metered": metered, "external": list(EXTERNAL), "scopes": {name: [dict(match) for match in matches]
                                                   for name, matches in SCOPES.items()},
            "limitations": ["Ambient work shows only in the lab's counters, so a counted flow has no event IDs."]}
