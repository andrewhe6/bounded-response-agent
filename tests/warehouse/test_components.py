"""Lab contract 3.0.0's GET /components (M3a): the read allowlist, strict validation against the
vendored contract's examples, and the vendored lab's ambient ticks in process."""

import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from integrations.warehouse import adapter
from lab_fixture import start_lab, tick
from warehouse_reads import default_components, RUN

EXAMPLES = Path(__file__).resolve().parents[2] / "integrations" / "warehouse" / "contract" / "examples"
UNMETERED = ("/events?limit=100&after=0", "/health", "/rules", "/controls")


def test_the_read_adapter_allows_components(monkeypatch):
    opened = []
    monkeypatch.setattr(adapter, "build_opener", lambda *_handlers: SimpleNamespace(
        open=lambda url, timeout: opened.append(url) or BytesIO(b"{}")))
    assert adapter.read_docker("/components") == {}
    assert opened == ["http://127.0.0.1:8765/components"]
    for path in ("/components?run_id=" + RUN, "/components/gateway"):
        with pytest.raises(ValueError, match="Unsupported warehouse read"):
            adapter.read_docker(path)


@pytest.mark.parametrize("name", ["components-w01-initial.json", "components-controlled.json"])
def test_the_contract_examples_validate(name):
    data = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
    assert adapter.validate_components(data, data["run_id"]) is data


def changed(change):
    data = default_components(RUN)
    change(data)
    return data


@pytest.mark.parametrize("change", [
    lambda data: data.update(run_id="b" * 24),
    lambda data: data.update(run_id=None),
    lambda data: data.update(extra=1),
    lambda data: data.pop("traffic"),
    lambda data: data["traffic"].update(enabled="yes"),
    lambda data: data["traffic"].update(interval_seconds=0),
    lambda data: data["traffic"].update(ticks=-1),
    lambda data: data["traffic"].update(scenario="stager"),
    lambda data: data["components"].pop("drop.example.test"),
    lambda data: data["components"].update({"laptop-3": {"orders": 1}}),
    lambda data: data["components"]["gateway"].update(denied=-1),
    lambda data: data["components"]["gateway"].update(denied=True),
    lambda data: data["components"]["gateway"].update(denied=1.0),
    lambda data: data["components"]["reporting"].pop("uploads"),
    lambda data: data["components"]["inventory"].update(fault_active=0),
], ids=["other_run", "no_run", "extra_key", "no_traffic", "enabled_text", "interval_zero", "negative_ticks",
        "operator_metadata", "missing_component", "unknown_component", "negative_counter", "bool_counter",
        "float_counter", "missing_counter", "fault_key"])
def test_malformed_components_fail_closed(change):
    with pytest.raises(ValueError):
        adapter.validate_components(changed(change), RUN)


def test_ambient_ticks_change_only_components(tmp_path, monkeypatch):
    """Business traffic is metered, never logged: ticks change /components alone, so evidence and the
    Execution agent's exact before-and-after reads never see it."""
    _service, labs, request = start_lab(tmp_path, monkeypatch)
    orders = labs["orders"]
    run = orders.reset()["run_id"]
    orders.operator("/operator/step", {"run_id": run, "activity": "helper"})

    def read(path):
        return request("http://orders:8000" + path)

    before = [read(path) for path in UNMETERED]
    assert adapter.validate_components(read("/components"), run)["traffic"]["ticks"] == 0
    tick(labs, 5)
    assert [read(path) for path in UNMETERED] == before
    view = adapter.validate_components(read("/components"), run)
    assert view["traffic"]["ticks"] == 5
    assert view["components"]["order-service"] == {"accepted": 10, "failed": 0}
    assert view["components"]["reporting"] == {"reports": 1, "uploads": 1, "uploads_denied": 0}
