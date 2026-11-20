"""C7a: the description's read and analysis tools, served by the MCP server and read-only."""

import asyncio
import json

import pytest
from mcp import Client

import server
from integrations.warehouse import actions as warehouse_actions
from integrations.warehouse import read_tools as warehouse_mcp
from product.response import ResponseRunner
from product.investigation import InvestigationRunner
from product.runtime_store import RuntimeJournal
from fakes import FakeModel, final, settings
from test_warehouse import DockerReads, RUN, model_for
from test_warehouse_response import selection
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import ACTIONS, ANALYSIS_TOOLS, WarehouseResponseEvidence, comparison, reviewed_baseline
from integrations.warehouse.impact import analyze_mission_impact, simulate_response, suspicious_flows


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    warehouse_mcp.captures.clear()
    monkeypatch.setattr(warehouse_mcp, "journal", lambda: RuntimeJournal(tmp_path))
    yield tmp_path
    warehouse_mcp.captures.clear()


def mcp(check):
    async def run():
        async with Client(server.mcp) as session:
            return await check(session)
    return asyncio.run(run())


async def call(session, name, args):
    reply = await session.call_tool(name, args)
    assert not reply.is_error, (name, args)
    return reply.structured_content


async def captured(kind="suspicious", response=False):
    reads = DockerReads(kind)
    evidence = await (WarehouseResponseEvidence if response else WarehouseEvidence)(reads).capture(5)
    return reads, evidence, warehouse_mcp.captures.register(evidence)


def test_findings_are_the_accepted_report_for_the_capture(isolated):
    async def check(session):
        reads, evidence, capture_id = await captured()
        missing = await call(session, "get_investigation_findings", {"capture_id": capture_id})
        assert missing["status"] == "not_found" and missing["limitations"]
        result = await InvestigationRunner(model_for(), warehouse_mcp.WarehouseMcpClient(session, capture_id),
                                     settings()).run(run_id=RUN)
        assert result["status"] == "completed"
        other = {**result["report"], "report_id": "RPT-OTHER", "evidence_digest": "0" * 64}
        RuntimeJournal(isolated).append("reports", result["report"])
        RuntimeJournal(isolated).append("reports", other)  # newer, but for other evidence
        found = await call(session, "get_investigation_findings", {"capture_id": capture_id})
        assert found["status"] == "ok" and found["report"] == result["report"]
        assert "claim" in found["limitations"][0]
        # Response's own capture of the same evidence finds the same report.
        response = await WarehouseResponseEvidence(reads).capture(5, end=result["report"]["window_end"])
        again = await call(session, "get_investigation_findings",
                           {"capture_id": warehouse_mcp.captures.register(response)})
        assert again["report"]["report_id"] == result["report"]["report_id"]
    mcp(check)


def test_mission_dependencies_carry_the_reference_digest():
    async def check(session):
        _, evidence, capture_id = await captured()
        result = await call(session, "get_mission_dependencies", {"capture_id": capture_id})
        assert result["status"] == "ok" and result["reference_sha256"] == evidence.catalog["sha256"]
        assert {record["function"] for record in result["dependencies"]} == {
            "order-intake", "archive-reconciliation", "reporting", "label-sync"}
        evidence.catalog = {**evidence.catalog, "sha256": "0" * 64}
        stale = await call(session, "get_mission_dependencies", {"capture_id": capture_id})
        assert stale["status"] == "stale_evidence" and "dependencies" not in stale
    mcp(check)


def test_verify_system_state_is_a_fresh_run_bound_read():
    async def check(session):
        reads, _, capture_id = await captured()
        reads.paths.clear()
        fresh = await call(session, "verify_system_state", {"capture_id": capture_id})
        assert reads.paths == ["/health", "/rules", "/controls"]
        assert fresh["status"] == "ok" and fresh["complete"] == {"health": True, "rules": True, "controls": True}
        assert fresh["telemetry_complete"] is True and not any(fresh["changed_since_capture"].values())
        assert fresh["controls"] == reads.controls
        reads.controls["destination"]["blocked"] = True
        reads.rules["blocked"] = True
        changed = await call(session, "verify_system_state", {"capture_id": capture_id})
        assert changed["changed_since_capture"] == {"health": False, "rules": True, "controls": True}
        reads.controls = {"run_id": RUN}  # malformed
        reads.health["telemetry"]["dropped_events"] = 2
        partial = await call(session, "verify_system_state", {"capture_id": capture_id})
        assert partial["status"] == "incomplete" and partial["controls"] is None
        assert partial["complete"]["controls"] is False and partial["telemetry_complete"] is False
        reads.health["run_id"] = "b" * 24
        other = await call(session, "verify_system_state", {"capture_id": capture_id})
        assert other["status"] == "stale_evidence" and other["health"] is None
    mcp(check)


def test_unavailable_state_is_a_limitation():
    async def check(session):
        _, evidence, capture_id = await captured()
        def offline(path):
            raise OSError("private diagnostic")
        evidence.reader = offline
        result = await call(session, "verify_system_state", {"capture_id": capture_id})
        assert result["status"] == "incomplete" and not any(result["complete"].values())
        assert len(result["limitations"]) == 3 and "private diagnostic" not in json.dumps(result)
    mcp(check)


def test_analysis_tools_are_the_c4c_functions_on_the_capture_state():
    async def check(session):
        reads, evidence, capture_id = await captured()
        reads.paths.clear()
        state = {"controls": evidence.controls, "order_service_available": True}
        dependencies = (await call(session, "get_mission_dependencies", {"capture_id": capture_id}))["dependencies"]
        # M3c: the simulation also gives each suspicious flow's outcome, from the capture's events.
        flows = suspicious_flows(evidence.data["events"], reviewed_baseline(evidence.references))
        assert flows
        for action in warehouse_actions.REGISTRY:
            simulated = await call(session, "simulate_response", {"capture_id": capture_id, "action": action})
            assert simulated == simulate_response(action, state, flows=flows)
            impact = await call(session, "analyze_mission_impact", {"capture_id": capture_id, "action": action})
            assert impact == analyze_mission_impact(action, state, dependencies)
        assert reads.paths == []  # analysis reads nothing and changes nothing
        unknown = await call(session, "simulate_response", {"capture_id": capture_id, "action": "reset_lab"})
        assert unknown["status"] == "limitation"
        for args in ({"capture_id": capture_id, "action": "Block; rm"}, {"capture_id": capture_id},
                     {"capture_id": capture_id, "action": "a" * 41}):
            assert (await session.call_tool("simulate_response", args)).is_error
        expired = await call(session, "analyze_mission_impact", {"capture_id": "WHC-" + "0" * 16,
                                                                 "action": "block_one_destination"})
        assert expired["status"] == "not_found"
    mcp(check)


def test_audit_log_is_newest_first_and_bounded(isolated):
    journal = RuntimeJournal(isolated)
    async def check(session):
        empty = await call(session, "get_audit_log", {})
        assert empty == {"status": "ok", "returned": 0, "entries": [], "limitations": empty["limitations"]}
        for number in range(60):
            journal.append("audit", {"audit_id": f"AUD-{number:04d}", "created_at": "2026-11-13T00:00:00+00:00",
                                     "event_type": "response_proposed", "subject_id": "DEC-1", "details": "x"})
        (isolated / "audit.jsonl").open("ab").write(b"not json\n")
        newest = await call(session, "get_audit_log", {"limit": 3})
        assert [entry["audit_id"] for entry in newest["entries"]] == ["AUD-0059", "AUD-0058", "AUD-0057"]
        assert (await call(session, "get_audit_log", {}))["returned"] == 20
        for limit in (0, 51, "5"):
            assert (await session.call_tool("get_audit_log", {"limit": limit})).is_error
    mcp(check)


def test_journal_tail_reads_only_the_end_of_a_large_file(tmp_path):
    journal = RuntimeJournal(tmp_path)
    for number in range(600):
        journal.append("audit", {"audit_id": f"AUD-{number:04d}", "created_at": "t", "event_type": "e",
                                 "subject_id": "s", "details": "d" * 480})
    assert (tmp_path / "audit.jsonl").stat().st_size > 256 * 1024
    entries = journal.tail("audit", 100)
    assert len(entries) == 100 and entries[0]["audit_id"] == "AUD-0599"
    assert journal.tail("reports", 5) == []
    for kind, limit in (("other", 1), ("audit", 0), ("audit", 101), ("audit", True)):
        with pytest.raises(ValueError):
            journal.tail(kind, limit)


def test_response_preflight_reads_the_analysis_of_all_six_over_mcp():
    async def check(session):
        reads, investigation_evidence, investigation_capture = await captured()
        report = (await InvestigationRunner(model_for(), warehouse_mcp.WarehouseMcpClient(session, investigation_capture),
                                      settings()).run(run_id=RUN))["report"]
        evidence = await WarehouseResponseEvidence(reads).capture(5, end=report["window_end"])
        client = warehouse_mcp.WarehouseMcpClient(session, warehouse_mcp.captures.register(evidence))
        model = FakeModel(final(selection("block_one_destination")))
        outcome = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=evidence.digest())
        assert outcome["status"] == "completed", outcome
        preflight = [(entry["tool"], entry["arguments"]["action"]) for entry in outcome["trace"]
                     if entry["stage"] == "tool_result" and entry["tool"] in ANALYSIS_TOOLS]
        assert sorted(preflight) == sorted((tool, action) for action in ACTIONS for tool in ANALYSIS_TOOLS)
        assert all(entry["selected_by"] == "response_preflight" for entry in outcome["trace"]
                   if entry["stage"] == "tool_result" and entry["tool"] in ANALYSIS_TOOLS)
        assert outcome["api_rounds"] == 1 and outcome["model_tool_calls"] == 0
        assert {"analyze_mission_impact", "simulate_response"} <= set(client.calls)
        # The candidates built from the MCP results equal the ones computed in process.
        events = reads.events["events"]
        context = {**(await evidence.call_tool("get_it_environment", {})).structured_content,
                   "latest_sequence": reads.events["latest_sequence"]}
        baseline = evidence.references.lookup("baselines", "BASE-WH-ORDERS")["record"]
        assert outcome["proposal"]["observed_comparison"] == comparison(events, baseline, context)
    mcp(check)


def test_response_stops_when_analysis_is_unavailable():
    async def check():
        reads = DockerReads("suspicious")
        evidence = await WarehouseResponseEvidence(reads).capture(5)
        report_evidence = await WarehouseEvidence(reads).capture(5, end=evidence.end.isoformat())
        report = (await InvestigationRunner(model_for(), report_evidence, settings()).run(run_id=RUN))["report"]
        original = evidence.call_tool

        async def broken(name, args):
            if name == "simulate_response":
                from types import SimpleNamespace
                return SimpleNamespace(is_error=False, structured_content={"status": "not_found"})
            return await original(name, args)
        evidence.call_tool = broken
        model = FakeModel(final(selection("block_one_destination")))
        outcome = await ResponseRunner(model, evidence, settings()).run(report=report, evidence_digest=evidence.digest())
        assert outcome["status"] == "insufficient_evidence" and model.requests == []
    asyncio.run(check())


def test_no_new_tool_can_change_anything():
    async def check(session):
        tools = {tool.name: tool for tool in (await session.list_tools()).tools}
        writers = {name for name, tool in tools.items() if tool.annotations.read_only_hint is not True}
        assert not writers & {"get_investigation_findings", "get_mission_dependencies", "verify_system_state",
                              "analyze_mission_impact", "simulate_response", "get_audit_log"}
    mcp(check)
