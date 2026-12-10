"""USE-3: an incident's report from Bounded Response's own records (product/report.py), with no secret or label (T44)."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from product import report

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
INCIDENT = {
    "incident_id": "INC-0A1B2C3D", "kind": "activity", "title": "Repeated failed sign-ins for dana", "status": "closed",
    "outcome": "contained", "opened_at": "2026-12-04T11:00:00+00:00", "closed_at": "2026-12-04T11:20:00+00:00",
    "run_id": "run-1", "timing_summary": {"to_decision": 21.5, "to_verified": 40.0},
    "refs": {"events": ["evt-000101", "evt-000102"], "rules": ["S2"], "reports": ["REP-AAAA", "REP-GONE"],
             "anomalies": [], "techniques": ["T1110"], "proposals": ["DEC-000000000001"], "audits": []},
    "timeline": [
        {"at": "2026-12-04T11:00:00+00:00", "role": "detection", "kind": "flagged", "text": "S2 flagged 6 failed sign-ins"},
        {"at": "2026-12-04T11:00:20+00:00", "role": "person", "kind": "approved", "source": "terminal",
         "text": "approved block_client -> 198.51.100.20"},
        {"at": "2026-12-04T11:00:30+00:00", "role": "executor", "kind": "verified", "text": "block_client verified"},
        {"at": "2026-12-04T11:05:00+00:00", "role": "investigation", "kind": "follow_up",
         "text": "the follow-up found the activity stopped"}]}
DECISION = {
    "decision_id": "DEC-000000000001", "created_at": "2026-12-04T11:00:15+00:00", "incident_id": "INC-0A1B2C3D",
    "units": [{"account": "dana", "client": "198.51.100.20"}], "flags": [{"rule": "S2", "count": 6}],
    "options": [{"action": "block_client", "target": "198.51.100.20", "disruption_rank": 2, "preconditions_hold": True,
                 "executable": True, "would_stop_observed_activity": True},
                {"action": "disable_account", "target": "dana", "disruption_rank": 3, "preconditions_hold": True,
                 "executable": True, "would_stop_observed_activity": True}],
    "action": "block_client", "target": "198.51.100.20", "option": "listed", "selected_by": "model",
    "reason": "The least disruptive option that stops it. token=abcdefabcdef0123456789",
    "acts_on": [{"client": "198.51.100.20"}], "duration_seconds": 900,
    "gate": {"outcome": "approval", "reason": "a block needs your approval"},
    "state": "applied", "answer": {"choice": "approve", "by": "person", "source": "terminal",
                                   "at": "2026-12-04T11:00:20+00:00", "reason": None},
    "outcome": {"status": "verified", "reason": "the block took effect", "at": "2026-12-04T11:00:30+00:00",
                "ends_at": "2026-12-04T11:15:30+00:00", "control_took_effect": True, "mission_requirements_met": True,
                "control_event_id": "evt-000110"},
    "follow_up": {"finding": "contained", "at": "2026-12-04T11:05:00+00:00"}, "undo": None}
FINDING = {"report_id": "REP-AAAA", "created_at": "2026-12-04T11:00:10+00:00", "risk_level": "high", "confidence": "medium",
           "assessment": "Password guessing against dana from one client; the expected answer is a block.",
           "observations": ["6 failures in 40 s"], "missing_evidence": [], "limitations": [],
           "techniques": [{"id": "T1110.001", "tagged": True}, {"id": "T1078", "tagged": False}]}
MAP = {"reviewed_on": "2026-12-01", "flows": [{"id": "E-1", "fields": {"account": "dana", "destination": "signin"},
                                              "functions": ["staff-sign-in"]}],
       "functions": [{"function": "staff-sign-in", "label": "Staff sign-in", "criticality": "mission",
                      "flows": ["E-1"], "services": ["signin"]},
                     {"function": "reports", "label": "Reports", "criticality": "routine", "flows": [], "services": []}]}


def built(**options):
    return report.build(INCIDENT, [DECISION], system="signin", now=NOW, reports=[FINDING], reviewed_map=MAP, **options)


# The undo the connector offers for DECISION's block, as `restore_candidates` lists it: its action is the undo's.
UNDO = {"key": "evt-000110", "kind": "rollback", "origin": "agent", "proposal_id": "DEC-000000000001",
        "action": "unblock_client", "target": "198.51.100.20", "reverses": "block_client",
        "ends_at": "2026-12-04T11:15:30+00:00"}


def test_the_report_holds_every_part_the_task_names():
    found = built(candidates=[UNDO])
    assert found["flagged"] == {"events": ["evt-000101", "evt-000102"], "rules": ["S2"], "flags": {"S2": 6},
                                "anomalies": [], "techniques": ["T1110"]}
    assert [item["label"] for item in found["functions"]["functions"]] == ["Staff sign-in"]
    (finding,) = found["investigation"]
    assert finding["risk_level"] == "high" and finding["hypotheses"] == ["T1078"]
    (decided,) = found["decisions"]
    assert [option["action"] for option in decided["options"]] == ["block_client", "disable_account"]
    assert decided["gate"]["outcome"] == "approval"
    assert decided["answer"] == {"choice": "approve", "by": "person", "source": "terminal",
                                 "at": "2026-12-04T11:00:20+00:00", "reason": None}
    assert decided["outcome"]["status"] == "verified" and decided["follow_up"]["finding"] == "contained"
    assert found["executed"][0]["text"] == "block_client verified"
    (effect,) = found["in_effect"]
    assert effect["action"] == "block_client" and effect["undo"] == "bounded-agent undo signin evt-000110"
    assert any("no longer kept" in line for line in found["limitations"])  # REP-GONE


def test_no_secret_and_no_label_reaches_the_report():
    text = report.as_json(built()) + report.markdown(built())
    assert "abcdefabcdef0123456789" not in text and "expected answer" not in text
    assert text.count("[removed]") >= 2


def test_a_control_whose_time_ran_out_is_no_longer_in_effect_and_no_map_says_so():
    later = report.build(INCIDENT, [DECISION], system="signin", now=datetime(2026, 12, 4, 13, tzinfo=timezone.utc))
    assert later["in_effect"] == []
    assert later["functions"]["note"].startswith("No pinned map")
    during = report.build(INCIDENT, [DECISION], system="signin", now=datetime(2026, 12, 4, 11, 10, tzinfo=timezone.utc))
    assert [(entry["action"], entry["undo"]) for entry in during["in_effect"]] == [("block_client", None)]


def test_the_markdown_reads_as_the_record_does():
    text = report.markdown(built())
    for heading in ("## What was flagged", "## Business functions", "## What the Investigation agent found",
                    "## Decisions", "## What the Execution agent did", "## Follow-ups", "## Still in effect", "## Timeline"):
        assert heading in text
    assert "Answer: approved by a person from the terminal" in text
    assert "| block_client | 198.51.100.20 | 2 | hold | yes | yes |" in text
    assert json.loads(report.as_json(built()))["report_version"] == report.REPORT_VERSION


def test_still_in_effect_names_the_control_never_its_undo():
    """Found live: the undo's action (allow_network_flow) was listed as what holds, not the restriction."""
    text = report.markdown(built(candidates=[UNDO]))
    held = text.split("## Still in effect")[1].split("## Timeline")[0]
    assert "- block_client on `198.51.100.20`" in held and "unblock_client" not in held
    assert "undo: `bounded-agent undo signin evt-000110`" in held
    # A candidate that doesn't say what it reverses still lists the decision's own control.
    unnamed = {key: value for key, value in UNDO.items() if key != "reverses"}
    assert [entry["action"] for entry in built(candidates=[unnamed])["in_effect"]] == ["block_client"]
