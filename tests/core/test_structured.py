"""Structured fields (SKILL-2, SKILL-3; D66): what the agents write is checked field by field, and trusted code
writes the old text fields from it, so every reader and every older record keeps working."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from fakes import FakeModel, final_report, settings
from product import investigation, response
from product.investigation import ReportCitationError, ReportRuleError, _validate_report
from product.runtime_store import RuntimeJournal
from signin_dashboard import ATTACKER, analyze, s  # noqa: F401 - s is a fixture
from webapp import deps

EVENTS = {"evt-1", "evt-2", "evt-3"}
BASE = {"assessment": "Three denied sign-ins for one account.", "risk_level": "needs_review", "confidence": "medium",
        "missing_evidence": [], "event_ids": ["evt-1", "evt-2"], "reference_ids": ["BASE-1"], "anomaly_ids": [],
        "response_review": True, "techniques": []}
FACTS = [{"text": "Three sign-ins for one account were denied.", "event_ids": ["evt-1", "evt-2", "evt-3"]}]
EXPLANATIONS = [{"kind": "routine", "text": "Its owner mistyped a new password.", "event_ids": ["evt-1"]},
                {"kind": "concerning", "text": "Someone guessed at the password.", "event_ids": []}]


def report(**changes):
    return json.dumps({**BASE, "facts": FACTS, "explanations": EXPLANATIONS, **changes})


# ----- SKILL-2: the report -----

def test_a_report_writes_its_old_fields_from_its_facts_and_explanations():
    checked = _validate_report(report(), EVENTS, {"BASE-1"})
    assert checked["facts"] == FACTS and checked["explanations"] == EXPLANATIONS
    assert checked["observations"] == ["Three sign-ins for one account were denied. (evt-1, evt-2, evt-3)"]
    assert checked["hypotheses"] == ["Routine: Its owner mistyped a new password.",
                                     "Concerning: Someone guessed at the password."]
    ids = [f"evt-{index:020d}" for index in range(4)]  # past 300 characters with its events, the text alone
    long = [{"text": "x" * 240, "event_ids": ids}]
    assert _validate_report(report(facts=long), EVENTS | set(ids), {"BASE-1"})["observations"] == ["x" * 240]


def test_a_reply_in_the_old_shape_is_refused():
    old = {**BASE, "observations": ["Three denied sign-ins"], "hypotheses": ["A guess"]}
    with pytest.raises(ValueError, match="missing or unknown fields"):
        _validate_report(json.dumps(old), EVENTS, {"BASE-1"})


@pytest.mark.parametrize("facts, explanations, error", [
    ([{"text": "A sign-in.", "event_ids": ["evt-9"]}], EXPLANATIONS, ReportCitationError),
    (FACTS, [{"kind": "routine", "text": "Its owner.", "event_ids": ["evt-9"]}, EXPLANATIONS[1]], ReportCitationError),
    ([], EXPLANATIONS, ReportRuleError),
    (FACTS, EXPLANATIONS[:1], ReportRuleError),
    (FACTS, [EXPLANATIONS[1]], ReportRuleError),
    ([{"text": "A sign-in.", "event_ids": []}], EXPLANATIONS, ValueError),
    ([{"text": "A sign-in.", "event_ids": ["evt-1"]}] * 2, EXPLANATIONS, ValueError),
    (FACTS, [{"kind": "likely", "text": "A guess.", "event_ids": []}, *EXPLANATIONS], ValueError),
    ([{"text": "", "event_ids": ["evt-1"]}], EXPLANATIONS, ValueError),
])
def test_each_fact_and_explanation_is_checked(facts, explanations, error):
    with pytest.raises(error):
        _validate_report(report(facts=facts, explanations=explanations), EVENTS, {"BASE-1"})


def test_insufficient_evidence_may_state_no_fact_and_weigh_no_explanation():
    checked = _validate_report(report(risk_level="insufficient_evidence", facts=[], explanations=[]), EVENTS,
                               {"BASE-1"})
    assert checked["observations"] == [] and checked["hypotheses"] == []


def test_a_missing_explanation_is_corrected_once_like_a_citation(s, monkeypatch):
    """SKILL-2: a report that weighs no concerning explanation gets the one correction round a citation gets, and
    the corrected report goes on to the Response agent."""
    models = []

    async def run(client, run_id, minutes, progress):
        cited = [client.evidence.data["events"][-1]["event_id"]]
        one_kind = [{**EXPLANATIONS[0], "event_ids": cited}]
        replies = [final_report(event_ids=cited, reference_ids=["BASE-SIGNIN"], risk_level="needs_review",
                                response_review=True, **({"explanations": one_kind} if first else {}))
                   for first in (True, False)]
        model = FakeModel(*replies)
        models.append(model)
        return await investigation.InvestigationRunner(model, client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(run_id=run_id, minutes=minutes)
    monkeypatch.setattr(deps, "run_live_investigation", run)
    s.system.failures(ATTACKER, 6)
    overview = analyze(s)
    (model,) = models
    first, second = model.requests
    assert "routine and one concerning" in second["input"] and "weigh a routine and a concerning" in second["input"]
    assert s.calls == ["response"]
    shown = overview["analysis"]["investigation"]["report"]
    assert [item["kind"] for item in shown["explanations"]] == ["routine", "concerning"]
    assert shown["facts"] and shown["observations"] and shown["hypotheses"][0].startswith("Routine: ")


def test_the_journal_keeps_a_reports_facts_and_explanations(tmp_path):
    checked = _validate_report(report(), EVENTS, {"BASE-1"})
    record = {**checked, "report_id": "RPT-0001", "created_at": "2026-11-26T00:00:00+00:00", "run_id": "run-1",
              "window_minutes": 5, "window_start": "a", "window_end": "b", "reference_version": "1",
              "reference_sha256": "c", "model": "m", "limitations": []}
    journal = RuntimeJournal(tmp_path)
    journal.append("reports", record)
    with pytest.raises(ValueError):
        journal.append("reports", {**record, "report_id": "RPT-0002", "facts": "not a list"})


def test_the_response_agent_reads_the_facts_without_their_copies():
    checked = _validate_report(report(), EVENTS, {"BASE-1"})
    view = response.report_view(checked)
    assert "facts" in view and "explanations" in view and "observations" not in view and "hypotheses" not in view
    older = {key: value for key, value in checked.items() if key not in {"facts", "explanations"}}
    assert response.report_view(older) == older  # an older report reads as it always did
