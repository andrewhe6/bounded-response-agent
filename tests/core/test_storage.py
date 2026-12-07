"""The reviewed reference source and the runtime journal stay separate."""

from __future__ import annotations

import json

import pytest

from integrations.warehouse.reference import REFERENCE_PATH, WarehouseReferenceStore as ReferenceStore
from product.runtime_store import RuntimeJournal


def test_reference_lookup_and_unknown_id() -> None:
    store = ReferenceStore()
    catalog = store.catalog()
    assert catalog["status"] == "ok"
    assert REFERENCE_PATH.name == "warehouse_reference.json"
    assert store.lookup("baselines", "BASE-WH-ORDERS")["record"]["expected_orders_per_step"] == 2
    assert store.lookup("baselines", "BASE-UNKNOWN")["status"] == "not_found"
    assert store.lookup("baselines", "../unusual")["status"] == "not_found"
    assert store.lookup("dependencies", "DEP-WH-ORDER-INTAKE")["status"] == "invalid_request"


def test_missing_and_malformed_reference_fails_closed(tmp_path) -> None:
    missing = ReferenceStore(tmp_path / "missing.json")
    assert missing.catalog()["status"] == "unavailable"
    assert missing.lookup("assets", "ASSET-WH-WS")["status"] == "unavailable"
    malformed = tmp_path / "bad.json"
    malformed.write_text('{"schema_version":1}', encoding="utf-8")
    assert ReferenceStore(malformed).catalog()["status"] == "unavailable"
    duplicate = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    duplicate["assets"].append(duplicate["assets"][0])
    malformed.write_text(json.dumps(duplicate), encoding="utf-8")
    assert ReferenceStore(malformed).lookup("assets", "ASSET-WH-WS")["status"] == "unavailable"


WAREHOUSE_REFERENCE = REFERENCE_PATH


def test_warehouse_reference_models_the_mission_and_its_backup() -> None:
    store = ReferenceStore(WAREHOUSE_REFERENCE)
    catalog = store.catalog()
    assert catalog["status"] == "ok", catalog
    assert catalog["ids"]["mission_dependencies"] == ["DEP-WH-ORDER-INTAKE", "DEP-WH-ARCHIVE-RECON", "DEP-WH-REPORTING", "DEP-WH-LABEL-SYNC"]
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


@pytest.mark.parametrize("change", ["unknown_kind", "duplicate_name", "missing_required_kind", "unknown_asset",
                                    "backup_not_backup", "criticality", "no_dependency", "unknown_field",
                                    "unknown_collection", "duplicate_id", "empty_collection"])
def test_invalid_mission_model_fails_closed(tmp_path, change) -> None:
    data = json.loads(WAREHOUSE_REFERENCE.read_text(encoding="utf-8"))
    dependency = data["mission_dependencies"][0]
    if change == "unknown_kind": data["assets"][3]["kind"] = "firewall"
    elif change == "duplicate_name": data["assets"][4]["name"] = data["assets"][3]["name"]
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


@pytest.mark.parametrize("change", ["process_field", "process_approval", "process_duplicate", "flow_field",
                                    "flow_duplicate", "reads_rows", "reads_no_readers", "autonomy_outside_approval",
                                    "autonomy_in_flight", "autonomy_date", "autonomy_extra", "two_users"])
def test_invalid_baseline_lists_and_autonomy_fail_closed(tmp_path, change) -> None:
    # Reference 0.6.0: the baseline's approved processes, flows and reads, and the policy's autonomy.
    data = json.loads(WAREHOUSE_REFERENCE.read_text(encoding="utf-8"))
    baseline, policy = data["baselines"][0], data["response_policies"][0]
    if change == "process_field": baseline["processes"][0]["pid"] = "1"
    elif change == "process_approval": baseline["processes"][0]["approval"] = "trusted"
    elif change == "process_duplicate": baseline["processes"].append(dict(baseline["processes"][0]))
    elif change == "flow_field": del baseline["approved_flows"][0]["destination"]
    elif change == "flow_duplicate": baseline["approved_flows"].append(dict(baseline["approved_flows"][0]))
    elif change == "reads_rows": baseline["inventory_reads"]["max_rows"] = 0
    elif change == "reads_no_readers": baseline["inventory_reads"]["readers"] = []
    elif change == "autonomy_outside_approval": policy["autonomy"]["eligible_actions"] = ["continue_monitoring"]
    elif change == "autonomy_in_flight": policy["autonomy"]["max_in_flight"] = 2
    elif change == "autonomy_date": policy["autonomy"]["review_due"] = "2027-02-30"
    elif change == "autonomy_extra": policy["autonomy"]["kill_switch"] = False
    else: data["assets"][1]["kind"] = "user"
    path = tmp_path / "reference.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert ReferenceStore(path).catalog()["status"] == "unavailable"


def test_the_baseline_and_autonomy_are_reviewed_data() -> None:
    store = ReferenceStore(WAREHOUSE_REFERENCE)
    baseline = store.lookup("baselines", "BASE-WH-ORDERS")["record"]
    approved = {(row["host"], row["process"]) for row in baseline["processes"] if row["approval"] == "approved"}
    assert ("workstation-07", "inventory-reconciler") in approved
    assert ("workstation-07", "warehouse-helper") not in approved
    assert {"host": "workstation-07", "process": "inventory-reconciler",
            "destination": "archive.example.test"} in baseline["approved_flows"]
    assert not any(flow["destination"] == "drop.example.test" for flow in baseline["approved_flows"])
    autonomy = store.lookup("response_policies", "POL-WH-RESPONSE")["record"]["autonomy"]
    assert autonomy["eligible_actions"] == ["restrict_network_flow", "rate_limit_flow"] and autonomy["max_in_flight"] == 1


def test_reference_holds_no_scenario_answers() -> None:
    text = REFERENCE_PATH.read_text(encoding="utf-8").lower()
    assert "scenario" not in text and "expected_outcome" not in text


def test_journal_appends_separate_jsonl_and_rejects_bad_records(tmp_path) -> None:
    journal = RuntimeJournal(tmp_path / "runtime")
    report = {"report_id": "RPT-0001", "created_at": "2026-01-15T14:04:00+00:00",
              "run_id": "run-0002", "window_minutes": 5,
              "window_start": "2026-01-15T14:00:00+00:00", "window_end": "2026-01-15T14:05:00+00:00",
              "reference_sha256": "a" * 64, "model": "synthetic-test-model",
              "assessment": "One routine synthetic sign-in event", "risk_level": "routine",
              "confidence": "low", "response_review": False, "reference_ids": ["BASE-REPORT-01"],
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
    from product.runtime_store import MAX_DETAILS_CHARS, RuntimeJournal
    journal = RuntimeJournal(tmp_path)
    entry = {"audit_id": "AUD-1", "created_at": "t", "event_type": "e", "subject_id": "s"}
    journal.append("audit", {**entry, "details": "d" * MAX_DETAILS_CHARS})
    for field, size in (("details", MAX_DETAILS_CHARS + 1), ("subject_id", 501)):
        with pytest.raises(ValueError):
            journal.append("audit", {**entry, "details": "d", field: "x" * size})


def test_the_core_checks_the_envelope_and_the_records_it_reads(tmp_path):
    # O3c: another system's reference passes the core's checks; the warehouse's own checks refuse it.
    from product.reference_store import ReferenceStore as CoreReferenceStore
    document = {"schema_version": 1, "dataset_id": "kiosk", "version": "1.0.0", "synthetic": True,
                "reviewed_on": "2026-11-18", "organization": "Kiosk (synthetic)",
                "assets": [{"id": "ASSET-K-TILL", "kind": "till", "label": "Till 1"}],
                "baselines": [{"id": "BASE-K", "approved_users": ["clerk"]}],
                "behavior_guides": [{"id": "BEH-K-LOGIN", "note": "a login outside opening hours"}],
                "response_policies": [{"id": "POL-K", "title": "Kiosk policy", "allowed_actions": ["pause_feed"],
                                       "approval_required_for": ["pause_feed"], "constraints": [], "limitations": []}],
                "mission_dependencies": [{"id": "DEP-K-SALES", "function": "sales", "criticality": "business",
                                          "depends_on": ["ASSET-K-TILL"]}]}
    path = tmp_path / "kiosk.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    assert CoreReferenceStore(path).catalog()["status"] == "ok"
    assert ReferenceStore(path).catalog()["status"] == "unavailable"
    for change in ({"response_policies": [{**document["response_policies"][0], "approval_required_for": ["other"]}]},
                   {"mission_dependencies": [{**document["mission_dependencies"][0], "depends_on": ["ASSET-K-NONE"]}]},
                   {"baselines": [{"id": "BASE-K", "detection_rules": []}]},
                   {"assets": [{"id": "BAD-ID"}]}):
        path.write_text(json.dumps({**document, **change}), encoding="utf-8")
        assert CoreReferenceStore(path).catalog()["status"] == "unavailable", change
