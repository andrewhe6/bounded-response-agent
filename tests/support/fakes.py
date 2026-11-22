"""Shared test doubles: scripted model replies and test settings. No API calls, no secrets."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from product.investigation import InvestigationSettings


def settings() -> InvestigationSettings:
    """Response and analysis tests: 3 tool calls, 5 model rounds, 800 output tokens."""
    return InvestigationSettings("synthetic-test-model", "https://gateway.example.test/v1",
                           Path("unused.key"), "http://127.0.0.1:8000/mcp", 3, 5, 800)


def investigation_settings() -> InvestigationSettings:
    """Investigation tests: 3 tool calls, 4 model rounds, 800 output tokens."""
    return InvestigationSettings("synthetic-test-model", "https://gateway.example.test/v1",
                           Path("unused.key"), "http://127.0.0.1:8000/mcp", 3, 4, 800)


class FakeModel:
    """A Responses API stand-in that returns the scripted replies in order and keeps each request."""

    def __init__(self, *responses) -> None:
        self.queue = list(responses)
        self.requests: list[dict] = []
        self.responses = self

    async def create(self, **request):
        self.requests.append(request)
        return self.queue.pop(0)


def final(data: dict) -> SimpleNamespace:
    """A completed reply whose text is one JSON document."""
    return SimpleNamespace(id="response-final", status="completed", output=[],
                           output_text=json.dumps(data))


def tool_call(name: str, arguments: dict) -> SimpleNamespace:
    """A reply that asks for one tool call (Response tests)."""
    return SimpleNamespace(id="response-tool", status="completed", output=[SimpleNamespace(
        type="function_call", name=name, arguments=json.dumps(arguments), call_id="call-1")],
        output_text="")


def investigation_tool_call(name: str, arguments: dict, call_id: str = "call-1") -> SimpleNamespace:
    """A reply that asks for one tool call (Investigation tests)."""
    return SimpleNamespace(id="response-1", status="completed", output=[SimpleNamespace(
        type="function_call", name=name, arguments=json.dumps(arguments), call_id=call_id)], output_text="")


def final_report(**changes) -> SimpleNamespace:
    """A completed Investigation report; tests replace the citations with their capture's IDs."""
    report = {"assessment": "The observed activity matches the routine baseline.",
              "risk_level": "routine", "confidence": "medium", "observations": ["Orders were submitted"],
              "hypotheses": ["Routine order activity"], "missing_evidence": [],
              "event_ids": ["evt-000003", "evt-000004"], "reference_ids": ["BASE-WH-ORDERS"],
              "anomaly_ids": [], "response_review": False}
    report.update(changes)
    return SimpleNamespace(id="response-2", status="completed", output=[],
                           output_text=json.dumps(report))


def report_dict(**changes) -> dict:
    return json.loads(final_report(**changes).output_text)


def proposal(*, action: str = "continue_monitoring", target: str = "", **changes) -> dict:
    """A Response proposal body; tests set the action, target, alternatives and citations they need."""
    alternatives = [{"action": other, "tradeoff": f"Synthetic impact of {other}"}
                    for other in ("continue_monitoring", "block_one_destination", "isolate_workstation")
                    if other != action]
    data = {"action": action, "target": target,
            "reason": "Independent review finds continued observation appropriate.",
            "alternatives": alternatives, "mission_impact": "Order intake remains available.",
            "uncertainties": ["Intent is not established."],
            "preconditions": ["Recheck current evidence before any future control."],
            "event_ids": ["evt-000003", "evt-000004"],
            "reference_ids": ["POL-WH-RESPONSE", "BASE-WH-ORDERS"]}
    data.update(changes)
    return data
