"""Warehouse Investigation and Response get the reviewed references up front, so one model call does: no
tool is offered to the model there, because every record a tool could return is in the prompt."""

import asyncio
import json
from dataclasses import replace

from product import investigation
from product.response import ResponseRunner
from product.investigation import InvestigationRunner
from fakes import FakeModel, final, settings
from fakes import final_report
from test_warehouse import DockerReads, RUN
from test_warehouse_response import capture, selection
from integrations.warehouse.adapter import WarehouseEvidence

ALL_REFERENCES = {"BASE-WH-ORDERS", "BEH-WH-HELPER"}


def test_warehouse_investigation_reports_in_one_call_with_references_preloaded():
    async def check():
        reads = DockerReads("suspicious")
        evidence = await WarehouseEvidence(reads).capture(5)
        model = FakeModel(final_report(event_ids=["evt-000003"], reference_ids=sorted(ALL_REFERENCES),
                                       risk_level="needs_review", response_review=True))
        result = await InvestigationRunner(model, evidence, settings()).run(run_id=RUN)
        assert result["status"] == "completed", result["message"]
        assert result["api_rounds"] == 1 and result["model_tool_calls"] == 0
        request = model.requests[0]
        assert "tools" not in request and "tool_choice" not in request
        prompt = json.loads(request["input"])
        records = {record["id"] for record in prompt["reference_records"]}
        assert ALL_REFERENCES <= records and any(r.startswith("ASSET-WH-") for r in records)
        assert prompt["environment"]["run_id"] == RUN
        assert "already included" in request["instructions"]
        # The preflight reads are recorded in the trace; none of them used a model round.
        preflight = [e["tool"] for e in result["trace"] if e.get("selected_by") == "investigation_preflight"]
        assert {"get_reference_asset", "get_reference_baseline", "get_behavior_guide",
                "get_it_environment"} <= set(preflight)
    asyncio.run(check())


def test_warehouse_investigation_still_rejects_invented_references():
    async def check():
        evidence = await WarehouseEvidence(DockerReads("suspicious")).capture(5)
        bad = final_report(event_ids=["evt-000003"], reference_ids=["BASE-REPORT-01"])
        model = FakeModel(bad, bad)  # one citation correction, then rejection
        result = await InvestigationRunner(model, evidence, settings()).run(run_id=RUN)
        assert result["status"] == "model_output_invalid" and result["report"] is None
        assert "did not open" in result["message"] and len(model.requests) == 2
    asyncio.run(check())


def test_warehouse_response_proposes_in_one_call_and_may_cite_preloaded_assets():
    async def check():
        report, evidence = await capture(DockerReads("suspicious"))
        choice = selection("block_one_destination")
        choice["reference_ids"] = ["BASE-WH-ORDERS", "POL-WH-RESPONSE", "BEH-WH-HELPER", "ASSET-WH-WS"]
        model = FakeModel(final(choice))
        result = await ResponseRunner(model, evidence, settings()).run(
            report=report, evidence_digest=evidence.digest())
        assert result["status"] == "completed", result["message"]
        assert result["api_rounds"] == 1 and result["model_tool_calls"] == 0
        prompt = json.loads(model.requests[0]["input"])
        assert {"BEH-WH-HELPER", "ASSET-WH-WS"} <= {r["id"] for r in prompt["reference_records"]}
        assert "already included" in model.requests[0]["instructions"]
        assert "tools" not in model.requests[0]
    asyncio.run(check())


def test_a_warehouse_response_tool_call_is_refused_not_answered():
    from fakes import tool_call

    async def check():
        report, evidence = await capture(DockerReads("suspicious"))
        model = FakeModel(tool_call("get_behavior_guide", {"guide_id": "BEH-WH-HELPER"}))
        result = await ResponseRunner(model, evidence, settings()).run(report=report, evidence_digest=evidence.digest())
        assert result["status"] == "model_output_invalid" and result["model_tool_calls"] == 0
        assert len(model.requests) == 1 and result["proposal"] is None
    asyncio.run(check())


def test_round_cap_tightens_but_never_loosens_the_configured_limit():
    configured = replace(settings(), max_api_rounds=8)
    assert investigation.capped(configured).max_api_rounds == 8
    token = investigation.ROUND_CAP.set(2)
    try:
        assert investigation.capped(configured).max_api_rounds == 2
        assert investigation.capped(replace(configured, max_api_rounds=2)).max_api_rounds == 2
    finally:
        investigation.ROUND_CAP.reset(token)
    assert investigation.capped(configured).max_api_rounds == 8
