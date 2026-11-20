"""Investigation report limits and private settings, without API calls.

The Investigation's behavior on warehouse captures is covered in test_warehouse.py,
test_warehouse_slim_analysis.py and test_model_calls.py.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fakes import report_dict
from integrations.warehouse.profile import PROFILE
from product.investigation import EVENT_ID_PATTERN, INSTRUCTIONS, REPORT_SCHEMA, _validate_report, load_settings, report_schema


def test_report_schema_matches_application_limits() -> None:
    properties = REPORT_SCHEMA["properties"]
    assert properties["assessment"] == {"type": "string", "minLength": 1, "maxLength": 500}
    for key in ("observations", "hypotheses", "missing_evidence"):
        assert properties[key]["maxItems"] == 12
        assert properties[key]["items"] == {
            "type": "string", "minLength": 1, "maxLength": 300}
    assert properties["event_ids"]["maxItems"] == 12
    assert properties["event_ids"]["items"]["pattern"] == EVENT_ID_PATTERN  # no system's own
    assert report_schema(r"^evt-[0-9]{6,}$")["properties"]["event_ids"]["items"]["pattern"] == r"^evt-[0-9]{6,}$"
    assert report_schema("([")["properties"]["event_ids"]["items"]["pattern"] == EVENT_ID_PATTERN
    assert REPORT_SCHEMA["properties"]["event_ids"]["items"]["pattern"] == EVENT_ID_PATTERN  # never changed
    assert properties["reference_ids"]["maxItems"] == 12
    assert "representative event IDs" in INSTRUCTIONS
    # The default names no system; the warehouse connector brings its own, which names the lab.
    assert "warehouse" not in INSTRUCTIONS and "reporting" not in INSTRUCTIONS
    assert "representative event IDs" in PROFILE.investigation_instructions
    assert "warehouse" in PROFILE.investigation_instructions and "reporting" not in PROFILE.investigation_instructions


def test_report_validator_accepts_boundaries_and_rejects_excess() -> None:
    event_ids = [f"evt-{index:06d}" for index in range(1, 13)]
    references = {"BASE-WH-ORDERS"}
    accepted = report_dict(assessment="a" * 500, event_ids=event_ids)
    assert _validate_report(json.dumps(accepted), set(event_ids), references)["assessment"] == "a" * 500

    too_long = report_dict(assessment="a" * 501, event_ids=event_ids)
    with pytest.raises(ValueError, match="Invalid assessment"):
        _validate_report(json.dumps(too_long), set(event_ids), references)

    too_many = report_dict(event_ids=[*event_ids, "evt-000013"])
    with pytest.raises(ValueError, match="Invalid report field: event_ids"):
        _validate_report(json.dumps(too_many), set(too_many["event_ids"]), references)


def test_private_settings_validate_without_reading_key(tmp_path) -> None:
    config = tmp_path / "overrides.toml"
    config.write_text('\n'.join([
        'model = "synthetic-test-model"', 'base_url = "https://gateway.example.test/v1"',
        'api_key_file = "missing.key"', 'mcp_server_url = "http://127.0.0.1:8000/mcp"',
        'trace_directory = "runtime/traces"', 'max_tool_calls = 3',
        'max_api_rounds = 4', 'max_output_tokens = 8000']), encoding="utf-8")
    loaded = load_settings(config)
    assert loaded.api_key_file == tmp_path / "missing.key"
    assert loaded.model == "synthetic-test-model"
    assert loaded.max_output_tokens == 8000
    assert not loaded.api_key_file.exists()


def test_private_files_may_carry_a_byte_order_mark(tmp_path) -> None:
    # Windows PowerShell 5.1's Set-Content -Encoding utf8 writes one; the loaders accept it.
    from product.investigation import load_api_key
    config = tmp_path / "overrides.toml"
    config.write_text('\n'.join([
        'model = "synthetic-test-model"', 'base_url = "https://gateway.example.test/v1"',
        'api_key_file = "key.txt"', 'mcp_server_url = "http://127.0.0.1:8000/mcp"',
        'trace_directory = "runtime/traces"', 'max_tool_calls = 3',
        'max_api_rounds = 4', 'max_output_tokens = 4000']), encoding="utf-8-sig")
    loaded = load_settings(config)
    (tmp_path / "key.txt").write_text("synthetic-key-value\r\n", encoding="utf-8-sig")
    assert load_api_key(loaded.api_key_file) == "synthetic-key-value"
    config.write_bytes(b"#" * (64 * 1024 + 1))
    with pytest.raises(ValueError):
        load_settings(config)


def test_example_settings_file_is_valid() -> None:
    example = Path(__file__).resolve().parents[1] / "config" / "overrides.example.toml"
    loaded = load_settings(example)
    assert loaded.max_api_rounds >= 8 and loaded.max_output_tokens >= 4000
