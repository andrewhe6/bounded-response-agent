"""Declarative comparison over a contract system (O7): the notes service, from its manifest alone.

The manifest says what each control stops, what it costs and what the mission needs; the engine
(product/comparison.py) compares every option on a capture, and Response runs over it with its
usual tools: the least disruptive control that stops every suspicious unit is the one compared
eligible, a two-step requirement refuses its second step, and a proposal stays current until the
system moves.
"""

from __future__ import annotations

import asyncio

from contract_fixture import connected
from fakes import FakeModel, final, final_report, proposal, settings
from notes_system import FLOW
from product.response import ResponseRunner
from product.investigation import InvestigationRunner

MONITORING = "continue_monitoring"


def compared(env):
    evidence = asyncio.run(env.connector.response_capture(5, end=None))
    context = asyncio.run(evidence.call_tool("get_it_environment", {})).structured_content
    context["latest_sequence"] = evidence.data["latest_sequence"]
    checked = env.connector.comparison(evidence.data["events"], env.connector.reviewed_baseline(), context)
    return evidence, checked, {item["action"]: item for item in checked["candidates"]}


def least(candidates):
    stopping = [item for name, item in candidates.items() if name != MONITORING and item["preconditions_hold"]
                and item["executable"] and item["would_stop_observed_activity"]]
    return min(stopping, key=lambda item: item["disruption_rank"])["action"] if stopping else MONITORING


def test_routine_exports_leave_nothing_to_stop(tmp_path):
    env = connected(tmp_path)
    env.notes.export(1024)
    env.notes.read("key-staff")
    _, checked, candidates = compared(env)
    assert checked["suspicious_flows"] == [] and least(candidates) == MONITORING
    assert candidates["restrict_export_flow"]["failed_preconditions"] == ["suspicious_transfer_observed"]
    assert [item["action"] for item in checked["candidates"] if item["category"] in ("control", "repair")
            or item["action"] == MONITORING] == [
        MONITORING, "restrict_export_flow", "revoke_key", "block_export_destination", "set_read_only"]


def test_each_shape_of_activity_has_its_least_disruptive_control(tmp_path):
    env = connected(tmp_path)
    env.notes.export(4096, process="sync-script", account="key-ops", destination="elsewhere.example.test")
    _, checked, candidates = compared(env)
    assert [flow["account"] for flow in checked["suspicious_flows"]] == ["key-ops"]
    assert least(candidates) == "revoke_key" and candidates["revoke_key"]["supporting_event_ids"] == ["nts-000001"]
    assert candidates["revoke_key"]["stops_flows"] == ["exporter/sync-script as key-ops > elsewhere.example.test"]
    assert candidates["block_export_destination"]["leaves_open"] == candidates["revoke_key"]["stops_flows"]
    assert candidates["set_read_only"]["would_stop_observed_activity"] is True

    other = connected(tmp_path / "b")
    other.notes.export(4096, destination="elsewhere.example.test")
    _, _, candidates = compared(other)
    assert least(candidates) == "set_read_only"  # only the read-only switch stops the export job elsewhere
    assert candidates["set_read_only"]["affected_functions"] == [
        {"id": "DEP-NOTES-EXPORT", "function": "export", "effect": "interrupted"}]


def test_an_approved_flow_an_anomaly_flags_is_suspicious(tmp_path):
    env = connected(tmp_path)
    env.notes.export(8 * 1024 * 1024)
    evidence = asyncio.run(env.connector.response_capture(5, end=None))
    evidence.anomalies = [{"kind": "alert", "series": "bytes_out", "labels": {
        "source": "exporter", "destination": "export.example.test", "outcome": "allowed"}}]
    context = asyncio.run(evidence.call_tool("get_it_environment", {})).structured_content
    context["latest_sequence"] = evidence.data["latest_sequence"]
    checked = env.connector.comparison(evidence.data["events"], env.connector.reviewed_baseline(), context)
    candidates = {item["action"]: item for item in checked["candidates"]}
    assert checked["suspicious_flows"][0]["process"] == "export-job"
    assert least(candidates) == "block_export_destination"  # the helper's restriction doesn't reach the job
    assert candidates["restrict_export_flow"]["target"] == FLOW and env.connector.catalog.AUTONOMY_ELIGIBLE == {
        "restrict_export_flow"}


def test_already_in_effect_and_an_unhealthy_mission_refuse(tmp_path):
    env = connected(tmp_path)
    env.notes.export(4096, process="sync-script", account="key-ops", destination="elsewhere.example.test")
    env.notes.contract.handle("POST", "/controls/revoke_key", {"Authorization": "Bearer notes-control-token-9876543210"},
                              ('{"operation_id": "OP-0000000000C1", "target": "key-ops", "run_id": "%s"}'
                               % env.notes.contract.run_id).encode())
    _, _, candidates = compared(env)
    assert "not_already_in_effect" in candidates["revoke_key"]["failed_preconditions"]
    env.notes.api_up = False
    _, checked, candidates = compared(env)
    assert checked["mission"]["mission_supported"] is False
    assert "mission_healthy" in candidates["set_read_only"]["failed_preconditions"]


def test_response_runs_over_a_contract_capture_with_its_usual_tools(tmp_path):
    env = connected(tmp_path)
    env.notes.export(4096, process="sync-script", account="key-ops", destination="elsewhere.example.test")

    async def run():
        investigation = await env.connector.capture(5)
        report = (await InvestigationRunner(FakeModel(final_report(event_ids=["nts-000001"], reference_ids=["BASE-NOTES"])),
                                      investigation, settings()).run(run_id=investigation.run_id))["report"]
        client = await env.connector.response_capture(5, end=report["window_end"])
        assert client.digest() == report["evidence_digest"]
        tools = {item.name for item in (await client.list_tools()).tools}
        assert {"simulate_response", "analyze_mission_impact", "get_response_policy"} <= tools
        simulated = (await client.call_tool("simulate_response", {"action": "revoke_key"})).structured_content
        assert simulated["stops_observed_flows"] is True and simulated["mission_requirement_met"] is True
        chosen = proposal(action="revoke_key", target="key-ops", event_ids=["nts-000001"],
                          reference_ids=["BASE-NOTES", "POL-NOTES-RESPONSE"])
        chosen["other_options"] = [{"action": other, "would_stop": "Synthetic", "why_not": f"Synthetic impact of {other}"}
                                  for other in env.connector.profile.actions if other != "revoke_key"]
        result = await ResponseRunner(FakeModel(final(chosen)), client, settings()).run(
            report=report, evidence_digest=client.digest())
        return report, client, result

    report, client, result = asyncio.run(run())
    assert result["status"] == "completed", result
    made = result["proposal"]
    assert made["mode"] == "contract" and made["action"] == "revoke_key" and made["approval_required"] is True
    assert asyncio.run(env.connector.proposal_current(made, report, client)) is True
    effect = env.connector.proposal_effect(made, client)
    assert effect["controls_after"]["revoke_key"] is True and effect["mission_requirement_met"] is True
    env.notes.read("key-staff")  # a new event: monitoring goes on, and the proposal still holds (Q12)
    assert asyncio.run(env.connector.proposal_current(made, report, client)) is True
    env.notes.restricted = True  # a control changed outside Bounded Response: now it doesn't
    assert asyncio.run(env.connector.proposal_current(made, report, client)) is False


def test_an_own_control_explains_the_denials_after_it(tmp_path):
    env = connected(tmp_path)
    result = env.notes.contract.handle(
        "POST", "/controls/block_export_destination", {"Authorization": "Bearer notes-control-token-9876543210"},
        ('{"operation_id": "OP-0000000000D1", "target": "export.example.test", "run_id": "%s"}'
         % env.notes.contract.run_id).encode())[1]
    env.notes.export(512)
    events = env.connector.scanner().scan(env.connector.reader())["events"]
    denied = [{"id": e["event_id"], "event": e, "rule": "N1"} for e in events if e["outcome"] == "denied"]
    mark = int(result["control_event_id"].split("-")[1])
    assert env.connector.contained(denied, {"block_export_destination": mark}, None) == ["block_export_destination"]
    assert env.connector.contained(denied, {"revoke_key": mark}, None) is None
    allowed = [{"id": e["event_id"], "event": e, "rule": "N1"} for e in events if e["event_type"] == "control_changed"]
    assert env.connector.contained(allowed, {"block_export_destination": mark}, None) is None
