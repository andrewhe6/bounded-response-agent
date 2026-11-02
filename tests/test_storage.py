"""The reference source, scenario scripts, and runtime journal stay separate."""

from __future__ import annotations

import json

import pytest

from environment import ITEnvironment
from reference_store import REFERENCE_PATH, ReferenceStore
from runtime_store import RuntimeJournal
from scenario_store import load_scenario


def test_reference_lookup_and_unknown_id() -> None:
    store = ReferenceStore()
    catalog = store.catalog()
    assert catalog["status"] == "ok"
    assert catalog["version"] == "1.0.0"
    assert store.lookup("baselines", "BASE-REPORT-01")["record"]["usual_report_count"] == 1
    assert store.lookup("baselines", "BASE-UNKNOWN")["status"] == "not_found"
    assert store.lookup("baselines", "../unusual")["status"] == "not_found"


def test_missing_and_malformed_reference_fails_closed(tmp_path) -> None:
    missing = ReferenceStore(tmp_path / "missing.json")
    assert missing.catalog()["status"] == "unavailable"
    environment = ITEnvironment(missing)
    context = environment.context()
    assert context["status"] == "unavailable"
    assert "known_workflow" not in context
    malformed = tmp_path / "bad.json"
    malformed.write_text('{"schema_version":1}', encoding="utf-8")
    assert ReferenceStore(malformed).catalog()["status"] == "unavailable"
    duplicate = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    duplicate["assets"].append(duplicate["assets"][0])
    malformed.write_text(json.dumps(duplicate), encoding="utf-8")
    assert ReferenceStore(malformed).lookup("assets", "ASSET-USER-01")["status"] == "unavailable"


def test_scenario_scripts_are_bounded_and_not_reference_answers(tmp_path) -> None:
    assert load_scenario("normal")[-1]["command"] == "sync partner"
    assert load_scenario("incomplete")[-1]["omit_process"] is True
    assert load_scenario("incomplete")[-1]["delay_seconds"] == 300
    assert "scenario" not in REFERENCE_PATH.read_text(encoding="utf-8").lower()
    assert "expected" not in REFERENCE_PATH.read_text(encoding="utf-8").lower()
    (tmp_path / "unusual.json").write_text(json.dumps({
        "schema_version": 2, "steps": [{"command": "del C:\\", "delay_seconds": 0,
                                         "omit_process": False}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="Scenario script"):
        load_scenario("unusual", tmp_path)
    (tmp_path / "unusual.json").write_text(json.dumps({
        "schema_version": 2, "steps": [{"command": "whoami", "delay_seconds": 601,
                                         "omit_process": False}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="Scenario script"):
        load_scenario("unusual", tmp_path)


def test_journal_appends_separate_jsonl_and_rejects_bad_records(tmp_path) -> None:
    journal = RuntimeJournal(tmp_path / "runtime")
    report = {"report_id": "RPT-0001", "created_at": "2026-01-15T14:04:00+00:00",
              "run_id": "run-0002", "window_minutes": 5,
              "window_start": "2026-01-15T14:00:00+00:00", "window_end": "2026-01-15T14:05:00+00:00",
              "reference_sha256": "a" * 64, "model": "synthetic-test-model",
              "assessment": "One routine synthetic sign-in event", "risk_level": "routine",
              "confidence": "low", "decision_review": False, "reference_ids": ["BASE-REPORT-01"],
              "event_ids": ["it-0001"], "observations": ["One synthetic sign-in event"],
              "hypotheses": [], "missing_evidence": [], "limitations": ["Intent unknown"],
              "reference_version": "1.0.0"}
    journal.append("reports", report)
    journal.append("reports", {**report, "report_id": "RPT-0002"})
    lines = (tmp_path / "runtime" / "reports.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["report_id"] for line in lines] == ["RPT-0001", "RPT-0002"]
    journal.append("audit", {"audit_id": "AUD-0001", "created_at": "2026-01-15T14:04:00+00:00",
                             "event_type": "report_created", "subject_id": "RPT-0001", "details": "Synthetic record"})
    assert (tmp_path / "runtime" / "audit.jsonl").is_file()
    with pytest.raises(ValueError):
        journal.append("reports", {**report, "extra": "not allowed"})
    assert REFERENCE_PATH.is_file()
