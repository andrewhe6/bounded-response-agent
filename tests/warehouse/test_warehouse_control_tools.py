"""C7b: the description's control tools, the only path the dashboard uses to change the lab."""

import asyncio
import json

import pytest
from mcp import Client
from starlette.testclient import TestClient

import server
from integrations.warehouse import actions
from integrations.warehouse import read_tools as warehouse_mcp
from integrations.warehouse import control_tools
from fakes import settings
from warehouse_reads import DockerReads
from warehouse_lab import lab  # noqa: F401 - a fixture
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence
from warehouse_e2e import approve, sent_controls
from webapp import deps
from integrations.warehouse import deps as warehouse_deps

# The tools table under "Course description coverage" in revision 7's checklist (the records index links it), one
# row per capability.
DESCRIPTION_TOOLS = {
    "get_investigation_findings", "get_mission_dependencies", "get_response_policy", "verify_system_state",
    "analyze_mission_impact", "simulate_response", "request_operator_approval", "get_audit_log",
    "block_network_flow", "disable_account", "isolate_endpoint", "activate_backup_system", "rollback_action"}
CONTROLS = {"block_network_flow", "disable_account", "isolate_endpoint", "activate_backup_system", "rollback_action",
            "restart_service"}


def tools():
    async def listing():
        async with Client(server.mcp) as session:
            return {tool.name: tool for tool in (await session.list_tools()).tools}
    return asyncio.run(listing())


def test_every_tool_the_description_names_is_registered():
    registered = tools()
    assert DESCRIPTION_TOOLS <= set(registered)
    assert control_tools.TOOL_NAMES == CONTROLS
    for name in CONTROLS:
        assert registered[name].annotations.read_only_hint is False
        assert registered[name].annotations.destructive_hint is True
    # Every executable forward action has exactly one control tool call; the repair has its own.
    executable = {entry.name for entry in actions.FORWARD if entry.executable and entry.control}
    assert set(control_tools.CONTROL_TOOLS) == executable
    assert "restart_service" in control_tools.TOOL_NAMES


def test_no_control_tool_is_offered_to_investigation_or_response():
    async def check():
        async with Client(server.mcp) as session:
            reads = DockerReads("suspicious")
            for kind in (WarehouseEvidence, WarehouseResponseEvidence):
                capture = warehouse_mcp.captures.register(await kind(reads).capture(5))
                offered = {tool.name for tool in (await warehouse_mcp.WarehouseMcpClient(
                    session, capture).list_tools()).tools}
                assert not offered & (CONTROLS | {"request_operator_approval", "execute_approved_response"})
                for name in CONTROLS:
                    with pytest.raises(ValueError):
                        await warehouse_mcp.WarehouseMcpClient(session, capture).call_tool(name, {})
    asyncio.run(check())
    assert not CONTROLS & set(warehouse_mcp.TOOL_MAP) and not CONTROLS & set(warehouse_mcp.TOOL_MAP.values())
    from product import response
    from product import investigation
    assert not CONTROLS & set(response.RESPONSE_TOOLS) and not CONTROLS & set(investigation.INVESTIGATION_TOOLS)


def test_calls_without_the_held_grant_are_denied_and_validated():
    async def check():
        async with Client(server.mcp) as session:
            grant = "g" * 43
            for name, args in (
                    ("block_network_flow", {"scope": "destination", "target": actions.DESTINATION}),
                    ("block_network_flow", {"scope": "flow", "target": actions.FLOW}),
                    ("disable_account", {"target": actions.ACCOUNT}),
                    ("isolate_endpoint", {"target": actions.WORKSTATION}),
                    ("activate_backup_system", {"target": actions.ORDER_INTAKE})):
                result = (await session.call_tool(name, {"grant_id": grant, "proposal_id": "DEC-ABC", **args})
                          ).structured_content
                assert result["status"] == "denied", (name, result)
            wrong_target = (await session.call_tool("disable_account", {
                "grant_id": grant, "proposal_id": "DEC-ABC", "target": "root"})).structured_content
            assert wrong_target["status"] == "denied"
            rollback = (await session.call_tool("rollback_action", {
                "grant_id": grant, "proposal_id": "RBK-ABC", "target": actions.DESTINATION})).structured_content
            assert rollback["status"] == "denied"
            for name, args in (
                    ("block_network_flow", {"grant_id": grant, "proposal_id": "DEC-ABC", "scope": "host",
                                            "target": actions.DESTINATION}),
                    ("disable_account", {"grant_id": "short", "proposal_id": "DEC-ABC", "target": actions.ACCOUNT}),
                    ("disable_account", {"grant_id": grant, "proposal_id": "RBK-ABC", "target": actions.ACCOUNT}),
                    ("rollback_action", {"grant_id": grant, "proposal_id": "DEC-ABC", "target": actions.ACCOUNT}),
                    ("isolate_endpoint", {"grant_id": grant, "proposal_id": "DEC-ABC"})):
                assert (await session.call_tool(name, args)).is_error, (name, args)
    asyncio.run(check())


def dashboard(lab, monkeypatch, action="block_one_destination"):
    executor, grant, proposal, report, evidence = asyncio.run(approve(lab, action))
    monkeypatch.setattr(deps, "grant_authority", lambda connector: executor.grants)
    monkeypatch.setattr(warehouse_deps, "WarehouseExecutor", lambda *a, **k: executor)
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: lab.journal)
    monkeypatch.setattr(warehouse_deps, "WarehouseResponseEvidence", lambda: evidence)
    monkeypatch.setattr(deps, "load_settings", settings)
    async def response(*_):
        return {"status": "completed", "message": "Reviewed", "proposal": proposal, "trace": [],
                "api_rounds": 1, "model_tool_calls": 0, "model": "test"}
    monkeypatch.setattr(deps, "run_live_response", response)
    app = server.create_app()
    app.state.investigation_state.update(status="completed", mode="warehouse", report=report)
    calls = []
    for kind in ("execute", "rollback"):
        handler = getattr(control_tools.desk, kind)
        async def recorded(*args, handler=handler, kind=kind):
            calls.append((kind, args[1:]))  # never record the grant
            return await handler(*args)
        setattr(control_tools.desk, kind, recorded)
    return app, proposal, calls


def approve_and_execute(browser, app, proposal):
    assert browser.portal.call(app.state.response_only).status_code == 202
    browser.portal.call(lambda: app.state.response_task)
    exact = {k: proposal[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    return exact, browser.get("/api/executor").json()


@pytest.mark.parametrize("action", ["restrict_network_flow", "disable_account", "activate_backup"])
def test_dashboard_approval_and_rollback_run_through_the_control_tools(lab, monkeypatch, action):
    app, proposal, calls = dashboard(lab, monkeypatch, action)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        exact, state = approve_and_execute(browser, app, proposal)
        assert state["status"] == "verified", state
        assert calls == [("execute", (proposal["proposal_id"], action, proposal["target"]))]
        rollback = browser.post("/api/rollback/request", json={k: browser.get("/api/rollback").json()["source"][k] for k in ("key", "action", "target")}).json()["proposal"]
        review = {k: rollback[k] for k in ("rollback_id", "action", "target")}
        assert browser.post("/api/rollback/review", json={**review, "choice": "approve"}).status_code == 202
        browser.portal.call(lambda: app.state.rollback_task)
        assert browser.get("/api/rollback").json()["status"] == "restored"
        assert calls[-1] == ("rollback", (rollback["rollback_id"], rollback["target"]))
    assert sent_controls(lab) == [action, actions.REGISTRY[action].reversal]
    assert "grant" not in json.dumps(calls)


def test_a_tool_called_with_another_actions_grant_is_denied(lab, monkeypatch):
    # The server calls disable_account with the block's grant and proposal: denied, nothing sent.
    app, proposal, calls = dashboard(lab, monkeypatch, "block_one_destination")
    original = control_tools.tool_call
    monkeypatch.setattr(control_tools, "tool_call", lambda action, grant, proposal_id, target: original(
        "disable_account", grant, proposal_id, actions.ACCOUNT))
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        _, state = approve_and_execute(browser, app, proposal)
    assert state["status"] == "denied", state
    assert calls == [("execute", (proposal["proposal_id"], "disable_account", actions.ACCOUNT))]
    assert lab.transport.sent == [] and not lab.labs["gateway"].blocked
    assert app.state.grants._grants == {}  # the held grant is dropped, never reused
