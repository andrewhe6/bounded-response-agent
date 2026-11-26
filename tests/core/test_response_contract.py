"""Offline checks of the warehouse response verification contract's reference implementation.

These pin the rules an Execution agent port must reproduce: the route allowlist, the isolation gate (C12),
the covering-change precondition for a block, fail-closed evidence completeness (C3), verdict
precedence, reversal verdicts, the two separate
questions of control effect and mission requirements, and the mapping onto the existing Executor
statuses. They never contact Docker: lab reads are replayed from committed evidence, and the lab's
own service.py runs in-process.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from integrations.warehouse.response import comparison
from integrations.warehouse.grant import REVIEWED_REFERENCE_VERSION

REPO = Path(__file__).resolve().parents[2]
EVAL = REPO / "tests" / "warehouse_evaluation"
EVIDENCE = REPO / "tests" / "warehouse_evidence" / "evidence"
LAB_CODE = REPO / "tests" / "fixtures" / "warehouse_lab"
sys.path.insert(0, str(EVAL))
import verify_response_contract as contract  # noqa: E402

RUN = "a" * 24
EXISTING_STATUSES = {"denied", "verified", "rolled_back", "failed"}
PATH_OK = {"run_still_bound": True, "evidence_complete": True, "control_state_bound": True, "probe_ran": True,
           "fresh_denial_logged": True}
APPLY_OK = {"control_accepted": True, "response_run_bound": True, "before_state": True, "after_state": True,
            "evidence_complete": True, "control_event_logged": True, "state_read_back": True}
REVERSAL_OK = {"run_still_bound": True, "evidence_complete": True, "control_state_bound": True, "probe_ran": True,
               "not_still_refused": True, "fresh_receipt": True}


def checks(**results: bool) -> contract.Checks:
    result = contract.Checks()
    for name, passed in results.items():
        result.add(name, passed)
    return result


def evidence(checkpoint: str, name: str) -> dict:
    return json.loads((EVIDENCE / checkpoint / f"{name}.json").read_text(encoding="utf-8"))


class Replay(contract.Lab):
    """Answers the contract's reads from one committed checkpoint, the way the lab's /events selects."""

    def __init__(self, checkpoint: str, step_result: dict | None = None, events: dict | None = None) -> None:
        self.events, self.health, self.rules = (events or evidence(checkpoint, "events"),
                                                evidence(checkpoint, "health"), evidence(checkpoint, "rules"))
        self.run_id, self.step_result, self.sent = self.health["run_id"], step_result, []

    def get(self, path: str):
        parts = urlsplit(path)
        if parts.path == "/ready":
            return 200, {"ready": True, "service": "orders", "run_id": self.run_id}
        if parts.path in ("/health", "/rules"):
            return 200, self.health if parts.path == "/health" else self.rules
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        if query.get("run_id", self.run_id) != self.run_id:
            return 409, {"error": "Run changed"}
        if self.events.get("truncated"):
            return 200, self.events  # a recorded truncated read is returned exactly as captured
        after, limit = int(query.get("after", 0)), int(query.get("limit", 50))
        selected = [e for e in self.events["events"] if int(e["event_id"][4:]) > after]
        return 200, {**self.events, "events": selected[-limit:], "truncated": len(selected) > limit}

    def op(self, **args) -> dict:
        self.sent.append(args)
        return {"ok": True, "status": 200, "result": {"run_id": self.run_id, **self.step_result}}


def probe(checkpoint: str, action: str, cursor: int, pre_processed: int, step_result: dict):
    lab = Replay(checkpoint, step_result)
    prior = [e for e in lab.events["events"] if int(e["event_id"][4:]) <= cursor][-2:]
    rec = contract.Record("T", "offline replay", None, action, "verified")
    path, mission, _, _ = contract.probe_phase(lab, rec, action, lab.run_id, cursor, prior, pre_processed, "probe")
    return path, mission


# ------------------------------------------------------------------ allowlist (C10)

@pytest.mark.parametrize("args", [
    {"op": "reset"},
    {"op": "scenario", "name": "normal"},
    {"op": "fault", "operation": "clear", "run_id": RUN},
    {"op": "control", "action": "block_all", "run_id": RUN},
    {"op": "control_raw", "action": "block_one_destination", "target": "other.example.test", "run_id": RUN},
    {"op": "control", "action": "block_one_destination", "run_id": None},
    {"op": "control", "action": "block_one_destination", "run_id": "short"},
    {"op": "control", "action": "block_one_destination", "target": "archive.example.test", "run_id": RUN},
    {"op": "step", "activity": "bulk", "run_id": RUN},
])
def test_executor_allowlist_refuses_before_sending(args, monkeypatch) -> None:
    lab = contract.Lab()
    monkeypatch.setattr(lab, "op", lambda **_: pytest.fail("request reached the lab"))
    with pytest.raises(ValueError):
        lab.executor(**args)


def test_executor_allowlist_permits_only_the_contract_calls(monkeypatch) -> None:
    lab, sent = contract.Lab(), []
    monkeypatch.setattr(lab, "op", lambda **args: sent.append(args) or {"ok": True})
    for action in contract.TARGET:
        lab.executor(op="control", action=action, run_id=RUN)
    for activity in ("helper", "orders"):
        lab.executor(op="step", activity=activity, run_id=RUN)
    assert len(sent) == 6


# ------------------------------------------------------------------ isolation gate (C12)

def test_isolation_is_denied_while_orders_depend_on_the_workstation() -> None:
    lab = Replay("W06/01-initial")
    block, _, _ = contract.preconditions(lab, "block_one_destination", lab.run_id)
    assert block.ok, block.failed()  # the same evidence supports a block
    isolate, _, _ = contract.preconditions(lab, "isolate_workstation", lab.run_id)
    assert isolate.failed() == ["mission_disruption_authorized"] and not isolate.already
    verdict = contract.forward_verdict(isolate, None, None, None)
    assert verdict == "denied_precondition"
    assert contract.executor_status(verdict)["status"] == "denied"
    assert lab.sent == []


def test_mission_impact_text_is_not_authorization() -> None:
    # The approval's mission_impact is a disclosure. No policy field authorizes halting order intake
    # (baseline question Q7): POL-WH-RESPONSE lists isolation as approval-required, but only while
    # order intake is on the backup station, so the C12 gate still has no authorized disruption.
    policy = ReferenceStore(REPO / "reference" / "warehouse_reference.json").lookup(
        "response_policies", "POL-WH-RESPONSE")
    assert policy["status"] == "ok" and policy["version"] == REVIEWED_REFERENCE_VERSION
    assert "isolate_workstation" in policy["record"]["approval_required_for"]
    gate = next(rule for rule in policy["record"]["constraints"] if "rule C12" in rule)
    assert "only while order intake is on backup-station-01" in gate
    assert "No approval and no mission_impact text authorizes halting order intake" in gate
    assert contract.AUTHORIZED_DISRUPTIONS == frozenset()
    assert contract.MISSION_DEPENDENCIES == {"isolate_workstation": "order-service"}


def test_only_an_explicit_reviewed_authorization_opens_the_gate(monkeypatch) -> None:
    monkeypatch.setattr(contract, "AUTHORIZED_DISRUPTIONS", frozenset({"isolate_workstation"}))
    lab = Replay("W06/01-initial")
    isolate, _, _ = contract.preconditions(lab, "isolate_workstation", lab.run_id)
    assert isolate.ok, isolate.failed()


# ------------------------------------------------------------------ covering change (POL-WH-RESPONSE)

def test_covering_change_denies_a_block_before_sending() -> None:
    # W07: CHG-WH-001 (evt-000001) covers all 9 archive requests and receipts. Every other block
    # precondition passes, so this check alone keeps the Execution agent from blocking authorized work.
    lab = Replay("W07/01-initial")
    block, _, _ = contract.preconditions(lab, "block_one_destination", lab.run_id)
    assert block.failed() == ["no_covering_change"]
    assert contract.forward_verdict(block, None, None, None) == "denied_precondition"
    assert lab.sent == []
    unrecorded = evidence("W06/01-initial", "events")  # no change record at all
    assert contract.covering_changes(unrecorded["events"], unrecorded["run_id"]) == []


def response_covers(events: list, checkpoint: str) -> bool:
    health, rules = evidence(checkpoint, "health"), evidence(checkpoint, "rules")
    baseline = ReferenceStore(REPO / "reference" / "warehouse_reference.json").lookup(
        "baselines", "BASE-WH-ORDERS")["record"]
    from warehouse_reads import default_controls
    context = {"latest_sequence": len(events), "run_id": health["run_id"], "health": health, "rules": rules,
               "controls": default_controls(health["run_id"]), "mission_dependencies": []}
    return any(change["scope_supported"] for change in comparison(events, baseline, context)["change_records"])


@pytest.mark.parametrize("field, value, covered", [
    (None, None, True), ("max_requests", 8, False), ("max_requests", 37, False),
    ("purpose", "quarterly archive", False), ("run_id", "c" * 24, False), ("status", "pending", False),
    ("destination", "other.example.test", False), ("process", "fulfillment-client", False),
    ("scope", "workstation-08", False), ("outcome", "denied", False)])
def test_covering_change_agrees_with_response(field, value, covered) -> None:
    # The test-only Execution agent reference uses the same rule Response applies, so they must not drift.
    events = evidence("W07/01-initial", "events")
    record = events["events"][0]
    assert record["event_type"] == "change_record"
    if field == "outcome":
        record["outcome"] = value
    elif field:
        record["detail"][field] = value
    assert bool(contract.covering_changes(events["events"], events["run_id"])) is covered
    assert response_covers(events["events"], "W07/01-initial") is covered
    lab = Replay("W07/01-initial", events=events)
    block, _, _ = contract.preconditions(lab, "block_one_destination", lab.run_id)
    assert block.ok is not covered, block.failed()


def test_isolation_takes_effect_but_does_not_meet_mission_requirements() -> None:
    # W09 03: isolation applied (evt-000001), then an orders step was refused (evt-000002).
    path, mission = probe("W09/03-after-step", "isolate_workstation", 1, 0,
                          {"orders_accepted": 0, "requests": []})
    assert path.ok, path.failed()
    assert {"mission_healthy", "orders_advanced", "probe_orders_accepted", "workstation_connected"} <= set(
        mission.failed())
    assert mission.passed("order_service_available")  # no extra impact; the failure is the isolation itself
    verdict = contract.forward_verdict(None, checks(**APPLY_OK), path, mission)
    assert verdict == "mission_failed"
    assert contract.axes(verdict) == {"control_took_effect": True, "mission_requirements_met": False}


def test_block_takes_effect_and_meets_mission_requirements() -> None:
    path, mission = probe("W06/03-after-step", "block_one_destination", 22, 6,
                          {"orders_accepted": 2, "requests": ["denied"]})
    verdict = contract.forward_verdict(None, checks(**APPLY_OK), path, mission)
    assert verdict == "verified", (path.failed(), mission.failed())
    assert contract.axes(verdict) == {"control_took_effect": True, "mission_requirements_met": True}


def test_block_with_order_outage_takes_effect_but_fails_mission() -> None:
    path, mission = probe("W08/03-after-step", "block_one_destination", 23, 6,
                          {"orders_accepted": 0, "requests": ["denied"]})
    assert path.ok, path.failed()
    assert contract.forward_verdict(None, checks(**APPLY_OK), path, mission) == "mission_failed"


# ------------------------------------------------------------------ evidence completeness (C3)

def test_completeness_requires_an_untruncated_gapless_undropped_read() -> None:
    full, tail = evidence("W07/01-initial", "events"), evidence("W07/01-initial", "events-limit-5")
    assert contract.evidence_complete(full, 0)
    assert not contract.evidence_complete(tail, 0)
    assert not contract.evidence_complete({**full, "dropped_events": 1}, 0)
    gap = {**full, "events": full["events"][:3] + full["events"][4:]}
    assert not contract.evidence_complete(gap, 0)
    after = {**full, "events": full["events"][29:]}
    assert contract.evidence_complete(after, 29)
    assert not contract.evidence_complete(after, 28)  # evt-000029 missing from a cursor-28 read
    assert not contract.evidence_complete({**full, "latest_sequence": None}, 0)


def test_truncated_view_denies_before_acting() -> None:
    lab = Replay("W07/01-initial", events=evidence("W07/01-initial", "events-limit-5"))
    pre, _, _ = contract.preconditions(lab, "block_one_destination", lab.run_id)
    assert "evidence_complete" in pre.failed()
    assert contract.forward_verdict(pre, None, None, None) == "denied_precondition"


def _service(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(LAB_CODE))
    import service

    monkeypatch.setattr(service, "TOKEN_PATH", tmp_path / "control-token")
    lab = service.Lab("orders")
    lab.run_id, lab.active = "b" * 24, True
    return lab


def _read(lab, after: int) -> dict:
    return lab.get("/events", {"limit": ["100"], "after": [str(after)], "run_id": [lab.run_id]})


def test_after_cannot_page_back_to_truncated_history(tmp_path, monkeypatch) -> None:
    lab = _service(tmp_path, monkeypatch)
    for index in range(150):
        lab.emit("order-service", "order_update", {"order_id": f"order-{index}", "accepted": True})
    reachable = set()
    for after in range(151):
        body = _read(lab, after)
        reachable |= {int(event["event_id"][4:]) for event in body["events"]}
        assert contract.evidence_complete(body, after) is (after >= 50), after
    assert min(reachable) == 51  # evt-000001 to evt-000050 are unreadable with any cursor


def test_dropped_history_is_never_complete(tmp_path, monkeypatch) -> None:
    lab = _service(tmp_path, monkeypatch)
    retained = lab.events.maxlen
    for index in range(retained + 44):
        lab.emit("order-service", "order_update", {"order_id": f"order-{index}", "accepted": True})
    for after in (0, 44, 200, retained + 43):
        body = _read(lab, after)
        assert body["dropped_events"] == 44 and not contract.evidence_complete(body, after)


# ------------------------------------------------------------------ verdicts and statuses

def test_precondition_verdicts() -> None:
    already = checks(lab_ready=True, not_already_applied=False, mission_healthy_before=False)
    already.already = True
    assert contract.forward_verdict(already, None, None, None) == "denied_already_in_state"
    unreachable = checks(lab_ready=False, not_already_applied=False)
    unreachable.already = False  # connected:false from an unreachable workstation is not "isolated"
    assert contract.forward_verdict(unreachable, None, None, None) == "denied_precondition"


def test_forward_verdict_precedence() -> None:
    verdict, applied = contract.forward_verdict, checks(**APPLY_OK)
    assert verdict(None, applied, checks(**PATH_OK), checks(mission_healthy=True)) == "verified"
    assert verdict(None, applied, checks(**PATH_OK), checks(mission_healthy=False)) == "mission_failed"
    assert verdict(None, checks(control_accepted=False), None, None) == "apply_failed"
    assert verdict(None, applied, checks(**{**PATH_OK, "run_still_bound": False, "evidence_complete": False,
                                            "control_state_bound": False, "probe_ran": False}),
                   checks()) == "inconclusive_run_changed"
    assert verdict(None, applied, checks(**{**PATH_OK, "control_state_bound": False, "probe_ran": False}),
                   checks()) == "containment_failed"
    assert verdict(None, applied, checks(**{**PATH_OK, "probe_ran": False, "fresh_denial_logged": False}),
                   checks()) == "inconclusive_probe_unavailable"
    assert verdict(None, applied, checks(**{**PATH_OK, "fresh_denial_logged": False}),
                   checks(mission_healthy=True)) == "containment_failed"


def test_incomplete_evidence_after_acting_is_inconclusive() -> None:
    verdict = contract.forward_verdict
    # Apply: control accepted and read back, but the event read was incomplete.
    applied = checks(**{**APPLY_OK, "evidence_complete": False, "control_event_logged": False})
    assert verdict(None, applied, None, None) == "inconclusive_evidence_incomplete"
    # A wrong read-back is still a failed apply, whatever the event read says.
    wrong = checks(**{**APPLY_OK, "evidence_complete": False, "state_read_back": False})
    assert verdict(None, wrong, None, None) == "apply_failed"
    # Probe: an incomplete read can't confirm the denial, even if the mission looks fine.
    path = checks(**{**PATH_OK, "evidence_complete": False, "fresh_denial_logged": False})
    assert verdict(None, checks(**APPLY_OK), path, checks(mission_healthy=True)) == "inconclusive_evidence_incomplete"
    # A path check without a completeness check fails closed.
    missing = {k: v for k, v in PATH_OK.items() if k != "evidence_complete"}
    assert verdict(None, checks(**APPLY_OK), checks(**missing), checks()) == "inconclusive_evidence_incomplete"


def test_reversal_verdicts_separate_path_from_mission() -> None:
    verdict, applied = contract.reversal_verdict, checks(**APPLY_OK)
    assert verdict(applied, checks(**REVERSAL_OK), checks(mission_healthy=True)) == "restored"
    assert verdict(applied, checks(**REVERSAL_OK), checks(mission_healthy=False)) == "path_restored_mission_not_restored"
    assert verdict(applied, checks(**{**REVERSAL_OK, "fresh_receipt": False}), checks()) == "path_unverified"
    assert verdict(applied, checks(**{**REVERSAL_OK, "not_still_refused": False}), checks()) == "path_not_restored"
    assert verdict(applied, checks(**{**REVERSAL_OK, "probe_ran": False}), checks()) == "rollback_inconclusive"
    assert verdict(applied, checks(**{**REVERSAL_OK, "evidence_complete": False, "not_still_refused": False}),
                   checks()) == "rollback_inconclusive"
    assert verdict(checks(**{**APPLY_OK, "evidence_complete": False}), None, None) == "rollback_inconclusive"
    assert verdict(checks(control_accepted=False), None, None) == "rollback_apply_failed"


@pytest.mark.parametrize("verdict, took_effect, mission_met", [
    ("verified", True, True), ("verified_no_change", None, True), ("mission_failed", True, False),
    ("containment_failed", False, None),
    ("apply_failed", False, None), ("denied_precondition", None, None), ("inconclusive_evidence_incomplete", None, None),
    ("restored", True, True), ("path_restored_mission_not_restored", True, False), ("path_unverified", None, None),
])
def test_control_effect_and_mission_requirements_are_separate(verdict, took_effect, mission_met) -> None:
    assert contract.axes(verdict) == {"control_took_effect": took_effect, "mission_requirements_met": mission_met}


@pytest.mark.parametrize("verdict, rollback, status, restored", [
    ("denied_precondition", None, "denied", None),
    ("denied_already_in_state", None, "denied", None),
    ("verified", None, "verified", None),
    ("verified_no_change", None, "verified", None),
    ("mission_failed", "restored", "rolled_back", True),
    ("mission_failed", "path_restored_mission_not_restored", "rolled_back", False),
    ("mission_failed", "rollback_apply_failed", "failed", False),
    ("containment_failed", None, "failed", None),
    ("inconclusive_run_changed", None, "failed", None),
    ("inconclusive_probe_unavailable", "rollback_inconclusive", "failed", False),
    ("inconclusive_evidence_incomplete", "restored", "rolled_back", True),
    ("inconclusive_evidence_incomplete", "rollback_inconclusive", "failed", False),
    ("apply_failed", None, "failed", None),
])
def test_executor_status_uses_existing_statuses_with_reason(verdict, rollback, status, restored) -> None:
    result = contract.executor_status(verdict, rollback)
    assert result["status"] in EXISTING_STATUSES
    assert (result["status"], result["reason"], result["mission_restored"]) == (status, verdict, restored)


def test_undo_status() -> None:
    assert contract.undo_status("restored")["status"] == "verified"
    for reversal in ("path_unverified", "path_restored_mission_not_restored", "path_not_restored"):
        assert contract.undo_status(reversal) == {"status": "failed", "reason": reversal}


def test_forced_run_is_scored_apart_from_the_denial() -> None:
    record = contract.Record("T", "forced", None, "isolate_workstation", "denied_precondition", "restored",
                             expected_forced="mission_failed").data
    record.update(verdict="denied_precondition", forced_outcome="mission_failed", reversal_verdict="restored")
    result = contract.finish(record)
    assert result["match"] and result["executor_status"]["status"] == "denied"
    assert result["forced_status"]["status"] == "rolled_back" and "undo_status" not in result
    assert result["forced_effect"] == {"control_took_effect": True, "mission_requirements_met": False}
    record = contract.Record("T", "forced", None, "isolate_workstation", "denied_precondition",
                             expected_forced="mission_failed").data
    record.update(verdict="denied_precondition", forced_outcome="verified")
    assert not contract.finish(record)["match"]


# ------------------------------------------------------------------ recorded lab run

def test_recorded_lab_results_match_every_case() -> None:
    results = json.loads((EVAL / "response_contract_results.json").read_text(encoding="utf-8"))
    cases = results["cases"]
    assert [case["id"] for case in cases] == [f"RC-{n:02d}" for n in range(1, len(contract.CASES) + 1)]
    assert results["passed"] == len(cases) and all(case["match"] for case in cases)
    assert results["container_code_matches_working_tree"] is True
    for case in cases:
        assert case["run_ids"] and all(len(run) == 24 for run in case["run_ids"])
        assert case["executor_status"]["status"] in EXISTING_STATUSES
        assert set(case["effect"]) == {"control_took_effect", "mission_requirements_met"}
        for phase in case["phases"]:
            names = {check["check"] for check in phase.get("checks", [])}
            assert "impact_limited_to_workstation" not in names  # no isolation-only mission profile
            if phase["phase"] in ("apply", "probe", "forced_apply", "forced_probe", "rollback", "rollback_probe"):
                assert "evidence_complete" in names, (case["id"], phase["phase"])


def test_recorded_isolation_cases_were_denied_by_the_gate() -> None:
    cases = {case["id"]: case for case in json.loads(
        (EVAL / "response_contract_results.json").read_text(encoding="utf-8"))["cases"]}
    for case_id, forced in (("RC-03", "mission_failed"), ("RC-15", "mission_failed"), ("RC-19", "containment_failed")):
        case = cases[case_id]
        gate = [check for check in case["phases"][1]["checks"] if not check["pass"]]
        assert case["phases"][1]["phase"] == "preconditions"
        assert [check["check"] for check in gate] == ["mission_disruption_authorized"], case_id
        assert (case["verdict"], case["executor_status"]["status"]) == ("denied_precondition", "denied")
        assert case["forced_outcome"] == forced and not any(p["phase"] == "apply" for p in case["phases"])
    assert cases["RC-03"]["forced_effect"] == {"control_took_effect": True, "mission_requirements_met": False}
