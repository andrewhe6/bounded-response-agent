"""Records that show an edit (section H, H4; threat T50), offline.

Each line of a journal carries the digest of the one before, and the journal's head is sealed with a key in the
private folder; the decision history's chain in the store records every save, step and prune. An edited, added or
removed line or record is found and said where; a broken history reads as unreadable, so nothing runs
automatically until a person reseals it. Lines written before the chain began are counted, never a break.
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from product import chain, paths
from product.agent_store import AgentStore
from product.runtime_store import RuntimeJournal


def audit(number: int) -> dict:
    return {"audit_id": f"AUD-{number:04d}", "created_at": "2026-11-25T12:00:00+00:00", "event_type": "note",
            "subject_id": f"S-{number}", "details": f"synthetic entry {number}"}


@pytest.fixture
def private(tmp_path, monkeypatch):
    folder = tmp_path / "private"
    folder.mkdir()
    monkeypatch.setenv(paths.ENV, str(folder))
    return folder


def journal_with(tmp_path, count: int = 4) -> RuntimeJournal:
    journal = RuntimeJournal(tmp_path / "runtime")
    for number in range(1, count + 1):
        journal.append("audit", audit(number))
    return journal


def lines(journal: RuntimeJournal) -> list[str]:
    return (journal.directory / "audit.jsonl").read_text(encoding="utf-8").splitlines()


def rewrite(journal: RuntimeJournal, new: list[str]) -> None:
    (journal.directory / "audit.jsonl").write_text("\n".join(new) + "\n", encoding="utf-8")


def test_each_line_carries_the_one_before_and_the_sealed_head_is_intact(tmp_path, private):
    journal = journal_with(tmp_path)
    found = [json.loads(line) for line in lines(journal)]
    assert found[0]["prev"] == chain.GENESIS and all(item["prev"] != chain.GENESIS for item in found[1:])
    assert (private / chain.KEY_FILE).is_file()
    assert journal.verify("audit").view() == {"status": "intact", "count": 4, "where": "", "detail": ""}
    assert journal.tail("audit", 2) == [audit(4), audit(3)]  # readers never see the link


@pytest.mark.parametrize("edit,where", [
    (lambda rows: [rows[0], rows[1].replace("synthetic entry 2", "nothing happened"), *rows[2:]],
     "between lines 2 and 3"),
    (lambda rows: [rows[0], *rows[2:]], "between lines 1 and 2"),                      # a line removed
    (lambda rows: [rows[0], rows[1], rows[1], *rows[2:]], "between lines 2 and 3"),    # a line added again
    (lambda rows: rows[:-1], "after line 3"),                                         # the last line removed
])
def test_an_edited_added_or_removed_line_is_found_and_said_where(tmp_path, private, edit, where):
    journal = journal_with(tmp_path)
    rewrite(journal, edit(lines(journal)))
    verdict = journal.verify("audit")
    assert verdict.status == "broken" and verdict.where == where, verdict


def test_a_head_rewritten_without_the_key_is_found(tmp_path, private):
    journal = journal_with(tmp_path)
    rewrite(journal, lines(journal)[:-1])
    head_file = journal.directory / "audit.head"
    head = json.loads(head_file.read_text(encoding="utf-8"))
    previous = json.loads(lines(journal)[-1])
    head.update(count=3, head=chain.link(previous["prev"], lines(journal)[-1].encode()))
    head_file.write_text(json.dumps(head), encoding="utf-8")  # consistent, but sealed with the old values
    verdict = journal.verify("audit")
    assert verdict.status == "broken" and "seal" in verdict.detail


@pytest.mark.parametrize("seal", ["é" * 64, "\ud800" * 64])
def test_a_seal_that_isnt_ascii_is_a_broken_head_never_an_error(tmp_path, private, seal):
    """FINAL-08: the seal is compared as bytes, so any text in its place is a seal that doesn't match."""
    journal = journal_with(tmp_path)
    head_file = journal.directory / "audit.head"
    head_file.write_text(json.dumps({**json.loads(head_file.read_text(encoding="utf-8")), "seal": seal}),
                         encoding="utf-8")
    verdict = journal.verify("audit")
    assert verdict.status == "broken" and "seal" in verdict.detail


def test_lines_from_before_the_chain_are_counted_never_a_break(tmp_path, private):
    folder = tmp_path / "runtime"
    folder.mkdir()
    (folder / "audit.jsonl").write_text(json.dumps(audit(1)) + "\n" + json.dumps(audit(2)) + "\n", encoding="utf-8")
    journal = RuntimeJournal(folder)
    journal.append("audit", audit(3))
    verdict = journal.verify("audit")
    assert verdict.status == "intact" and verdict.count == 1 and "2 older lines carry no chain" in verdict.detail
    assert [item["audit_id"] for item in journal.tail("audit", 5)] == ["AUD-0003", "AUD-0002", "AUD-0001"]


def test_with_no_private_folder_the_chain_is_kept_and_said_unsigned(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path / "absent"))
    journal = journal_with(tmp_path)
    assert journal.verify("audit").status == "unsigned" and not (tmp_path / "absent").exists()
    rewrite(journal, lines(journal)[:2])
    assert journal.verify("audit").status == "broken"


# ----- the decision history -----

def decision(number: int) -> dict:
    return {"decision_id": f"DEC-{number:012X}", "created_at": f"2026-11-25T12:00:{number:02d}+00:00",
            "action": "rate_limit_logins", "target": "198.51.100.7", "state": "proposed"}


def store_with(tmp_path, count: int = 3) -> AgentStore:
    store = AgentStore(tmp_path / "agent.sqlite3")
    for number in range(1, count + 1):
        assert store.save_decision(decision(number))
    assert store.settle_decision(decision(1)["decision_id"], {"answer": {"choice": "approve"}})
    return store


def test_the_history_is_sealed_and_intact(tmp_path, private):
    store = store_with(tmp_path)
    assert store.history_check()["status"] == "intact" and len(store.decisions()) == 3
    store.close()


@pytest.mark.parametrize("edit", [
    "UPDATE decisions SET record = replace(record, '198.51.100.7', '198.51.100.9') WHERE rowid = 2",
    "DELETE FROM decisions WHERE rowid = 2",
    "INSERT INTO decisions (decision_id, created_at, action, state, caution_at, record) VALUES ('DEC-00000000FFFF', "
    "'2026-11-25T12:00:59+00:00', 'disable_account', 'proposed', NULL, '{}')",
    "DELETE FROM decision_chain WHERE seq = (SELECT MAX(seq) FROM decision_chain)",
])
def test_an_edited_history_is_unreadable_so_nothing_runs_automatically(tmp_path, private, edit):
    store = store_with(tmp_path)
    store._db.execute(edit)
    assert store.decisions() is None and store.decisions(action="rate_limit_logins") is None
    assert store.history_check()["status"] == "broken" and store.available
    # A person looks, then reseals: the records as they are begin a new chain.
    assert store.reseal_history()["status"] == "intact" and store.decisions() is not None
    store.close()


def test_a_history_from_before_the_chain_begins_it(tmp_path, private):
    store = store_with(tmp_path)
    store._db.execute("DELETE FROM decision_chain")
    store._db.execute("DELETE FROM settings WHERE key = 'decision_chain_head'")
    store.close()
    store = AgentStore(tmp_path / "agent.sqlite3")
    assert len(store.decisions()) == 3 and store.history_check()["status"] == "intact"
    store.close()


def test_a_store_of_schema_7_gains_the_chain(tmp_path, private):
    path = tmp_path / "agent.sqlite3"
    store = store_with(tmp_path)
    store.close()
    db = sqlite3.connect(path)
    db.executescript("DROP TABLE decision_chain; DELETE FROM settings WHERE key = 'decision_chain_head'; "
                     "PRAGMA user_version = 7;")
    db.close()
    store = AgentStore(path)
    assert store.available and len(store.decisions()) == 3 and store.history_check()["status"] == "intact"
    store.close()


def test_an_in_memory_store_keeps_an_unsigned_chain():
    store = AgentStore.in_memory()
    store.save_decision(decision(1))
    assert store.history_check()["status"] == "unsigned" and store.decisions() is not None


# ----- where a break is reported -----

def test_check_reports_an_edit_with_where_and_the_way_back(tmp_path, private):
    from bounded_agent.check_setup import check_records
    folder = tmp_path / "runtime"
    journal = RuntimeJournal(folder)
    for number in range(1, 4):
        journal.append("audit", audit(number))
    store = AgentStore(folder / "agent.sqlite3")
    store.save_decision(decision(1))
    store.close()
    result = check_records(folder)
    assert result.status == "OK" and "audit 3" in result.detail and "decision history 1" in result.detail
    rewrite(journal, lines(journal)[:2])
    result = check_records(folder)
    assert result.status == "FAIL" and "audit:" in result.detail and "--reseal" in result.fix


def test_the_export_says_where_the_history_breaks_and_the_reseal_is_audited(tmp_path, private, monkeypatch):
    from bounded_agent import agents, history
    from bounded_agent.ask import Asker
    folder = tmp_path / "runtime"
    monkeypatch.setattr(agents, "runtime", lambda system: folder)
    store = AgentStore(folder / "agent.sqlite3")
    for number in (1, 2):
        store.save_decision(decision(number))
    store._db.execute("UPDATE decisions SET record = replace(record, 'proposed', 'approved') WHERE rowid = 1")
    store.close()
    said = []
    assert history.history("range", destination=tmp_path / "out.jsonl", say=said.append) == 1
    assert "its chain is broken" in said[0] and "--reseal" in said[-1]
    assert history.reseal("range", Asker(assume_yes=False, interactive=False), said.append) == 1  # no yes, no change
    assert history.reseal("range", Asker(assume_yes=True), said.append) == 0
    assert history.history("range", destination=tmp_path / "out.jsonl", say=said.append) == 0
    assert "its chain is intact" in said[-1]
    resealed = [item for item in RuntimeJournal(folder).tail("audit", 5) if item["event_type"] == "history_resealed"]
    assert len(resealed) == 1 and '"status":"broken"' in resealed[0]["details"]


def test_the_dashboard_says_when_records_were_edited(tmp_path, private, monkeypatch):
    from types import SimpleNamespace

    from webapp import deps
    from webapp.overview import Overview
    journal = journal_with(tmp_path)
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)
    view = Overview.records_view(SimpleNamespace(store=AgentStore.in_memory()))
    assert view["broken"] == [] and view["verdicts"]["audit"]["status"] == "intact"
    rewrite(journal, lines(journal)[1:])
    view = Overview.records_view(SimpleNamespace(store=AgentStore.in_memory()))
    assert view["broken"] == ["audit (at line 1)"]
