"""Upgrades that keep everything (RUN-2), offline.

From a store, its journals and a private folder as v4.0.0's code wrote them (schema 7) and as v5.0.0's did (schema 8)
(`tests/fixtures/upgrade/`, written by its `write.py` from each version's own commit): running the
installer again keeps every attached system. The store migrates forward after a backup; the local lock's pins,
`records.key` and the chains survive; `bounded-agent list` shows each instance's version. A store a newer version
wrote is refused calmly, saying which version wrote it, and is left as it is.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from bounded_agent import agents, detach, firstrun
from bounded_agent.ask import Asker
from integrations.contract import local_lock
from product import __version__, agent_store, chain, paths
from product.agent_store import AgentStore
from product.runtime_store import RuntimeJournal

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "upgrade"
VERSIONS = {"v4.0.0": 7, "v5.0.0": 8}


def materialize(label: str, root: Path) -> tuple[Path, Path]:
    """The fixture as an installed computer holds it: (the private folder, the instance's runtime folder)."""
    private, runtime = root / "private", root / "runtime"
    shutil.copytree(FIXTURES / label / "private", private)
    shutil.copytree(FIXTURES / label / "instance", runtime)
    with closing(sqlite3.connect(runtime / "agent.sqlite3")) as db:
        db.executescript((FIXTURES / label / "store.sql").read_text(encoding="utf-8"))
    return private, runtime


@pytest.fixture
def computer(tmp_path, monkeypatch):
    def make(label: str) -> tuple[Path, Path]:
        private, runtime = materialize(label, tmp_path)
        monkeypatch.setenv(paths.ENV, str(private))
        monkeypatch.delenv(paths.SYSTEM_ENV, raising=False)
        return private, runtime
    return make


def test_the_fixtures_name_the_commit_and_schema_that_wrote_them():
    for label, schema in VERSIONS.items():
        source = json.loads((FIXTURES / label / "SOURCE.json").read_text(encoding="utf-8"))
        assert source["version"] == label[1:] and source["schema"] == schema and len(source["commit"]) == 40
        assert (FIXTURES / label / "store.sql").read_text(encoding="utf-8").rstrip().endswith(
            f"PRAGMA user_version = {schema};")


@pytest.mark.parametrize("label", list(VERSIONS))
def test_an_older_store_migrates_forward_after_a_backup_and_keeps_its_records(computer, label):
    private, runtime = computer(label)
    path = runtime / "agent.sqlite3"
    assert agent_store.inspect(path) == {"schema": VERSIONS[label], "version": None, "newer": False,
                                         "readable": True}
    store = AgentStore(path)
    assert store.available and store.problem is None and not store.newer
    assert [item["incident_id"] for item in store.incidents()] == ["INC-UPGRADE-2", "INC-UPGRADE-1"]
    assert store.open_incident()["incident_id"] == "INC-UPGRADE-2"
    assert [event["text"] for event in store.incident_events("INC-UPGRADE-1")] == ["synthetic"]
    assert {item["action_id"]: item["state"] for item in store.requests()} == {
        "OP-UPGRADE00001": "approval", "OP-UPGRADE00002": "rejected"}
    assert [item["decision_id"] for item in store.decisions()] == ["DEC-UPGRADE-1"]
    assert store.history_check()["status"] == "intact"  # the chain v5.0.0 sealed, or the one v4.0.0's store gains
    assert store.get_setting("autonomy_mode") == "approval_only"
    assert store.load_cursor()["sequence"] == 42 and store.load_offered("r" * 24) == {"evt-000041"}
    store.close()
    backup = runtime / f"agent.sqlite3.schema-{VERSIONS[label]}.bak"
    with closing(sqlite3.connect(backup)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == VERSIONS[label]
        assert db.execute("SELECT COUNT(*) FROM incidents").fetchone()[0] == 2
    assert agent_store.inspect(path) == {"schema": agent_store.SCHEMA_VERSION, "version": __version__,
                                         "newer": False, "readable": True}
    store = AgentStore(path)  # opened again: nothing to migrate, no second backup
    assert store.available and len(list(runtime.glob("*.bak"))) == 1
    store.close()


@pytest.mark.parametrize("label", list(VERSIONS))
def test_the_journals_chain_goes_on_from_what_the_older_version_wrote(computer, label):
    _private, runtime = computer(label)
    journal = RuntimeJournal(runtime)
    journal.append("audit", {"audit_id": "AUD-UPGRADE-4", "created_at": "2026-12-04T10:00:00+00:00",
                             "event_type": "note", "subject_id": "INC-UPGRADE-1", "details": "after the upgrade"})
    verdict = journal.verify("audit")
    assert verdict.status == "intact", verdict
    if label == "v4.0.0":  # its lines came before the chain: counted, never a break
        assert verdict.count == 1 and "3 older lines carry no chain" in verdict.detail
    else:
        assert verdict.count == 4
    assert [item["audit_id"] for item in journal.tail("audit", 4)] == [
        "AUD-UPGRADE-4", "AUD-UPGRADE-3", "AUD-UPGRADE-2", "AUD-UPGRADE-1"]


@pytest.mark.parametrize("label", list(VERSIONS))
def test_running_setup_again_keeps_the_lock_its_key_and_the_records_key(computer, label, capsys):
    private, runtime = computer(label)
    (private / "overrides.toml").write_text('model = "synthetic"\napi_key_file = "model.key"\n', encoding="utf-8")
    (private / "model.key").write_text("synthetic-not-a-key\n", encoding="utf-8")
    AgentStore(runtime / "agent.sqlite3").close()  # the instance ran once on the new version
    before = {name: (private / name).read_bytes() for name in ("lock.json", "lock.key", "records.key")
              if (private / name).exists()}
    assert label == "v4.0.0" or "records.key" in before
    assert firstrun.setup(Asker({}, interactive=False), say=lambda _line: None) == 0
    assert {name: (private / name).read_bytes() for name in before} == before
    good, bad = local_lock.entries(private)
    assert list(good) == ["upgrade_demo"] and bad == {}
    assert chain.key(create=False, folder=private) is not None


def test_a_store_a_newer_version_wrote_is_refused_calmly_and_left_as_it_is(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path / "private"))
    path = tmp_path / "agent.sqlite3"
    AgentStore(path).close()
    with closing(sqlite3.connect(path)) as db:
        db.execute("UPDATE settings SET value = ? WHERE key = 'program'",
                   (json.dumps({"version": "9.9.0", "schema": 99}),))
        db.execute("PRAGMA user_version = 99")
        db.commit()
    before = path.read_bytes()
    store = AgentStore(path)
    assert not store.available and store.newer
    assert "written by Bounded Response 9.9.0 (schema 99)" in store.problem and __version__ in store.problem
    assert "left as it is" in store.problem and "Traceback" not in store.problem
    assert path.read_bytes() == before and not list(tmp_path.glob("*.bak"))
    assert agent_store.inspect(path)["newer"] is True


def test_start_refuses_a_newer_store_before_anything_runs_and_list_says_its_version(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.RUNTIME_ROOT_ENV, str(tmp_path / "runtimes"))
    folder = tmp_path / "runtimes" / "kiosk"
    folder.mkdir(parents=True)
    path = folder / agents.STORE

    class Record:
        system, port, mode, folder = "kiosk", None, "process", tmp_path / "private" / "systems" / "kiosk"

    assert detach.instance_version(Record()) == "not run yet"
    AgentStore(path).close()
    assert detach.instance_version(Record()) == __version__
    with closing(sqlite3.connect(path)) as db:
        db.execute("DELETE FROM settings WHERE key = 'program'")
        db.commit()
    assert detach.instance_version(Record()) == f"5.0.0 or older (schema {agent_store.SCHEMA_VERSION})"
    with closing(sqlite3.connect(path)) as db:
        db.execute("INSERT INTO settings (key, value, updated_at) VALUES ('program', ?, '2030-01-01')",
                   (json.dumps({"version": "9.9.0", "schema": 99}),))
        db.execute("PRAGMA user_version = 99")
        db.commit()
    assert detach.instance_version(Record()) == f"9.9.0, newer than this {__version__}"
    spawned = []
    state = agents.start(Record(), spawn=lambda *args, **kwargs: spawned.append(args))
    assert not state.running and not spawned and "9.9.0" in state.detail and "left as it is" in state.detail


def test_a_backup_that_fails_stops_the_upgrade_and_leaves_the_store_as_it_was(computer, monkeypatch):
    _private, runtime = computer("v5.0.0")
    path = runtime / "agent.sqlite3"
    monkeypatch.setattr(agent_store.sqlite3, "connect", _refusing(agent_store.sqlite3.connect, ".bak"))
    store = AgentStore(path)
    assert not store.available and "couldn't be backed up" in store.problem and not store.newer
    assert agent_store.inspect(path)["schema"] == 8 and not list(runtime.glob("*.bak"))


def _refusing(connect, suffix: str):
    def refuse(target, *args, **kwargs):
        if str(target).endswith(suffix):
            raise sqlite3.OperationalError("disk full")
        return connect(target, *args, **kwargs)
    return refuse


def test_only_the_newest_backups_stay(tmp_path):
    path = tmp_path / "agent.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        for schema in range(1, 6):
            agent_store.backup(db, path, schema)
    assert len(list(tmp_path.glob("agent.sqlite3.schema-*.bak"))) == agent_store.MAX_BACKUPS
