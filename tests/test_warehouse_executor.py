"""Trusted execution boundaries against the lab's real state machine; no Docker/model calls."""

import asyncio
import importlib.util
import json
import sys
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from starlette.testclient import TestClient

import server
import warehouse_control as control
import warehouse_executor as execution
from decision import DecisionRunner
from integration_settings import WarehouseSettings
from monitor import MonitorRunner
from reference_store import ReferenceStore
from runtime_store import RuntimeJournal
from test_decision import FakeModel, final, settings
from test_warehouse import model_for
from test_warehouse_approval import review  # noqa: F401 - shared dashboard fixture
from test_warehouse_decision import selection
from warehouse_adapter import WarehouseEvidence
from warehouse_decision import WarehouseDecisionEvidence
from warehouse_executor import WarehouseExecutor
from warehouse_grant import WarehouseGrantAuthority


PROBE = control.probe_operation("helper")
LAB_SERVICE = Path(__file__).resolve().parent / "fixtures" / "warehouse_lab" / "service.py"


@pytest.fixture
def lab_settings(tmp_path):
    folder = tmp_path / "warehouse"
    folder.mkdir()
    (folder / "compose.yaml").write_text("name: warehouse-demo\nservices: {}\n", encoding="utf-8")
    return WarehouseSettings(lab_dir=folder)


@pytest.fixture
def lab(tmp_path):
    spec = importlib.util.spec_from_file_location("execution_lab", LAB_SERVICE)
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
    orders = labs["orders"]
    run = orders.reset()["run_id"]
    for _ in range(3):
        orders.operator("/operator/step", {"run_id": run, "activity": "helper"})

    class Transport:
        def __init__(self):
            self.sent, self.reads = [], []
            self.after_write = self.before_write = self.after_read = None

        def reader(self, path):
            return request("http://orders:8000" + path)

        def read(self, route, run_id, after=None):
            self.reads.append((route, run_id))
            path = ("/" + route if route != "events" else f"/events?limit=100&after=0&run_id={run_id}"
                    if after is None else f"/events?limit=100&after={after}&order=oldest&run_id={run_id}")
            try:
                result = self.reader(path)
            except service.Rejected as error:
                raise ValueError("run_changed" if error.status == 409 else "read_unavailable") from None
            if self.after_read:
                result = self.after_read(route, result)
            return result

        def write(self, operation, run_id):
            assert operation in control.OPERATIONS
            self.sent.append((operation, run_id))
            if self.before_write:
                reply = self.before_write(operation)
                if reply is not None:
                    return reply
            probe = control.PROBE_OPERATIONS.get(operation)
            path = "/operator/step" if probe else "/control"
            body = ({"run_id": run_id, "activity": probe} if probe else
                    {"run_id": run_id, "action": operation, "target": control.PAIRS[operation]})
            try:
                reply = {"status": 200, "result": orders.operator(path, body)}
            except service.Rejected as error:
                reply = {"status": error.status, "error": "peer_rejected"}
            if self.after_write:
                reply = self.after_write(operation, reply)
            return reply

    transport = Transport()
    return SimpleNamespace(service=service, labs=labs, orders=orders, run=run, transport=transport,
                           journal=RuntimeJournal(tmp_path / "audit"), refs=tmp_path / "reference.json")


async def approved(lab):
    lab.refs.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(lab.refs)
    monitor = await WarehouseEvidence(lab.transport.reader, refs).capture(5)
    report = (await MonitorRunner(model_for(), monitor, settings()).run(run_id=lab.run))["report"]
    evidence = await WarehouseDecisionEvidence(lab.transport.reader, refs).capture(5, end=report["window_end"])
    choice = selection(control.BLOCK)
    choice["event_ids"] = ["evt-000007"]
    result = await DecisionRunner(FakeModel(final(choice)), evidence, settings()).run(
        report=report, evidence_digest=evidence.digest())
    assert result["status"] == "completed", result
    proposal = result["proposal"]
    grants = WarehouseGrantAuthority()
    grant = await grants.issue(proposal, report, evidence)
    assert grant is not None
    executor = WarehouseExecutor(grants, lab.transport, lab.journal)
    return executor, grant, proposal, report, evidence


def run(lab, change=None):
    async def execute():
        executor, grant, proposal, report, evidence = await approved(lab)
        if change:
            change(executor, grant, proposal, report, evidence)
        result = await executor.execute(grant, proposal, report, evidence)
        records = [json.loads(line) for line in (lab.journal.directory / "audit.jsonl").read_text().splitlines()]
        assert all(len(r["details"]) <= 500 for r in records)
        assert json.loads(records[-1]["details"])["phase"] == "outcome"
        assert lab.service.token() not in json.dumps(result) + json.dumps(records)
        return result
    return asyncio.run(execute())


def test_rc02_exact_block_preserves_orders_and_grant_is_spent(lab):
    async def execute():
        executor, grant, proposal, report, evidence = await approved(lab)
        result = await executor.execute(grant, proposal, report, evidence)
        assert result["status"] == "verified", result
        assert result["control_took_effect"] is result["mission_requirements_met"] is True
        assert executor.grants.expiry(grant) is None
        assert (await executor.execute(grant, proposal, report, evidence))["status"] == "denied"
    asyncio.run(execute())
    assert lab.transport.sent == [(control.BLOCK, lab.run), (PROBE, lab.run)]
    assert lab.orders.processed == 8 and lab.labs["gateway"].blocked
    assert all(run_id == lab.run for _, run_id in lab.transport.reads)


def test_rc14_rollback_restores_path_but_not_mission(lab):
    lab.orders.operator("/operator/fault", {"run_id": lab.run, "operation": "arm_after_action"})
    result = run(lab)
    assert result["status"] == "rolled_back" and result["reason"] == "mission_failed"
    assert result["control_took_effect"] is True and result["mission_requirements_met"] is False
    assert result["rollback"] == "path_restored_mission_not_restored"
    assert result["mission_restored"] is False and "Path restored, mission not restored" in result["message"]
    assert lab.transport.sent == [(control.BLOCK, lab.run), (PROBE, lab.run),
                                  (control.UNBLOCK, lab.run), (PROBE, lab.run)]
    assert not lab.labs["gateway"].blocked and lab.orders.fault and lab.orders.processed == 6
    assert lab.labs["external"].received == 4


@pytest.mark.parametrize("fault", ["reset", "ready", "gap", "truncated", "dropped", "health", "worker",
    "blocked", "steps", "target", "isolation", "expiry", "policy", "report", "evidence", "spent"])
def test_preconditions_deny_before_control(lab, fault):
    def change(executor, grant, proposal, report, evidence):
        if fault == "reset": lab.orders.reset()
        elif fault == "ready":
            lab.transport.after_read = lambda route, result: {**result, "ready": False} if route == "ready" else result
        elif fault in {"gap", "truncated", "dropped"}:
            def corrupt(route, result):
                if route == "events":
                    if fault == "gap": result["events"].pop(2)
                    elif fault == "truncated": result["truncated"] = True
                    else: result["dropped_events"] = 1
                return result
            lab.transport.after_read = corrupt
        elif fault == "health": lab.orders.fault = True
        elif fault == "worker": lab.labs["workstation"].connected = False
        elif fault == "blocked": lab.labs["gateway"].blocked = True
        elif fault == "steps": lab.labs["workstation"].steps = 11
        elif fault == "target": proposal["target"] = "other.test"
        elif fault == "isolation": proposal["action"] = "isolate_workstation"
        elif fault == "expiry": executor.grants._grants[grant]["expires_at"] = "2000-01-01T00:00:00+00:00"
        elif fault == "policy": lab.refs.write_text(lab.refs.read_text().replace("0.5.0-reviewed", "9.9.9-test"))
        elif fault == "report": report["report_id"] = "RPT-OTHER"
        elif fault == "evidence": lab.orders.emit("order-service", "health_condition", {"available": True})
        else: executor.grants.clear()
    result = run(lab, change)
    assert result["status"] == "denied", result
    assert not lab.transport.sent


@pytest.mark.parametrize("fault", ["version_1", "version_3", "no_version", "peer_restarted", "peer_other_run",
                                   "peer_missing", "extra_key"])
def test_readiness_requires_contract_v2_and_peers_on_the_bound_run(lab, fault):
    # C2b (G1): /ready must report a 2.x contract and every peer on the approval-bound run.
    def change(*_):
        def ready(route, result):
            if route != "ready":
                return result
            if fault == "version_1": result["contract_version"] = "1.0.1"
            elif fault == "version_3": result["contract_version"] = "3.0.0"
            elif fault == "no_version": del result["contract_version"]
            elif fault == "peer_restarted": result["peers"]["gateway"] = None
            elif fault == "peer_other_run": result["peers"]["external"] = "b" * 24
            elif fault == "peer_missing": del result["peers"]["workstation"]
            else: result["operator"] = True
            return result
        lab.transport.after_read = ready
    result = run(lab, change)
    assert result["status"] == "denied" and result["reason"] == "denied_precondition", result
    assert not lab.transport.sent


@pytest.mark.parametrize("fault", ["control_range_moved", "control_range_ahead", "probe_range_moved",
                                   "probe_range_ahead", "event_after_probe"])
def test_event_sequence_bounds_what_a_call_produced(lab, fault):
    # C2b (G2): a control or probe is judged only by the events its event_sequence names, and
    # nothing else may sit between the reads around it. Any mismatch is never verified.
    def after(op, reply):
        if reply.get("status") != 200:
            return reply
        sequence = reply["result"]["event_sequence"]
        if op == control.BLOCK and fault == "control_range_moved": sequence["after"] -= 1
        elif op == control.BLOCK and fault == "control_range_ahead": sequence["last"] += 1
        elif op == PROBE and len(lab.transport.sent) == 2:
            if fault == "probe_range_moved": sequence["after"] += 1
            elif fault == "probe_range_ahead": sequence["last"] += 1
            elif fault == "event_after_probe":
                lab.orders.emit("order-service", "order_update", {"order_id": "other", "accepted": True})
        return reply
    lab.transport.after_write = after
    result = run(lab)
    assert result["status"] != "verified", result
    assert result["reason"] in {"inconclusive_evidence_changed", "inconclusive_evidence_incomplete"}, result
    assert lab.transport.sent.count((control.BLOCK, lab.run)) == 1


def test_change_during_grant_recheck_denies_before_write(lab):
    def change(executor, *_):
        original = executor.grants.consume
        async def consume(*args):
            result = await original(*args)
            lab.orders.emit("order-service", "health_condition", {"available": True})
            return result
        executor.grants.consume = consume
    assert run(lab, change)["status"] == "failed"
    assert not lab.transport.sent


@pytest.mark.parametrize("deadline", ["proposal", "grant"])
def test_deadline_checked_after_final_reads_before_block(lab, monkeypatch, deadline):
    def change(executor, grant, proposal, *_):
        original = executor.snapshot
        reads = 0
        async def snapshot(run_id):
            nonlocal reads
            result = await original(run_id)
            reads += 1
            if reads == 2:
                if deadline == "proposal":
                    proposal["expires_at"] = "2000-01-01T00:00:00+00:00"
                else:
                    future = datetime.now(timezone.utc) + timedelta(minutes=6)
                    monkeypatch.setattr(execution, "datetime", SimpleNamespace(now=lambda *_: future))
            return result
        executor.snapshot = snapshot
    result = run(lab, change)
    assert result["status"] == "denied" and result["reason"] == "denied_grant_expired"
    assert not lab.transport.sent


def test_rc16_lost_control_response_reconciles_without_retry(lab):
    lab.transport.after_write = lambda op, reply: {"status": None} if op == control.BLOCK else reply
    assert run(lab)["status"] == "verified"
    assert lab.transport.sent == [(control.BLOCK, lab.run), (PROBE, lab.run)]


@pytest.mark.parametrize("status", [None, 302, 400, 401, 409, 500, 503])
def test_rejected_or_missing_control_never_retried(lab, status):
    lab.transport.before_write = lambda op: {"status": status} if op == control.BLOCK else None
    result = run(lab)
    assert result["status"] == "failed" and result["reason"] == "apply_failed"
    assert lab.transport.sent == [(control.BLOCK, lab.run)]
    assert any(route == "rules" for route, _ in lab.transport.reads)


@pytest.mark.parametrize("fault", ["run", "foreign", "incomplete", "read_failure", "probe_failure",
    "probe_lost", "leak", "unblocked", "bad_control_response", "rollback_failure", "rollback_probe_failure"])
def test_post_apply_failures_never_claim_success(lab, fault):
    if fault in {"rollback_failure", "rollback_probe_failure"}:
        lab.orders.armed = True
    def before(op):
        if fault == "probe_failure" and op == PROBE and len(lab.transport.sent) == 2:
            return {"status": 409}
        if fault == "rollback_failure" and op == control.UNBLOCK:
            return {"status": 503}
        if fault == "rollback_probe_failure" and op == PROBE and len(lab.transport.sent) == 4:
            return {"status": 503}
    lab.transport.before_write = before
    def after(op, reply):
        if op == control.BLOCK:
            if fault == "run": lab.orders.reset()
            elif fault == "foreign": lab.orders.operator("/control", {"run_id": lab.run,
                    "action": control.UNBLOCK, "target": control.DESTINATION})
            elif fault == "incomplete":
                lab.transport.after_read = lambda route, result: {**result, "truncated": True} if route == "events" else result
            elif fault == "read_failure":
                def unavailable(*_): raise OSError("private diagnostic must not leak")
                lab.transport.read = unavailable
            elif fault == "bad_control_response": reply["result"]["after"]["blocked"] = False
        if op == PROBE and len(lab.transport.sent) == 2:
            if fault == "probe_lost": return {"status": None}
            if fault == "leak": lab.orders.emit("external", "destination_received", {"request_number": 99})
            if fault == "unblocked": lab.labs["gateway"].blocked = False
        return reply
    lab.transport.after_write = after
    result = run(lab)
    assert result["status"] != "verified", result
    assert lab.transport.sent.count((control.BLOCK, lab.run)) == 1
    assert lab.transport.sent.count((control.UNBLOCK, lab.run)) <= 1
    if fault in {"run", "foreign", "incomplete", "read_failure", "unblocked"}:
        assert (control.UNBLOCK, lab.run) not in lab.transport.sent
    if fault in {"probe_failure", "probe_lost", "leak", "bad_control_response"}:
        assert result["rollback"] == "restored", result
    if fault == "rollback_failure": assert result["rollback"] == "rollback_apply_failed"
    if fault == "rollback_probe_failure": assert result["rollback"] == "rollback_inconclusive"


def test_audit_unavailable_denies_before_control(lab, monkeypatch):
    async def execute():
        executor, grant, proposal, report, evidence = await approved(lab)
        def fail(*_): raise OSError("private diagnostic")
        monkeypatch.setattr(lab.journal, "append", fail)
        result = await executor.execute(grant, proposal, report, evidence)
        assert result["status"] == "failed" and result["audit_persisted"] is False
        assert "private diagnostic" not in json.dumps(result)
    asyncio.run(execute())
    assert not lab.transport.sent


def test_intermediate_audit_failure_cannot_record_verified_outcome(lab, monkeypatch):
    original = lab.journal.append
    def append(kind, record):
        if json.loads(record["details"])["phase"] == control.BLOCK:
            raise OSError("private diagnostic")
        original(kind, record)
    monkeypatch.setattr(lab.journal, "append", append)
    result = run(lab)
    assert result["status"] == "failed" and result["audit_persisted"] is False
    records = [json.loads(line) for line in (lab.journal.directory / "audit.jsonl").read_text().splitlines()]
    assert json.loads(records[-1]["details"])["status"] == "failed"


@pytest.mark.parametrize("operation", ["probe", "probe:bulk", "probe:helper;whoami", "reset", "fault",
    "authorize", "bulk", "http://example.test", "probe; whoami", None, "isolate_workstation "])
def test_transport_refuses_unlisted_operations_before_spawning(monkeypatch, operation):
    monkeypatch.setattr(control.subprocess, "run", lambda *_a, **_k: pytest.fail("spawned"))
    with pytest.raises(ValueError): control.WarehouseControl().write(operation, "a" * 24)


@pytest.mark.parametrize("run_id", [None, "", "a" * 23, "A" * 24, "a" * 24 + ";whoami"])
def test_transport_refuses_unbound_run_before_spawning(monkeypatch, run_id):
    monkeypatch.setattr(control.subprocess, "run", lambda *_a, **_k: pytest.fail("spawned"))
    with pytest.raises(ValueError): control.WarehouseControl().write(control.BLOCK, run_id)


def test_transport_uses_fixed_arguments_and_suppresses_diagnostics(monkeypatch, lab_settings):
    def spawn(args, **kwargs):
        assert args == ["docker", "compose", "exec", "-T", "orders", "python", "-c",
                        control.CONTROL_PROGRAM, "a" * 24, control.BLOCK]
        assert kwargs["shell"] is False and kwargs["cwd"] == lab_settings.lab_dir
        assert kwargs["capture_output"] and kwargs["timeout"] == 20
        return SimpleNamespace(returncode=1, stdout="private token", stderr="private token")
    monkeypatch.setattr(control.subprocess, "run", spawn)
    assert control.WarehouseControl(lab_settings).write(control.BLOCK, "a" * 24) == {"status": None}


@pytest.mark.parametrize("compose", [None, "", "name: other-lab\n", "  name: warehouse-demo\n",
                                     "# name: warehouse-demo\n", "x-name: warehouse-demo\n"])
def test_transport_refuses_unset_or_foreign_lab_dir_before_spawning(monkeypatch, tmp_path, compose):
    monkeypatch.setattr(control.subprocess, "run", lambda *_a, **_k: pytest.fail("spawned"))
    folder = tmp_path / "warehouse"
    folder.mkdir()
    if compose is not None:
        (folder / "compose.yaml").write_text(compose, encoding="utf-8")
    transport = control.WarehouseControl(WarehouseSettings(lab_dir=folder))
    unset = control.WarehouseControl()  # the tests' private settings file is absent: no lab_dir
    for item in (transport, unset):
        assert item.writable() is False
        assert item.write(control.BLOCK, "a" * 24) == {"status": None}


@pytest.mark.parametrize("line", ["name: warehouse-demo", "name: 'warehouse-demo'",
                                  'name: "warehouse-demo"  # lab project'])
def test_transport_accepts_the_lab_project_name(tmp_path, line):
    (tmp_path / "compose.yaml").write_text(f"{line}\nservices: {{}}\n", encoding="utf-8")
    assert control.WarehouseControl(WarehouseSettings(lab_dir=tmp_path)).writable() is True


def test_executor_refuses_an_unwritable_transport_before_spending_the_grant(lab):
    lab.transport.writable = lambda: False
    async def execute():
        executor, grant, proposal, report, evidence = await approved(lab)
        result = await executor.execute(grant, proposal, report, evidence)
        assert result["status"] == "denied" and result["reason"] == "denied_transport_unavailable"
        assert executor.grants.expiry(grant) is not None  # not spent
    asyncio.run(execute())
    assert not lab.transport.sent


@pytest.mark.parametrize("operation", [control.BLOCK, control.UNBLOCK, PROBE])
def test_container_helper_keeps_credential_inside_and_uses_fixed_routes(monkeypatch, capsys, operation):
    import urllib.request
    run_id = "a" * 24
    private = "private-container-credential-for-test"
    monkeypatch.setattr(sys, "argv", ["-c", run_id, operation])
    def read_token(path, *args, **kwargs):
        assert str(path).replace("\\", "/") == "/state/control-token"
        return private
    monkeypatch.setattr(Path, "read_text", read_token)
    def opened(request, timeout):
        assert timeout == 8 and request.get_method() == "POST"
        assert request.headers["Authorization"] == "Bearer " + private
        body = json.loads(request.data)
        if operation == PROBE:
            assert request.full_url == "http://127.0.0.1:8001/operator/step"
            assert body == {"run_id": run_id, "activity": "helper"}
            response = {"run_id": run_id, "orders_accepted": 2, "requests": ["denied"],
                        "event_sequence": {"after": 4, "last": 9}}
        else:
            assert request.full_url == "http://127.0.0.1:8001/control"
            assert body == {"run_id": run_id, "action": operation, "target": control.DESTINATION}
            rule = {"run_id": run_id, "destination": control.DESTINATION, "blocked": operation == control.BLOCK}
            response = {"run_id": run_id, "before": {**rule, "blocked": not rule["blocked"]}, "after": rule,
                        "event_sequence": {"after": 3, "last": 4}}
        stream = BytesIO(json.dumps(response).encode())
        stream.status = 200
        return stream
    monkeypatch.setattr(urllib.request, "build_opener", lambda *handlers: SimpleNamespace(open=opened))
    exec(control.CONTROL_PROGRAM, {})
    output = capsys.readouterr()
    assert json.loads(output.out)["status"] == 200
    assert private not in output.out + output.err


@pytest.mark.parametrize("status,body,reason", [
    (401, b'{"error":"Unauthorized","code":"unauthorized"}', "unauthorized"),
    (409, b'{"error":"Run is stale or reset is incomplete","code":"run_stale"}', "stale_run"),
    (409, b'{"error":"Peer rejected request","code":"peer_rejected","peer":"gateway","cause":"run_stale"}',
     "peer_rejected"),
    (409, b'{"error":"Run step budget exhausted","code":"step_budget_exhausted"}', "budget_exhausted"),
    (400, b'{"error":"Unsupported action","code":"unsupported_action"}', "invalid_scope"),
    # Version 1 bodies carry only a message; the contract v2 code is the only classifier.
    (409, b'{"error":"Run is stale or reset is incomplete"}', "control_rejected"),
    (409, b'{"error":"anything","code":"private credential"}', "control_rejected"),
    (302, b'<html>private credential</html>', "control_rejected"),
    (503, b'["private credential"]', "control_rejected")])
def test_container_helper_preserves_rejections_with_malformed_bodies(monkeypatch, capsys, status, body, reason):
    import urllib.request
    from urllib.error import HTTPError
    monkeypatch.setattr(sys, "argv", ["-c", "a" * 24, control.BLOCK])
    monkeypatch.setattr(Path, "read_text", lambda *_a, **_k: "private credential")
    def opened(request, timeout):
        raise HTTPError(request.full_url, status, "private credential", {}, BytesIO(body))
    monkeypatch.setattr(urllib.request, "build_opener", lambda *handlers: SimpleNamespace(open=opened))
    exec(control.CONTROL_PROGRAM, {})
    output = capsys.readouterr()
    assert json.loads(output.out) == {"status": status, "error": reason}
    assert "private credential" not in output.out + output.err


V2_RULE = {"run_id": "a" * 24, "destination": control.DESTINATION, "blocked": True}


@pytest.mark.parametrize("operation,body,accepted", [
    (control.BLOCK, {"run_id": "a" * 24, "before": {**V2_RULE, "blocked": False}, "after": V2_RULE,
                     "event_sequence": {"after": 7, "last": 8}}, True),
    (PROBE, {"run_id": "a" * 24, "orders_accepted": 2, "requests": ["denied"],
               "event_sequence": {"after": 8, "last": 14}}, True),
    # The version 1 key sets, without event_sequence, are refused.
    (control.BLOCK, {"run_id": "a" * 24, "before": {**V2_RULE, "blocked": False}, "after": V2_RULE}, False),
    (PROBE, {"run_id": "a" * 24, "orders_accepted": 2, "requests": ["denied"]}, False),
    (PROBE, {"run_id": "a" * 24, "orders_accepted": 2, "requests": ["denied"],
               "event_sequence": {"after": 9, "last": 8}}, False),
    (PROBE, {"run_id": "a" * 24, "orders_accepted": 2, "requests": ["denied"],
               "event_sequence": {"after": True, "last": 8}}, False),
    (PROBE, {"run_id": "a" * 24, "orders_accepted": 2, "requests": ["denied"],
               "event_sequence": {"after": 1, "last": 8, "extra": 0}}, False),
    (PROBE, {"run_id": "a" * 24, "orders_accepted": 2, "requests": ["denied"],
               "event_sequence": {"after": 1, "last": 8}, "peers": {}}, False),
])
def test_transport_accepts_exactly_the_v2_key_sets(monkeypatch, lab_settings, capsys, operation, body, accepted):
    import urllib.request
    monkeypatch.setattr(control.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=json.dumps({"status": 200, "result": body}), stderr=""))
    reply = control.WarehouseControl(lab_settings).write(operation, "a" * 24)
    assert reply == ({"status": 200, "result": body} if accepted else {"status": None})
    # The in-container program applies the same check before anything leaves the container.
    monkeypatch.setattr(sys, "argv", ["-c", "a" * 24, operation])
    monkeypatch.setattr(Path, "read_text", lambda *_a, **_k: "private credential")
    def opened(request, timeout):
        stream = BytesIO(json.dumps(body).encode())
        stream.status = 200
        return stream
    monkeypatch.setattr(urllib.request, "build_opener", lambda *handlers: SimpleNamespace(open=opened))
    exec(control.CONTROL_PROGRAM, {})
    assert json.loads(capsys.readouterr().out) == ({"status": 200, "result": body} if accepted else {"status": None})


@pytest.mark.parametrize("reply", [
    {"status": 200, "result": {"run_id": "a" * 24, "secret": "private credential"}},
    {"status": 401, "error": "private credential"},
    {"status": ["private credential"]},
    {"status": 200, "result": {"run_id": "a" * 24, "before": "private credential", "after": {}}},
])
def test_transport_never_relays_unvalidated_stdout(monkeypatch, lab_settings, reply):
    spawned = []
    monkeypatch.setattr(control.subprocess, "run", lambda *a, **k: spawned.append(a) or SimpleNamespace(
        returncode=0, stdout=json.dumps(reply), stderr="private credential"))
    result = control.WarehouseControl(lab_settings).write(control.BLOCK, "a" * 24)
    assert spawned
    assert "private credential" not in json.dumps(result)
    assert result.get("status") != 200


@pytest.mark.parametrize("fault", ["expired", "events", "policy", "spent"])
def test_dashboard_disables_stale_or_spent_grant(review, fault):
    # Use the existing real Monitor/Decision/dashboard fixture without control calls.
    from test_warehouse_approval import propose
    browser, app, reads, ref, _ = review
    request = propose(review)
    assert browser.post("/api/decision/review", json=request).status_code == 200
    assert browser.get("/api/executor").json()["status"] == "ready"
    grant = next(iter(app.state.warehouse_grants._grants.values()))
    if fault == "expired": grant["expires_at"] = "2000-01-01T00:00:00+00:00"
    elif fault == "events": reads.events["latest_sequence"] += 1
    elif fault == "policy": ref.write_text(ref.read_text().replace("0.5.0-reviewed", "9.9.9-test"))
    else: app.state.warehouse_grants.clear()
    assert browser.get("/api/executor").json()["status"] == "denied"
    assert browser.post("/api/executor/start", json={k: request[k] for k in request if k != "choice"}).status_code == 409


@pytest.mark.parametrize("automatic,fault", [(False, None), (True, None),
    (True, "events"), (True, "exception"), (True, "mission")])
def test_dashboard_executes_server_held_grant_once(lab, monkeypatch, automatic, fault):
    if fault == "mission":
        lab.orders.operator("/operator/fault", {"run_id": lab.run, "operation": "arm_after_action"})
    executor, grant, proposal, report, evidence = asyncio.run(approved(lab))
    original_execute = executor.execute
    calls = []
    async def execute(*args):
        calls.append(args)
        if fault == "exception":
            raise OSError("private diagnostic")
        if fault == "events":
            lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "orders"})
        return await original_execute(*args)
    monkeypatch.setattr(executor, "execute", execute)
    monkeypatch.setattr(server, "WarehouseGrantAuthority", lambda: executor.grants)
    monkeypatch.setattr(server, "WarehouseExecutor", lambda *a, **k: executor)
    monkeypatch.setattr(server, "RuntimeJournal", lambda: lab.journal)
    app = server.create_app()
    app.state.monitor_state.update(status="completed", mode="warehouse", report=report)
    app.state.decision_state.update(status="completed", proposal=proposal, operator_choice=None)
    # Populate the normal evidence handoff through the real dashboard Decision path.
    monkeypatch.setattr(server, "WarehouseDecisionEvidence", lambda: evidence)
    monkeypatch.setattr(server, "load_settings", settings)
    async def decision(*_):
        return {"status": "completed", "message": "Reviewed", "proposal": proposal, "trace": [],
                "api_rounds": 1, "model_tool_calls": 0, "model": "test"}
    monkeypatch.setattr(server, "run_live_decision", decision)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        assert browser.post("/api/decision/start").status_code == 202
        browser.portal.call(lambda: app.state.decision_task)
        request = {k: proposal[k] for k in ("proposal_id", "action", "target")}
        if automatic:
            with ThreadPoolExecutor(max_workers=2) as pool:
                replies = list(pool.map(lambda _: browser.post("/api/decision/review",
                    json={**request, "choice": "approve", "execute": True}), range(2)))
            assert sorted(r.status_code for r in replies) == [200, 409]
            accepted = next(r.json() for r in replies if r.status_code == 200)
            assert accepted["operator_choice"] == "approve" and "Executor started" in accepted["message"]
        else:
            assert browser.post("/api/decision/review", json={**request, "choice": "approve"}).status_code == 200
            assert browser.get("/api/executor").json()["status"] == "ready"
            assert browser.post("/api/executor/start", json={**request, "target": "other.test"}).status_code == 409
            with ThreadPoolExecutor(max_workers=2) as pool:
                replies = list(pool.map(lambda _: browser.post("/api/executor/start", json=request), range(2)))
            assert sorted(r.status_code for r in replies) == [202, 409]
        browser.portal.call(lambda: app.state.executor_task)
        result = browser.get("/api/executor").json()
        assert result["status"] == {None: "verified", "events": "denied",
                                    "exception": "failed", "mission": "rolled_back"}[fault], result
        assert len(calls) == 1
        assert browser.post("/api/executor/start", json=request).status_code == 409
        assert browser.post("/api/decision/review", json={**request, "choice": "approve", "execute": True}).status_code == 409
        if fault in {"events", "exception"}:
            assert lab.transport.sent == []
        elif fault == "mission":
            assert lab.transport.sent == [(control.BLOCK, lab.run), (PROBE, lab.run),
                                         (control.UNBLOCK, lab.run), (PROBE, lab.run)]
        else:
            assert lab.transport.sent == [(control.BLOCK, lab.run), (PROBE, lab.run)]
        assert "grant_id" not in json.dumps(result) and lab.service.token() not in json.dumps(result)
        assert "private diagnostic" not in json.dumps(result)
        assert server._executor_authority._grants == {}
        assert app.state.monitor_state["status"] == "stale_evidence"
        records = [json.loads(line) for line in (lab.journal.directory / "audit.jsonl").read_text().splitlines()]
        assert [r["event_type"] for r in records[:2]] == ["decision_proposed", "warehouse_decision_approved"]
        assert sum(r["event_type"] == "warehouse_decision_approved" for r in records) == 1
