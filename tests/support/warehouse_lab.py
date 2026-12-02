"""The vendored warehouse lab running in process behind the executor."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from integrations.warehouse import control
from product.response import ResponseRunner
from integrations.warehouse.settings import WarehouseSettings
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from product.runtime_store import RuntimeJournal
from fakes import FakeModel, final, settings
from lab_fixture import start_lab
from warehouse_reads import model_for
from warehouse_selection import selection
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence
from integrations.warehouse.executor import WarehouseExecutor
from warehouse_grants import WarehouseGrantAuthority

PROBE = control.probe_operation("helper")


@pytest.fixture
def lab_settings(tmp_path):
    folder = tmp_path / "warehouse"
    folder.mkdir()
    (folder / "compose.yaml").write_text("name: warehouse-demo\nservices: {}\n", encoding="utf-8")
    return WarehouseSettings(lab_dir=folder)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    service, labs, request = start_lab(tmp_path, monkeypatch)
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


def change_reference(path: Path) -> None:
    """Make a reviewed reference another one: its version, and so its digest, changes. The bytes are written as they
    are, so on every platform the version is all that changes (CODE-3: writing the text back once replaced a version
    the reference no longer held, and changed it only on Windows, by its line endings)."""
    text = path.read_text(encoding="utf-8")
    version = json.loads(text)["version"]
    changed = text.replace(f'"version": "{version}"', '"version": "9.9.9-test"', 1)
    assert changed != text, "the reference names no version to change"
    path.write_bytes(changed.encode("utf-8"))


async def approved(lab):
    lab.refs.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(lab.refs)
    investigation = await WarehouseEvidence(lab.transport.reader, refs).capture(5)
    report = (await InvestigationRunner(model_for(), investigation, settings()).run(run_id=lab.run))["report"]
    evidence = await WarehouseResponseEvidence(lab.transport.reader, refs).capture(5, end=report["window_end"])
    choice = selection(control.BLOCK)
    choice["event_ids"] = ["evt-000007"]
    result = await ResponseRunner(FakeModel(final(choice)), evidence, settings()).run(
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
