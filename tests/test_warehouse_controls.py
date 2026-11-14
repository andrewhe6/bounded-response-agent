"""Warehouse evidence includes the control state, and the simulation matches the real lab (C4d)."""

import asyncio
import importlib.util
import json
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

import warehouse_actions as actions
from test_warehouse import DockerReads, RUN, default_controls
from warehouse_adapter import WarehouseEvidence, timestamp
from warehouse_impact import simulate_response

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests" / "fixtures" / "warehouse_lab" / "service.py"
EVIDENCE = REPO / "warehouse" / "evidence"


def test_capture_binds_the_control_state_into_digest_and_environment():
    async def check():
        reads = DockerReads("suspicious")
        evidence = await WarehouseEvidence(reads).capture(5)
        assert evidence.controls == default_controls(RUN)
        environment = (await evidence.call_tool("get_it_environment", {})).structured_content
        assert environment["controls"] == default_controls(RUN)
        digest = evidence.digest()
        reads.controls["flow"]["restricted"] = True
        assert not await evidence.is_current()
        assert (await evidence.call_tool("get_it_recent_events", {"minutes": 5, "limit": 10})).structured_content[
            "status"] == "stale_evidence"
        changed = await WarehouseEvidence(reads).capture(5, end=evidence.end.isoformat())
        assert changed.digest() != digest
    asyncio.run(check())


@pytest.mark.parametrize("fault", ["other_run", "extra_key", "missing_part", "wrong_id", "bad_flag", "bad_intake",
                                   "not_object", "unavailable"])
def test_malformed_or_unavailable_control_state_fails_closed(fault):
    reads = DockerReads()
    if fault == "other_run": reads.controls["run_id"] = "b" * 24
    elif fault == "extra_key": reads.controls["fault_active"] = False
    elif fault == "missing_part": del reads.controls["account"]
    elif fault == "wrong_id": reads.controls["destination"]["name"] = "other.example.test"
    elif fault == "bad_flag": reads.controls["workstation"]["connected"] = "yes"
    elif fault == "bad_intake": reads.controls["order_intake"]["active"] = "laptop-3"
    elif fault == "not_object": reads.controls = []
    def reader(path):
        if fault == "unavailable" and path == "/controls":
            raise ValueError("Warehouse read unavailable")
        return reads(path)
    with pytest.raises(ValueError):
        asyncio.run(WarehouseEvidence(reader).capture(5))


def test_recorded_evidence_replays_with_the_default_control_state():
    # W01-W09 predate /controls. The test reader supplies the lab's default control state; the
    # committed files are read, never edited.
    folder = EVIDENCE / "W06" / "01-initial"
    files = {name: (folder / f"{name}.json").read_bytes() for name in ("events", "health", "rules")}
    recorded = {name: json.loads(raw) for name, raw in files.items()}
    run = recorded["health"]["run_id"]

    def reader(path):
        if path == "/controls":
            return default_controls(run)
        return deepcopy(recorded["events" if path.startswith("/events") else path.strip("/")])

    async def check():
        end = timestamp(recorded["events"]["events"][-1]["timestamp"]) + timedelta(seconds=1)
        evidence = await WarehouseEvidence(reader).capture(10, end=end.isoformat())
        assert evidence.controls == default_controls(run) and evidence.data == recorded["events"]
        result = (await evidence.call_tool("get_it_recent_events", {"minutes": 10, "limit": 100})).structured_content
        assert result["status"] == "ok" and result["returned"] == recorded["events"]["latest_sequence"]
    asyncio.run(check())
    assert {name: (folder / f"{name}.json").read_bytes() for name in files} == files


def vendored_lab(tmp_path):
    spec = importlib.util.spec_from_file_location("controls_lab", FIXTURE)
    service = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(service)
    service.TOKEN_PATH = tmp_path / "private-control-token"
    labs = {name: service.Lab(name) for name in ("orders", "workstation", "gateway", "external")}

    def request(url, body=None, authenticated=False):
        parsed = urlsplit(url)
        role = parsed.hostname if parsed.hostname in labs else "orders"
        if body is None:
            return deepcopy(labs[role].get(parsed.path, parse_qs(parsed.query)))
        return deepcopy(labs[role].post(parsed.path, body, parsed.port == 8001))

    service.request = request
    return labs["orders"], request


def state_of(read):
    return {"controls": read("http://orders:8000/controls"),
            "order_service_available": read("http://orders:8000/health")["order_service"]["available"]}


def observed_probe(orders, read, run, activity):
    result = orders.operator("/operator/step", {"run_id": run, "activity": activity})
    sequence = result["event_sequence"]
    events = [e for e in read(f"http://orders:8000/events?limit=100&after={sequence['after']}&run_id={run}")["events"]
              if int(e["event_id"][4:]) <= sequence["last"]]
    stations = {e["source_asset"] for e in events if e["event_type"] == "network_connection"
                and e["detail"]["destination"] == "order-service"}
    denials = [e["detail"]["reason"] for e in events if e["event_type"] == "control_denial"]
    return {"orders_accepted": result["orders_accepted"], "order_station": stations.pop() if stations else None,
            "requests": result["requests"], "receipts": sum(e["event_type"] == "destination_received" for e in events),
            "denial": denials[0] if denials else None}


CASES = [(entry.name, False) for entry in actions.FORWARD] + [("isolate_workstation", True)] + [
    (name, True) for name in ("allow_network_flow", "unblock_one_destination", "enable_account", "restore_primary",
                              "reconnect_workstation")]
SETUP = {"allow_network_flow": "restrict_network_flow", "unblock_one_destination": "block_one_destination",
         "enable_account": "disable_account", "restore_primary": "activate_backup",
         "reconnect_workstation": "isolate_workstation", "isolate_workstation": "activate_backup"}


@pytest.mark.parametrize("action,prepared", CASES)
@pytest.mark.parametrize("activity", ["helper", "reconcile", "orders"])
def test_simulation_predicts_the_vendored_lab(tmp_path, action, prepared, activity):
    orders, read = vendored_lab(tmp_path)
    run = orders.reset()["run_id"]
    if prepared:
        orders.operator("/control", {"run_id": run, "action": SETUP[action],
                                     "target": actions.REGISTRY[SETUP[action]].target})
    prediction = simulate_response(action, state_of(read))
    assert prediction["status"] == "ok"
    if action != actions.MONITOR:
        orders.operator("/control", {"run_id": run, "action": action, "target": prediction["target"]})
    after = state_of(read)
    assert {part: after["controls"][part] for part in prediction["controls_after"]} == prediction["controls_after"]
    assert observed_probe(orders, read, run, activity) == prediction["probes_after"][activity]
    health = read("http://orders:8000/health")
    assert health["healthy"] is prediction["mission_requirement_met"]
