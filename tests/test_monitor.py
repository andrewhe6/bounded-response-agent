"""Monitor tool boundaries, evidence citations, and failure behavior without API calls."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp import Client

import server
from environment import ITEnvironment
from monitor import (INSTRUCTIONS, MONITOR_TOOL_NAMES, REPORT_SCHEMA, MonitorRunner,
                     MonitorSettings, _validate_report, load_settings)
from reference_store import ReferenceStore


def settings() -> MonitorSettings:
    return MonitorSettings("synthetic-test-model", "https://gateway.example.test/v1",
                           Path("unused.key"), "http://127.0.0.1:8000/mcp", 3, 4, 800)


def tool_call(name: str, arguments: dict, call_id: str = "call-1") -> SimpleNamespace:
    return SimpleNamespace(id="response-1", status="completed", output=[SimpleNamespace(
        type="function_call", name=name, arguments=json.dumps(arguments), call_id=call_id)], output_text="")


def final_report(**changes) -> SimpleNamespace:
    report = {"assessment": "The observed transfer matches the routine baseline.",
              "risk_level": "routine", "confidence": "medium", "observations": ["One report was sent"],
              "hypotheses": ["Routine reporting activity"], "missing_evidence": [],
              "event_ids": ["it-0003", "it-0004"], "reference_ids": ["BASE-REPORT-01"],
              "decision_review": False}
    report.update(changes)
    return SimpleNamespace(id="response-2", status="completed", output=[],
                           output_text=json.dumps(report))


def report_dict(**changes) -> dict:
    return json.loads(final_report(**changes).output_text)


def test_report_schema_matches_application_limits() -> None:
    properties = REPORT_SCHEMA["properties"]
    assert properties["assessment"] == {"type": "string", "minLength": 1, "maxLength": 500}
    for key in ("observations", "hypotheses", "missing_evidence"):
        assert properties[key]["maxItems"] == 12
        assert properties[key]["items"] == {
            "type": "string", "minLength": 1, "maxLength": 300}
    assert properties["event_ids"]["maxItems"] == 12
    assert properties["reference_ids"]["maxItems"] == 12
    assert "representative event IDs" in INSTRUCTIONS


def test_report_validator_accepts_boundaries_and_rejects_excess() -> None:
    event_ids = [f"it-{index:04d}" for index in range(1, 13)]
    references = {"BASE-REPORT-01"}
    accepted = report_dict(assessment="a" * 500, event_ids=event_ids)
    assert _validate_report(json.dumps(accepted), set(event_ids), references)["assessment"] == "a" * 500

    too_long = report_dict(assessment="a" * 501, event_ids=event_ids)
    with pytest.raises(ValueError, match="Invalid assessment"):
        _validate_report(json.dumps(too_long), set(event_ids), references)

    too_many = report_dict(event_ids=[*event_ids, "it-0013"])
    with pytest.raises(ValueError, match="Invalid report field: event_ids"):
        _validate_report(json.dumps(too_many), set(too_many["event_ids"]), references)


class FakeModel:
    def __init__(self, *responses) -> None:
        self.queue = list(responses)
        self.requests: list[dict] = []
        self.responses = self

    async def create(self, **request):
        self.requests.append(request)
        return self.queue.pop(0)


def run_with_model(monkeypatch, model: FakeModel, *, scenario: str = "normal", references=None,
                   monitor_settings: MonitorSettings | None = None):
    sandbox = ITEnvironment()
    if scenario:
        sandbox.run(f"scenario {scenario}")
    monkeypatch.setattr(server, "environment", sandbox)
    if references is not None:
        monkeypatch.setattr(server, "references", references)

    async def check():
        async with Client(server.mcp) as client:
            runner = MonitorRunner(model, client, monitor_settings or settings())
            return await runner.run(run_id=sandbox.run_id)

    return sandbox, asyncio.run(check())


def test_model_selects_only_monitor_tool_and_report_is_grounded(monkeypatch) -> None:
    model = FakeModel(tool_call("get_reference_baseline", {"baseline_id": "BASE-REPORT-01"}),
                      final_report())
    sandbox, result = run_with_model(monkeypatch, model)
    assert result["status"] == "completed"
    assert result["report"]["run_id"] == sandbox.run_id
    assert result["report"]["reference_ids"] == ["BASE-REPORT-01"]
    assert result["api_rounds"] == 2 and result["model_tool_calls"] == 1
    assert {tool["name"] for tool in model.requests[0]["tools"]} == {
        "get_reference_asset", "get_reference_baseline", "get_behavior_guide"}
    assert model.requests[0]["tool_choice"] == "required"
    assert {tool["name"] for tool in model.requests[1]["tools"]} == set(MONITOR_TOOL_NAMES)
    assert model.requests[1]["tool_choice"] == "auto"
    assert "get_response_policy" not in {tool["name"] for tool in model.requests[0]["tools"]}
    assert "scenario normal" not in model.requests[0]["input"]
    assert "response_policies" not in model.requests[0]["input"]
    assert all("response_policies" not in str(entry) for entry in result["trace"])
    assert model.requests[1]["previous_response_id"] == "response-1"
    assert [entry["tool"] for entry in result["trace"] if entry["stage"] == "tool_result"] == [
        "get_it_recent_events", "get_reference_catalog", "get_reference_baseline",
        "get_it_recent_events", "get_reference_catalog"]


def test_monitor_keeps_model_assessment_without_editorial_retry(monkeypatch) -> None:
    citation_only = final_report(
        assessment="The initial report correctly cited the verified workstation asset ID.",
        observations=["The reference ID was correctly cited and verified."],
        hypotheses=["The citation was accurate."],
        reference_ids=["ASSET-WS-07"])
    model = FakeModel(tool_call("get_reference_asset", {"asset_id": "ASSET-WS-07"}),
                      citation_only)
    _, result = run_with_model(monkeypatch, model, scenario="unusual")
    assert result["status"] == "completed" and result["api_rounds"] == 2
    assert result["report"]["assessment"] == "The initial report correctly cited the verified workstation asset ID."


def test_monitor_routine_opinion_does_not_trigger_extra_model_round(monkeypatch) -> None:
    routine = final_report(
        assessment="The export and transfer align with routine reporting activity.",
        observations=["The user exported 24 reports and completed an archive transfer."],
        hypotheses=["Routine workflow."], reference_ids=["ASSET-WS-07"], confidence="high")
    model = FakeModel(tool_call("get_reference_asset", {"asset_id": "ASSET-WS-07"}),
                      routine)
    _, result = run_with_model(monkeypatch, model, scenario="unusual")
    assert result["status"] == "completed" and result["api_rounds"] == 2
    assert result["report"]["risk_level"] == "routine"
    assert not any(item["stage"] == "report_rejected" for item in result["trace"])


def test_monitor_allows_routine_assessment_with_approved_change_record(monkeypatch) -> None:
    report = final_report(
        assessment="The bulk export and archive transfer match approved change CHG-204.",
        observations=["The user exported 24 reports and completed the planned transfer."],
        hypotheses=["Approved one-time backlog transfer."], reference_ids=["ASSET-WS-07"])
    model = FakeModel(tool_call("get_reference_asset", {"asset_id": "ASSET-WS-07"}), report)
    _, result = run_with_model(monkeypatch, model, scenario="benign_lookalike")
    assert result["status"] == "completed" and result["api_rounds"] == 2
    assert result["report"]["risk_level"] == "routine"


def test_unknown_citation_and_disallowed_tool_are_rejected(monkeypatch) -> None:
    model = FakeModel(tool_call("get_reference_baseline", {"baseline_id": "BASE-REPORT-01"}),
                      final_report(event_ids=["it-9999"]),
                      final_report(event_ids=["it-9999"]))
    _, result = run_with_model(monkeypatch, model)
    assert result["status"] == "model_output_invalid" and result["report"] is None
    assert result["api_rounds"] == 3
    assert [entry for entry in result["trace"] if entry["stage"] == "report_rejected"] == [
        {"stage": "report_rejected", "reason": "The model cited event IDs outside the retrieved events.",
         "retrying": True},
        {"stage": "report_rejected", "reason": "The model cited event IDs outside the retrieved events.",
         "retrying": False}]
    assert "it-9999" not in model.requests[2]["input"]

    model = FakeModel(tool_call("get_it_recent_events", {"minutes": 5, "limit": 10}))
    _, result = run_with_model(monkeypatch, model)
    assert result["status"] == "model_output_invalid"
    assert result["model_tool_calls"] == 0
    assert result["trace"][-1]["stage"] == "tool_rejected"

    model = FakeModel(tool_call("get_response_policy", {"policy_id": "POL-RESPONSE-01"}))
    _, result = run_with_model(monkeypatch, model)
    assert result["status"] == "model_output_invalid"
    assert result["model_tool_calls"] == 0
    assert result["trace"][-1]["stage"] == "tool_rejected"


def test_citation_feedback_can_lead_to_another_reference_lookup(monkeypatch) -> None:
    next_lookup = tool_call("get_behavior_guide", {"guide_id": "BEH-BULK-TRANSFER-01"}, "call-2")
    next_lookup.id = "response-3"
    model = FakeModel(tool_call("get_reference_asset", {"asset_id": "ASSET-WS-07"}),
                      final_report(reference_ids=["BEH-BULK-TRANSFER-01"]), next_lookup,
                      final_report(reference_ids=["BEH-BULK-TRANSFER-01"]))
    _, result = run_with_model(monkeypatch, model)
    assert result["status"] == "completed"
    assert result["api_rounds"] == 4 and result["model_tool_calls"] == 2
    assert result["report"]["reference_ids"] == ["BEH-BULK-TRANSFER-01"]
    assert {"stage": "report_rejected", "reason": "The model cited reference IDs it did not open.",
            "retrying": True} in result["trace"]
    assert model.requests[2]["previous_response_id"] == "response-2"
    assert "ASSET-WS-07" in model.requests[2]["input"]
    assert "BEH-BULK-TRANSFER-01" not in model.requests[2]["input"]


def test_report_needs_retrieved_reference_and_model_failure_is_sanitized(monkeypatch) -> None:
    model = FakeModel(final_report())
    _, result = run_with_model(monkeypatch, model)
    assert result["status"] == "model_output_invalid"
    assert result["report"] is None
    assert result["message"] == "The model finalized before reading a reference record."
    assert result["trace"][-1] == {"stage": "report_rejected",
                                   "reason": "The model finalized before reading a reference record."}
    assert model.requests[0]["tool_choice"] == "required"

    class FailingModel:
        responses = None

        def __init__(self):
            self.responses = self

        async def create(self, **_request):
            raise TimeoutError("synthetic-private-provider-detail")

    _, result = run_with_model(monkeypatch, FailingModel())
    assert result["status"] == "model_unavailable"
    assert "synthetic-private-provider-detail" not in str(result)
    assert result["api_rounds"] == 1


def test_model_tool_budget_stops_before_second_call(monkeypatch) -> None:
    model = FakeModel(tool_call("get_reference_baseline", {"baseline_id": "BASE-REPORT-01"}),
                      tool_call("get_behavior_guide", {"guide_id": "BEH-BULK-TRANSFER-01"}, "call-2"))
    _, result = run_with_model(monkeypatch, model,
                               monitor_settings=replace(settings(), max_tool_calls=1))
    assert result["status"] == "tool_limit_reached"
    assert result["model_tool_calls"] == 1
    assert [entry["tool"] for entry in result["trace"] if entry["stage"] == "tool_result" and entry["selected_by"] == "model"] == [
        "get_reference_baseline"]


def test_empty_or_missing_reference_skips_model(monkeypatch, tmp_path) -> None:
    model = FakeModel()
    _, result = run_with_model(monkeypatch, model, scenario="")
    assert result["status"] == "insufficient_evidence"
    assert result["api_rounds"] == 0 and not model.requests

    model = FakeModel()
    _, result = run_with_model(monkeypatch, model, references=ReferenceStore(tmp_path / "missing.json"))
    assert result["status"] == "insufficient_evidence"
    assert result["api_rounds"] == 0 and not model.requests


def test_private_settings_validate_without_reading_key(tmp_path) -> None:
    config = tmp_path / "overrides.toml"
    config.write_text('\n'.join([
        'model = "synthetic-test-model"', 'base_url = "https://gateway.example.test/v1"',
        'api_key_file = "missing.key"', 'mcp_server_url = "http://127.0.0.1:8000/mcp"',
        'trace_directory = "runtime/traces"', 'max_tool_calls = 3',
        'max_api_rounds = 4', 'max_output_tokens = 8000']), encoding="utf-8")
    loaded = load_settings(config)
    assert loaded.api_key_file == tmp_path / "missing.key"
    assert loaded.model == "synthetic-test-model"
    assert loaded.max_output_tokens == 8000
    assert not loaded.api_key_file.exists()


def test_reference_and_event_change_during_run_rejects_report(monkeypatch) -> None:
    sandbox = ITEnvironment()
    sandbox.run("scenario normal")
    monkeypatch.setattr(server, "environment", sandbox)

    class ChangingModel(FakeModel):
        async def create(self, **request):
            response = await super().create(**request)
            if len(self.requests) == 2:
                sandbox.run("reset")
            return response

    model = ChangingModel(tool_call("get_reference_baseline", {"baseline_id": "BASE-REPORT-01"}),
                          final_report())

    async def check():
        async with Client(server.mcp) as client:
            return await MonitorRunner(model, client, settings()).run(run_id="run-0002")

    result = asyncio.run(check())
    assert result["status"] == "stale_evidence" and result["report"] is None


def test_private_files_may_carry_a_byte_order_mark(tmp_path) -> None:
    # Windows PowerShell 5.1's Set-Content -Encoding utf8 writes one; the loaders accept it.
    from monitor import load_api_key
    config = tmp_path / "overrides.toml"
    config.write_text('\n'.join([
        'model = "synthetic-test-model"', 'base_url = "https://gateway.example.test/v1"',
        'api_key_file = "key.txt"', 'mcp_server_url = "http://127.0.0.1:8000/mcp"',
        'trace_directory = "runtime/traces"', 'max_tool_calls = 3',
        'max_api_rounds = 4', 'max_output_tokens = 4000']), encoding="utf-8-sig")
    loaded = load_settings(config)
    (tmp_path / "key.txt").write_text("synthetic-key-value\r\n", encoding="utf-8-sig")
    assert load_api_key(loaded.api_key_file) == "synthetic-key-value"
    config.write_bytes(b"#" * (64 * 1024 + 1))
    with pytest.raises(ValueError):
        load_settings(config)


def test_example_settings_file_is_valid() -> None:
    example = Path(__file__).resolve().parents[1] / "config" / "overrides.example.toml"
    loaded = load_settings(example)
    assert loaded.max_api_rounds >= 8 and loaded.max_output_tokens >= 4000
