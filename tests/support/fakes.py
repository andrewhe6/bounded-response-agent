"""Shared test doubles: scripted model replies and test settings. No API calls, no secrets."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from product.investigation import InvestigationSettings


def settings() -> InvestigationSettings:
    """Response and analysis tests: 3 tool calls, 5 model rounds, 800 output tokens."""
    return InvestigationSettings("synthetic-test-model", "https://gateway.example.test/v1",
                           Path("unused.key"), 3, 5, 800)


def investigation_settings() -> InvestigationSettings:
    """Investigation tests: 3 tool calls, 4 model rounds, 800 output tokens."""
    return InvestigationSettings("synthetic-test-model", "https://gateway.example.test/v1",
                           Path("unused.key"), 3, 4, 800)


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


def stated(event_ids: list[str]) -> dict:
    """A report's facts and explanations (SKILL-2), on the events a test cites."""
    cited = list(event_ids[:1])
    return {"facts": [{"text": "Orders were submitted", "event_ids": cited}] if cited else [],
            "explanations": [{"kind": "routine", "text": "Routine order activity", "event_ids": cited},
                             {"kind": "concerning", "text": "An account submitting orders it shouldn't",
                              "event_ids": []}]}


def final_report(**changes) -> SimpleNamespace:
    """A completed Investigation report; tests replace the citations with their capture's IDs, and its facts and
    explanations rest on the first event it cites unless a test gives its own."""
    report = {"assessment": "The observed activity matches the routine baseline.",
              "risk_level": "routine", "confidence": "medium", "missing_evidence": [],
              "event_ids": ["evt-000003", "evt-000004"], "reference_ids": ["BASE-WH-ORDERS"],
              "anomaly_ids": [], "response_review": False}
    report.update(changes)
    for key, value in stated(report["event_ids"] if type(report["event_ids"]) is list else []).items():
        report.setdefault(key, value)
    return SimpleNamespace(id="response-2", status="completed", output=[],
                           output_text=json.dumps(report))


def report_dict(**changes) -> dict:
    return json.loads(final_report(**changes).output_text)


def compared(actions, picked: str) -> list[dict]:
    """Each other option a scripted proposal compares (SKILL-3): what it would stop, and why not."""
    return [{"action": other, "would_stop": "Synthetic", "why_not": f"Synthetic impact of {other}"}
            for other in actions if other != picked]


def proposal(*, action: str = "continue_monitoring", target: str = "", **changes) -> dict:
    """A Response proposal body (SKILL-3's shape); tests set the action, target, other options and citations they
    need."""
    data = {"action": action, "target": target,
            "rationale": {"stops": "Nothing yet: observation goes on.", "stops_event_ids": [], "leaves_open": "",
                          "why_this_option": "Independent review finds continued observation appropriate."},
            "other_options": compared(("continue_monitoring", "block_one_destination", "isolate_workstation"), action),
            "mission_impact": "Order intake remains available.",
            "open_questions": [{"question": "Intent is not established.",
                                "settled_by": "What the account does next."}],
            "preconditions": ["Recheck current evidence before any future control."],
            "event_ids": ["evt-000003", "evt-000004"],
            "reference_ids": ["POL-WH-RESPONSE", "BASE-WH-ORDERS"]}
    data.update(changes)
    return data
