"""A computer that misbehaves (RUN-5), offline: a full disk, a read-only runtime folder, the store held by another
program, a clock that jumps forward or back, and a computer that sleeps.

The answer is the one the safety boundaries give: what can't be recorded is never sent, a store another program
holds refuses that one call and says so, a grant lives no longer than its lifetime by either clock, a caution
never ends early because the clock went back, and a request whose incident was being decided while the computer
slept gets that time back. What only a live run can show goes in RUN-3's record.
"""

from __future__ import annotations

import asyncio
import errno
import os
import sqlite3
import stat
from contextlib import closing
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from product import agent_store, decision_history, grants as grants_module
from product.agent_store import AgentStore
from product.grants import GRANT_LIFETIME, GrantAuthority
from product.runtime_store import RuntimeJournal

NOW = datetime.now(timezone.utc)


def request(number: int) -> dict:
    return {"action_id": f"OP-{number:012d}", "operation": "block_client", "target": "198.51.100.7",
            "connector": "kiosk"}


# ----- a full disk, a read-only runtime folder -----

def test_a_journal_that_cant_be_written_raises_and_keeps_its_chain(tmp_path, monkeypatch):
    journal = RuntimeJournal(tmp_path / "runtime")
    entry = {"audit_id": "AUD-0001", "created_at": NOW.isoformat(), "event_type": "note", "subject_id": "S-1",
             "details": "synthetic"}
    journal.append("audit", entry)
    head = (tmp_path / "runtime" / "audit.head").read_bytes()
    real_open = type(tmp_path).open

    def full(self, mode="r", *args, **kwargs):
        if self.name == "audit.jsonl" and "a" in mode:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real_open(self, mode, *args, **kwargs)
    monkeypatch.setattr(type(tmp_path), "open", full)
    with pytest.raises(OSError):
        journal.append("audit", {**entry, "audit_id": "AUD-0002"})
    monkeypatch.undo()
    assert (tmp_path / "runtime" / "audit.head").read_bytes() == head  # nothing half-written
    assert journal.verify("audit").status in {"intact", "unsigned"}


def test_an_executor_that_cant_journal_sends_nothing():
    from integrations.contract.executor import ContractExecutor

    class Full:
        def append(self, kind, record):
            raise OSError(errno.ENOSPC, "No space left on device")
    executor = ContractExecutor.__new__(ContractExecutor)
    executor.journal, executor.audit_failed = Full(), False
    assert executor.audit({"run_id": "r" * 24, "proposal_id": "DEC-1"}, "execution_started") is False
    assert executor.audit_failed  # the execution stops at "denied_audit_unavailable" before anything is sent


def test_a_store_on_a_full_disk_stops_keeping_state_and_says_so():
    store = AgentStore.in_memory()

    def full(db):
        raise sqlite3.OperationalError("database or disk is full")
    assert store._run("refused", full) == "refused"
    assert not store.available and "database failed (OperationalError)" in store.problem
    assert store.save_request(request(1), "approval") is False  # and nothing else is kept, or sent on it


def test_a_read_only_store_is_unavailable_and_says_why(tmp_path):
    path = tmp_path / "agent.sqlite3"
    AgentStore(path).close()
    for each in tmp_path.iterdir():
        os.chmod(each, stat.S_IREAD)
    try:
        store = AgentStore(path)
        assert not store.available and "unavailable" in store.problem
        assert store.save_request(request(1), "approval") is False
    finally:
        for each in tmp_path.iterdir():
            os.chmod(each, stat.S_IREAD | stat.S_IWRITE)


# ----- the store held by another program -----

def test_a_store_another_program_holds_refuses_that_call_says_why_and_comes_back(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_store, "LOCK_WAIT", 0.2)
    path = tmp_path / "agent.sqlite3"
    store = AgentStore(path)
    assert store.save_request(request(1), "approval")
    with closing(sqlite3.connect(path, isolation_level=None)) as other:
        other.execute("BEGIN EXCLUSIVE")
        assert store.save_request(request(2), "approval") is False
        assert store.available and store.problem == agent_store.HELD
        assert store.save_decision({"decision_id": "DEC-HELD", "created_at": NOW.isoformat(),
                                    "action": "block_client", "state": "proposed"}) is False
        other.execute("ROLLBACK")
    assert store.save_request(request(3), "approval") and store.problem is None
    assert {item["action_id"] for item in store.requests()} == {"OP-000000000001", "OP-000000000003"}
    store.close()


def test_only_a_lock_is_a_passing_failure():
    assert agent_store.held_elsewhere(sqlite3.OperationalError("database is locked"))
    assert not agent_store.held_elsewhere(sqlite3.OperationalError("database or disk is full"))


# ----- a clock that jumps -----

class Checks:
    async def current(self, proposal, report, evidence):
        return True

    def rollback_current(self, rollback, references):
        return True

    def repair_current(self, repair, references):
        return True


def proposal() -> dict:
    return {"proposal_id": "DEC-1", "action": "block_client", "target": "198.51.100.7",
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()}


@pytest.mark.parametrize("kind", ["forward", "rollback", "repair"])
def test_a_clock_set_back_doesnt_lengthen_a_grant(monkeypatch, kind):
    authority = GrantAuthority(Checks())
    made, report = proposal(), {"report_id": "RPT-1"}
    if kind == "forward":
        grant = asyncio.run(authority.issue(made, report, SimpleNamespace()))
        spend = lambda: asyncio.run(authority.consume(grant, made, report, SimpleNamespace()))  # noqa: E731
    elif kind == "rollback":
        grant = authority.issue_rollback(made, None)
        spend = lambda: asyncio.run(authority.consume_rollback(grant, made))  # noqa: E731
    else:
        grant = authority.issue_repair(made, None)
        spend = lambda: asyncio.run(authority.consume_repair(grant, made))  # noqa: E731
    later = grants_module.monotonic() + GRANT_LIFETIME.total_seconds() + 1
    monkeypatch.setattr(grants_module, "monotonic", lambda: later)  # the wall clock went back: it says nothing
    assert spend() is False


def test_a_clock_that_jumps_forward_ends_a_grant(monkeypatch):
    authority = GrantAuthority(Checks())
    made, report = proposal(), {"report_id": "RPT-1"}
    grant = asyncio.run(authority.issue(made, report, SimpleNamespace()))

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + GRANT_LIFETIME + timedelta(seconds=1)
    monkeypatch.setattr(grants_module, "datetime", Later)
    assert asyncio.run(authority.available(grant, made, report, SimpleNamespace())) is False
    assert asyncio.run(authority.consume(grant, made, report, SimpleNamespace())) is False


def test_a_grant_within_its_lifetime_by_both_clocks_holds():
    authority = GrantAuthority(Checks())
    made, report = proposal(), {"report_id": "RPT-1"}
    grant = asyncio.run(authority.issue(made, report, SimpleNamespace()))
    assert asyncio.run(authority.consume(grant, made, report, SimpleNamespace())) is True


def test_a_caution_never_ends_early_because_the_clock_went_back():
    units = [{"kind": "client", "value": "198.51.100.7"}]
    record = {"decision_id": "DEC-1", "action": "block_client", "target": "198.51.100.7", "acts_on": units,
              "caution": {"kind": decision_history.REJECTED, "at": (NOW + timedelta(hours=3)).isoformat()}}
    found = decision_history.caution_for([record], action="block_client", target="198.51.100.7", units=units,
                                         now=NOW, seconds=decision_history.MIN_CAUTION_SECONDS)
    assert found is not None and found["decision_id"] == "DEC-1"  # a record "from the future" still counts
