"""The warehouse lab's counters as the anomaly detector reads them (lab contract 3.1.0, decision D16).

`GET /metrics` counts all work, ambient and step alike. The detector (product/detection/anomaly.py)
learns these series and judges the ones named here:

- `gateway_bytes_total`: a flow the warm-up never saw (A1), or a flow's volume far above its learned
  rate (A2). Uploads are what leaves the warehouse, and bytes carry both their rate and their size.
- `inventory_rows_read_total`: a reader or query the warm-up never saw (A1), or a read volume far
  above the learned one (A2).
- `orders_total`: a lane whose steady orders stopped (A3, a note: the mission's health and the
  rules answer what stops it).

Denied and failed outcomes are a control's effect, which the rules and the echo
already answer, so the detector ignores them. The reviewed baseline's `metric_limits` (A4) can
name any series.
"""

from __future__ import annotations

from typing import Any, Mapping

from product.detection.anomaly import SeriesRule

SCOPE = {
    # A spike must exceed the learned rate by 1 MiB a minute: ambient uploads stay under 300 KiB. A new or
    # spiking upload flow is consistent with exfiltration over it (section T, D50: evidence, never proof).
    "gateway_bytes_total": SeriesRule(new=True, spike_floor=1048576.0, techniques=("T1041", "T1048", "T1030")),
    # Ambient stock reads stay under 2,400 rows a minute. A new or spiking reader is consistent with collection.
    "inventory_rows_read_total": SeriesRule(new=True, spike_floor=5000.0, techniques=("T1005", "T1119")),
    # Each lane submits about 20 ambient orders a minute. A drop is a note, consistent with no technique.
    "orders_total": SeriesRule(drop_floor=6.0, techniques=()),
}
IGNORE = {"outcome": ("denied", "failed")}


def describe(name: str, labels: Mapping[str, str]) -> tuple[str, str]:
    """A series in words, and its unit."""
    if name in ("gateway_bytes_total", "gateway_requests_total"):
        subject = (f"{labels.get('process')}'s uploads from {labels.get('host')} to {labels.get('destination')}"
                   + ("" if labels.get("outcome") == "observed" else f" ({labels.get('outcome')})"))
        return subject, "bytes" if name == "gateway_bytes_total" else "requests"
    if name == "inventory_rows_read_total":
        return f"{labels.get('process')}'s {labels.get('query')} of the stock table", "rows"
    if name == "orders_total":
        return f"{labels.get('outcome')} orders from {labels.get('station')}", "orders"
    if name == "process_runs_total":
        return f"runs of {labels.get('process')} on {labels.get('host')}", "runs"
    if name == "control_denials_total":
        return f"refusals on {labels.get('host')} ({labels.get('reason')})", "refusals"
    return name, "counts"


def limits(baseline: Any) -> list[dict[str, Any]]:
    """The reviewed baseline's hard limits (A4), or none without a baseline."""
    value = baseline.get("metric_limits") if type(baseline) is dict else None
    return list(value) if type(value) is list else []
