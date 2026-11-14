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


WAREHOUSE_REFERENCE = REFERENCE_PATH.with_name("warehouse_reference.json")


def test_reporting_reference_is_unchanged_by_the_optional_collection() -> None:
    # C4b: mission_dependencies is optional, so the reporting reference stays valid as it is.
    store = ReferenceStore()
    assert set(store.catalog()["ids"]) == {"assets", "baselines", "behavior_guides", "response_policies"}
    assert store.lookup("mission_dependencies", "DEP-WH-ORDER-INTAKE")["status"] == "not_found"
    assert store.lookup("dependencies", "DEP-WH-ORDER-INTAKE")["status"] == "invalid_request"


def test_warehouse_reference_models_the_mission_and_its_backup() -> None:
    store = ReferenceStore(WAREHOUSE_REFERENCE)
    catalog = store.catalog()
    assert catalog["status"] == "ok", catalog
    assert catalog["ids"]["mission_dependencies"] == ["DEP-WH-ORDER-INTAKE", "DEP-WH-ARCHIVE-RECON"]
    assets = {store.lookup("assets", asset_id)["record"]["name"]: store.lookup("assets", asset_id)["record"]["kind"]
              for asset_id in catalog["ids"]["assets"]}
    assert assets["svc-warehouse-helper"] == "service_account"
    assert assets["archive.example.test"] == "external_destination"
    assert assets["backup-station-01"] == "backup_system"
    intake = store.lookup("mission_dependencies", "DEP-WH-ORDER-INTAKE")["record"]
    assert intake["function"] == "order-intake" and intake["criticality"] == "mission"
    assert intake["backup"] == "ASSET-WH-BACKUP" and "ASSET-WH-WS" in intake["depends_on"]
    archive = store.lookup("mission_dependencies", "DEP-WH-ARCHIVE-RECON")["record"]
    assert archive["criticality"] == "business" and "backup" not in archive
    assert "ASSET-WH-ARCHIVE" in archive["depends_on"]


@pytest.mark.parametrize("change", ["unknown_kind", "duplicate_kind", "missing_required_kind", "unknown_asset",
                                    "backup_not_backup", "criticality", "no_dependency", "unknown_field",
                                    "unknown_collection", "duplicate_id", "empty_collection"])
def test_invalid_mission_model_fails_closed(tmp_path, change) -> None:
    data = json.loads(WAREHOUSE_REFERENCE.read_text(encoding="utf-8"))
    dependency = data["mission_dependencies"][0]
    if change == "unknown_kind": data["assets"][3]["kind"] = "firewall"
    elif change == "duplicate_kind": data["assets"][4]["kind"] = "service_account"
    elif change == "missing_required_kind": data["assets"][0]["kind"] = "backup_system"
    elif change == "unknown_asset": dependency["depends_on"] = ["ASSET-WH-MISSING"]
    elif change == "backup_not_backup": dependency["backup"] = "ASSET-WH-WS"
    elif change == "criticality": dependency["criticality"] = "critical"
    elif change == "no_dependency": dependency["depends_on"] = []
    elif change == "unknown_field": dependency["owner"] = "operations"
    elif change == "unknown_collection": data["runbooks"] = []
    elif change == "duplicate_id": data["mission_dependencies"][1]["id"] = dependency["id"]
    else: data["mission_dependencies"] = []
    path = tmp_path / "reference.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert ReferenceStore(path).catalog()["status"] == "unavailable"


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


def test_audit_details_may_reach_their_own_limit(tmp_path):
    from runtime_store import MAX_DETAILS_CHARS, RuntimeJournal
    journal = RuntimeJournal(tmp_path)
    entry = {"audit_id": "AUD-1", "created_at": "t", "event_type": "e", "subject_id": "s"}
    journal.append("audit", {**entry, "details": "d" * MAX_DETAILS_CHARS})
    for field, size in (("details", MAX_DETAILS_CHARS + 1), ("subject_id", 501)):
        with pytest.raises(ValueError):
            journal.append("audit", {**entry, "details": "d", field: "x" * size})
