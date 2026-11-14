"""Local browser route and MCP evidence share one simulation."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

from mcp import Client
from starlette.testclient import TestClient

import server
from environment import ITEnvironment


def test_dashboard_command_is_visible_to_mcp(monkeypatch) -> None:
    sandbox = ITEnvironment()
    monkeypatch.setattr(server, "environment", sandbox)
    app = server.create_app()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        assert "Synthetic simulation only" in browser.get("/").text
        result = browser.post("/api/command", json={"command": "scenario unusual"})
        assert result.status_code == 200
        assert browser.get("/api/state").json()["event_count"] == 5

    async def read() -> None:
        async with Client(server.mcp) as client:
            tools = (await client.list_tools()).tools
            # The reporting tools; the warehouse tools are checked in test_warehouse_mcp.py.
            assert {tool.name for tool in tools} >= {
                "get_it_environment", "get_it_recent_events", "get_reference_catalog",
                "get_reference_asset", "get_reference_baseline", "get_behavior_guide",
                "get_response_policy", "execute_approved_response"}
            assert all(tool.annotations.read_only_hint is True for tool in tools
                       if tool.name.startswith("get_"))
            assert next(tool for tool in tools if tool.name == "execute_approved_response").annotations.read_only_hint is False
            context = (await client.call_tool("get_it_environment", {})).structured_content
            events = (await client.call_tool("get_it_recent_events", {"minutes": 5, "limit": 2})).structured_content
            assert context["synthetic"] is True
            assert events["total_matching"] == 5 and events["returned"] == 2
            assert (await client.call_tool("get_it_recent_events", {"minutes": 0})).is_error
            catalog = (await client.call_tool("get_reference_catalog", {})).structured_content
            assert catalog["status"] == "ok"
            assert "BASE-REPORT-01" in catalog["ids"]["baselines"]
            guide = (await client.call_tool("get_behavior_guide", {"guide_id": "BEH-BULK-TRANSFER-01"})).structured_content
            assert guide["record"]["benign_explanations"]
            assert "expected" not in str(catalog) + str(guide) + str(context)
            assert (await client.call_tool("get_reference_baseline", {"baseline_id": "../scenarios/unusual"})).is_error
            denied = (await client.call_tool("execute_approved_response", {
                "grant_id": "a" * 43, "proposal_id": "DEC-UNKNOWN",
                "action": "isolate_workstation", "target": "workstation-07"})).structured_content
            assert denied["status"] == "denied"
            assert sandbox.snapshot()["state"]["workstation_connected"] is True

    asyncio.run(read())


def test_browser_route_rejects_unapproved_input_and_foreign_clients(monkeypatch) -> None:
    sandbox = ITEnvironment()
    monkeypatch.setattr(server, "environment", sandbox)
    app = server.create_app()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        assert browser.post("/api/command", json={"command": "whoami && exit"}).status_code == 400
        assert browser.post("/api/command", json={"command": "whoami", "extra": True}).status_code == 400
        assert browser.post("/api/command", json={"command": "whoami"},
                            headers={"Origin": "https://foreign.example"}).status_code == 403
        browser.headers["X-Dashboard-Token"] = "wrong"
        assert browser.get("/api/state").status_code == 403
        assert browser.get("/api/monitor").status_code == 403
        assert browser.post("/api/command", json={"command": "whoami"}).status_code == 403
        assert browser.post("/api/monitor/start", json={"minutes": 5}).status_code == 403
        assert sandbox.snapshot()["event_count"] == 0


def test_stepwise_dashboard_events_match_mcp_without_scenario_label(monkeypatch) -> None:
    sandbox = ITEnvironment()
    monkeypatch.setattr(server, "environment", sandbox)
    app = server.create_app()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        page = browser.get("/")
        assert page.status_code == 200
        # The reporting demo is no longer on the page; its routes still serve the stepwise replay.
        assert 'id="start-step"' not in page.text
        initial_run = browser.get("/api/state").json()["run_id"]
        start = browser.post("/api/command", json={"command": "scenario start incomplete"})
        assert start.status_code == 200
        assert start.json()["environment"]["run_id"] != initial_run
        for index in range(1, 5):
            step = browser.post("/api/command", json={"command": "scenario next"})
            assert step.status_code == 200
            assert step.json()["environment"]["scenario_progress"]["completed_steps"] == index
        assert browser.post("/api/command", json={"command": "scenario next"}).status_code == 400
        dashboard = browser.get("/api/state").json()

    async def read() -> None:
        async with Client(server.mcp) as client:
            response = (await client.call_tool("get_it_recent_events", {"minutes": 5})).structured_content
            context = (await client.call_tool("get_it_environment", {})).structured_content
            assert response["run_id"] == dashboard["run_id"] == context["run_id"]
            assert response["total_matching"] == 1
            assert response["outside_window_count"] == 3
            assert response["events"][0] == dashboard["recent_events"][-1]
            assert "incomplete" not in str(response) + str(context)

    asyncio.run(read())


def test_dashboard_monitor_job_shows_trace_and_blocks_replay_changes(monkeypatch) -> None:
    sandbox = ITEnvironment()
    monkeypatch.setattr(server, "environment", sandbox)
    monkeypatch.setattr(server, "load_settings", lambda: SimpleNamespace(model="synthetic-test-model"))
    saved = []

    class FakeJournal:
        def append(self, kind, record):
            saved.append((kind, record))

    monkeypatch.setattr(server, "RuntimeJournal", FakeJournal)

    async def fake_run(_client, run_id, minutes, progress):
        progress({"stage": "tool_result", "tool": "get_it_recent_events", "arguments": {"minutes": minutes}})
        await asyncio.sleep(0.15)
        report = {"report_id": "RPT-TEST", "run_id": run_id, "assessment": "Synthetic routine activity"}
        return {"status": "completed", "message": "Monitor report accepted for review.",
                "report": report, "trace": [{"stage": "report_accepted"}],
                "api_rounds": 2, "model_tool_calls": 1, "model": "synthetic-test-model"}

    monkeypatch.setattr(server, "run_live_monitor", fake_run)
    app = server.create_app()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        assert browser.post("/api/monitor/start", json={"minutes": 5}).status_code == 400
        browser.post("/api/command", json={"command": "scenario normal"})
        assert browser.post("/api/monitor/start", json={"minutes": True}).status_code == 400
        started = browser.post("/api/monitor/start", json={"minutes": 5})
        assert started.status_code == 202
        assert browser.post("/api/command", json={"command": "reset"}).status_code == 409
        assert browser.post("/api/monitor/start", json={"minutes": 5}).status_code == 409
        for _ in range(50):
            state = browser.get("/api/monitor").json()
            if state["status"] != "running":
                break
            time.sleep(0.01)
        assert state["status"] == "completed"
        assert state["report"]["run_id"] == sandbox.run_id
        assert state["api_rounds"] == 2
        assert saved[0][0] == "reports"
        assert browser.post("/api/command", json={"command": "reset"}).status_code == 200
        cleared = browser.get("/api/monitor").json()
        assert cleared["status"] == "idle" and cleared["report"] is None and not cleared["trace"]
