"""Response compares the six alternatives, selects only eligible executable ones, and warns (C4e)."""

import asyncio
import json
from dataclasses import replace
from pathlib import Path

import pytest

from integrations.warehouse import actions
from product import option_kinds
from product.response import ResponseRunner
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from fakes import FakeModel, final, settings
from warehouse_reads import DockerReads, model_for
from warehouse_selection import capture, selection
from warehouse_lab import lab  # noqa: F401 - a fixture
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence

SIX = ["continue_monitoring", "restrict_network_flow", "block_one_destination", "disable_account",
       "activate_backup", "isolate_workstation"]


def switch_on(monkeypatch, *names):
    registry = dict(actions.REGISTRY)
    for name in names:
        registry[name] = replace(registry[name], executable=True)
        if registry[name].reversal:
            registry[registry[name].reversal] = replace(registry[registry[name].reversal], executable=True)
    monkeypatch.setattr(actions, "REGISTRY", registry)
    monkeypatch.setattr(actions, "FORWARD", tuple(e for e in registry.values()
                                                  if e.reverses is None and not e.repair))


async def decide(reads, action, references=None):
    report, client = await capture(reads, references)
    model = FakeModel(final(selection(action)))
    result = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
    return result, model


def test_model_sees_six_actions_their_targets_and_the_candidates():
    async def check():
        result, model = await decide(DockerReads("suspicious"), "block_one_destination")
        assert result["status"] == "completed", result
        request = model.requests[0]
        schema = request["text"]["format"]["schema"]["properties"]
        offered = SIX + list(option_kinds.CORE)  # OPT-5: the core's options, which the pinned policy allows
        assert schema["action"]["enum"] == offered
        assert schema["other_options"]["items"]["properties"]["action"]["enum"] == offered
        prompt = json.loads(request["input"])
        assert prompt["exact_targets"] == {name: actions.REGISTRY[name].target for name in SIX}
        assert [item["action"] for item in prompt["observed_comparison"]["candidates"]
                if item["category"] in ("control", "repair") or item["action"] == "continue_monitoring"] == SIX
        assert "all six" in request["instructions"] and "rule C12" in request["instructions"]
        dependencies = prompt["environment"]["mission_dependencies"]
        assert [item["id"] for item in dependencies] == ["DEP-WH-ORDER-INTAKE", "DEP-WH-ARCHIVE-RECON", "DEP-WH-REPORTING", "DEP-WH-LABEL-SYNC"]
    asyncio.run(check())


def test_candidates_carry_target_effect_impact_rank_preconditions_and_executable():
    async def check():
        result, _ = await decide(DockerReads("suspicious"), "block_one_destination")
        candidates = {item["action"]: item for item in result["proposal"]["observed_comparison"]["candidates"]}
        for rank, name in enumerate(SIX):
            item = candidates[name]
            assert item["target"] == actions.REGISTRY[name].target and item["disruption_rank"] == rank
            assert item["executable"] is actions.REGISTRY[name].executable
        assert [name for name in SIX if candidates[name]["would_stop_observed_activity"]] == [
            "restrict_network_flow", "block_one_destination", "disable_account", "isolate_workstation"]
        assert [name for name in SIX if candidates[name]["preconditions_hold"]] == SIX[:5]
        assert candidates["isolate_workstation"]["failed_preconditions"] == ["order_intake_on_backup (rule C12)"]
        effects = {name: {f["function"]: f["effect"] for f in candidates[name]["affected_functions"]} for name in SIX}
        assert effects["block_one_destination"] == {"archive-reconciliation": "interrupted", "reporting": "interrupted"}
        assert effects["disable_account"] == {"label-sync": "interrupted"}
        assert effects["restrict_network_flow"] == {}
        assert effects["activate_backup"] == {"order-intake": "moved_to_backup"}
        assert effects["isolate_workstation"] == {"order-intake": "interrupted", "archive-reconciliation": "interrupted"}
        assert candidates["isolate_workstation"]["mission_requirement_met"] is False
        # The flow restriction (C5c) is executable, eligible, stops the activity and ranks below the block.
        assert result["proposal"]["less_disruptive_eligible"] == ["restrict_network_flow"]
    asyncio.run(check())


def test_less_disruptive_eligible_is_a_warning_not_a_rejection(monkeypatch):
    switch_on(monkeypatch, "restrict_network_flow")
    async def check():
        result, _ = await decide(DockerReads("suspicious"), "block_one_destination")
        assert result["status"] == "completed"
        assert result["proposal"]["less_disruptive_eligible"] == ["restrict_network_flow"]
        least, _ = await decide(DockerReads("suspicious"), "restrict_network_flow")
        assert least["status"] == "completed" and least["proposal"]["less_disruptive_eligible"] == []
        monitoring, _ = await decide(DockerReads("suspicious"), "continue_monitoring")
        assert monitoring["proposal"]["less_disruptive_eligible"] == []
    asyncio.run(check())


def test_isolation_is_refused_while_intake_is_on_the_workstation():
    reads = DockerReads("suspicious")
    async def check():
        result, model = await decide(reads, "isolate_workstation")
        assert result["status"] == "model_output_invalid" and "rule C12" in result["message"]
        assert result["retryable"] is False and len(model.requests) == 1
    asyncio.run(check())


def test_isolation_after_the_backup_is_accepted():
    # C5f made isolation executable; Q7's answer allows it once order intake is on the backup.
    reads = DockerReads("suspicious")
    reads.controls["order_intake"]["active"] = "backup-station-01"
    async def check():
        result, _ = await decide(reads, "isolate_workstation")
        assert result["status"] == "completed", result
        candidate = next(item for item in result["proposal"]["observed_comparison"]["candidates"]
                         if item["action"] == "isolate_workstation")
        assert candidate["mission_requirement_met"] is True
    asyncio.run(check())


@pytest.mark.parametrize("action,fault,reason", [
    ("block_one_destination", "already", "not_already_in_effect"),
    ("block_one_destination", "normal", "suspicious_transfer_observed"),
    ("block_one_destination", "covered", "no_covering_change"),
    ("activate_backup", "on_backup", "not_already_in_effect"),
])
def test_ineligible_actions_are_refused_with_the_failed_precondition(monkeypatch, action, fault, reason):
    switch_on(monkeypatch, "activate_backup")
    reads = DockerReads("normal" if fault == "normal" else "benign" if fault == "covered" else "suspicious")
    if fault == "already":
        reads.controls["destination"]["blocked"] = reads.rules["blocked"] = True
    if fault == "on_backup":
        reads.controls["order_intake"]["active"] = "backup-station-01"
    async def check():
        result, _ = await decide(reads, action)
        assert result["status"] == "model_output_invalid" and reason in result["message"], result["message"]
    asyncio.run(check())


def test_the_wrong_target_or_a_reversal_is_refused():
    async def check():
        result, _ = await decide(DockerReads("suspicious"), "unblock_one_destination")
        assert result["status"] == "model_output_invalid" and "not policy-allowed" in result["message"]
        report, client = await capture(DockerReads("suspicious"))
        model = FakeModel(final(selection("block_one_destination", target=actions.FLOW)))
        wrong = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
        assert wrong["status"] == "model_output_invalid" and "outside the synthetic policy scope" in wrong["message"]
    asyncio.run(check())


async def vendored_response(lab, action):
    lab.refs.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(lab.refs)
    investigation = await WarehouseEvidence(lab.transport.reader, refs).capture(5)
    report = (await InvestigationRunner(model_for(), investigation, settings()).run(run_id=lab.run))["report"]
    evidence = await WarehouseResponseEvidence(lab.transport.reader, refs).capture(5, end=report["window_end"])
    helper = next(e["event_id"] for e in evidence.data["events"] if e["source_asset"] == "gateway"
                  and e["detail"].get("process") == "warehouse-helper" and e["outcome"] == "observed")
    choice = selection(action, event_ids=[helper])
    return await ResponseRunner(FakeModel(final(choice)), evidence, settings()).run(
        report=report, evidence_digest=evidence.digest())


@pytest.mark.parametrize("action", SIX)
def test_on_the_vendored_lab_each_executable_action_is_accepted_and_each_ineligible_refused(lab, action):
    # C4's done-when: with fake model replies on the vendored lab after three helper steps.
    result = asyncio.run(vendored_response(lab, action))
    candidate = next(item for item in (result["proposal"] or {}).get("observed_comparison", {}).get(
        "candidates", []) if item["action"] == action) if result["proposal"] else None
    if action == "isolate_workstation":  # executable, but order intake is still on workstation-07
        assert result["status"] == "model_output_invalid" and "rule C12" in result["message"]
    elif actions.REGISTRY[action].executable:
        assert result["status"] == "completed", result["message"]
        assert candidate["preconditions_hold"] and candidate["executable"]
    else:
        assert result["status"] == "model_output_invalid" and result["proposal"] is None
        assert "not executable" in result["message"]
    assert not lab.transport.sent
