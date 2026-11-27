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
from signin_dashboard import s  # noqa: F401 - a fixture


def test_report_schema_matches_application_limits() -> None:
    properties = REPORT_SCHEMA["properties"]
    assert properties["assessment"] == {"type": "string", "minLength": 1, "maxLength": 500}
    assert properties["missing_evidence"]["maxItems"] == 12
    assert properties["missing_evidence"]["items"] == {"type": "string", "minLength": 1, "maxLength": 300}
    # SKILL-2: facts and explanations where observations and hypotheses were, each on the events it rests on.
    assert "observations" not in properties and "hypotheses" not in properties
    assert properties["facts"]["maxItems"] == 8 and properties["explanations"]["maxItems"] == 6
    assert properties["facts"]["items"]["properties"]["event_ids"]["minItems"] == 1
    assert properties["explanations"]["items"]["properties"]["kind"]["enum"] == ["routine", "concerning"]
    patterned = report_schema(r"^evt-[0-9]{6,}$")["properties"]
    assert all(patterned[key]["items"]["properties"]["event_ids"]["items"]["pattern"] == r"^evt-[0-9]{6,}$"
               for key in ("facts", "explanations", "techniques"))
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
    example = Path(__file__).resolve().parents[2] / "config" / "overrides.example.toml"
    loaded = load_settings(example)
    assert loaded.max_api_rounds >= 8 and loaded.max_output_tokens >= 4000
    text = example.read_text(encoding="utf-8")
    assert "mcp_server_url" not in text and "trace_directory" not in text  # retired: nothing reads them


def test_an_older_settings_file_loads_with_its_retired_keys_and_no_others(tmp_path) -> None:
    config = tmp_path / "overrides.toml"
    lines = ['model = "synthetic-test-model"', 'base_url = "https://gateway.example.test/v1"', 'api_key_file = "key.txt"',
             'max_tool_calls = 3', 'max_api_rounds = 4', 'max_output_tokens = 4000']
    config.write_text("\n".join(lines), encoding="utf-8")
    plain = load_settings(config)
    config.write_text("\n".join([*lines, 'mcp_server_url = "anything"', "trace_directory = 7"]), encoding="utf-8")
    assert load_settings(config) == plain
    for extra in ('unknown = "x"', 'trace_dir = "runtime"'):
        config.write_text("\n".join([*lines, extra]), encoding="utf-8")
        with pytest.raises(ValueError, match="missing or unknown fields"):
            load_settings(config)
    config.write_text("\n".join([*lines[1:], 'mcp_server_url = "x"']), encoding="utf-8")
    with pytest.raises(ValueError, match="missing or unknown fields"):  # a retired key replaces none
        load_settings(config)


def test_the_report_rules_are_in_every_instruction_and_a_disagreeing_report_is_corrected_once(s, monkeypatch):
    """Found live (revision 12): the model reported needs_review with response_review false, which
    the validator rightly refuses. The rules now end every system's instructions, the schema says
    them, and such a report gets one correction round, as a citation does."""
    from dataclasses import replace

    from fakes import FakeModel, final_report, settings
    from product import investigation
    from product import skills
    from product.investigation import InvestigationRunner
    from signin_dashboard import analyze, ATTACKER
    from webapp import deps

    models = []

    async def run(client, run_id, minutes, progress):
        cited = [client.evidence.data["events"][-1]["event_id"]]
        replies = [final_report(event_ids=cited, reference_ids=["BASE-SIGNIN"], risk_level="needs_review",
                                response_review=response_review) for response_review in (False, True)]
        model = FakeModel(*replies)
        models.append(model)
        return await InvestigationRunner(model, client, investigation.capped(replace(settings(), max_api_rounds=8)),
                                         progress).run(run_id=run_id, minutes=minutes)
    monkeypatch.setattr(deps, "run_live_investigation", run)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    (model,) = models
    first, second = model.requests
    assert skills.text("report-rules") in first["instructions"]
    assert "true when risk_level is needs_review" in json.dumps(first["text"])
    assert "must request Response review" in second["input"] and "keep risk_level and" in second["input"]
    assert s.calls == ["response"]  # the corrected report was accepted, and Response ran on it
