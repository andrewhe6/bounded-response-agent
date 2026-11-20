"""Response on lab 3.0.0's attacks (M3d): candidates from suspicious flows, one least disruptive
answer per attack, the two-step plan, and a window longer than the event listing.

Offline: the vendored lab runs in process, and Investigation and Response get fake model replies.
"""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from product.response import ResponseRunner
from fakes import FakeModel, final, final_report, settings
from lab_fixture import start_lab, tick
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from test_warehouse_response import selection
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import NEEDS_SUSPICIOUS_TRANSFER, WarehouseResponseEvidence, reviewed_baseline
from integrations.warehouse.impact import closes, suspicious_flows

REFERENCE = Path(__file__).resolve().parents[1] / "reference" / "warehouse_reference.json"
# Each attack's answer: the least disruptive eligible action that stops every suspicious flow of
# the attack, or, when only the isolation would and rule C12 refuses it, the backup first.
LEAST = {"helper": "restrict_network_flow", "bulk": "restrict_network_flow",
         "stager": "block_one_destination", "drop": "disable_account", "compromise": "activate_backup"}


@pytest.fixture
def lab(tmp_path, monkeypatch):
    _service, labs, request = start_lab(tmp_path, monkeypatch)
    run = labs["orders"].reset()["run_id"]
    refs = tmp_path / "reference.json"
    refs.write_bytes(REFERENCE.read_bytes())

    def step(activity, count=1):
        for _ in range(count):
            labs["orders"].operator("/operator/step", {"run_id": run, "activity": activity})

    return SimpleNamespace(labs=labs, run=run, step=step, refs=ReferenceStore(refs),
                           reader=lambda path: request("http://orders:8000" + path))


def citing(action, **changes):
    """The fake model's proposal of `action`, citing transfers on the flows the action closes."""
    def choose(evidence):
        flows = suspicious_flows(evidence.data["events"], reviewed_baseline(evidence.references))
        cited = [event_id for flow in flows if closes(action, flow) for event_id in flow["event_ids"]]
        if action not in NEEDS_SUSPICIOUS_TRANSFER or not cited:
            cited = [evidence.data["events"][-1]["event_id"]]
        return selection(action, event_ids=cited[-12:], **changes)
    return choose


def decide(lab, choose):
    """Investigation, then Response with a fake model whose proposal `choose(evidence)` builds."""
    async def run():
        investigation = await WarehouseEvidence(lab.reader, lab.refs).capture(5)
        # Investigation cites the newest event, which every listing shows.
        newest = investigation.data["events"][-1]["event_id"]
        investigation_model = FakeModel(final_report(event_ids=[newest], reference_ids=["BASE-WH-ORDERS"]))
        report = (await InvestigationRunner(investigation_model, investigation, settings()).run(run_id=lab.run))["report"]
        assert report is not None
        evidence = await WarehouseResponseEvidence(lab.reader, lab.refs).capture(5, end=report["window_end"])
        model = FakeModel(final(choose(evidence)))
        result = await ResponseRunner(model, evidence, settings()).run(
            report=report, evidence_digest=evidence.digest())
        return result, model
    return asyncio.run(run())


def candidates(result):
    return {item["action"]: item for item in result["proposal"]["observed_comparison"]["candidates"]}


@pytest.mark.parametrize("activity", sorted(LEAST))
def test_each_attack_has_its_own_least_disruptive_answer(lab, activity):
    lab.step(activity)
    tick(lab.labs, 3)  # ambient business traffic adds no events and changes no evidence
    result, _ = decide(lab, citing(LEAST[activity]))
    assert result["status"] == "completed", result["message"]
    proposal, items = result["proposal"], candidates(result)
    stopping = [name for name, item in items.items()
                if item["preconditions_hold"] and item["executable"] and item["would_stop_observed_activity"]]
    if activity == "compromise":
        # Only the isolation stops all three flows, and rule C12 is all that refuses it now.
        assert stopping == [] and items["isolate_workstation"]["would_stop_observed_activity"]
        assert items["isolate_workstation"]["failed_preconditions"] == ["order_intake_on_backup (rule C12)"]
        assert items["activate_backup"]["enables"] == "isolate_workstation"
    else:
        assert stopping[0] == LEAST[activity] and items["activate_backup"]["enables"] is None
    assert proposal["less_disruptive_eligible"] == []
    flows = proposal["observed_comparison"]["suspicious_flows"]
    assert flows and set(proposal["observed_comparison"]["suspicious_request_ids"]) == {
        event_id for flow in flows for event_id in flow["event_ids"]}


@pytest.mark.parametrize("activity,action,leaves", [
    ("drop", "restrict_network_flow", ["workstation-07/warehouse-helper as svc-warehouse-helper > drop.example.test"]),
    ("drop", "block_one_destination", ["workstation-07/warehouse-helper as svc-warehouse-helper > drop.example.test"]),
    ("stager", "restrict_network_flow", ["workstation-07/archive-sync as svc-archive-sync > archive.example.test"]),
    ("stager", "disable_account", ["workstation-07/archive-sync as svc-archive-sync > archive.example.test"]),
])
def test_a_containment_that_stops_no_suspicious_flow_is_refused(lab, activity, action, leaves):
    lab.step(activity)
    result, model = decide(lab, citing(action))
    assert result["status"] == "model_output_invalid" and result["retryable"] is False
    assert "suspicious_transfer_observed" in result["message"] and len(model.requests) == 1
    # The comparison the model saw says why: the flow stays open under that control.
    comparison = json.loads(model.requests[0]["input"])["observed_comparison"]
    item = next(item for item in comparison["candidates"] if item["action"] == action)
    assert item["stops_flows"] == [] and item["leaves_open"] == leaves and item["supporting_event_ids"] == []


def test_a_partial_containment_is_accepted_and_says_what_it_leaves_open(lab):
    lab.step("compromise")
    result, _ = decide(lab, citing("block_one_destination"))
    assert result["status"] == "completed", result["message"]
    item = candidates(result)["block_one_destination"]
    assert item["would_stop_observed_activity"] is False and item["stops_flows"] == [
        "workstation-07/warehouse-helper as svc-warehouse-helper > archive.example.test",
        "workstation-07/archive-sync as svc-archive-sync > archive.example.test"]
    assert item["leaves_open"] == ["workstation-07/warehouse-helper as svc-warehouse-helper > drop.example.test"]


def test_the_two_step_plan_names_the_isolation_only_where_the_backup_enables_it(lab):
    lab.step("compromise")
    planned, model = decide(lab, citing("activate_backup", plan_next="isolate_workstation"))
    assert planned["status"] == "completed", planned["message"]
    assert planned["proposal"]["plan_next"] == "isolate_workstation"
    schema = model.requests[0]["text"]["format"]["schema"]
    assert "plan_next" in schema["required"] and "plan_next isolate_workstation" in model.requests[0]["instructions"]
    # Leaving plan_next out means no next step.
    plain, _ = decide(lab, citing("activate_backup"))
    assert plain["status"] == "completed" and plain["proposal"]["plan_next"] is None
    # Only the backup may name a next step.
    other, _ = decide(lab, citing("block_one_destination", plan_next="isolate_workstation"))
    assert other["status"] == "model_output_invalid" and "plan_next is only for activate_backup" in other["message"]


def test_no_plan_where_a_lighter_action_stops_every_flow(lab):
    lab.step("drop")
    result, _ = decide(lab, citing("activate_backup", plan_next="isolate_workstation"))
    assert result["status"] == "model_output_invalid" and "plan_next is only for activate_backup" in result["message"]


def test_after_the_backup_the_isolation_is_eligible_and_the_plan_is_spent(lab):
    lab.step("compromise")
    lab.labs["orders"].operator("/control", {"run_id": lab.run, "action": "activate_backup",
                                             "target": "order-intake"})
    lab.step("compromise")
    result, _ = decide(lab, citing("isolate_workstation"))
    assert result["status"] == "completed", result["message"]
    items = candidates(result)
    assert items["isolate_workstation"]["preconditions_hold"] and items["isolate_workstation"]["would_stop_observed_activity"]
    assert items["activate_backup"]["enables"] is None
    assert "not_already_in_effect" in items["activate_backup"]["failed_preconditions"]


def test_a_window_longer_than_the_event_listing_is_compared_in_full(lab):
    # Twelve burst steps: well over the 100 events a listing shows.
    lab.step("bulk", 12)
    result, model = decide(lab, citing("restrict_network_flow"))
    assert result["status"] == "completed", result["message"]
    prompt = json.loads(model.requests[0]["input"])
    listed = prompt["events"]
    assert len(listed["events"]) == 100 and listed["total_matching"] > 100 and listed["truncated"] is True
    assert any("newest 100" in text for text in listed["limitations"])
    comparison = result["proposal"]["observed_comparison"]
    assert comparison["full_run_in_window"] is True
    # Every completed helper upload is compared, including those older than the listing.
    oldest = min(int(event_id[4:]) for event_id in comparison["suspicious_request_ids"])
    assert oldest < int(listed["events"][0]["event_id"][4:])
    assert len(comparison["suspicious_request_ids"]) == 36
    assert set(comparison["suspicious_request_ids"]) <= set(prompt["allowed_citations"]["event_ids"])
