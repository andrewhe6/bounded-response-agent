"""A system that misbehaves (RUN-4), offline: the notes service behind tests/support/faulty_system.py, reached over
loopback HTTP by the contract connector's own transport.

Answers that time out, come slowly, are oversized or malformed; a contract or a deployment that changes during a
run; a restart during a control; a `/controls` that disagrees with the events. Each answer is the one the safety
boundaries give (beside T3, T6 and T20's tests): a read that fails is named with its fix and never guessed at, the
next scan goes on from where the last good one stopped, a control is never sent twice, an uncertain one is looked
up, and an outcome nobody can confirm is never called verified.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from contract_runs import journaled, keyops_upload, proposed
from faulty_system import notes_over_http
from integrations.contract import client as contract_client
from integrations.contract.client import ContractProblem
from integrations.contract.executor import Stopped
from product.grants import GrantAuthority
from product.runtime_store import RuntimeJournal

FAST = 0.5  # the client's timeout in these tests, so an answer that never comes costs half a second


def execute(env, made, report, client, tmp_path, *, before_write=None):
    grants = GrantAuthority(env.connector.grant_checks())
    grant = asyncio.run(grants.issue(made, report, client))
    assert grant is not None
    executor = env.connector.executor(grants, RuntimeJournal(tmp_path / "journal"), before_write)
    return asyncio.run(executor.execute(grant, made, report, client)), grants, grant


@pytest.fixture
def system(tmp_path, monkeypatch):
    monkeypatch.setattr(contract_client, "TIMEOUT", FAST)
    with notes_over_http(tmp_path) as env:
        env.scanner, env.reader = env.connector.scanner(), env.connector.reader()
        env.scan = lambda: env.scanner.scan(env.reader)
        yield env


def refused(env, kind: str) -> ContractProblem:
    with pytest.raises(ContractProblem) as stopped:
        env.scan()
    assert stopped.value.kind == kind, stopped.value
    assert env.connector.read_problem(stopped.value).fix  # the watch shows what to do about it
    return stopped.value


def ids(scan) -> list[str]:
    return [event["event_id"] for event in scan["new"]]


# ----- answers that time out, come slowly, are oversized or malformed -----

def test_an_answer_that_never_comes_is_named_and_the_next_scan_goes_on(system):
    system.notes.read("key-staff")
    assert ids(system.scan()) == ["nts-000001", "nts-000002"]
    system.notes.read("key-ops")
    system.faulty.fault("/events", "timeout")
    started = time.monotonic()
    refused(system, "unreachable")
    assert time.monotonic() - started < FAST + 2  # bounded by the client's timeout, never waited out
    after = system.scan()  # from where the last good scan stopped: nothing skipped, nothing read twice
    assert ids(after) == ["nts-000003", "nts-000004"] and after["complete"] and not after["gap"]


def test_a_slow_answer_within_the_timeout_is_read(system):
    system.notes.read("key-staff")
    system.faulty.fault("/health", "slow", seconds=FAST / 3)
    assert system.scan()["complete"]


@pytest.mark.parametrize("route,kind,words", [
    ("/health", "oversized", "size limit"),
    ("/controls", "malformed", "outside the agent contract"),
    ("/ready", "off_contract", "outside the agent contract"),
    ("/events", "off_contract", "outside the agent contract"),
])
def test_an_oversized_or_malformed_answer_is_refused_never_guessed_at(system, route, kind, words):
    system.notes.read("key-staff")
    system.faulty.fault(route, kind)
    assert words in str(refused(system, "invalid"))
    assert system.scan()["complete"]  # the next good answer is read as usual


@pytest.mark.parametrize("route,kind", [("/capabilities", "reset"), ("/events", "error"), ("/ready", "timeout")])
def test_a_closed_connection_or_a_server_error_is_unreachable(system, route, kind):
    system.faulty.fault(route, kind)
    refused(system, "unreachable")


def test_counters_that_fail_only_quiet_the_detector(system):
    system.faulty.fault("/metrics", "error")
    scan = system.scan()
    assert scan["metrics"] is None and scan["complete"]


# ----- a contract or a deployment that changes during a run -----

def test_a_contract_major_that_changes_during_a_run_is_refused_until_it_comes_back(system):
    system.scan()
    system.faulty.rewrite("/ready", lambda answer: {**answer, "contract_version": "2.0.0"})
    refused(system, "invalid")  # a MAJOR this build doesn't read is outside the contract it checks against
    system.faulty.rewrite("/ready", None)
    assert system.scan()["complete"]


def test_a_contract_that_changes_its_actions_during_a_run_is_checked_again(system):
    system.scan()
    system.faulty.rewrite("/ready", lambda answer: {**answer, "contract_version": "1.9.0"})
    system.faulty.rewrite("/capabilities", lambda answer: {**answer, "actions": answer["actions"][1:]})
    assert "differ from its pinned manifest" in str(refused(system, "incompatible"))


def test_a_new_deployment_with_the_same_run_is_read_as_a_new_system(system):
    system.notes.read("key-staff")
    assert system.scan()["run_changed"] is True
    moved = lambda answer: {**answer, "deployment_id": "notes-dep-0002"}  # noqa: E731
    for route in ("/ready", "/capabilities", "/events", "/controls", "/health", "/metrics"):
        system.faulty.rewrite(route, moved)
    scan = system.scan()
    assert scan["run_changed"] is True and ids(scan) == ["nts-000001", "nts-000002"]  # its events read again
    assert system.faulty.sent("GET", "/capabilities") == 2  # and its actions checked again


def test_answers_that_name_two_deployments_in_one_scan_are_refused(system):
    system.scan()
    system.faulty.rewrite("/controls", lambda answer: {**answer, "deployment_id": "notes-dep-0002"})
    assert "deployment" in str(refused(system, "between_runs"))


# ----- a restart during a control -----

def test_a_control_whose_answer_is_lost_is_looked_up_and_never_sent_again(system, tmp_path):
    made, report, client = proposed(system, "revoke_key", "key-ops", keyops_upload(system))
    system.faulty.fault("/controls/revoke_key", "applied_then_lost", method="POST")
    result, *_ = execute(system, made, report, client, tmp_path, before_write=journaled("OP-00000000FA01")[0])
    assert result["status"] == "verified", result
    assert system.faulty.sent("POST", "/controls/revoke_key") == 1 and "key-ops" in system.notes.revoked
    assert system.faulty.sent("GET", "/operations/OP-00000000FA01") == 1


def test_a_system_that_restarts_as_a_control_arrives_gets_it_once_and_nothing_is_called_done(system, tmp_path):
    made, report, client = proposed(system, "revoke_key", "key-ops", keyops_upload(system))
    handle = system.faulty.handle

    def restarting(method, target, headers, body):
        if method == "POST" and target.startswith("/controls/"):
            system.notes.reset()  # the system restarts: a new run, which refuses the old run's control
        return handle(method, target, headers, body)
    system.faulty.handle = restarting
    result, *_ = execute(system, made, report, client, tmp_path, before_write=journaled("OP-00000000FA02")[0])
    assert result["status"] == "failed" and result["reason"] == "inconclusive_run_changed", result
    assert "Outcome unverified" in result["message"]
    assert system.faulty.sent("POST", "/controls/revoke_key") == 1 and not system.notes.revoked


def test_a_deployment_that_changes_during_a_control_stops_it_before_it_is_sent(system, tmp_path):
    made, report, client = proposed(system, "revoke_key", "key-ops", keyops_upload(system))
    grants = GrantAuthority(system.connector.grant_checks())
    grant = asyncio.run(grants.issue(made, report, client))
    executor = system.connector.executor(grants, RuntimeJournal(tmp_path / "journal"), journaled("OP-00000000FA03")[0])
    first = executor.snapshot

    async def then_redeployed(run):
        found = await first(run)  # the control's first read; then the system is deployed again, same run
        for route in ("/ready", "/events", "/controls", "/health"):
            system.faulty.rewrite(route, lambda answer: {**answer, "deployment_id": "notes-dep-0002"})
        return found
    executor.snapshot = then_redeployed
    result = asyncio.run(executor.execute(grant, made, report, client))
    # the grant's own check, or the control's next read, finds the other deployment: nothing is sent
    assert result["status"] in {"denied", "failed"} and result["control_took_effect"] is None, result
    assert system.faulty.sent("POST", "/controls/revoke_key") == 0 and not system.notes.revoked


def test_a_snapshot_whose_answers_name_two_deployments_stops(system, tmp_path):
    made, report, client = proposed(system, "revoke_key", "key-ops", keyops_upload(system))
    executor = system.connector.executor(GrantAuthority(system.connector.grant_checks()),
                                         RuntimeJournal(tmp_path / "journal"))
    assert asyncio.run(executor.snapshot(made["run_id"]))["deployment"] == "notes-dep-0001"
    system.faulty.rewrite("/health", lambda answer: {**answer, "deployment_id": "notes-dep-0002"})
    with pytest.raises(Stopped, match="inconclusive_run_changed"):
        asyncio.run(executor.snapshot(made["run_id"]))
    # nor is a grant issued on it: the proposal's check reads the same system
    assert asyncio.run(GrantAuthority(system.connector.grant_checks()).issue(made, report, client)) is None


# ----- a /controls that disagrees with the events -----

def test_controls_that_deny_what_the_events_show_make_the_outcome_unverified(system, tmp_path):
    made, report, client = proposed(system, "revoke_key", "key-ops", keyops_upload(system))

    def denies(answer):
        entry = answer["controls"]["revoke_key"]
        return {**answer, "controls": {**answer["controls"], "revoke_key": {**entry, "in_effect": False}}}
    system.faulty.rewrite("/controls", lambda answer: denies(answer) if system.notes.revoked else answer)
    result, *_ = execute(system, made, report, client, tmp_path, before_write=journaled("OP-00000000FA04")[0])
    assert result["status"] != "verified" and result["reason"] == "apply_failed", result
    assert system.faulty.sent("POST", "/controls/revoke_key") == 1


def test_a_proposal_on_evidence_whose_controls_disagree_gets_no_grant(system):
    def claims(answer):  # /controls says the flow was restricted by an event that is a key's use
        entry = answer["controls"]["restrict_export_flow"]
        return {**answer, "controls": {**answer["controls"], "restrict_export_flow": {
            **entry, "in_effect": True, "changed_event": "nts-000001"}}}
    system.faulty.rewrite("/controls", claims)
    made, report, client = proposed(system, "revoke_key", "key-ops", keyops_upload(system))
    assert asyncio.run(GrantAuthority(system.connector.grant_checks()).issue(made, report, client)) is None
    assert system.faulty.sent("POST", "/controls/revoke_key") == 0


def test_a_control_in_effect_with_no_event_of_it_is_a_gap_in_the_evidence(system):
    system.notes.read("key-staff")
    system.scan()

    def claims(answer):
        entry = answer["controls"]["restrict_export_flow"]
        return {**answer, "controls": {**answer["controls"], "restrict_export_flow": {
            **entry, "in_effect": True, "changed_event": "nts-000002"}}}
    system.faulty.rewrite("/controls", claims)
    system.notes.read("key-ops")
    scan = system.scan()
    assert scan["complete"] is False and scan["disagreements"] == ["restrict_export_flow"]
    assert "restrict_export_flow" not in scan["control_events"]  # never counted as anyone's change
    assert scan["controls"]["restrict_export_flow"]["in_effect"] is True
