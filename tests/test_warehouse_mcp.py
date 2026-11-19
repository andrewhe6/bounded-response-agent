"""Warehouse evidence through the MCP server: capture-bound, bounded and read-only (P2.3)."""

import asyncio
import json

import pytest
from mcp import Client

import server
from integrations.warehouse import read_tools as warehouse_mcp
from product.decision import DecisionRunner
from product.monitor import MonitorRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from fakes import FakeModel, final, settings
from test_warehouse import DockerReads, RUN, model_for
from test_warehouse_decision import selection
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.decision import WarehouseDecisionEvidence
from webapp import deps
from integrations.warehouse import deps as warehouse_deps

WRITE_TOOLS = {"request_operator_approval", "block_network_flow", "disable_account",
               "isolate_endpoint", "activate_backup_system", "rollback_action", "restart_service"}
READ_TOOLS = {"get_warehouse_capture", "get_warehouse_events", "get_warehouse_environment",
              "get_warehouse_reference_catalog", "get_warehouse_reference_asset",
              "get_warehouse_reference_baseline", "get_warehouse_behavior_guide",
              # C7a: the description's read and analysis tools.
              "get_investigation_findings", "get_mission_dependencies", "verify_system_state",
              "analyze_mission_impact", "simulate_response", "get_audit_log"}


@pytest.fixture(autouse=True)
def empty_registry():
    warehouse_mcp.captures.clear()
    yield
    warehouse_mcp.captures.clear()


def mcp(check):
    async def run():
        async with Client(server.mcp) as session:
            return await check(session)
    return asyncio.run(run())


async def captured(kind="suspicious", decision=False, references=None):
    reads = DockerReads(kind)
    evidence = await (WarehouseDecisionEvidence if decision else WarehouseEvidence)(reads, references).capture(5)
    return reads, evidence, warehouse_mcp.captures.register(evidence)


def test_warehouse_tools_are_registered_and_read_only():
    async def check(session):
        tools = {tool.name: tool for tool in (await session.list_tools()).tools}
        assert READ_TOOLS <= set(tools)
        assert all(tools[name].annotations.read_only_hint is True for name in READ_TOOLS)
        # Only the approval and control tools can write; none is ever offered to Monitor or Decision.
        writers = {name for name, tool in tools.items() if tool.annotations.read_only_hint is not True}
        assert writers == WRITE_TOOLS and not writers & set(warehouse_mcp.TOOL_MAP.values())
    mcp(check)


def test_capture_id_binds_digest_run_window_and_sequence():
    async def check(session):
        reads, evidence, capture_id = await captured()
        assert warehouse_mcp.captures.get(capture_id) is evidence
        described = (await session.call_tool("get_warehouse_capture", {"capture_id": capture_id})).structured_content
        assert described == {"status": "ok", "capture_id": capture_id, "mode": "warehouse", "run_id": RUN,
                             "evidence_digest": evidence.digest(), "window_minutes": 5,
                             "window_end": evidence.end.isoformat(),
                             "event_sequence": str(reads.events["latest_sequence"]),
                             "reference_sha256": evidence.catalog["sha256"], "limitations": []}
        reads.events["latest_sequence"] += 1
        stale = (await session.call_tool("get_warehouse_capture", {"capture_id": capture_id})).structured_content
        assert stale["status"] == "stale_evidence" and stale["limitations"]
        events = (await session.call_tool("get_warehouse_events", {
            "capture_id": capture_id, "minutes": 5, "limit": 100})).structured_content
        assert events == {"status": "stale_evidence", "run_id": RUN}
    mcp(check)


def test_tools_return_the_capture_and_nothing_else():
    async def check(session):
        reads, evidence, capture_id = await captured()
        events = (await session.call_tool("get_warehouse_events", {
            "capture_id": capture_id, "minutes": 5, "limit": 100})).structured_content
        assert events["status"] == "ok" and events["events"] == reads.events["events"]
        assert events == (await evidence.call_tool("get_it_recent_events", {"minutes": 5, "limit": 100})).structured_content
        environment = (await session.call_tool("get_warehouse_environment", {"capture_id": capture_id})).structured_content
        assert environment["health"] == reads.health and environment["rules"] == reads.rules
        catalog = (await session.call_tool("get_warehouse_reference_catalog", {"capture_id": capture_id})).structured_content
        assert catalog["status"] == "ok" and catalog["sha256"] == evidence.catalog["sha256"]
        for tool, argument, identifier in (
                ("get_warehouse_reference_asset", "asset_id", "ASSET-WH-WS"),
                ("get_warehouse_reference_baseline", "baseline_id", "BASE-WH-ORDERS"),
                ("get_warehouse_behavior_guide", "guide_id", "BEH-WH-HELPER")):
            record = (await session.call_tool(tool, {"capture_id": capture_id, argument: identifier})).structured_content
            assert record["status"] == "ok" and record["record"]["id"] == identifier
        # A reporting ID is not in the warehouse reference, and no warehouse tool reads the lab freely.
        missing = (await session.call_tool("get_warehouse_reference_baseline", {
            "capture_id": capture_id, "baseline_id": "BASE-REPORT-01"})).structured_content
        assert missing["status"] == "not_found"
        assert set(reads.paths) == {"/events?limit=100&after=0", "/health", "/rules", "/controls"}
        text = json.dumps([events, environment, catalog])
        assert "scenario" not in text and "grant" not in text and "token" not in text
    mcp(check)


def test_arguments_are_validated_and_bounded():
    async def check(session):
        _, _, capture_id = await captured()
        for tool, args in (
                ("get_warehouse_events", {"capture_id": capture_id, "minutes": 61, "limit": 10}),
                ("get_warehouse_events", {"capture_id": capture_id, "minutes": 5, "limit": 101}),
                ("get_warehouse_events", {"capture_id": capture_id, "minutes": "5", "limit": 10}),
                ("get_warehouse_events", {"capture_id": "WHC-nothex", "minutes": 5, "limit": 10}),
                ("get_warehouse_environment", {"capture_id": "../etc"}),
                ("get_warehouse_environment", {}),
                ("get_warehouse_reference_asset", {"capture_id": capture_id, "asset_id": "asset; drop"}),
                ("get_warehouse_reference_asset", {"capture_id": capture_id, "asset_id": "A" * 49})):
            response = await session.call_tool(tool, args)
            assert response.is_error and response.structured_content is None, (tool, args)
        # The server drops an argument a tool doesn't declare; it can't select another run or route.
        plain = (await session.call_tool("get_warehouse_events", {
            "capture_id": capture_id, "minutes": 5, "limit": 10})).structured_content
        extra = (await session.call_tool("get_warehouse_events", {
            "capture_id": capture_id, "minutes": 5, "limit": 10, "run_id": "b" * 24,
            "path": "/operator/reset"})).structured_content
        assert extra == plain and extra["run_id"] == RUN
        widened = (await session.call_tool("get_warehouse_events", {
            "capture_id": capture_id, "minutes": 10, "limit": 10})).structured_content
        assert widened["status"] == "invalid_request" and "widen" in widened["limitations"][0]
        unknown = (await session.call_tool("get_warehouse_events", {
            "capture_id": "WHC-" + "0" * 16, "minutes": 5, "limit": 10})).structured_content
        assert unknown["status"] == "not_found"
    mcp(check)


def test_unavailable_lab_is_a_limitation_not_evidence():
    async def check(session):
        reads, evidence, capture_id = await captured()
        def offline(path):
            raise OSError("private diagnostic")
        evidence.reader = offline
        result = (await session.call_tool("get_warehouse_events", {
            "capture_id": capture_id, "minutes": 5, "limit": 10})).structured_content
        assert result["status"] == "unavailable" and "events" not in result
        assert "private diagnostic" not in json.dumps(result)
        described = (await session.call_tool("get_warehouse_capture", {"capture_id": capture_id})).structured_content
        assert described["status"] == "stale_evidence"
    mcp(check)


def test_registry_is_bounded_and_takes_only_warehouse_captures():
    async def check(session):
        ids = [(await captured())[2] for _ in range(warehouse_mcp.MAX_CAPTURES + 2)]
        assert len(set(ids)) == len(ids)
        assert warehouse_mcp.captures.get(ids[0]) is None and warehouse_mcp.captures.get(ids[-1]) is not None
        expired = (await session.call_tool("get_warehouse_environment", {"capture_id": ids[0]})).structured_content
        assert expired["status"] == "not_found"
        warehouse_mcp.captures.discard(ids[-1])
        assert warehouse_mcp.captures.get(ids[-1]) is None
    mcp(check)
    with pytest.raises(ValueError):
        warehouse_mcp.captures.register(object())
    assert warehouse_mcp.captures.get(None) is None


def test_response_policy_answers_from_the_reviewed_warehouse_reference(tmp_path):
    async def check(session):
        removed = (await session.call_tool("get_response_policy", {"policy_id": "POL-RESPONSE-01"})).structured_content
        assert removed["status"] == "not_found"  # the reporting demo's policy is gone
        warehouse = (await session.call_tool("get_response_policy", {"policy_id": "POL-WH-RESPONSE"})).structured_content
        assert warehouse["status"] == "ok" and "isolate_workstation" in warehouse["record"]["allowed_actions"]
        missing = (await session.call_tool("get_response_policy", {"policy_id": "POL-OTHER"})).structured_content
        assert missing["status"] == "not_found"
        # With a capture ID it reads that capture's reference, here a changed copy.
        data = json.loads(warehouse_mcp.WAREHOUSE_REFERENCE_PATH.read_text(encoding="utf-8"))
        data["response_policies"][0]["title"] = "Copied for this capture"
        copy = tmp_path / "warehouse.json"
        copy.write_text(json.dumps(data), encoding="utf-8")
        _, _, capture_id = await captured(decision=True, references=ReferenceStore(copy))
        bound = (await session.call_tool("get_response_policy", {
            "policy_id": "POL-WH-RESPONSE", "capture_id": capture_id})).structured_content
        assert bound["record"]["title"] == "Copied for this capture"
        reporting_only = (await session.call_tool("get_response_policy", {
            "policy_id": "POL-RESPONSE-01", "capture_id": capture_id})).structured_content
        assert reporting_only["status"] == "not_found"
        expired = (await session.call_tool("get_response_policy", {
            "policy_id": "POL-WH-RESPONSE", "capture_id": "WHC-" + "0" * 16})).structured_content
        assert expired["status"] == "not_found"
        assert (await session.call_tool("get_response_policy", {
            "policy_id": "POL-WH-RESPONSE", "capture_id": "bad"})).is_error
    mcp(check)


def test_monitor_and_decision_run_over_mcp_tool_calls():
    async def check(session):
        reads, monitor_evidence, monitor_capture = await captured()
        monitor_client = warehouse_mcp.WarehouseMcpClient(session, monitor_capture)
        result = await MonitorRunner(model_for(), monitor_client, settings()).run(run_id=RUN)
        assert result["status"] == "completed", result
        report = result["report"]
        assert report["mode"] == "warehouse" and report["evidence_digest"] == monitor_evidence.digest()
        # Warehouse Monitor reads every reference record and the environment up front (no model round).
        assert set(monitor_client.calls) == {"get_warehouse_events", "get_warehouse_reference_catalog",
                                             "get_warehouse_reference_baseline", "get_warehouse_reference_asset",
                                             "get_warehouse_behavior_guide", "get_warehouse_environment"}
        decision_evidence = await WarehouseDecisionEvidence(reads).capture(5, end=report["window_end"])
        decision_client = warehouse_mcp.WarehouseMcpClient(
            session, warehouse_mcp.captures.register(decision_evidence))
        outcome = await DecisionRunner(FakeModel(final(selection("block_one_destination"))),
                                       decision_client, settings()).run(
            report=report, evidence_digest=decision_evidence.digest())
        assert outcome["status"] == "completed", outcome
        assert outcome["proposal"]["action"] == "block_one_destination"
        assert {"get_warehouse_environment", "get_warehouse_events", "get_warehouse_reference_catalog",
                "get_response_policy", "get_warehouse_reference_baseline"} <= set(decision_client.calls)
        # Every traced tool result came back from the MCP server as the role's own tool name.
        assert {entry["tool"] for entry in outcome["trace"] if entry["stage"] == "tool_result"} <= set(
            warehouse_mcp.TOOL_MAP)
    mcp(check)


def test_roles_keep_their_tool_sets_over_mcp():
    async def check(session):
        _, _, monitor_capture = await captured()
        _, _, decision_capture = await captured(decision=True)
        monitor_client = warehouse_mcp.WarehouseMcpClient(session, monitor_capture)
        decision_client = warehouse_mcp.WarehouseMcpClient(session, decision_capture)
        monitor_tools = {tool.name for tool in (await monitor_client.list_tools()).tools}
        decision_tools = {tool.name for tool in (await decision_client.list_tools()).tools}
        assert decision_tools - monitor_tools == {"get_response_policy", "analyze_mission_impact",
                                                  "simulate_response"}
        assert all(tool.annotations.read_only_hint is True for tool in (await decision_client.list_tools()).tools)
        with pytest.raises(ValueError):
            await monitor_client.call_tool("get_response_policy", {"policy_id": "POL-WH-RESPONSE"})
        for client in (monitor_client, decision_client):
            for name in ("execute_approved_response", "get_warehouse_events", "get_warehouse_capture"):
                with pytest.raises(ValueError):
                    await client.call_tool(name, {})
        with pytest.raises(ValueError):
            warehouse_mcp.WarehouseMcpClient(session, "WHC-" + "0" * 16)
    mcp(check)


@pytest.mark.parametrize("change", [None, "during_monitor", "after_decision"])
def test_dashboard_warehouse_runs_use_mcp_tool_calls(monkeypatch, change):
    # P2.3b: the dashboard's Monitor and Decision read warehouse evidence through MCP tool calls,
    # and changed evidence is still stale_evidence.
    from starlette.testclient import TestClient
    reads = DockerReads("suspicious")
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", lambda: WarehouseEvidence(reads))
    monkeypatch.setattr(warehouse_deps, "WarehouseDecisionEvidence", lambda: WarehouseDecisionEvidence(reads))
    monkeypatch.setattr(deps, "load_settings", settings)
    monkeypatch.setattr(deps.RuntimeJournal, "append", lambda *args: None)
    clients = {}

    class ChangingModel(FakeModel):
        async def create(self, **request):
            response = await super().create(**request)
            if change == "during_monitor" and len(self.requests) == 1:  # while the model writes its report
                reads.events["latest_sequence"] += 1
            return response

    async def monitor(client, run_id, minutes, progress):
        clients["monitor"] = client
        return await MonitorRunner(ChangingModel(*model_for().queue), client, settings(), progress).run(
            run_id=run_id, minutes=minutes)

    async def decision(client, report, digest, progress):
        clients["decision"] = client
        return await DecisionRunner(FakeModel(final(selection("block_one_destination"))), client, settings(),
                                    progress).run(report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_monitor", monitor)
    monkeypatch.setattr(deps, "run_live_decision", decision)
    app = server.create_app()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        assert browser.portal.call(app.state.monitor_only, 5).status_code == 202
        browser.portal.call(lambda: app.state.monitor_task)
        report = browser.get("/api/monitor").json()
        assert isinstance(clients["monitor"], warehouse_mcp.WarehouseMcpClient)
        assert "get_warehouse_events" in clients["monitor"].calls
        if change == "during_monitor":
            assert report["status"] == "stale_evidence" and report["report"] is None
            return
        assert report["status"] == "completed", report
        tools = [entry["tool"] for entry in report["trace"] if entry["stage"] == "tool_result"]
        assert "get_it_recent_events" in tools and "get_reference_baseline" in tools
        assert browser.portal.call(app.state.decision_only).status_code == 202
        browser.portal.call(lambda: app.state.decision_task)
        state = browser.get("/api/decision").json()
        assert state["status"] == "completed", state
        assert isinstance(clients["decision"], warehouse_mcp.WarehouseMcpClient)
        assert clients["decision"].capture_id != clients["monitor"].capture_id
        assert {"get_warehouse_environment", "get_response_policy"} <= set(clients["decision"].calls)
        if change == "after_decision":
            reads.rules["blocked"] = True
            state = browser.get("/api/decision").json()
            assert state["status"] == "stale_evidence" and state["proposal"] is None


def test_changed_evidence_is_stale_over_mcp():
    async def check(session):
        reads, _, capture_id = await captured()
        client = warehouse_mcp.WarehouseMcpClient(session, capture_id)
        class ChangingModel(FakeModel):
            async def create(self, **request):
                response = await super().create(**request)
                if len(self.requests) == 1:  # while the model writes its report
                    reads.events["latest_sequence"] += 1
                return response
        result = await MonitorRunner(ChangingModel(*model_for().queue), client, settings()).run(run_id=RUN)
        assert result["status"] == "stale_evidence" and result["report"] is None
    mcp(check)
