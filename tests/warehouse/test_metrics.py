"""Lab contract 3.1.0's GET /metrics (N5a): the read allowlist, strict validation against the vendored
contract's examples, and the vendored lab's counters in process, the siphon step included."""

import json
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from integrations.warehouse import adapter
from integrations.warehouse.watch import Scanner
from lab_fixture import start_lab, tick
from warehouse_reads import RUN

EXAMPLES = Path(__file__).resolve().parents[2] / "integrations" / "warehouse" / "contract" / "examples"
SIPHON_BYTES = 1048576


def series(data, name, **labels):
    """The value of one series, or 0 when the run never incremented it."""
    return next((item["value"] for item in data["series"]
                 if item["name"] == name and all(item["labels"].get(k) == v for k, v in labels.items())), 0)


def test_the_read_adapter_allows_metrics(monkeypatch):
    opened = []
    monkeypatch.setattr(adapter, "build_opener", lambda *_handlers: SimpleNamespace(
        open=lambda url, timeout: opened.append(url) or BytesIO(b"{}")))
    assert adapter.read_docker("/metrics") == {}
    assert opened == ["http://127.0.0.1:8765/metrics"]
    for path in ("/metrics?run_id=" + RUN, "/metrics/gateway"):
        with pytest.raises(ValueError, match="Unsupported warehouse read"):
            adapter.read_docker(path)


@pytest.mark.parametrize("name", ["metrics-w01-initial.json", "metrics-controlled.json", "metrics-siphon.json"])
def test_the_contract_examples_validate(name):
    data = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
    assert adapter.validate_metrics(data, data["run_id"]) is data


def example():
    return json.loads((EXAMPLES / "metrics-w01-initial.json").read_text(encoding="utf-8"))


def changed(change):
    data = example()
    change(data)
    return data


@pytest.mark.parametrize("change", [
    lambda data: data.update(run_id="b" * 24),
    lambda data: data.update(extra=1),
    lambda data: data.update(series={}),
    lambda data: data["series"].append(deepcopy(data["series"][0])),
    lambda data: data["series"].append({"name": "scenario_total", "labels": {}, "value": 1}),
    lambda data: data["series"][0].update(kind="counter"),
    lambda data: data["series"][0].update(value=-1),
    lambda data: data["series"][0].update(value=1.5),
    lambda data: data["series"][0].update(value=True),
    lambda data: data["series"][0]["labels"].update(scenario="siphon"),
    lambda data: data["series"][0]["labels"].pop("host"),
    lambda data: data["series"][0]["labels"].update(host="laptop-3"),
    lambda data: data["series"][0]["labels"].update(outcome="accepted"),
    lambda data: data.update(series=data["series"] * 30),
], ids=["other_run", "extra_key", "series_object", "repeated_series", "unknown_series", "extra_series_key",
        "negative", "float", "bool", "scenario_label", "missing_label", "unknown_host", "wrong_outcome",
        "too_many"])
def test_malformed_metrics_fail_closed(change):
    with pytest.raises(ValueError):
        adapter.validate_metrics(changed(change), example()["run_id"])


def test_the_vendored_lab_counts_ambient_and_step_work(tmp_path, monkeypatch):
    """Unlike /components, /metrics counts steps too, with modeled bytes, and a scan carries it."""
    _service, labs, request = start_lab(tmp_path, monkeypatch)
    orders = labs["orders"]
    run = orders.reset()["run_id"]

    def read(path):
        return request("http://orders:8000" + path)

    assert adapter.validate_metrics(read("/metrics"), run)["series"] == []
    tick(labs, 6)
    orders.operator("/operator/step", {"run_id": run, "activity": "siphon"})
    data = adapter.validate_metrics(read("/metrics"), run)
    flow = {"host": "workstation-07", "process": "inventory-reconciler", "destination": "archive.example.test",
            "outcome": "observed"}
    # Two ambient reconciliations of 8 KiB, then six siphon batches of 1 MiB on the same approved flow.
    assert series(data, "gateway_requests_total", **flow) == 8
    assert series(data, "gateway_bytes_total", **flow) == 2 * 8192 + 6 * SIPHON_BYTES
    assert series(data, "orders_total", station="workstation-07", outcome="accepted") == 8
    assert series(data, "process_runs_total", process="report-builder") == 1
    scan = Scanner().scan(read)
    assert scan["metrics"] == data and scan["components"]["components"]["order-service"]["accepted"] == 12
    # A siphon step's events name no activity, and look like reconciliation.
    events = read("/events?limit=100&after=0")["events"]
    assert "siphon" not in json.dumps(events)
    assert {event["detail"].get("process") for event in events if event["event_type"] == "process_start"} == {
        "inventory-reconciler"}


def test_a_scan_stands_without_metrics(tmp_path, monkeypatch):
    _service, labs, request = start_lab(tmp_path, monkeypatch)
    labs["orders"].reset()

    def read(path):
        if path == "/metrics":
            raise OSError("not answering")
        return request("http://orders:8000" + path)

    scan = Scanner().scan(read)
    assert scan["metrics"] is None and scan["components"] is not None
