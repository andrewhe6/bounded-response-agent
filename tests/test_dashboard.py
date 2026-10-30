"""Dashboard boundaries and background jobs using synthetic runners only."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from bounded_response import agent, dashboard


SENSITIVE = "synthetic-sensitive-value"
CONFIG = {"configured": True, "model": "synthetic-model", "max_output_tokens": 800, "message": "Not contacted."}


def result(status: str = "completed") -> dict[str, Any]:
    return {"status": status, "final_answer": "Synthetic prediction. Human review required; no action taken.",
            "trace_path": "runtime/traces/synthetic.json", "api_usage": {"usage_available": True}}


@pytest.fixture
def client(monkeypatch: Any) -> Any:
    monkeypatch.setattr(dashboard, "live_configuration", lambda: dict(CONFIG))
    monkeypatch.setattr(agent, "load_api_key", lambda *a: pytest.fail("No real credential may be loaded"))
    monkeypatch.setattr(agent, "_create_openai_client", lambda *a: pytest.fail("No live provider may be constructed"))
    async def original(request: Any) -> Any:
        return JSONResponse({"original": True})
    app = dashboard.add_dashboard(Starlette(routes=[Route("/mcp", original)]), host="127.0.0.1", port=8000, mcp_path="/mcp", open_browser=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as connected:
        connected.headers["X-Dashboard-Token"] = app.state.dashboard.token
        yield connected, app.state.dashboard


def finish(client: Any, controller: Any) -> None:
    async def wait() -> None:
        await asyncio.wait_for(controller.task, 3)
    client.portal.call(wait)


def test_startup_and_status_do_not_contact_llm_or_load_credentials(client: Any) -> None:
    browser, controller = client
    response = browser.get("/")
    assert response.status_code == 200
    assert "__BOOTSTRAP__" not in response.text and "__NONCE__" not in response.text
    assert all(name in response.text for name in agent.OFFLINE_SCENARIOS)
    assert "showModal()" in response.text and "window.confirm" not in response.text
    assert "textContent" in response.text and "innerHTML" not in response.text
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    snapshot = browser.get("/api/state").json()
    assert snapshot["server"] == "ready" and snapshot["job"]["api_requests"] == 0
    assert "token" not in snapshot and SENSITIVE not in json.dumps(snapshot)
    assert browser.get("/mcp").json() == {"original": True}
    assert controller.task is None


def test_display_catalog_has_descriptive_names_and_expected_flows() -> None:
    catalog = dashboard._catalog()
    assert {case["id"] for case in catalog["cases"]} == set(agent.OFFLINE_SCENARIOS)
    assert len({case["title"] for case in catalog["cases"]}) == len(agent.OFFLINE_SCENARIOS)
    assert all(20 <= len(case["flow"]) <= 220 for case in catalog["cases"])
    assert {case["id"] for case in catalog["live_scenarios"]} == set(dashboard.LIVE_SCENARIOS)
    assert "skips the LLM" in next(case["flow"] for case in catalog["live_scenarios"] if case["id"] == "cooling-unknown")


def test_live_results_show_only_validated_proposal_and_final_attempt_count(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    proposal = {"recommendation": "block_external_destination", "status": "ok", "human_approval_required": True}
    async def completed(case: str) -> Any:
        return {**result(), "api_usage": {"usage_available": True, "requests_attempted": 1,
                "responses": [], "input_tokens": 12, "output_tokens": 6, "total_tokens": 18},
                "model_response": {"status": "accepted", "proposal_verified": True, "proposal": proposal,
                    "explanation": "Synthetic advisory wording.", "validation": {"code": "ok"}}}
    monkeypatch.setattr(controller, "run_live", completed)
    assert browser.post("/api/run", json={"action": "live", "case": "cooling-egress", "confirmed": True}).status_code == 202
    finish(browser, controller)
    job = browser.get("/api/state").json()["job"]
    assert job["api_requests"] == 1 and job["total_tokens"] == 18
    assert job["results"][0]["model_proposal"] == proposal
    assert job["results"][0]["unverified_explanation"] == "Synthetic advisory wording."
    assert "Validated LLM proposal" in browser.get("/").text


def test_console_uses_hst_in_gui_and_terminal(client: Any, monkeypatch: Any, caplog: Any) -> None:
    _, controller = client
    class Clock:
        @staticmethod
        def now(zone: Any) -> datetime:
            return datetime(2026, 10, 6, 15, 30, tzinfo=timezone.utc).astimezone(zone)
    monkeypatch.setattr(dashboard, "datetime", Clock)
    with caplog.at_level("INFO", logger="bounded_response.dashboard"):
        controller.log("Synthetic HST check.")
    assert controller.logs[-1]["time"] == "05:30:00 HST"
    assert "[05:30:00 HST] Synthetic HST check." in caplog.text


@pytest.mark.parametrize("path,method", [("/api/state", "get"), ("/api/run", "post")])
def test_operator_api_requires_per_server_token(client: Any, path: str, method: str) -> None:
    browser, controller = client
    browser.headers.pop("X-Dashboard-Token")
    assert getattr(browser, method)(path).status_code == 403
    browser.headers["X-Dashboard-Token"] = "wrong"
    assert getattr(browser, method)(path).status_code == 403
    assert controller.task is None


@pytest.mark.parametrize("headers", [{"Origin": "https://external.example"}, {"Origin": "null"}, {"Host": "external.example:8000"}])
def test_foreign_origins_and_hosts_cannot_read_or_start_jobs(client: Any, headers: Any) -> None:
    browser, controller = client
    assert browser.get("/", headers=headers).status_code == 403
    assert browser.get("/api/state", headers=headers).status_code == 403
    assert browser.post("/api/run", headers=headers, json={"action": "all"}).status_code == 403
    assert controller.task is None


def test_non_ascii_dashboard_token_is_rejected_without_server_error(client: Any) -> None:
    browser, controller = client
    assert browser.get("/api/state", headers={"X-Dashboard-Token": b"\xff" * 43}).status_code == 403
    assert browser.post("/api/run", headers={"X-Dashboard-Token": b"\xff" * 43}, json={"action": "reset"}).status_code == 403
    assert controller.task is None


@pytest.mark.parametrize("payload", [None, [], {}, {"action": "execute"}, {"action": []},
    {"action": "demo", "case": "../source"}, {"action": "demo", "case": 1},
    {"action": "live", "case": "cooling-egress"}, {"action": "live", "case": "cooling-egress", "confirmed": 1},
    {"action": "live", "case": "unlisted", "confirmed": True}, {"action": "tests", "case": "dependent"},
    {"action": "tests", "command": "untrusted"}, {"action": "live", "case": "cooling-egress", "confirmed": True, "api_key": SENSITIVE}])
def test_invalid_requests_cannot_dispatch_jobs(client: Any, payload: Any) -> None:
    browser, controller = client
    assert browser.post("/api/run", content=json.dumps(payload)).status_code == 400
    assert controller.task is None and controller.job["api_requests"] == 0


@pytest.mark.parametrize("body,status", [('not-json', 400), ('{"action":"tests","action":"live"}', 400),
    ('[' * 1200 + '0' + ']' * 1200, 400), ('{"action":"reset","confirmed":1e400}', 400), ('x' * 4097, 413)])
def test_body_limits_and_strict_json(client: Any, body: str, status: int) -> None:
    browser, controller = client
    assert browser.post("/api/run", content=body).status_code == status
    assert controller.task is None


def test_demo_progress_results_and_terminal_logs(client: Any, monkeypatch: Any, caplog: Any) -> None:
    browser, controller = client
    async def demo(case: str) -> Any:
        call = {"name": "get_event", "arguments": {"event_id": "evt-002"},
            "result": {"status": "ok", "api_key": SENSITIVE, "command": "<script>untrusted</script>"}}
        controller.progress({"event": "tool_started", "name": call["name"], "arguments": call["arguments"]})
        controller.progress({"event": "tool_finished", **call})
        return {**result(), "tool_calls": [call]}
    monkeypatch.setattr(controller, "run_demo", demo)
    with caplog.at_level("INFO", logger="bounded_response.dashboard"):
        assert browser.post("/api/run", json={"action": "demo", "case": "dependent"}).status_code == 202
        finish(browser, controller)
    job = browser.get("/api/state").json()["job"]
    assert job["status"] == "completed" and job["completed_tools"] == 1
    assert "get_event" in job["tools"][0]["name"]
    assert "<script>untrusted</script>" in job["tools"][0]["result"]
    assert SENSITIVE not in json.dumps(job) and "[REDACTED]" in json.dumps(job)
    assert "Button clicked: demo / dependent" in caplog.text and "Calling get_event" in caplog.text


def test_two_tabs_cannot_start_concurrent_jobs_and_shutdown_cancels(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    gate = asyncio.Event()
    cancelled = []
    async def demo(case: str) -> Any:
        try:
            await gate.wait()
        except asyncio.CancelledError:
            cancelled.append(True)
            raise
        return result()
    monkeypatch.setattr(controller, "run_demo", demo)
    assert browser.post("/api/run", json={"action": "demo", "case": "dependent"}).status_code == 202
    assert browser.post("/api/run", json={"action": "all"}).status_code == 409
    browser.portal.call(controller.close)
    assert cancelled == [True] and controller.job["status"] == "cancelled"
    assert browser.post("/api/run", json={"action": "tests"}).status_code == 503


@pytest.mark.parametrize("failure", ["failed_result", "exception", None])
def test_run_all_stops_at_first_failure_and_runs_all_on_success(client: Any, monkeypatch: Any, failure: Any) -> None:
    browser, controller = client
    calls = []
    async def demo(case: str) -> Any:
        calls.append(case)
        if case == "alternate" and failure == "exception":
            raise ValueError(SENSITIVE)
        return result("unavailable" if case == "alternate" and failure else "completed")
    monkeypatch.setattr(controller, "run_demo", demo)
    assert browser.post("/api/run", json={"action": "all"}).status_code == 202
    finish(browser, controller)
    assert calls == (list(agent.OFFLINE_SCENARIOS) if failure is None else ["dependent", "alternate"])
    assert controller.job["status"] == ("completed" if failure is None else "failed")
    assert controller.job["expected_tools"] == sum(len(case["calls"]) for case in agent.OFFLINE_SCENARIOS.values())
    assert SENSITIVE not in json.dumps(controller.snapshot())


def test_live_requires_confirmation_then_retains_unverified_wording_and_real_counters(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    calls = []
    async def live(case: str) -> Any:
        calls.append(case)
        controller.progress({"event": "model_started", "live": True})
        controller.progress({"event": "model_finished", "usage": {"input_tokens": 12, "output_tokens": 6, "total_tokens": 18, "usage_available": True}})
        return {**result(), "model_response": {"status": "accepted", "explanation": "Synthetic model wording.", "validation": {"code": "ok"}}}
    monkeypatch.setattr(controller, "run_live", live)
    assert browser.post("/api/run", json={"action": "live", "case": "cooling-egress", "confirmed": False}).status_code == 400
    assert calls == []
    assert browser.post("/api/run", json={"action": "live", "case": "cooling-egress", "confirmed": True}).status_code == 202
    finish(browser, controller)
    job = browser.get("/api/state").json()["job"]
    assert calls == ["cooling-egress"] and job["api_requests"] == 1 and job["total_tokens"] == 18
    assert job["results"][0]["unverified_explanation"] == "Synthetic model wording."


def test_unconfigured_live_is_rejected_without_loading_key(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    monkeypatch.setattr(dashboard, "live_configuration", lambda: {**CONFIG, "configured": False})
    assert browser.post("/api/run", json={"action": "live", "case": "cooling-egress", "confirmed": True}).status_code == 409
    assert controller.task is None


def test_provider_failure_preserves_unknown_usage_and_suppresses_error_text(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    async def live(case: str) -> Any:
        controller.progress({"event": "model_started", "live": True})
        raise agent.OpenAIError(SENSITIVE)
    monkeypatch.setattr(controller, "run_live", live)
    browser.post("/api/run", json={"action": "live", "case": "cooling-egress", "confirmed": True})
    finish(browser, controller)
    assert controller.job["api_requests"] == 1 and controller.job["usage_available"] is False
    assert SENSITIVE not in json.dumps(controller.snapshot())


def test_final_api_counters_do_not_depend_on_progress_notifications(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    async def live(case: str) -> Any:
        return {**result(), "api_usage": {"usage_available": True, "input_tokens": 10, "output_tokens": 3,
            "total_tokens": 13, "responses": [{"input_tokens": 10, "output_tokens": 3, "total_tokens": 13}]}}
    monkeypatch.setattr(controller, "run_live", live)
    browser.post("/api/run", json={"action": "live", "case": "cooling-egress", "confirmed": True})
    finish(browser, controller)
    assert controller.job["api_requests"] == 1 and controller.job["total_tokens"] == 13
    assert controller.job["input_tokens"] == 10 and controller.job["output_tokens"] == 3


def test_insufficient_evidence_live_case_records_no_request(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    async def live(case: str) -> Any:
        return {**result(), "model_response": {"status": "not_requested"}}
    monkeypatch.setattr(controller, "run_live", live)
    browser.post("/api/run", json={"action": "live", "case": "cooling-unknown", "confirmed": True})
    finish(browser, controller)
    assert controller.job["status"] == "completed" and controller.job["api_requests"] == 0
    assert controller.job["usage_available"] is True and controller.job["total_tokens"] == 0
    assert any("LLM skipped" in line["message"] for line in controller.logs)


def test_reset_clears_completed_run_and_preserves_server_and_configuration(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    async def demo(case: str) -> Any:
        return result()
    monkeypatch.setattr(controller, "run_demo", demo)
    browser.post("/api/run", json={"action": "demo", "case": "dependent"})
    finish(browser, controller)
    previous_id = controller.job["id"]
    token = controller.token
    assert browser.post("/api/run", json={"action": "reset"}).status_code == 200
    snapshot = browser.get("/api/state").json()
    assert snapshot["server"] == "ready" and snapshot["configuration"] == CONFIG
    assert snapshot["job"]["status"] == "idle" and snapshot["job"]["id"] != previous_id
    assert snapshot["job"]["results"] == [] and snapshot["job"]["tools"] == []
    assert controller.task is None and controller.token == token
    assert [entry["message"] for entry in snapshot["logs"] if entry["kind"] == "section"] == ["- [Reset] -"]
    assert "System reset" in snapshot["logs"][-1]["message"]
    browser.post("/api/run", json={"action": "demo", "case": "dependent"})
    finish(browser, controller)
    assert controller.job["status"] == "completed"


def test_reset_waits_for_cleanup_and_blocks_other_jobs(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    started, cleaning, released = asyncio.Event(), asyncio.Event(), asyncio.Event()
    async def demo(case: str) -> Any:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cleaning.set()
            await released.wait()
            raise
    monkeypatch.setattr(controller, "run_demo", demo)
    browser.post("/api/run", json={"action": "demo", "case": "dependent"})
    browser.portal.call(started.wait)
    resetting = browser.portal.start_task_soon(controller.reset)
    browser.portal.call(cleaning.wait)
    assert browser.get("/api/state").json()["resetting"] is True
    assert browser.post("/api/run", json={"action": "all"}).status_code == 409
    assert browser.post("/api/run", json={"action": "reset"}).status_code == 409
    browser.portal.call(released.set)
    assert resetting.result(timeout=2) is True
    assert controller.job["status"] == "idle" and controller.ready is True


def test_reset_live_run_closes_model_client_without_another_request(client: Any, monkeypatch: Any, tmp_path: Path) -> None:
    from mcp_server.server import mcp
    browser, controller = client
    started, closed = asyncio.Event(), []
    async def create(**kwargs: Any) -> Any:
        started.set()
        await asyncio.Event().wait()
    class Model:
        responses = SimpleNamespace(create=create)
        async def close(self) -> None:
            closed.append(True)
    monkeypatch.setattr(agent, "_create_openai_client", lambda *a: Model())
    monkeypatch.setattr(agent, "_mcp_target", lambda *a: mcp)
    monkeypatch.setattr(agent, "load_api_key", lambda *a: "synthetic-test-key")
    monkeypatch.setattr(dashboard, "_live_args", lambda: SimpleNamespace(model="synthetic-model", api_key_file=None,
        base_url=None, trace_directory=str(tmp_path), max_tool_calls=12, max_output_tokens=800))
    browser.post("/api/run", json={"action": "live", "case": "cooling-egress", "confirmed": True})
    browser.portal.call(started.wait)
    assert controller.job["api_requests"] == 1 and controller.job["completed_tools"] == 9
    assert browser.post("/api/run", json={"action": "reset"}).status_code == 200
    assert closed == [True] and controller.job["api_requests"] == 0 and controller.ready is True
    assert any("Previous run started 1 API request" in entry["message"] for entry in controller.logs)
    assert "synthetic-test-key" not in json.dumps(controller.snapshot())


def test_reset_cannot_bypass_operator_token_or_accept_reset_paths(client: Any) -> None:
    browser, controller = client
    assert browser.post("/api/run", json={"action": "reset", "path": "runtime"}).status_code == 400
    browser.headers.pop("X-Dashboard-Token")
    assert browser.post("/api/run", json={"action": "reset"}).status_code == 403
    assert controller.job["status"] == "idle"


def test_dashboard_jobs_have_timeouts(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    monkeypatch.setattr(dashboard, "RUN_TIMEOUT_SECONDS", .01)
    async def blocked(case: str) -> Any:
        await asyncio.Event().wait()
    monkeypatch.setattr(controller, "run_demo", blocked)
    browser.post("/api/run", json={"action": "demo", "case": "dependent"})
    finish(browser, controller)
    assert controller.job["status"] == "failed" and "TimeoutError" in controller.job["results"][0]["final_answer"]


def test_tests_button_runs_only_fixed_pytest_arguments_and_bounds_output(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    calls = []
    class Process:
        returncode = None
        stdout = SimpleNamespace(read=None)
        def __init__(self) -> None:
            chunks = iter([b"." * 30_000, b"\n400 passed\n", b""])
            async def read(size: int) -> bytes:
                return next(chunks)
            self.stdout = SimpleNamespace(read=read)
        async def wait(self) -> int:
            self.returncode = 0
            return 0
    async def create(*arguments: str, **kwargs: Any) -> Any:
        calls.append((arguments, kwargs))
        return Process()
    monkeypatch.setattr(dashboard.asyncio, "create_subprocess_exec", create)
    browser.post("/api/run", json={"action": "tests"})
    finish(browser, controller)
    arguments, options = calls[0]
    assert arguments[1:5] == ("-m", "pytest", "-q", "--basetemp")
    assert Path(arguments[5]).parent == dashboard.PROJECT_ROOT / ".venv"
    assert options["cwd"] == dashboard.PROJECT_ROOT and "shell" not in options
    assert controller.job["status"] == "completed" and controller.job["api_requests"] == 0
    assert len(controller.job["results"][0]["final_answer"]) <= dashboard.MAX_DETAIL_CHARS


def test_cancelled_test_job_terminates_only_owned_process(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    terminated = []
    class Process:
        returncode = None
        async def read(self, size: int) -> bytes:
            await asyncio.Event().wait()
        @property
        def stdout(self) -> Any:
            return self
        def terminate(self) -> None:
            terminated.append(True)
            self.returncode = -1
        async def wait(self) -> int:
            return -1
    async def create(*args: Any, **kwargs: Any) -> Any:
        return Process()
    monkeypatch.setattr(dashboard.asyncio, "create_subprocess_exec", create)
    browser.post("/api/run", json={"action": "tests"})
    browser.portal.call(controller.close)
    assert terminated == [True] and controller.process is None


def test_test_console_coalesces_fragments_and_preserves_utf8(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    class Process:
        returncode = None
        def __init__(self) -> None:
            chunks = iter([b".", b".", b". [100%]\n", b"\xe2\x9c", b"\x93 421 passed\n", b""])
            async def read(size: int) -> bytes:
                return next(chunks)
            self.stdout = SimpleNamespace(read=read)
        async def wait(self) -> int:
            self.returncode = 0
            return 0
    async def create(*args: Any, **kwargs: Any) -> Any:
        return Process()
    monkeypatch.setattr(dashboard.asyncio, "create_subprocess_exec", create)
    browser.post("/api/run", json={"action": "tests"})
    finish(browser, controller)
    messages = [entry["message"] for entry in controller.logs]
    assert "... [100%]" in messages and "✓ 421 passed" in messages and "." not in messages
    assert "�" not in controller.job["results"][0]["final_answer"]


def test_lifespan_and_browser_opening_preserve_sdk_startup_and_shutdown(monkeypatch: Any) -> None:
    events = []
    monkeypatch.setattr(dashboard, "live_configuration", lambda: CONFIG)
    @asynccontextmanager
    async def original(app: Any) -> Any:
        events.append("sdk-started")
        yield {"synthetic": True}
        events.append("sdk-stopped")
    async def open_browser(host: str, port: int, url: str) -> None:
        events.append(url)
    monkeypatch.setattr(dashboard, "_open_when_ready", open_browser)
    app = dashboard.add_dashboard(Starlette(lifespan=original), host="127.0.0.1", port=8000, mcp_path="/mcp")
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.get("/")
        assert events == ["sdk-started", "http://127.0.0.1:8000"]
    assert events[-1] == "sdk-stopped" and not app.state.dashboard.ready


@pytest.mark.parametrize("host,port,path", [("0.0.0.0", 8000, "/mcp"), ("127.0.0.1", 0, "/mcp"),
    ("127.0.0.1", 8000, "/"), ("127.0.0.1", 8000, "/api/run/"), ("127.0.0.1", 8000, "/mcp?x=1")])
def test_dashboard_requires_loopback_and_separate_endpoint(host: str, port: int, path: str) -> None:
    with pytest.raises(ValueError):
        dashboard.add_dashboard(Starlette(), host=host, port=port, mcp_path=path)


def test_logs_and_tool_details_are_bounded(client: Any) -> None:
    _, controller = client
    for index in range(300):
        controller.log(str(index))
    assert len(controller.snapshot()["logs"]) == dashboard.MAX_LOGS
    assert controller.logs[-1]["message"] == "299"
    assert "Display truncated" in dashboard._detail({"data": "x" * 30_000})


def test_console_groups_each_phase_once_in_gui_and_terminal(client: Any, caplog: Any) -> None:
    _, controller = client
    with caplog.at_level("INFO", logger="bounded_response.dashboard"):
        controller.log("Synthetic evidence check.", section="MCP evidence")
        controller.log("Second evidence check.", section="MCP evidence")
        controller.log("Synthetic request.", section="LLM request")
        controller.log("Synthetic validation.", section="Validation")
    headers = [entry["message"] for entry in controller.logs if entry["kind"] == "section"]
    assert headers[-3:] == ["- [MCP evidence] -", "- [LLM request] -", "- [Validation] -"]
    assert headers.count("- [MCP evidence] -") == 1
    assert all(caplog.text.count(header) == 1 for header in headers[-3:])


def test_impact_progress_identifies_the_compared_action(client: Any) -> None:
    _, controller = client
    controller.progress({"event": "tool_started", "name": "analyze_mission_impact",
                         "arguments": {"scenario_id": "cooling-egress", "action": "block_external_destination"}})
    assert "analyze_mission_impact (block_external_destination)" in controller.logs[-1]["message"]


@pytest.mark.parametrize("failure,code", [
    ("provider", None), ("mismatch", "decision_mismatch"), ("incomplete", "response_incomplete"),
])
def test_live_failures_keep_real_mcp_decision_and_do_not_expose_rejected_text(
    client: Any, monkeypatch: Any, tmp_path: Path, failure: str, code: Any,
) -> None:
    from mcp_server.server import mcp
    from bounded_response.model_output import planning_decision_fields
    from bounded_response.planning import ResponsePlanner
    browser, controller = client
    calls, closed = [], []
    simulation = ResponsePlanner(dashboard.PROJECT_ROOT / "examples" / "response_scenarios.json").simulate_response("cooling-egress")
    async def create(**request: Any) -> Any:
        calls.append(request)
        if failure == "provider":
            raise agent.OpenAIError(SENSITIVE)
        answer = {**planning_decision_fields(simulation), "explanation": SENSITIVE}
        if failure == "mismatch":
            answer["recommendation"] = "isolate_workstation"
        text = json.dumps(answer)
        return SimpleNamespace(status="incomplete" if failure == "incomplete" else "completed", error=None,
            incomplete_details=SimpleNamespace(reason="max_output_tokens") if failure == "incomplete" else None,
            output_text=text, output=[SimpleNamespace(type="message", status="completed", content=[SimpleNamespace(type="output_text", text=text)])],
            usage=SimpleNamespace(input_tokens=20, output_tokens=10, total_tokens=30))
    class Model:
        responses = SimpleNamespace(create=create)
        async def close(self) -> None:
            closed.append(True)
    monkeypatch.setattr(agent, "_create_openai_client", lambda *args: Model())
    monkeypatch.setattr(agent, "_mcp_target", lambda *args: mcp)
    monkeypatch.setattr(agent, "load_api_key", lambda *args: "synthetic-key")
    monkeypatch.setattr(dashboard, "_live_args", lambda: SimpleNamespace(model="synthetic-model", api_key_file=None,
        base_url=None, trace_directory=str(tmp_path), max_tool_calls=12, max_output_tokens=800))
    browser.post("/api/run", json={"action": "live", "case": "cooling-egress", "confirmed": True})
    finish(browser, controller)
    job = browser.get("/api/state").json()["job"]
    displayed = job["results"][0]
    assert len(calls) == 1 and closed == [True] and job["completed_tools"] == 9
    assert job["status"] == "failed" and job["api_requests"] == displayed["api_usage"]["api_requests"] == 1
    assert displayed["workflow"]["complete"] is True
    assert displayed["workflow"]["recommendation"] == "block_external_destination"
    assert displayed["workflow"]["automatic_action_taken"] is False
    assert displayed["model_proposal"] is None and displayed["unverified_explanation"] is None
    if failure == "provider":
        assert displayed["model_status"] == "provider_error"
        assert displayed["model_error"] == {"error_type": "OpenAIError"}
        assert displayed["api_usage"]["usage_available"] is False
    else:
        assert displayed["model_status"] == "rejected" and displayed["model_validation"]["code"] == code
        assert displayed["api_usage"]["total_tokens"] == 30
    assert SENSITIVE not in json.dumps(controller.snapshot())
    assert SENSITIVE not in Path(displayed["trace_path"]).read_text(encoding="utf-8")


def test_live_settings_are_private_one_request_and_no_startup_secret_read(monkeypatch: Any, tmp_path: Path) -> None:
    config = tmp_path / "overrides.toml"
    key = tmp_path / "synthetic.key"
    key.write_text(SENSITIVE, encoding="utf-8")
    config.write_text('model = "synthetic-model"\napi_key_file = "synthetic.key"\nmax_api_rounds = 6\nmax_output_tokens = 1000\n', encoding="utf-8")
    monkeypatch.setattr(dashboard, "PRIVATE_CONFIG", config)
    monkeypatch.setattr(agent, "load_api_key", lambda *a: pytest.fail("Status must not read key contents"))
    args = dashboard._live_args()
    assert args.max_api_rounds == 1 and args.max_output_tokens == 800
    assert dashboard.live_configuration()["configured"] is True
    assert SENSITIVE not in json.dumps(dashboard.live_configuration())


def test_loaded_overrides_report_the_exact_insufficient_budget_without_reading_key(monkeypatch: Any, tmp_path: Path) -> None:
    config = tmp_path / "overrides.toml"
    original = 'model = "synthetic-configured-model"\napi_key_file = "synthetic.key"\nmax_tool_calls = 8\nmax_output_tokens = 400\n'
    config.write_text(original, encoding="utf-8")
    (tmp_path / "synthetic.key").write_text(SENSITIVE, encoding="utf-8")
    monkeypatch.setattr(dashboard, "PRIVATE_CONFIG", config)
    monkeypatch.setattr(agent, "load_api_key", lambda *a: pytest.fail("Configuration status must not read key contents"))
    monkeypatch.setattr(agent, "_create_openai_client", lambda *a: pytest.fail("Configuration status must not create a provider"))
    settings = dashboard.live_configuration()
    assert settings["configured"] is False
    assert settings["model"] == "synthetic-configured-model" and settings["max_output_tokens"] == 400
    assert settings["code"] == "insufficient_tool_budget"
    assert settings["max_tool_calls"] == 8 and settings["required_tool_calls"] == 9
    assert "Overrides loaded" in settings["message"] and "max_tool_calls is 8" in settings["message"]
    assert "Reset System" in settings["message"] and SENSITIVE not in json.dumps(settings)
    with pytest.raises(ValueError, match="at least 9"):
        dashboard._live_args()
    assert config.read_text(encoding="utf-8") == original


def test_reset_rereads_private_overrides_and_credential_file_presence_without_loading_it(monkeypatch: Any, tmp_path: Path) -> None:
    config = tmp_path / "overrides.toml"
    key = tmp_path / "synthetic.key"
    key.write_text(SENSITIVE, encoding="utf-8")
    config.write_text('model = "synthetic-model"\napi_key_file = "synthetic.key"\nmax_tool_calls = 8\n', encoding="utf-8")
    monkeypatch.setattr(dashboard, "PRIVATE_CONFIG", config)
    monkeypatch.setattr(agent, "load_api_key", lambda *a: pytest.fail("Startup and Reset must not read a credential"))
    monkeypatch.setattr(agent, "_create_openai_client", lambda *a: pytest.fail("Startup and Reset must not construct a provider"))
    app = dashboard.add_dashboard(Starlette(), host="127.0.0.1", port=8000, mcp_path="/mcp", open_browser=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard.token
        assert browser.get("/api/state").json()["configuration"]["configured"] is False
        config.write_text('model = "synthetic-updated-model"\napi_key_file = "synthetic.key"\nmax_tool_calls = 12\n', encoding="utf-8")
        assert browser.post("/api/run", json={"action": "reset"}).status_code == 200
        settings = browser.get("/api/state").json()["configuration"]
        assert settings["configured"] is True and settings["model"] == "synthetic-updated-model"
        assert SENSITIVE not in json.dumps(settings)
        config.write_text('model = "synthetic-updated-model"\napi_key_file = "unavailable-synthetic.key"\nmax_tool_calls = 12\n', encoding="utf-8")
        assert browser.post("/api/run", json={"action": "reset"}).status_code == 200
        assert browser.get("/api/state").json()["configuration"]["configured"] is False
        assert app.state.dashboard.job["api_requests"] == 0


def test_live_route_returns_the_safe_configuration_reason_without_dispatch(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    message = "Overrides loaded, but max_tool_calls is 8. Planning requires at least 9."
    monkeypatch.setattr(dashboard, "live_configuration", lambda: {**CONFIG, "configured": False, "message": message})
    response = browser.post("/api/run", json={"action": "live", "case": "cooling-egress", "confirmed": True})
    assert response.status_code == 409 and response.json()["error"] == message
    assert controller.task is None and controller.job["api_requests"] == 0


@pytest.mark.parametrize("revision", [None, "a" * 64])
def test_live_confirmation_requires_the_displayed_settings_revision(client: Any, monkeypatch: Any, revision: Any) -> None:
    browser, controller = client
    monkeypatch.setattr(dashboard, "live_configuration", lambda: {**CONFIG, "configuration_revision":"b" * 64})
    body = {"action":"live", "case":"mvp-egress", "confirmed":True}
    if revision is not None:
        body["configuration_revision"] = revision
    response = browser.post("/api/run", json=body)
    assert response.status_code == 409 and "No API request" in response.json()["error"]
    assert controller.task is None and controller.job["api_requests"] == 0


def test_live_confirmation_accepts_fresh_revision_and_binds_it_to_the_job(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    revision = "b" * 64
    monkeypatch.setattr(dashboard, "live_configuration", lambda: {**CONFIG, "configuration_revision":revision})
    async def live(case: str) -> Any:
        assert controller.job["configuration_revision"] == revision
        return result()
    monkeypatch.setattr(controller, "run_live", live)
    assert browser.post("/api/run", json={"action":"live", "case":"mvp-egress", "confirmed":True,
        "configuration_revision":revision}).status_code == 202
    finish(browser, controller)
    assert controller.job["status"] == "completed"


@pytest.mark.parametrize("body", [{"action":"demo", "case":"dependent", "configuration_revision":"a" * 64},
    {"action":"live", "case":"mvp-egress", "confirmed":True, "configuration_revision":True},
    {"action":"live", "case":"mvp-egress", "confirmed":True, "configuration_revision":"invalid"}])
def test_configuration_revision_is_strict_and_live_only(client: Any, body: Any) -> None:
    browser, controller = client
    assert browser.post("/api/run", json=body).status_code == 400
    assert controller.task is None


def test_settings_change_after_admission_is_rejected_before_loading_a_credential(client: Any, monkeypatch: Any) -> None:
    browser, controller = client
    monkeypatch.setattr(dashboard, "live_configuration", lambda: {**CONFIG, "configuration_revision":"a" * 64})
    monkeypatch.setattr(dashboard, "_live_args", lambda: SimpleNamespace())
    monkeypatch.setattr(dashboard, "describe_live_settings", lambda args: {**CONFIG, "configuration_revision":"b" * 64})
    assert browser.post("/api/run", json={"action":"live", "case":"mvp-egress", "confirmed":True,
        "configuration_revision":"a" * 64}).status_code == 202
    finish(browser, controller)
    snapshot = browser.get("/api/state").json()
    assert snapshot["job"]["status"] == "failed" and snapshot["job"]["api_requests"] == 0
    assert snapshot["response"]["approval"] is None
    assert "No API request or control change" in snapshot["job"]["results"][0]["final_answer"]


def test_confirmed_live_runner_passes_fixed_scenario_http_endpoint_and_limits(client: Any, monkeypatch: Any, tmp_path: Path) -> None:
    browser, controller = client
    settings = SimpleNamespace(model="synthetic-model", api_key_file=None, base_url=None,
        trace_directory=str(tmp_path), max_tool_calls=12, max_output_tokens=400)
    monkeypatch.setattr(dashboard, "_live_args", lambda: settings)
    monkeypatch.setattr(agent, "load_api_key", lambda *a: "synthetic-test-key")
    captured = []
    async def run(config: Any, prompt: str, **kwargs: Any) -> Any:
        captured.append((config, kwargs))
        return result()
    monkeypatch.setattr(agent, "run_agent", run)
    browser.post("/api/run", json={"action": "live", "case": "cooling-lateral", "confirmed": True})
    finish(browser, controller)
    config, kwargs = captured[0]
    assert config.scenario_id == "cooling-lateral" and config.max_api_rounds == 1 and config.max_output_tokens == 400
    assert config.mcp_server_url == "http://127.0.0.1:8000/mcp" and "in_process" not in kwargs
    assert SENSITIVE not in json.dumps(controller.snapshot()) and "synthetic-test-key" not in json.dumps(controller.snapshot())


def test_server_stdio_and_headless_keep_existing_transport_paths(monkeypatch: Any) -> None:
    from mcp_server import server
    calls = []
    monkeypatch.setattr(server.mcp, "run", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(dashboard, "add_dashboard", lambda *a, **kw: pytest.fail("Headless transports must not create a dashboard"))
    server.main(["--transport", "stdio"])
    server.main(["--transport", "streamable-http", "--headless"])
    assert calls[0] == {"transport": "stdio"}
    assert calls[1]["transport"] == "streamable-http" and calls[1]["stateless_http"] is True


def test_http_entrypoint_creates_one_listener_without_automatically_using_llm(monkeypatch: Any) -> None:
    from mcp_server import server
    import uvicorn
    calls = []
    monkeypatch.setattr(dashboard, "live_configuration", lambda: CONFIG)
    monkeypatch.setattr(agent, "load_api_key", lambda *a: pytest.fail("Server startup must not read a key"))
    monkeypatch.setattr(server.mcp, "streamable_http_app", lambda **kw: Starlette())
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: calls.append((app, kw)))
    server.main(["--transport", "streamable-http", "--no-browser"])
    assert len(calls) == 1
    app, options = calls[0]
    assert options["host"] == "127.0.0.1" and options["port"] == 8000
    assert app.state.dashboard.task is None
    assert {route.path for route in app.routes} == {"/", "/api/state", "/api/run"}
