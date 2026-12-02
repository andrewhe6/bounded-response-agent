"""Every branch of the trusted code that decides (CODE-2): the Policy Gate, the grants, the automatic checks, the
operations journal and the chains. These are the branches the rest of the suite didn't run, each with its own case:
every one refuses, or records nothing it can't, and none lets anything more run. `python dev/branch_coverage.py`
shows that every line and branch of these modules runs, or names the reason beside one that can't here."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from product import autonomy, chain, gate
from product.grants import GrantAuthority
from product.operations import Lease, OperationLog, SystemLock

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
CLIENT = "198.51.100.7"


# ----- the Policy Gate -----

class Entry:
    def __init__(self, name: str, target: str = "", targeting: dict | None = None) -> None:
        self.name, self.target, self.targeting, self.repair = name, target, targeting, False


class Catalog:
    AUTONOMY_ELIGIBLE = frozenset({"limit_client"})

    def __init__(self, *entries: Entry) -> None:
        self.entries = {entry.name: entry for entry in entries}

    def forward(self, name):
        return self.entries.get(name)

    def target_ok(self, name, target) -> bool:
        entry = self.entries[name]
        return entry.targeting is not None or target == entry.target


CATALOG = Catalog(Entry("limit_client", targeting={"target_type": "client", "target_format": "ip_address",
                                                   "parameters": {"per_minute": {"minimum": 1, "maximum": 30}},
                                                   "max_duration_seconds": 3600}),
                  Entry("block_host", target="host-1"))
POLICY = {"allowed_actions": ["limit_client", "block_host"],
          "limits": {"actions": {"limit_client": {"hard": {"max_duration_seconds": 600,
                                                           "max_per_target": {"count": 2, "window_seconds": 3600}}}}}}


def judged(operation, target, parameters=None, duration=None, *, policy=POLICY, history=()):
    request = {"operation": operation, "target": target, "parameters": parameters or {}, "duration_seconds": duration}
    return gate.judge(request, catalog=CATALOG, policy=policy, history=history, now=NOW)


@pytest.mark.parametrize("limits", [
    {"actions": []},                                                  # not a mapping
    {"actions": {f"action_{number}": {} for number in range(21)}},    # more than 20
    {"actions": {"Not-A-Name": {}}},
    {"actions": {"limit_client": {"automatic": {"targets": ["*"], "reason": "x"}}}},
    {"actions": {"limit_client": {"hard": {"max_per_hour": 3}}}},
])
def test_limits_in_another_shape_are_refused(limits):
    assert gate.valid_limits(limits) is False
    assert gate.valid_limits({"actions": {"limit_client": {"automatic": {}, "hard": {}}}}) is True


def test_a_target_or_a_range_that_isnt_an_address_matches_nothing():
    assert gate.matches("not-an-address", ["198.51.100.0/24"], "ip_address") is False
    assert gate.matches(CLIENT, ["198.51.100.0/99"], "ip_address") is False
    assert gate.matches(CLIENT, ["198.51.100.0/24"], "ip_address") is True


def test_without_the_reviewed_policy_or_its_allowance_the_gate_denies():
    assert judged("block_host", "host-1", policy=None)["reasons"] == ["the reviewed policy is unavailable"]
    refused = judged("block_host", "host-1", policy={**POLICY, "allowed_actions": ["limit_client"]})
    assert refused["outcome"] == "denied" and refused["reasons"] == ["the reviewed policy doesn't allow block_host"]


def test_past_the_hard_limit_on_its_duration_it_denies():
    result = judged("limit_client", CLIENT, {"per_minute": 3}, 900)
    assert result["outcome"] == "denied" and "over the hard limit of 600" in result["reasons"][0]


@pytest.mark.parametrize("parameters,duration", [({"per_minute": 3}, None), (None, 60)])
def test_an_action_with_an_exact_target_takes_no_parameters_or_duration(parameters, duration):
    result = judged("block_host", "host-1", parameters, duration)
    assert result["outcome"] == "denied" and "takes no parameters or duration" in result["reasons"][0]


def test_a_history_entry_with_an_unreadable_time_is_not_counted():
    applied = {"operation": "limit_client", "target": CLIENT, "at": (NOW - timedelta(minutes=5)).isoformat()}
    unreadable = {**applied, "at": "five minutes ago"}
    assert judged("limit_client", CLIENT, {"per_minute": 3}, 300, history=[applied, applied])["outcome"] == "denied"
    assert judged("limit_client", CLIENT, {"per_minute": 3}, 300, history=[unreadable, applied])["outcome"] != "denied"


# ----- the grants -----

class Checks:
    """A connector's grant checks; each can be made to fail by raising."""

    catalog = CATALOG

    def __init__(self, *, raising: str = "") -> None:
        self.raising = raising

    def _maybe(self, name: str) -> None:
        if self.raising == name:
            raise RuntimeError(name)

    async def current(self, proposal, report, evidence) -> bool:
        self._maybe("current")
        return True

    def policy_record(self, evidence):
        self._maybe("policy_record")
        return {"autonomy": {"eligible_actions": ["limit_client"], "review_due": "2999-01-01"}}

    def rollback_current(self, rollback, references) -> bool:
        self._maybe("rollback_current")
        return True

    def repair_current(self, repair, references) -> bool:
        self._maybe("repair_current")
        return True


def later(minutes: int = 3) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


PROPOSAL = {"action": "limit_client", "target": CLIENT, "expires_at": later(60)}


def test_a_check_that_fails_issues_no_grant():
    for raising in ("current", "policy_record"):
        authority = GrantAuthority(Checks(raising=raising))
        authority.autonomy_allowed = lambda: True
        assert asyncio.run(authority.issue(PROPOSAL, {}, None, kind="policy")) is None, raising
    authority = GrantAuthority(Checks(raising="rollback_current"))
    assert authority.issue_rollback({"expires_at": later()}, None) is None
    authority = GrantAuthority(Checks(raising="repair_current"))
    assert authority.issue_repair({"expires_at": later()}, None) is None


def test_a_proposal_that_has_expired_gets_no_grant():
    authority = GrantAuthority(Checks())
    expired = {**PROPOSAL, "expires_at": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()}
    assert asyncio.run(authority.issue(expired, {}, None)) is None
    assert asyncio.run(authority.issue(PROPOSAL, {}, None)) is not None


def test_an_unreadable_grant_is_never_consumed():
    authority = GrantAuthority(Checks())
    rollback = {"expires_at": later()}
    grant = authority.issue_rollback(rollback, None)
    authority._grants[grant]["expires_at"] = "not a time"
    assert asyncio.run(authority.consume_rollback(grant, rollback)) is False
    repair = {"expires_at": later()}
    grant = authority.issue_repair(repair, None)
    authority._grants[grant]["expires_at"] = "not a time"
    assert asyncio.run(authority.consume_repair(grant, repair)) is False


def test_a_held_grant_of_another_kind_is_never_available_for_a_proposal():
    authority = GrantAuthority(Checks())
    grant = authority.issue_rollback({"expires_at": later()}, None)
    assert asyncio.run(authority.available(grant, PROPOSAL, {}, None)) is False
    assert asyncio.run(authority.available("no-such-grant", PROPOSAL, {}, None)) is False


def test_a_repair_runs_only_under_its_own_grant():
    authority = GrantAuthority(Checks())
    assert asyncio.run(authority.consume_repair("no-such-grant", {})) is False
    rollback = {"expires_at": later()}
    grant = authority.issue_rollback(rollback, None)
    assert asyncio.run(authority.consume_repair(grant, rollback)) is False


# ----- the automatic checks -----

def test_a_review_date_that_cant_be_read_refuses_autonomy():
    policy = {"autonomy": {"eligible_actions": ["limit_client"], "review_due": "after the audit"}}
    assert autonomy.policy_refusal("limit_client", policy, NOW.date(), CATALOG) == (
        "the policy's automatic-action review date is unreadable")


def test_a_ledger_entry_without_a_readable_time_is_skipped():
    ledger = [{"outcome": "authorized"}, {"outcome": "authorized", "at": None},
              {"outcome": "authorized", "at": "noon"}, {"outcome": "authorized", "at": NOW.isoformat()},
              {"outcome": "declined", "at": NOW.isoformat()}]
    assert autonomy.authorized_at(ledger) == [NOW]


# ----- the operations journal -----

def test_a_system_lock_says_whether_it_is_held_and_fails_closed(tmp_path):
    lock = SystemLock("contract", "http://127.0.0.1:8780", tmp_path / "locks")
    assert lock.held is False
    assert lock.acquire() is True and lock.held is True
    lock.release()
    assert lock.held is False
    blocked = tmp_path / "a-file"
    blocked.write_text("", encoding="utf-8")
    assert SystemLock("contract", "x", blocked / "locks").acquire() is False  # its folder can't be made


def test_a_lock_that_cant_be_unlocked_is_still_closed():
    class Handle:
        closed = False

        def seek(self, offset: int) -> None:
            raise OSError("the disk went away")

        def close(self) -> None:
            self.closed = True
    lock = SystemLock("contract", "x", Path("."))
    lock._file = handle = Handle()
    lock.release()
    assert handle.closed and lock.held is False


def test_without_a_store_nothing_is_journaled_or_settled():
    journal = OperationLog(None, Lease(None))
    assert journal.begin(kind="control", subject_id="P-1", action="block_host", target="host-1", run_id="R",
                         authorized_by="operator") is None
    with pytest.raises(RuntimeError, match="no store"):
        journal.finish("OP-000000000001", {"status": "verified"})


# ----- the chains -----

def test_a_key_that_cant_be_read_or_made_is_none(tmp_path, monkeypatch):
    (tmp_path / chain.KEY_FILE).mkdir()  # a folder where the key should be
    assert chain.key(folder=tmp_path) is None
    other = tmp_path / "other"
    other.mkdir()

    def refused(*args, **kwargs):
        raise PermissionError("read-only")
    monkeypatch.setattr(chain.os, "open", refused)
    assert chain.key(folder=other) is None


def test_a_key_another_process_made_first_is_the_one_used(tmp_path, monkeypatch):
    made = "ab" * 32

    def raced(path, *args, **kwargs):
        Path(path).write_text(made + "\n", encoding="utf-8")  # the other process wins the race
        raise FileExistsError(path)
    monkeypatch.setattr(chain.os, "open", raced)
    assert chain.key(folder=tmp_path) == bytes.fromhex(made)


def test_a_journal_and_its_head_are_judged_as_they_are(tmp_path):
    journal = tmp_path / "audit.jsonl"
    journal.write_text('{"audit_id": "AUD-1"}\n', encoding="utf-8")
    assert chain.verify_journal(journal, "audit", None).status == "unsigned"  # nothing chained yet
    chain.head_path(journal).write_text("{not json", encoding="utf-8")
    assert chain.read_head(journal) == {"invalid": True}
    assert chain.verify_journal(journal, "audit", None).detail == "the head is unreadable"
    journal.write_text("", encoding="utf-8")
    chain.head_path(journal).unlink()
    line = chain.next_line(journal, {"audit_id": "AUD-1"}, "audit", None)
    journal.write_bytes(line + b"\n")
    chain.commit(journal, line, "audit", None)
    assert chain.verify_journal(journal, "audit", None).status == "unsigned"
    journal.write_bytes(line + b"\n\xff\xfe not a line\n")
    broken = chain.verify_journal(journal, "audit", None)
    assert broken.broken and broken.where == "line 2" and broken.detail == "the line is unreadable"


def decisions(*steps: tuple[str, str, str]) -> tuple[list, dict]:
    """Chain entries for (decision_id, kind, record text) steps, and their head."""
    current, entries = chain.GENESIS, []
    for seq, (decision_id, kind, text) in enumerate(steps, 1):
        digest = chain.record_digest(text)
        stored = chain.link(current, chain.entry_payload(decision_id, kind, digest))
        entries.append((seq, decision_id, kind, digest, current, stored))
        current = stored
    return entries, {"base": chain.GENESIS, "head": current, "count": len(entries)}


def test_the_decision_history_chain_breaks_where_it_was_changed():
    assert chain.verify_entries([], {}, None, "decisions", None).status == "unsigned"
    assert chain.verify_entries([], {"D-1": "{}"}, None, "decisions", None).detail == (
        "the history has records and no chain")
    entries, head = decisions(("D-1", "saved", "{}"), ("D-1", "pruned", "{}"))
    assert chain.verify_entries(entries, {}, head, "decisions", None).status == "unsigned"
    assert chain.verify_entries(entries, {}, {"head": head["head"]}, "decisions", None).detail == (
        "the head is unreadable")
    sealed = {**head, "seal": "0" * 64}
    assert chain.verify_entries(entries, {}, sealed, "decisions", b"k" * 32).detail == (
        "the head's seal doesn't match")
    moved = [entries[0], (2, "D-1", "pruned", entries[1][3], chain.GENESIS, entries[1][5])]
    assert chain.verify_entries(moved, {}, head, "decisions", None).where == "entry 2"
    back = chain.verify_entries(entries, {"D-1": "{}"}, head, "decisions", None)
    assert back.broken and back.detail == "a pruned decision is back"
