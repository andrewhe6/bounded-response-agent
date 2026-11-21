"""Declarative verification and reconciliation (O8): the contract executor, over the notes service.

One approved control is applied once, verified by its own control event, the readback, the
manifest's probe and the mission, and rolled back once when that fails. A lost answer is looked up,
never resent; a stop in the middle of an execution is reconciled through `/operations/{id}`. An
operator-approved undo and a repair run the same way.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from contract_fixture import connected
from fakes import FakeModel, final, final_report, proposal, settings
from integrations.contract.client import ContractProblem
from integrations.contract.executor import derived
from notes_system import FLOW
from product.response import ResponseRunner
from product.grants import GrantAuthority
from product.investigation import InvestigationRunner
from product.runtime_store import RuntimeJournal


def proposed(env, action, target, event_ids):
    """A real proposal: the notes capture, an Investigation report, and Response choosing `action`."""
    async def run():
        investigation = await env.connector.capture(5)
        report = (await InvestigationRunner(FakeModel(final_report(event_ids=event_ids, reference_ids=["BASE-NOTES"])),
                                      investigation, settings()).run(run_id=investigation.run_id))["report"]
        client = await env.connector.response_capture(5, end=report["window_end"])
        chosen = proposal(action=action, target=target, event_ids=event_ids,
                          reference_ids=["BASE-NOTES", "POL-NOTES-RESPONSE"])
        chosen["alternatives"] = [{"action": other, "tradeoff": f"Synthetic impact of {other}"}
                                  for other in env.connector.profile.actions if other != action]
        result = await ResponseRunner(FakeModel(final(chosen)), client, settings()).run(
            report=report, evidence_digest=client.digest())
        assert result["status"] == "completed", result
        return result["proposal"], report, client
    return asyncio.run(run())


def journaled(operation_id="OP-00000000AB01"):
    """The operations journal's dispatch hook: records each write it is asked to allow."""
    sent = []

    def before_write(action, sequence):
        sent.append((action, sequence))
        return True
    before_write.operation_id = operation_id
    return before_write, sent


def execute(env, made, report, client, tmp_path, *, before_write=None):
    grants = GrantAuthority(env.connector.grant_checks())
    grant = asyncio.run(grants.issue(made, report, client))
    assert grant is not None
    executor = env.connector.executor(grants, RuntimeJournal(tmp_path / "journal"), before_write)
    return asyncio.run(executor.execute(grant, made, report, client)), grants, grant


def keyops_upload(env):
    env.notes.export(4096, process="sync-script", account="key-ops", destination="elsewhere.example.test")
    return ["nts-000001"]


def test_an_approved_control_is_applied_once_and_verified(tmp_path):
    env = connected(tmp_path)
    made, report, client = proposed(env, "revoke_key", "key-ops", keyops_upload(env))
    before_write, sent = journaled()
    result, grants, grant = execute(env, made, report, client, tmp_path, before_write=before_write)
    assert result["status"] == "verified", result
    assert result["control_took_effect"] is True and result["mission_requirements_met"] is True
    assert "key-ops" in env.notes.revoked and sent == [("revoke_key", 1)]
    changed = [e for e in env.notes.contract._events if e["event_type"] == "control_changed"]
    assert [e["detail"]["operation_id"] for e in changed] == ["OP-00000000AB01"]
    assert result["control_event_id"] == changed[0]["event_id"]
    # The grant was one-use; the connector's lookup now says the control is applied.
    assert asyncio.run(grants.consume(grant, made, report, client)) is False
    found = asyncio.run(env.connector.lookup({"operation_id": "OP-00000000AB01", "dispatches": [{}]}))
    assert found["verdict"] == "applied"


def test_a_control_that_doesnt_take_effect_is_rolled_back_once(tmp_path):
    env = connected(tmp_path)
    made, report, client = proposed(env, "revoke_key", "key-ops", keyops_upload(env))

    def leaky(key, note="note-0001"):  # the key keeps working: the revocation doesn't take
        env.notes.contract.record("key_use", "notes-api", "allowed", key=key, operation="read")
        return "allowed"
    env.notes.read = leaky
    before_write, sent = journaled("OP-00000000AB02")
    result, *_ = execute(env, made, report, client, tmp_path, before_write=before_write)
    assert result["status"] == "rolled_back" and result["reason"] == "containment_failed", result
    assert result["control_took_effect"] is False and result["rollback"] == "restored"
    assert [action for action, _ in sent] == ["revoke_key", "restore_key"]  # one write, one rollback
    found = asyncio.run(env.connector.lookup({"operation_id": "OP-00000000AB02", "dispatches": [{}, {}]}))
    assert found["verdict"] == "reversed"


def test_a_lost_answer_is_looked_up_never_resent(tmp_path):
    env = connected(tmp_path)
    made, report, client = proposed(env, "revoke_key", "key-ops", keyops_upload(env))
    posts, original = [], env.connector.client.transport

    def flaky(method, url, headers, body):
        status, answer = original(method, url, headers, body)
        if method == "POST" and "/controls/" in url:
            posts.append(url)
            raise ContractProblem("unreachable", "The answer was lost.")
        return status, answer
    env.connector.client.transport = flaky
    result, *_ = execute(env, made, report, client, tmp_path, before_write=journaled("OP-00000000AB03")[0])
    assert result["status"] == "verified", result
    assert len(posts) == 1 and "key-ops" in env.notes.revoked


def test_a_stop_mid_execution_is_reconciled_through_the_system(tmp_path):
    env = connected(tmp_path)
    made, report, client = proposed(env, "revoke_key", "key-ops", keyops_upload(env))
    original = env.connector.client.transport

    def stops_after_the_write(method, url, headers, body):
        answer = original(method, url, headers, body)
        if method == "POST" and "/controls/" in url:
            raise KeyboardInterrupt  # the server stopped right after the system applied it
        return answer
    env.connector.client.transport = stops_after_the_write
    grants = GrantAuthority(env.connector.grant_checks())
    grant = asyncio.run(grants.issue(made, report, client))
    executor = env.connector.executor(grants, RuntimeJournal(tmp_path / "j"), journaled("OP-00000000AB04")[0])
    with pytest.raises(KeyboardInterrupt):
        asyncio.run(executor.execute(grant, made, report, client))
    env.connector.client.transport = original
    found = asyncio.run(env.connector.lookup({"operation_id": "OP-00000000AB04", "dispatches": [{}]}))
    assert found["verdict"] == "applied" and found["in_effect"] is True
    # An operation that never reached the system is not applied.
    assert asyncio.run(env.connector.lookup({"operation_id": "OP-00000000AB05", "dispatches": [{}]}))[
        "verdict"] == "not_applied"


def test_a_stale_proposal_gets_no_grant_and_writes_nothing(tmp_path):
    env = connected(tmp_path)
    made, report, client = proposed(env, "revoke_key", "key-ops", keyops_upload(env))
    env.notes.restricted = True  # the system's controls moved after the capture (a new event alone wouldn't: Q12)
    grants = GrantAuthority(env.connector.grant_checks())
    assert asyncio.run(grants.issue(made, report, client)) is None
    assert env.notes.revoked == set()


def test_an_approved_undo_and_a_repair(tmp_path):
    env = connected(tmp_path)
    made, report, client = proposed(env, "revoke_key", "key-ops", keyops_upload(env))
    result, grants, _ = execute(env, made, report, client, tmp_path, before_write=journaled("OP-00000000AB06")[0])
    expires = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    undo = {"mode": "contract", "kind": "rollback", "rollback_id": "RBK-0001", "action": "restore_key",
            "target": "key-ops", "reverses": "revoke_key", "run_id": made["run_id"],
            "control_event_id": result["control_event_id"], "expires_at": expires}
    references = env.connector.references()
    grant = grants.issue_rollback(undo, references)
    assert grant is not None
    executor = env.connector.executor(grants, RuntimeJournal(tmp_path / "j2"), journaled("OP-00000000AB07")[0])
    assert asyncio.run(executor.check_rollback(undo)) is None
    undone = asyncio.run(executor.rollback(grant, undo))
    assert undone["status"] == "restored", undone
    assert "key-ops" not in env.notes.revoked
    assert asyncio.run(executor.check_rollback(undo)) == "denied_foreign_control"  # the record no longer holds

    env.notes.crash_exporter()
    repair = {"mode": "contract", "kind": "repair", "rollback_id": "RPR-0001", "action": "restart_exporter",
              "target": "exporter", "reverses": None, "run_id": made["run_id"], "expires_at": expires}
    executor = env.connector.executor(grants, RuntimeJournal(tmp_path / "j3"), journaled("OP-00000000AB08")[0])
    assert asyncio.run(executor.check_repair(repair)) is None
    grant = grants.issue_repair(repair, references)
    repaired = asyncio.run(executor.repair(grant, repair))
    assert repaired["status"] == "restored", repaired
    assert env.notes.exporter_up is True
    assert asyncio.run(executor.check_repair(repair)) == "denied_not_failed"


def test_an_unpinned_manifest_never_gets_a_grant(tmp_path):
    import shutil
    folder = tmp_path / "manifests"
    from contract_fixture import MANIFESTS
    shutil.copytree(MANIFESTS, folder)
    (folder / "notes" / "reference.json").write_text(
        (folder / "notes" / "reference.json").read_text(encoding="utf-8").replace("Synthetic test data.", "Edited."),
        encoding="utf-8")
    env = connected(tmp_path, manifests=folder)
    made, report, client = proposed(env, "revoke_key", "key-ops", keyops_upload(env))
    assert asyncio.run(GrantAuthority(env.connector.grant_checks()).issue(made, report, client)) is None
    assert env.connector.restore_candidates({"run_id": made["run_id"]}, []) == []
    assert derived("OP-000000000001", "rollback") != derived("OP-000000000001", "probe")
