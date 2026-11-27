"""The model's attack knowledge (section T, T3): a read-only tool, tags as evidence, and hypotheses.

The Investigation agent reads what the reviewed rules tagged the flagged activity as consistent with, and
every vetted technique it may name; it names up to four, each on its events. One no rule tagged is a
hypothesis. Nothing it names changes a tier, a check or a grant, and no technique text carries a label.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from fakes import FakeModel, final_report, settings
from product import decision_history, investigation, skills, techniques
from product.investigation import InvestigationRunner, _validate_report
from product.technique_tool import register_tools
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture
from webapp import deps

REPO = Path(__file__).resolve().parents[2]


class Tools:
    def __init__(self):
        self.tools = {}

    def tool(self, **_):
        def add(function):
            self.tools[function.__name__] = function
            return function
        return add


def test_the_tool_answers_from_the_vetted_subset_only():
    server = Tools()
    register_tools(server)
    found = server.tools["get_technique"]("T1110.001")
    assert found["status"] == "ok" and found["technique"]["name"] == "Password Guessing"
    assert {"D3-MFA", "D3-AL"} <= {item["id"] for item in found["technique"]["countermeasures"]}
    assert "never proof of intent" in found["limitations"][0]
    assert server.tools["get_technique"]("D3-OTF")["technique"]["tactic"] == "Isolate"
    assert server.tools["get_technique"]("T9999")["status"] == "not_found"


def test_a_reports_techniques_are_vetted_and_rest_on_retrieved_events():
    base = json.loads(final_report(event_ids=["sgn-000001"], reference_ids=["BASE-SIGNIN"]).output_text)
    good = {**base, "techniques": [{"id": "T1078", "event_ids": ["sgn-000001"], "why": "the sign-in worked"}]}
    assert _validate_report(json.dumps(good), {"sgn-000001"}, {"BASE-SIGNIN"})["techniques"][0]["id"] == "T1078"
    assert _validate_report(json.dumps(base), {"sgn-000001"}, {"BASE-SIGNIN"})["techniques"] == []
    for bad, error in ((["T9999"], investigation.ReportCitationError), (["T1078", "sgn-9"], investigation.ReportCitationError),
                       ([], ValueError)):
        item = {"id": bad[0] if bad else "T1078", "event_ids": ["sgn-000001", *bad[1:]] if bad else [], "why": "x"}
        with pytest.raises(error):
            _validate_report(json.dumps({**base, "techniques": [item]}), {"sgn-000001"}, {"BASE-SIGNIN"})
    with pytest.raises(ValueError):
        _validate_report(json.dumps({**base, "techniques": [good["techniques"][0]] * 5}), {"sgn-000001"}, {"BASE-SIGNIN"})


def test_the_investigation_reads_the_tags_names_a_hypothesis_and_the_record_keeps_it(s, monkeypatch):
    models = []

    async def run(client, run_id, minutes, progress):
        events = client.evidence.data["events"]
        cited = [events[-1]["event_id"]]
        named = [{"id": "T1110", "event_ids": cited, "why": "repeated wrong passwords"},
                 {"id": "T1110.003", "event_ids": cited, "why": "one client, more than one account"}]
        model = FakeModel(final_report(event_ids=cited, reference_ids=["BASE-SIGNIN"], risk_level="needs_review",
                                       response_review=True, techniques=named))
        models.append(model)
        return await InvestigationRunner(model, client, investigation.capped(replace(settings(), max_api_rounds=8)),
                                         progress).run(run_id=run_id, minutes=minutes)
    monkeypatch.setattr(deps, "run_live_investigation", run)
    s.system.failures(ATTACKER, 3, user="dana")
    s.system.failures(ATTACKER, 3, user="erin")
    overview = analyze(s)
    (model,) = models
    request = model.requests[0]
    sent = json.loads(request["input"])
    assert skills.text("report-techniques") in request["instructions"]
    assert [item["id"] for item in sent["techniques"]["seen"]] == ["T1110"]
    seen = sent["techniques"]["seen"][0]
    assert seen["from"] == ["S1"] and seen["countermeasures"] and "never proof" in sent["techniques"]["note"]
    assert {"id": "T1078", "name": "Valid Accounts"} in sent["vetted_techniques"]
    report = overview["analysis"]["investigation"]["report"]
    assert [(item["id"], item["tagged"]) for item in report["techniques"]] == [("T1110", True), ("T1110.003", False)]
    assert report["techniques_seen"] == ["T1110"]
    record = s.app.state.store.decision(overview["response"]["proposal"]["proposal_id"])
    assert record["techniques"] == ["T1110"] and record["hypotheses"] == ["T1110.003"]
    assert "hypotheses" in decision_history.EXPORTED


def test_with_no_rule_matched_no_technique_reaches_the_model(s):
    """Tags come only from rules matched on evidence: a capture whose events no rule flags gives none."""
    routine = {"event_id": "sgn-000001", "event_type": "login", "outcome": "allowed", "source_asset": "web",
               "timestamp": "2026-11-24T00:00:00Z", "detail": {"user": "alice", "address": "198.51.100.20"}}
    assert s.env.connector.techniques_seen([routine], None) == []
    assert techniques.view([]) == []


def test_no_technique_text_a_model_reads_carries_a_label_or_an_answer():
    for name in ("attack.json", "d3fend.json", "selection.json"):
        text = (REPO / "reference" / "attack" / name).read_text(encoding="utf-8")
        assert not decision_history.LABEL_WORDS.search(text), name
    view = json.dumps([*techniques.view([{"id": key} for key in techniques.knowledge().attack]), techniques.catalog()])
    assert not decision_history.LABEL_WORDS.search(view)
    # The answer keys' rows and variants are tests' own words: none is a vetted name a model reads.
    for answers in (REPO / "tests").glob("*_evaluation/*.json"):
        keys = json.loads(answers.read_text(encoding="utf-8"))
        rows = keys.get("rows", keys) if type(keys) is dict else {}
        assert not any(type(row) is str and row in view for row in rows)
