"""`bounded-agent history` (U1): a system's decisions read from its store, read-only, and their export."""

from __future__ import annotations

import base64
import json
import zlib

import pytest

from bounded_agent import agents, cli, detach, history
from bounded_agent.ask import Asker
from decision_records import record
from product import paths
from product.agent_store import AgentStore


@pytest.fixture
def stored(tmp_path, monkeypatch):
    """A runtime folder whose store holds three decisions, one of them with its capture."""
    root = tmp_path / "runtime"
    monkeypatch.setattr(agents, "runtime", lambda system: root / system)
    monkeypatch.setattr(paths, "runtime_root", lambda: root)
    store = AgentStore(root / "notes" / history.STORE)
    for index, (answer, outcome, caution) in enumerate((("approved", "verified", None), ("rejected", None, "rejected"),
                                                        ("automatic", "verified", None))):
        item = record(f"DEC-00000000000{index}", answer=answer, outcome=outcome, caution=caution)
        store.save_decision({**item, "created_at": f"2026-11-24T1{index}:00:00+00:00"})
    store.save_capture("DEC-000000000000", "d" * 64, {"events": [1]})
    store.close()
    return root


def test_the_decisions_are_listed_newest_first_with_what_came_of_each(stored):
    said = []
    assert history.history("notes", say=said.append) == 0
    assert [line.split()[2] for line in said] == ["DEC-000000000002", "DEC-000000000001", "DEC-000000000000"]
    assert said[0].endswith("ran automatically, verified") and "counts against it: you rejected it" in said[1]
    said = []
    assert history.history("notes", limit=1, say=said.append) == 0 and said[-1].startswith("2 older:")


def test_one_decisions_whole_record_and_an_unknown_one(stored):
    said = []
    assert history.history("notes", "DEC-000000000001", say=said.append) == 0
    assert json.loads(said[1])["answer"]["choice"] == "rejected"
    assert history.history("notes", "DEC-NONE", say=said.append) == 1 and "no decision DEC-NONE" in said[-1]


def test_an_export_is_jsonl_oldest_first_and_holds_captures_only_when_asked(stored, tmp_path):
    said, plain, full = [], tmp_path / "out" / "plain.jsonl", tmp_path / "full.jsonl"
    assert history.history("notes", destination=plain, say=said.append) == 0 and said[-1].startswith("Wrote 3 decision(s)")
    lines = [json.loads(line) for line in plain.read_text(encoding="utf-8").splitlines()]
    assert [item["decision_id"][-1] for item in lines] == ["0", "1", "2"]
    assert not any("capture_zlib_base64" in item for item in lines)
    assert history.history("notes", destination=full, with_captures=True, say=said.append) == 0 and "private" in said[-1]
    first = json.loads(full.read_text(encoding="utf-8").splitlines()[0])
    assert json.loads(zlib.decompress(base64.b64decode(first["capture_zlib_base64"]))) == {"events": [1]}


def test_no_store_and_an_older_store_say_so_and_the_store_never_changes(stored):
    said = []
    assert history.history("other", say=said.append) == 1 and "no decision history" in said[-1]
    path = stored / "notes" / history.STORE
    before = path.read_bytes()
    history.history("notes", say=said.append)
    assert path.read_bytes() == before
    (stored / "old").mkdir()
    (stored / "old" / history.STORE).write_bytes(b"")
    assert history.history("old", say=said.append) == 1 and "start its instance" in said[-1]


def test_the_command_needs_an_attached_system_and_an_export_for_captures(stored, monkeypatch):
    with pytest.raises(SystemExit, match="isn't attached"):
        cli.main(["history", "notes"])
    monkeypatch.setattr(cli, "attached", lambda name: object())
    with pytest.raises(SystemExit, match="--captures goes with --export"):
        cli.main(["history", "notes", "--captures"])
    assert cli.main(["history", "notes", "--limit", "1"]) == 0


def test_detach_offers_a_copy_first(stored):
    said = []
    detach.offer_export("notes", stored / "notes", Asker({"export": True}, interactive=False), said.append)
    (kept,) = (stored / "history-exports").glob("notes-*.jsonl")
    assert len(kept.read_text(encoding="utf-8").splitlines()) == 3 and str(kept) in said[-1]
    detach.offer_export("notes", stored / "notes", Asker({"export": False}, interactive=False), said.append)
    detach.offer_export("other", stored / "other", Asker({}, interactive=False), said.append)  # nothing to keep: no question
    assert len(list((stored / "history-exports").glob("*"))) == 1
