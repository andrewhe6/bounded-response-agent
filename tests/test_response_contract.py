"""Offline checks of the warehouse response verification contract's reference implementation.

These pin the rules an Executor port must reproduce: the route allowlist, verdict precedence,
reversal verdicts, and the mapping onto the existing Executor statuses. They never contact the lab.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parent / "warehouse_evaluation"
sys.path.insert(0, str(EVAL))
import verify_response_contract as contract  # noqa: E402

RUN = "a" * 24
EXISTING_STATUSES = {"denied", "verified", "rolled_back", "failed"}
PATH_OK = {"run_still_bound": True, "control_state_bound": True, "probe_ran": True, "fresh_denial_logged": True}
REVERSAL_OK = {"run_still_bound": True, "control_state_bound": True, "probe_ran": True,
               "not_still_refused": True, "fresh_receipt": True}


def checks(**results: bool) -> contract.Checks:
    result = contract.Checks()
    for name, passed in results.items():
        result.add(name, passed)
    return result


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


def test_precondition_verdicts() -> None:
    already = checks(lab_ready=True, not_already_applied=False, mission_healthy_before=False)
    already.already = True
    assert contract.forward_verdict(already, None, None, None) == "denied_already_in_state"
    unreachable = checks(lab_ready=False, not_already_applied=False)
    unreachable.already = False  # connected:false from an unreachable workstation is not "isolated"
    assert contract.forward_verdict(unreachable, None, None, None) == "denied_precondition"


def test_forward_verdict_precedence() -> None:
    verdict, applied = contract.forward_verdict, checks(control_accepted=True)
    assert verdict(None, applied, checks(**PATH_OK), checks(mission_healthy=True)) == "verified"
    assert verdict(None, applied, checks(**PATH_OK), checks(mission_healthy=False)) == "mission_failed"
    assert verdict(None, checks(control_accepted=False), None, None) == "apply_failed"
    assert verdict(None, applied, checks(**{**PATH_OK, "run_still_bound": False, "control_state_bound": False,
                                            "probe_ran": False}), checks()) == "inconclusive_run_changed"
    assert verdict(None, applied, checks(**{**PATH_OK, "control_state_bound": False, "probe_ran": False}),
                   checks()) == "containment_failed"
    assert verdict(None, applied, checks(**{**PATH_OK, "probe_ran": False, "fresh_denial_logged": False}),
                   checks()) == "inconclusive_probe_unavailable"
    assert verdict(None, applied, checks(**{**PATH_OK, "fresh_denial_logged": False}),
                   checks(mission_healthy=True)) == "containment_failed"


def test_reversal_verdicts_separate_path_from_mission() -> None:
    verdict, applied = contract.reversal_verdict, checks(control_accepted=True)
    assert verdict(applied, checks(**REVERSAL_OK), checks(mission_healthy=True)) == "restored"
    assert verdict(applied, checks(**REVERSAL_OK), checks(mission_healthy=False)) == "path_restored_mission_not_restored"
    assert verdict(applied, checks(**{**REVERSAL_OK, "fresh_receipt": False}), checks()) == "path_unverified"
    assert verdict(applied, checks(**{**REVERSAL_OK, "not_still_refused": False}), checks()) == "path_not_restored"
    assert verdict(applied, checks(**{**REVERSAL_OK, "probe_ran": False}), checks()) == "rollback_inconclusive"
    assert verdict(checks(control_accepted=False), None, None) == "rollback_apply_failed"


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


def test_recorded_lab_results_match_every_case() -> None:
    results = json.loads((EVAL / "response_contract_results.json").read_text(encoding="utf-8"))
    cases = results["cases"]
    assert [case["id"] for case in cases] == [f"RC-{n:02d}" for n in range(1, len(contract.CASES) + 1)]
    assert results["passed"] == len(cases) and all(case["match"] for case in cases)
    assert results["container_code_matches_working_tree"] is True
    for case in cases:
        assert case["run_ids"] and all(len(run) == 24 for run in case["run_ids"])
        assert case["executor_status"]["status"] in EXISTING_STATUSES
