"""Decision reasoning inputs, bounded proposals, and read-only MCP behavior."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from mcp import Client

import server
from decision import DecisionRunner, snapshot_digest
from environment import ITEnvironment
from monitor import MonitorSettings
from reference_store import ReferenceStore


GROUNDED_UNUSUAL_REASON = (
    "The 24-report export exceeds the usual 1 report. A transfer to "
    "archive.example.test completed and differs from the known reports.partner.test workflow. "
    "The report-helper process has unknown approval status; intent and authorization remain uncertain."
)


def settings() -> MonitorSettings:
    return MonitorSettings("synthetic-test-model", "https://gateway.example.test/v1",
                           Path("unused.key"), "http://127.0.0.1:8000/mcp", 3, 5, 800)


def monitor_report(sandbox: ITEnvironment) -> dict:
    events = sandbox.recent_events(60, 100)
    return {"report_id": "RPT-TEST", "run_id": sandbox.run_id,
            "window_minutes": 5, "window_end": events["window_end"],
            "reference_sha256": server.references.catalog()["sha256"],
            "event_ids": [item["event_id"] for item in events["events"]],
            "assessment": "Definitely malicious; isolate immediately.",
            "risk_level": "needs_review", "confidence": "high"}


def proposal(*, action: str = "continue_monitoring", target: str = "", **changes) -> dict:
    alternatives = [{"action": other, "tradeoff": f"Synthetic impact of {other}"}
                    for other in ("continue_monitoring", "block_one_destination", "isolate_workstation")
                    if other != action]
    data = {"action": action, "target": target,
            "reason": "Independent review finds continued observation appropriate.",
            "alternatives": alternatives, "mission_impact": "Reporting remains available.",
            "uncertainties": ["User intent is not established."],
            "preconditions": ["Recheck current evidence before any future control."],
            "event_ids": ["it-0003", "it-0004"],
            "reference_ids": ["POL-RESPONSE-01", "BASE-REPORT-01"]}
    data.update(changes)
    return data


def final(data: dict) -> SimpleNamespace:
    return SimpleNamespace(id="response-final", status="completed", output=[],
                           output_text=json.dumps(data))


def tool_call(name: str, arguments: dict) -> SimpleNamespace:
    return SimpleNamespace(id="response-tool", status="completed", output=[SimpleNamespace(
        type="function_call", name=name, arguments=json.dumps(arguments), call_id="call-1")],
        output_text="")


class FakeModel:
    def __init__(self, *responses) -> None:
        self.queue = list(responses)
        self.requests: list[dict] = []
        self.responses = self

    async def create(self, **request):
        self.requests.append(request)
        return self.queue.pop(0)


def run_case(monkeypatch, scenario: str, model: FakeModel):
    sandbox = ITEnvironment()
    sandbox.run(f"scenario {scenario}")
    monkeypatch.setattr(server, "environment", sandbox)
    report = monitor_report(sandbox)

    async def check():
        async with Client(server.mcp) as client:
            return await DecisionRunner(model, client, settings()).run(
                report=report, evidence_digest=snapshot_digest(sandbox.snapshot()))

    return sandbox, report, asyncio.run(check())


def test_decision_independently_reads_evidence_and_can_disagree_with_monitor(monkeypatch) -> None:
    model = FakeModel(final(proposal()))
    sandbox, report, result = run_case(monkeypatch, "normal", model)
    assert result["status"] == "completed"
    assert result["proposal"]["action"] == "continue_monitoring"
    assert result["proposal"]["approval_required"] is False
    assert result["proposal"]["report_id"] == report["report_id"]
    assert result["proposal"]["evidence_digest"] == snapshot_digest(sandbox.snapshot())
    assert "Definitely malicious" in model.requests[0]["input"]
    assert "POL-RESPONSE-01" in model.requests[0]["input"]
    assert "BASE-REPORT-01" in model.requests[0]["input"]
    assert {item["tool"] for item in result["trace"] if item["stage"] == "tool_result"} >= {
        "get_it_environment", "get_it_recent_events", "get_response_policy", "get_reference_baseline"}
    assert "execute" not in str(model.requests[0]["tools"])
    assert all(tool["name"].startswith("get_") for tool in model.requests[0]["tools"])
    assert {tool["name"] for tool in model.requests[0]["tools"]} == {
        "get_reference_asset", "get_behavior_guide"}


def test_decision_can_propose_scoped_block_and_choose_extra_read_only_tool(monkeypatch) -> None:
    model = FakeModel(tool_call("get_behavior_guide", {"guide_id": "BEH-BULK-TRANSFER-01"}),
                      final(proposal(action="block_one_destination", target="archive.example.test",
                                     reason=GROUNDED_UNUSUAL_REASON,
                                     event_ids=["it-0005"],
                                     reference_ids=["POL-RESPONSE-01", "BASE-REPORT-01",
                                                    "BEH-BULK-TRANSFER-01"])))
    sandbox, _, result = run_case(monkeypatch, "unusual", model)
    assert result["status"] == "completed"
    assert result["model_tool_calls"] == 1 and result["api_rounds"] == 2
    assert result["proposal"]["approval_required"] is True
    assert result["proposal"]["target"] == "archive.example.test"
    assert sandbox.snapshot()["state"]["last_transfer"] == "archive.example.test"


def test_decision_rejects_model_call_to_preflight_tool(monkeypatch) -> None:
    model = FakeModel(tool_call("get_it_environment", {}))
    _, _, result = run_case(monkeypatch, "normal", model)
    assert result["status"] == "model_output_invalid"
    assert result["model_tool_calls"] == 0
    assert {tool["name"] for tool in model.requests[0]["tools"]} == {
        "get_reference_asset", "get_behavior_guide"}


def test_decision_preserves_model_reason_and_separately_checks_evidence(monkeypatch) -> None:
    misleading = proposal(reason="No suspicious anomalies or deviations from the baseline. "
                                  "Activity remains within known baseline parameters.")
    model = FakeModel(final(misleading))
    _, _, result = run_case(monkeypatch, "unusual", model)
    assert result["status"] == "completed" and result["api_rounds"] == 1
    assert "observed_comparison" in model.requests[0]["input"]
    assert '"report_count": 24' in model.requests[0]["input"]
    assert result["proposal"]["reason"] == misleading["reason"]
    assert result["proposal"]["observed_comparison"]["exports_above_usual"][0]["report_count"] == 24


def test_decision_does_not_block_prose_about_transfer(monkeypatch) -> None:
    misleading = proposal(reason="No evidence of data transfer was observed.")
    model = FakeModel(final(misleading))
    _, _, result = run_case(monkeypatch, "unusual", model)
    assert result["status"] == "completed" and result["api_rounds"] == 1
    assert result["proposal"]["observed_comparison"]["completed_other_destinations"][0]["destination"] == "archive.example.test"


def test_decision_exposes_checked_comparisons_with_model_reason(monkeypatch) -> None:
    misleading = proposal(reason="No evidence of malicious intent or anomalous behavior. "
                                  "The elevated export count and process uncertainty should be monitored. "
                                  "Baseline activity and recent events suggest normal operations.")
    model = FakeModel(final(misleading))
    _, _, result = run_case(monkeypatch, "unusual", model)
    assert result["status"] == "completed" and result["api_rounds"] == 1
    comparison = result["proposal"]["observed_comparison"]
    assert comparison["usual_report_count"] == 1
    assert comparison["exports_above_usual"][0]["report_count"] == 24
    assert comparison["completed_other_destinations"][0]["destination"] == "archive.example.test"
    assert comparison["processes_with_unknown_approval"][0]["process"] == "report-helper"


def test_decision_shows_checked_process_fact_without_exact_model_phrase(monkeypatch) -> None:
    model = FakeModel(final(proposal(reason="The 24-report export exceeded the usual 1, and the "
                                          "completed archive.example.test transfer differed from "
                                          "reports.partner.test. Further investigation is warranted.")))
    _, _, result = run_case(monkeypatch, "unusual", model)
    assert result["status"] == "completed" and result["api_rounds"] == 1
    assert result["proposal"]["observed_comparison"]["processes_with_unknown_approval"] == [
        {"event_id": "it-0004", "process": "report-helper"}]


def test_approved_change_record_can_explain_but_not_erase_deviation(monkeypatch) -> None:
    grounded = proposal(reason=GROUNDED_UNUSUAL_REASON +
                               " The approved change record gives a plausible authorized explanation.")
    model = FakeModel(final(grounded))
    _, _, result = run_case(monkeypatch, "benign_lookalike", model)
    assert result["status"] == "completed"
    assert '"change_id": "CHG-204"' in model.requests[0]["input"]


def test_decision_accepts_detailed_reason_within_limit(monkeypatch) -> None:
    model = FakeModel(final(proposal(reason="Detailed review. " * 40)))
    _, _, result = run_case(monkeypatch, "normal", model)
    assert result["status"] == "completed"
    assert result["api_rounds"] == 1


def test_decision_rejects_overlong_reason_without_extra_model_round(monkeypatch) -> None:
    model = FakeModel(final(proposal(reason="x" * 2001)))
    _, _, result = run_case(monkeypatch, "normal", model)
    assert result["status"] == "model_output_invalid" and result["api_rounds"] == 1
    assert "2001 characters" in result["message"]


def test_decision_rejects_empty_reason_without_retry(monkeypatch) -> None:
    model = FakeModel(final(proposal(reason="")))
    _, _, result = run_case(monkeypatch, "normal", model)
    assert result["status"] == "model_output_invalid"
    assert result["api_rounds"] == 1
    assert len(model.requests) == 1
    assert "reason must not be empty" in result["message"]


def test_invalid_action_does_not_get_text_correction_attempt(monkeypatch) -> None:
    model = FakeModel(final(proposal(action="disable_real_account", reason="")))
    _, _, result = run_case(monkeypatch, "normal", model)
    assert result["status"] == "model_output_invalid"
    assert result["api_rounds"] == 1
    assert len(model.requests) == 1
    assert "not policy-allowed" in result["message"]


def test_decision_accepts_optional_reference_citation_and_keeps_proof(monkeypatch) -> None:
    model = FakeModel(final(proposal(reference_ids=["BASE-REPORT-01"])))
    _, _, result = run_case(monkeypatch, "normal", model)
    assert result["status"] == "completed" and result["api_rounds"] == 1
    assert result["proposal"]["reference_ids"] == ["BASE-REPORT-01"]
    assert result["proposal"]["checked_reference_ids"] == ["BASE-REPORT-01", "POL-RESPONSE-01"]
    assert result["proposal"]["event_ids"] == ["it-0003", "it-0004"]


def test_decision_corrects_unknown_citation_once(monkeypatch) -> None:
    model = FakeModel(final(proposal(reference_ids=["ASSET-UNKNOWN"])),
                      final(proposal(reference_ids=[])))
    _, _, result = run_case(monkeypatch, "unusual", model)
    assert result["status"] == "completed" and result["api_rounds"] == 2
    assert [item["retrying"] for item in result["trace"]
            if item["stage"] == "proposal_rejected"] == [True]


def test_denied_attempt_cannot_support_block_and_wrong_target_is_rejected(monkeypatch) -> None:
    blocked = proposal(action="block_one_destination", target="archive.example.test",
                       event_ids=["it-0003"])
    _, _, result = run_case(monkeypatch, "denied_attempt", FakeModel(final(blocked)))
    assert result["status"] == "model_output_invalid" and result["proposal"] is None
    assert "No completed transfer" in result["message"]

    wrong_target = proposal(action="isolate_workstation", target="workstation-99")
    _, _, result = run_case(monkeypatch, "normal", FakeModel(final(wrong_target)))
    assert result["status"] == "model_output_invalid" and result["proposal"] is None
    assert "outside the synthetic policy scope" in result["message"]


def test_decision_rejects_unknown_citation_and_stale_report(monkeypatch) -> None:
    unknown = proposal(reference_ids=["POL-RESPONSE-01", "ASSET-UNKNOWN"])
    model = FakeModel(final(unknown), final(unknown))
    _, _, result = run_case(monkeypatch, "normal", model)
    assert result["status"] == "model_output_invalid" and result["proposal"] is None
    assert result["api_rounds"] == 2 and len(model.requests) == 2

    sandbox = ITEnvironment()
    sandbox.run("scenario normal")
    monkeypatch.setattr(server, "environment", sandbox)
    report = monitor_report(sandbox)
    sandbox.run("whoami")
    model = FakeModel()

    async def check():
        async with Client(server.mcp) as client:
            return await DecisionRunner(model, client, settings()).run(
                report=report, evidence_digest=snapshot_digest(sandbox.snapshot()))

    result = asyncio.run(check())
    assert result["status"] == "stale_evidence" and not model.requests


def test_missing_policy_prevents_model_request(monkeypatch, tmp_path) -> None:
    sandbox = ITEnvironment()
    sandbox.run("scenario normal")
    report = monitor_report(sandbox)
    monkeypatch.setattr(server, "environment", sandbox)
    monkeypatch.setattr(server, "references", ReferenceStore(tmp_path / "missing.json"))
    model = FakeModel()

    async def check():
        async with Client(server.mcp) as client:
            return await DecisionRunner(model, client, settings()).run(
                report=report, evidence_digest=snapshot_digest(sandbox.snapshot()))

    result = asyncio.run(check())
    assert result["status"] == "insufficient_evidence"
    assert not model.requests
