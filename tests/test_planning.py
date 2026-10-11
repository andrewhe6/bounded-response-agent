"""Synthetic mission, policy, and replay tests without network or enforcement."""

from __future__ import annotations

import json
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import Any

import pytest

from bounded_response.planning import MAX_SOURCE_BYTES, ResponsePlanner, load_scenarios


EXAMPLE_PATH = Path(__file__).resolve().parents[1] / "examples" / "response_scenarios.json"


def _document() -> dict[str, Any]:
    """Use the hand-authored example, never generated or live event data."""

    return json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))


def _planner(tmp_path: Path, document: dict[str, Any]) -> ResponsePlanner:
    path = tmp_path / "synthetic-scenarios.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return ResponsePlanner(path)


def test_external_blocking_preserves_mission_and_requires_approval() -> None:
    result = ResponsePlanner(EXAMPLE_PATH).simulate_response("cooling-egress")
    candidates = {item["action"]: item for item in result["candidates"]}

    assert result["status"] == "ok"
    assert result["recommendation"] == "block_external_destination"
    assert result["human_approval_required"] is True
    assert result["automatic_action_taken"] is False
    block = candidates["block_external_destination"]
    assert block["target_destination_ip"] == "203.0.113.66"
    assert block["predicted_removed_flow_ids"] == ["external-suspect"]
    assert set(block["predicted_remaining_flow_ids"]) == {"engineering-peer", "cooling-telemetry"}
    assert block["predicted_cooling_monitoring_available"] is True
    assert candidates["continue_monitoring"]["effective"] is False
    assert candidates["isolate_workstation"]["effective"] is True
    assert candidates["isolate_workstation"]["mission_safe"] is False
    assert result["evidence"]["event_ids"] == ["evt-002"]


def test_lateral_threat_has_no_safe_effective_candidate() -> None:
    result = ResponsePlanner(EXAMPLE_PATH).simulate_response("cooling-lateral")

    assert result["status"] == "no_safe_action"
    assert result["recommendation"] is None
    assert result["human_approval_required"] is True
    assert not any(item["eligible"] for item in result["candidates"])
    block = next(item for item in result["candidates"] if item["action"] == "block_external_destination")
    assert block["mission_safe"] is True
    assert block["effective"] is False


def test_isolation_is_selected_when_critical_dependency_is_removed(tmp_path: Path) -> None:
    document = _document()
    document["scenarios"][1]["mission"]["depends_on_flow_ids"] = []
    result = _planner(tmp_path, document).simulate_response("cooling-lateral")

    assert result["recommendation"] == "isolate_workstation"
    assert result["human_approval_required"] is True
    isolation = next(row for row in result["candidates"] if row["action"] == "isolate_workstation")
    assert isolation["predicted_remaining_flow_ids"] == []
    assert isolation["predicted_cooling_monitoring_available"] is True


def test_monitoring_is_selected_when_no_active_threat_remains(tmp_path: Path) -> None:
    document = _document()
    document["scenarios"][0]["finding"].update(active_threat=False, threat_flow_ids=[])
    result = _planner(tmp_path, document).simulate_response("cooling-egress")

    assert result["recommendation"] == "continue_monitoring"
    assert result["human_approval_required"] is False
    assert result["candidates"][0]["predicted_removed_flow_ids"] == []


def test_policy_rejection_prevents_otherwise_safe_blocking(tmp_path: Path) -> None:
    document = _document()
    document["policy"]["allowed_actions"] = ["continue_monitoring", "isolate_workstation"]
    planner = _planner(tmp_path, document)
    impact = planner.analyze_mission_impact("cooling-egress", "block_external_destination")

    assert impact["candidate"]["effective"] is True
    assert impact["candidate"]["mission_safe"] is True
    assert impact["candidate"]["policy_eligible"] is False
    assert planner.simulate_response("cooling-egress")["status"] == "no_safe_action"


def test_blocking_is_rejected_if_its_flow_supports_required_monitoring(tmp_path: Path) -> None:
    document = _document()
    document["scenarios"][0]["mission"]["depends_on_flow_ids"] = ["external-suspect"]
    result = _planner(tmp_path, document).simulate_response("cooling-egress")

    assert result["status"] == "no_safe_action"
    assert result["candidates"][1]["mission_safe"] is False


def test_empty_policy_allowlist_returns_no_safe_action(tmp_path: Path) -> None:
    document = _document()
    document["policy"]["allowed_actions"] = []
    result = _planner(tmp_path, document).simulate_response("cooling-egress")

    assert result["status"] == "no_safe_action"
    assert not any(item["policy_eligible"] for item in result["candidates"])


@pytest.mark.parametrize("missing", ["finding", "mission"])
def test_missing_evidence_produces_no_prediction_or_recommendation(tmp_path: Path, missing: str) -> None:
    document = _document()
    document["scenarios"][0][missing] = None
    planner = _planner(tmp_path, document)
    simulation = planner.simulate_response("cooling-egress")
    impact = planner.analyze_mission_impact("cooling-egress", "isolate_workstation")

    assert simulation["status"] == impact["status"] == "insufficient_evidence"
    assert simulation["recommendation"] is None
    assert simulation["candidates"] == []
    assert impact["candidate"] is None
    assert any("unavailable" in value for value in simulation["limitations"])
    assert planner.get_response_policy("cooling-egress")["status"] == "ok"


@pytest.mark.parametrize("field", ["snapshot", "finding", "mission"])
@pytest.mark.parametrize("observed_at", ["2026-09-27T19:55:00Z", "2026-09-27T20:07:00Z"])
def test_stale_or_future_evidence_blocks_planning(tmp_path: Path, field: str, observed_at: str) -> None:
    document = _document()
    scenario = document["scenarios"][0]
    (scenario if field == "snapshot" else scenario[field])["observed_at"] = observed_at
    result = _planner(tmp_path, document).simulate_response("cooling-egress")

    assert result["status"] == "insufficient_evidence"
    assert result["recommendation"] is None
    assert result["candidates"] == []
    assert any("stale" in value or "future-dated" in value for value in result["limitations"])


def test_freshness_boundary_uses_replay_time_not_wall_clock(tmp_path: Path) -> None:
    document = _document()
    document["scenarios"][0]["mission"]["observed_at"] = "2026-09-27T19:56:00Z"
    result = _planner(tmp_path, document).simulate_response("cooling-egress")

    assert result["status"] == "ok"
    assert result["reference_time"] == "2026-09-27T20:06:00Z"
    assert result["historical_replay"] is True
    assert result["simulation_only"] is True


def test_replay_is_repeatable_and_source_and_records_remain_unchanged() -> None:
    before = EXAMPLE_PATH.read_bytes()
    planner = ResponsePlanner(EXAMPLE_PATH)
    first = planner.simulate_response("cooling-egress")
    planner.analyze_mission_impact("cooling-egress", "isolate_workstation")
    first["candidates"][1]["predicted_remaining_flow_ids"].clear()
    second = planner.simulate_response("cooling-egress")

    assert second["candidates"][1]["predicted_remaining_flow_ids"] == ["cooling-telemetry", "engineering-peer"]
    assert second == planner.simulate_response("cooling-egress")
    assert EXAMPLE_PATH.read_bytes() == before
    _, scenarios, _ = load_scenarios(EXAMPLE_PATH)
    with pytest.raises(FrozenInstanceError):
        scenarios[0].asset_id = "changed"


@pytest.mark.parametrize("scenario_id", ["", "x" * 129, "../source.json", "C:/source.json", None, True])
def test_invalid_identifiers_are_rejected_before_source_access(tmp_path: Path, scenario_id: Any) -> None:
    result = ResponsePlanner(tmp_path / "missing.json").simulate_response(scenario_id)

    assert result["status"] == "invalid_argument"
    assert result["recommendation"] is None


def test_unknown_id_unavailable_source_and_invalid_action_are_honest(tmp_path: Path) -> None:
    planner = ResponsePlanner(EXAMPLE_PATH)
    assert planner.simulate_response("unknown-scenario")["status"] == "not_found"
    assert ResponsePlanner(tmp_path / "missing.json").simulate_response("cooling-egress")["status"] == "unavailable"
    result = planner.analyze_mission_impact("cooling-egress", "unsupported_action")
    assert result["status"] == "invalid_argument"
    assert result["candidate"] is None


@pytest.mark.parametrize("bad_source", [
    b"not-json", b"\xff", b'{}', b'{"schema_version":1,"schema_version":1}',
    b" " * (MAX_SOURCE_BYTES + 1),
], ids=["malformed-json", "invalid-utf8", "missing-fields", "duplicate-field", "oversized"])
def test_malformed_sources_fail_closed(tmp_path: Path, bad_source: bytes) -> None:
    path = tmp_path / "invalid.json"
    path.write_bytes(bad_source)
    result = ResponsePlanner(path).simulate_response("cooling-egress")

    assert result["status"] == "insufficient_evidence"
    assert result["recommendation"] is None
    assert result["candidates"] == []


@pytest.mark.parametrize("violation", [
    "nonsynthetic", "duplicate_scenario", "duplicate_flow", "unknown_threat_flow",
    "unknown_mission_flow", "mismatched_destination", "real_ip", "no_approval",
    "unsupported_action", "naive_time", "overflow_time", "inactive_mission_flow",
    "empty_active_threat", "boolean_version", "float_schema_version", "extra_policy_field",
])
def test_invalid_source_relationships_and_policy_fail_closed(tmp_path: Path, violation: str) -> None:
    document = _document()
    scenario = document["scenarios"][0]
    if violation == "nonsynthetic":
        scenario["synthetic"] = False
    elif violation == "duplicate_scenario":
        document["scenarios"].append(scenario)
    elif violation == "duplicate_flow":
        scenario["flows"].append(scenario["flows"][0])
    elif violation == "unknown_threat_flow":
        scenario["finding"]["threat_flow_ids"] = ["unknown-flow"]
    elif violation == "unknown_mission_flow":
        scenario["mission"]["depends_on_flow_ids"] = ["unknown-flow"]
    elif violation == "mismatched_destination":
        scenario["finding"]["suspicious_destination_ip"] = "203.0.113.67"
    elif violation == "real_ip":
        scenario["flows"][0]["destination_ip"] = "10.0.0.1"
    elif violation == "no_approval":
        document["policy"]["human_approval_required_for_containment"] = False
    elif violation == "unsupported_action":
        document["policy"]["allowed_actions"].append("disable_account")
    elif violation == "naive_time":
        scenario["reference_time"] = "2026-09-27T20:06:00"
    elif violation == "overflow_time":
        scenario["reference_time"] = "0001-01-01T00:00:00+14:00"
    elif violation == "inactive_mission_flow":
        scenario["flows"][2]["active"] = False
    elif violation == "empty_active_threat":
        scenario["finding"]["threat_flow_ids"] = []
    elif violation == "boolean_version":
        scenario["snapshot_version"] = True
    elif violation == "float_schema_version":
        document["schema_version"] = 1.0
    elif violation == "extra_policy_field":
        document["policy"]["approved"] = True
    result = _planner(tmp_path, document).simulate_response("cooling-egress")

    assert result["status"] == "insufficient_evidence"
    assert result["recommendation"] is None
    assert result["candidates"] == []
