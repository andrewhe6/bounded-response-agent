"""Bounded Response's durable state: SQLite in the instance's runtime folder (decision D10; O2a: `BRA_RUNTIME_DIR`,
else the ignored `runtime/`).

What it keeps, so a restarted server neither repeats work nor forgets what it did:

- `settings`: operator choices such as the autonomy mode.
- `watch_cursor`: the watch's event cursor per run, with the flags it has not analyzed yet.
- `restore_offered`: undo and repair options the watch already proposed, per run.
- `agent_controls`: Bounded Response's own verified controls and its stack of verified executions.
- `model_ledger`: model calls Bounded Response's analyses spent; the last hour's bound what the watch starts (D64).
- `autonomy_ledger`: what bounded autonomy did, for its budget and cooldown.
- `incidents` and `incident_events`: each incident and its timeline.
- `metric_profiles` (schema 2): each connector's learned counter rates (product/detection/anomaly.py).
- `operations` (schema 3): every control, undo and repair, written before it is dispatched and
  settled when it ends or, after a restart, by reconciliation (product/operations.py).
- `lease` (schema 3): which instance may write; the others only observe.
- `flow_graphs` (schema 4): the flow graph of each of the newest runs (S1, product/flowgraph.py).
- `decisions` and `decision_captures` (schema 7): the decision history and the newest decisions' captures
  (section U, product/decision_history.py).

Grants are never stored: they live only in server memory, and a restart drops them. The audit and
report journals stay JSONL (`product/runtime_store.py`). If the database can't be opened or written, the
store says why (`problem`) and every call becomes a no-op that reads as empty; the server then
runs without persistence and with bounded autonomy off.

The store is one class built of parts (CODE-4): the tables and how a row's values are written are
`store_rows.py`, the lease, the operations journal and what the watch keeps `store_operations.py`, and the
decision history's chain `store_chain.py`.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import zlib
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from product import __version__, chain, decision_history, paths
from product.integration_settings import StorageSettings
# The tables and a row's values, the operations journal with what the watch keeps, and the decision history's chain
# are each in a module of their own (CODE-4); the store is all of them.
from product.store_chain import StoreChain
from product.store_chain import history_verdict as history_verdict
from product.store_operations import StoreOperations
from product.store_rows import MIGRATIONS, _dump, _load, _now, _short

DEFAULT_PATH = paths.runtime_dir() / "agent.sqlite3"  # BRA_RUNTIME_DIR, else the clone's runtime/ (O2a)
SCHEMA_VERSION = 11
MAX_GRAPHS = 4                 # the newest runs' flow graphs kept
DAILY_DAYS = 400               # USE-6: the days of counts kept
MAX_INCIDENTS = 200            # the most a listing returns by default; RUN-1's `incidents_kept` prunes
MAX_INCIDENT_EVENTS = 200      # per incident
MAX_INCIDENT_STEPS = 160       # DASH-2: per incident, the newest kept

MAX_DECISIONS, MAX_MONITORING = 1000, 200   # decisions kept, newest first; of continued monitoring, fewer
DECISION_LIMIT = 5000          # with every record that still counts: past it no new one is taken (and no
                               # automatic action runs without its record)
DECISION_RETENTION = timedelta(days=180)
MAX_CAPTURES = 50              # the newest decisions' captures kept for a replay
MAX_CAPTURE_BYTES = 256 * 1024  # one capture, compressed
MAX_CAPTURE_TEXT = 8 * 1024 * 1024  # and as text
REQUEST_STATES = ("requested", "automatic", "approval", "denied", "recommendation", "waiting", "approved",
                  "rejected", "expired", "applied", "failed", "cleared")
# RUN-1: the states a request ends in; only such a request is ever pruned.
SETTLED_REQUEST_STATES = ("denied", "recommendation", "rejected", "expired", "applied", "failed", "cleared")



LOCK_WAIT = 5.0  # RUN-5: seconds a call waits for a database another program holds, before it is refused
HELD = ("Another program holds Bounded Response's database, so what it was writing wasn't kept and nothing that "
        "needed it was sent; it is tried again at the next write. Close what holds agent.sqlite3 (a database browser, "
        "a backup or sync tool).")


def held_elsewhere(error: sqlite3.OperationalError) -> bool:
    """RUN-5: the database is locked or busy because another connection holds it, which passes."""
    return getattr(error, "sqlite_errorcode", None) in {5, 6} or any(
        words in str(error).lower() for words in ("database is locked", "database table is locked", "busy"))


PROGRAM = "program"  # RUN-2: the settings key naming the version that last wrote the store
MAX_BACKUPS = 3        # RUN-2: the newest backups an upgrade made, kept beside the store


class UpgradeProblem(ValueError):
    """RUN-2: a store this version can't open as it is: one a newer version wrote, or one whose backup failed."""

    def __init__(self, words: str, *, newer: bool = False) -> None:
        super().__init__(words)
        self.newer = newer


def written_by(db: sqlite3.Connection) -> str | None:
    """The version that last wrote this store, when it recorded one (5.1.0 and later)."""
    try:
        row = db.execute("SELECT value FROM settings WHERE key = ?", (PROGRAM,)).fetchone()
    except sqlite3.Error:
        return None
    found = _load(row[0], {}) if row else {}
    version = found.get("version") if type(found) is dict else None
    return version if type(version) is str and len(version) <= 40 else None


def newer_words(version: str | None, schema: int) -> str:
    """What `start`, `list`, `check` and the instance say of a store a newer version wrote."""
    writer = f"Bounded Response {version}" if version else "a newer Bounded Response"
    return (f"This runtime folder's store was written by {writer} (schema {schema}); this is {__version__} (schema "
            f"{SCHEMA_VERSION}), which can't read it, so it is left as it is. Install {version or 'that version'} or "
            "later again, or give this instance a new runtime folder.")


def backup(db: sqlite3.Connection, path: Path, schema: int) -> Path:
    """RUN-2: the store as it is, copied beside it before an upgrade migrates it (`agent.sqlite3.schema-7.bak`); only
    the newest MAX_BACKUPS stay. A backup that fails stops the upgrade, and the store is left as it was."""
    target = path.with_name(f"{path.name}.schema-{schema}.bak")
    try:
        with closing(sqlite3.connect(target)) as copy:
            db.backup(copy)
    except (sqlite3.Error, OSError) as error:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise UpgradeProblem(f"The store couldn't be backed up before its upgrade to schema {SCHEMA_VERSION} "
                             f"({type(error).__name__}), so it is left as it was: free some space or check the runtime "
                             "folder, then start the instance again.") from None
    def number(each: Path) -> int:
        middle = each.name[len(path.name) + len(".schema-"):-len(".bak")]
        return int(middle) if middle.isdigit() else -1
    kept = sorted(path.parent.glob(f"{path.name}.schema-*.bak"), key=number)
    for older in kept[:-MAX_BACKUPS]:
        try:
            older.unlink()
        except OSError:
            pass
    return target


def inspect(path: Path | str) -> dict[str, Any] | None:
    """RUN-2: a store's schema and the version that last wrote it, read without changing it; None when there is no
    store. `newer` when this version can't read it."""
    path = Path(path)
    if not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=2)) as db:
            schema = int(db.execute("PRAGMA user_version").fetchone()[0])
            version = written_by(db)
    except sqlite3.Error:
        return {"schema": None, "version": None, "newer": False, "readable": False}
    return {"schema": schema, "version": version, "newer": schema > SCHEMA_VERSION, "readable": True}


class AgentStore(StoreOperations, StoreChain):
    """One SQLite database, opened once; every method is safe to call from any thread."""

    def __init__(self, path: Path | str | None = DEFAULT_PATH) -> None:
        self.path = None if path is None else str(path)
        self.problem: str | None = None
        self.limits = StorageSettings()  # RUN-1: the server sets the [storage] settings in force
        # H4: the key that seals the decision history's head, from the private folder; none for a test's store.
        self._seal = None if self.path in (None, ":memory:") else chain.key()
        self._lock = threading.Lock()
        self._db: sqlite3.Connection | None = None
        if self.path is None:
            self.problem = "Persistence is off for this server."
            return
        self.newer = False  # RUN-2: a store a newer version wrote, left as it is
        db = None
        try:
            if self.path != ":memory:":
                Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.path, timeout=LOCK_WAIT, check_same_thread=False, isolation_level=None)
            self._migrate(db, None if self.path == ":memory:" else Path(self.path))
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")  # fails on a read-only database: no persistence then
            db.execute("ROLLBACK")
            self._stamp(db)
            self._db = db
        except UpgradeProblem as error:
            self.problem, self.newer = str(error), error.newer
            if db is not None:
                db.close()
        except (sqlite3.Error, OSError, ValueError) as error:
            self.problem = f"Bounded Response's database is unavailable ({type(error).__name__}); state won't survive a restart."
            if db is not None:
                db.close()

    @classmethod
    def in_memory(cls) -> "AgentStore":
        """A private database that lasts as long as this object: for tests."""
        return cls(":memory:")

    @property
    def available(self) -> bool:
        return self._db is not None

    def status(self) -> dict[str, Any]:
        return {"available": self.available, "problem": self.problem,
                "path": None if self.path in (None, ":memory:") else Path(self.path).name}

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    # ----- plumbing -----

    @staticmethod
    def _stamp(db: sqlite3.Connection) -> None:
        """RUN-2: which version of Bounded Response last opened the store for writing, and its schema. Written at
        every start, so a store that can't be written (a read-only runtime folder, RUN-5) is found here, not at
        the first record it can't keep."""
        value = _dump({"version": __version__, "schema": SCHEMA_VERSION})
        db.execute("INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET "
                   "value = excluded.value, updated_at = excluded.updated_at", (PROGRAM, value, _now()))

    @staticmethod
    def _migrate(db: sqlite3.Connection, path: Path | None = None) -> None:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise UpgradeProblem(newer_words(written_by(db), version), newer=True)  # left as it is: nothing written
        if path is not None:
            db.execute("PRAGMA journal_mode=WAL")
        if 0 < version < SCHEMA_VERSION and path is not None:
            backup(db, path, version)
        for target in range(version + 1, SCHEMA_VERSION + 1):
            db.execute("BEGIN")
            try:
                for statement in MIGRATIONS[target]:
                    db.execute(statement)
                db.execute(f"PRAGMA user_version = {target}")
                db.execute("COMMIT")
            except sqlite3.Error:
                db.execute("ROLLBACK")
                raise

    def _run(self, default: Any, work) -> Any:
        """Run `work(db)` in one transaction.

        A value that can't be stored (too large, not JSON) is refused and nothing changes. A
        database another program holds past the wait refuses this one call, and says so (RUN-5); any
        other database failure disables the store for the rest of this server's life, and says so.
        """
        with self._lock:
            if self._db is None:
                return default
            try:
                self._db.execute("BEGIN IMMEDIATE")
                try:
                    result = work(self._db)
                    self._db.execute("COMMIT")
                except BaseException:
                    if self._db.in_transaction:
                        self._db.execute("ROLLBACK")
                    raise
                if self.problem == HELD:
                    self.problem = None  # the other program let go
                return result
            except (ValueError, TypeError):
                return default
            except sqlite3.Error as error:
                if isinstance(error, sqlite3.OperationalError) and held_elsewhere(error):
                    # nothing of this call is kept (a control's journal entry, and so the control, with it), and the
                    # next call tries again
                    self.problem = HELD
                    return default
                self.problem = (f"Bounded Response's database failed ({type(error).__name__}); state won't survive "
                                "a restart.")
                try:
                    self._db.close()
                finally:
                    self._db = None
                return default

    # ----- settings -----

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self._run(None, lambda db: db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone())
        return default if row is None else _load(row[0], default)

    def set_setting(self, key: str, value: Any) -> bool:
        def work(db):
            db.execute("INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                       "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                       (key, _dump(value), _now()))
            return True
        return self._run(False, work)

    def bind_connector(self, connector: str) -> bool:
        """O2b: a runtime folder serves the instance of one connector. The first instance to open the
        store records its connector; for another connector the store closes, says why and returns
        False, and the server refuses to start on it."""
        def work(db):
            row = db.execute("SELECT value FROM settings WHERE key = 'connector'").fetchone()
            if row is None:
                db.execute("INSERT INTO settings (key, value, updated_at) VALUES ('connector', ?, ?)",
                           (_dump(connector), _now()))
                return connector
            return _load(row[0])
        owner = self._run(connector, work)
        if owner == connector:
            return True
        self.close()
        self.problem = (f"This runtime folder belongs to the {owner} connector's instance. Give the {connector} "
                        "agent its own runtime folder (BRA_RUNTIME_DIR, or bounded-agent serve --runtime-dir).")
        return False

    # ----- the decision history (U1) -----

    @staticmethod
    def _prune_decisions(db: sqlite3.Connection, now: datetime) -> None:
        """Keep the newest decisions; one that may still count against its option is never pruned, so
        nothing can push a caution out by making more decisions (T30)."""
        counting = (now - timedelta(seconds=decision_history.MAX_CAUTION_SECONDS)).isoformat()
        free = "(caution_at IS NULL OR caution_at < ?)"
        db.execute(f"DELETE FROM decisions WHERE created_at < ? AND {free}",
                   ((now - DECISION_RETENTION).isoformat(), counting))
        for where, keep in (("state = 'monitoring'", MAX_MONITORING), ("1 = 1", MAX_DECISIONS)):
            db.execute(f"DELETE FROM decisions WHERE {where} AND {free} AND decision_id NOT IN (SELECT decision_id "
                       f"FROM decisions WHERE {where} ORDER BY created_at DESC, rowid DESC LIMIT ?)", (counting, keep))
        db.execute("DELETE FROM decision_captures WHERE decision_id NOT IN (SELECT decision_id FROM decisions)")

    # ----- the decision history's chain (H4) -----

    def save_decision(self, record: dict[str, Any]) -> bool:
        """Add one decision's record. False when it can't be kept (then nothing runs automatically on it)."""
        def work(db: sqlite3.Connection) -> bool:
            if db.execute("SELECT 1 FROM decisions WHERE decision_id = ?", (record["decision_id"],)).fetchone():
                return False  # a decision is recorded once; its later steps settle it
            head = self._chain_head(db)
            text = _dump(record)
            before = {row[0] for row in db.execute("SELECT decision_id FROM decisions")}
            db.execute("INSERT INTO decisions (decision_id, created_at, action, state, caution_at, record) "
                       "VALUES (?, ?, ?, ?, NULL, ?)", (record["decision_id"], record["created_at"], record["action"],
                                                        record["state"], text))
            self._prune_decisions(db, datetime.now(timezone.utc))
            if db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] > DECISION_LIMIT:
                raise ValueError("The decision history is full.")  # rolled back: nothing is added
            after = {row[0] for row in db.execute("SELECT decision_id FROM decisions")}
            for pruned in sorted(before - after):
                head = self._chain_add(db, head, pruned, "pruned", "", keep=False)
            if record["decision_id"] in after:
                head = self._chain_add(db, head, record["decision_id"], "saved", chain.record_digest(text), keep=False)
            self._keep_head(db, head)
            return True
        return self._run(False, work) is True

    def settle_decision(self, decision_id: str, change: dict[str, Any]) -> bool:
        """Add a later step to a decision (its answer, its outcome, ...). False when there is no such record."""
        def work(db: sqlite3.Connection) -> bool:
            row = db.execute("SELECT record FROM decisions WHERE decision_id = ?", (decision_id,)).fetchone()
            record = None if row is None else _load(row[0])
            if type(record) is not dict:
                return False
            record = decision_history.settle(record, change)
            head = self._chain_head(db)
            text = _dump(record)
            db.execute("UPDATE decisions SET state = ?, caution_at = ?, record = ? WHERE decision_id = ?",
                       (record["state"], (record.get("caution") or {}).get("at"), text, decision_id))
            self._chain_add(db, head, decision_id, "settled", chain.record_digest(text))
            return True
        return self._run(False, work) is True

    def decision(self, decision_id: str) -> dict[str, Any] | None:
        row = self._run(None, lambda db: db.execute("SELECT record FROM decisions WHERE decision_id = ?",
                                                    (decision_id,)).fetchone())
        found = None if row is None else _load(row[0])
        return found if type(found) is dict else None

    def decisions(self, limit: int = DECISION_LIMIT, *, action: str | None = None) -> list[dict[str, Any]] | None:
        """The decisions kept, newest first; None when they can't be read (a caution then fails closed)."""
        def work(db: sqlite3.Connection) -> list[dict[str, Any]]:
            rows = db.execute("SELECT record FROM decisions " + ("WHERE action = ? " if action else "")
                              + "ORDER BY created_at DESC, rowid DESC LIMIT ?",
                              (*((action,) if action else ()), max(1, min(limit, DECISION_LIMIT)))).fetchall()
            found = [_load(row[0]) for row in rows]
            if not all(type(item) is dict for item in found):
                raise ValueError("A decision record is unreadable.")
            # H4 (D49): an edited, added or removed record breaks the chain, and a broken history is an
            # unreadable one: nothing runs automatically until a person looks.
            if self._verify_chain(db).broken:
                raise ValueError("The decision history's chain is broken.")
            return found
        return self._run(None, work)

    def save_capture(self, decision_id: str, digest: str, capture: dict[str, Any]) -> bool:
        """Keep one decision's capture for a replay, compressed; False when it is too large."""
        try:
            packed = zlib.compress(json.dumps(capture, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)
        except (TypeError, ValueError):
            return False
        if len(packed) > MAX_CAPTURE_BYTES:
            return False

        def work(db: sqlite3.Connection) -> bool:
            db.execute("INSERT OR REPLACE INTO decision_captures (decision_id, saved_at, digest, capture) "
                       "VALUES (?, ?, ?, ?)", (decision_id, _now(), digest, packed))
            db.execute("DELETE FROM decision_captures WHERE decision_id NOT IN (SELECT decision_id FROM decision_captures "
                       "ORDER BY saved_at DESC, rowid DESC LIMIT ?)", (MAX_CAPTURES,))
            return True
        return self._run(False, work) is True

    def capture(self, decision_id: str) -> dict[str, Any] | None:
        """One decision's kept capture: {"digest", "capture"}, or None."""
        row = self._run(None, lambda db: db.execute("SELECT digest, capture FROM decision_captures WHERE decision_id = ?",
                                                    (decision_id,)).fetchone())
        if row is None:
            return None
        try:
            unpack = zlib.decompressobj()
            raw = unpack.decompress(row[1], MAX_CAPTURE_TEXT)
            found = json.loads(raw) if unpack.eof else None
        except (zlib.error, ValueError):
            return None
        return {"digest": row[0], "capture": found} if type(found) is dict else None

    # ----- action requests (Q11) -----

    def save_request(self, record: dict[str, Any], state: str) -> bool:
        """Save a new action request, or its new state; an action ID is never reused for another
        request (False)."""
        if state not in REQUEST_STATES or type(record.get("action_id")) is not str:
            return False

        def work(db: sqlite3.Connection) -> bool:
            found = db.execute("SELECT record FROM action_requests WHERE action_id = ?",
                               (record["action_id"],)).fetchone()
            if found is not None:
                before = _load(found[0], {})
                if any(before.get(key) != record.get(key) for key in ("operation", "target", "connector")):
                    return False
                merged = {**before, **record}  # an answer adds its source and reason to what was saved
                if "reason" not in record:  # a reason belongs to the state that gave it (found live, revision 12)
                    merged.pop("reason", None)
                db.execute("UPDATE action_requests SET state = ?, record = ?, source = ?, reason = ? WHERE action_id = ?",
                           (state, _dump({**merged, "state": state}), _short(merged.get("source")),
                            _short(merged.get("reason")), record["action_id"]))
            else:
                db.execute("INSERT INTO action_requests (action_id, created_at, state, record, source, reason) "
                           "VALUES (?, ?, ?, ?, ?, ?)",
                           (record["action_id"], _now(), state, _dump({**record, "state": state}),
                            _short(record.get("source")), _short(record.get("reason"))))
            self._prune_requests(db, datetime.now(timezone.utc))
            return True
        return self._run(False, work) is True

    def requests(self, states: tuple[str, ...] | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """Saved action requests, newest first, in any of `states`."""
        def work(db: sqlite3.Connection) -> list[dict[str, Any]]:
            if states:
                marks = ",".join("?" * len(states))
                rows = db.execute(f"SELECT record FROM action_requests WHERE state IN ({marks}) "
                                  "ORDER BY created_at DESC LIMIT ?", (*states, limit)).fetchall()
            else:
                rows = db.execute("SELECT record FROM action_requests ORDER BY created_at DESC LIMIT ?",
                                  (limit,)).fetchall()
            return [_load(row[0], {}) for row in rows]
        return self._run([], work)

    # ----- the flow graph (S1) -----

    def save_graph(self, graph: dict[str, Any]) -> bool:
        """Keep one run's flow graph snapshot (product/flowgraph.py), and only the newest runs'."""
        run_id = graph.get("run_id") if type(graph) is dict else None
        if type(run_id) is not str or not run_id:
            return False

        def work(db):
            db.execute("INSERT INTO flow_graphs (run_id, saved_at, graph) VALUES (?, ?, ?) "
                       "ON CONFLICT(run_id) DO UPDATE SET saved_at = excluded.saved_at, graph = excluded.graph",
                       (run_id, _now(), _dump(graph)))
            db.execute("DELETE FROM flow_graphs WHERE run_id NOT IN (SELECT run_id FROM flow_graphs "
                       "ORDER BY saved_at DESC LIMIT ?)", (MAX_GRAPHS,))
            return True
        return self._run(False, work)

    def load_graph(self, run_id: str | None = None) -> dict[str, Any] | None:
        """A run's stored flow graph, or the newest one; None if there is none."""
        def work(db):
            if run_id is None:
                return db.execute("SELECT graph FROM flow_graphs ORDER BY saved_at DESC LIMIT 1").fetchone()
            return db.execute("SELECT graph FROM flow_graphs WHERE run_id = ?", (run_id,)).fetchone()
        row = self._run(None, work)
        return None if row is None else _load(row[0], None)

    # ----- learned counter rates (N5c) -----

    def load_profile(self, connector: str) -> dict[str, Any] | None:
        row = self._run(None, lambda db: db.execute("SELECT profile FROM metric_profiles WHERE connector = ?",
                                                    (connector,)).fetchone())
        return None if row is None else _load(row[0], None)

    def save_profile(self, connector: str, profile: dict[str, Any]) -> bool:
        def work(db):
            db.execute("INSERT INTO metric_profiles (connector, profile, updated_at) VALUES (?, ?, ?) "
                       "ON CONFLICT(connector) DO UPDATE SET profile = excluded.profile, updated_at = excluded.updated_at",
                       (connector, _dump(profile), _now()))
            return True
        return self._run(False, work)

    # ----- the write lease (N7) -----

    # ----- the operations journal (N7) -----

    # ----- the watch -----

    # ----- Bounded Response's own controls -----

    # ----- bounded autonomy -----

    # ----- incidents -----

    def save_incident(self, incident: dict[str, Any]) -> bool:
        def work(db):
            db.execute("INSERT INTO incidents (incident_id, run_id, opened_at, closed_at, status, record) "
                       "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(incident_id) DO UPDATE SET "
                       "run_id = excluded.run_id, closed_at = excluded.closed_at, status = excluded.status, "
                       "record = excluded.record",
                       (incident["incident_id"], incident.get("run_id"), incident["opened_at"],
                        incident.get("closed_at"), incident["status"], _dump(incident)))
            self._prune_incidents(db, datetime.now(timezone.utc))
            return True
        return self._run(False, work)

    def _prune_incidents(self, db: sqlite3.Connection, now: datetime) -> int:
        """RUN-1: past the newest `incidents_kept`, or older than `incident_days`, a closed incident goes with its
        timeline and steps; an open one never does."""
        cutoff = (now - timedelta(days=self.limits.incident_days)).isoformat()
        stale = db.execute("SELECT incident_id FROM incidents WHERE status != 'open' AND (COALESCE(closed_at, opened_at) "
                           "< ? OR incident_id IN (SELECT incident_id FROM incidents ORDER BY opened_at DESC LIMIT -1 "
                           "OFFSET ?))", (cutoff, self.limits.incidents_kept)).fetchall()
        for (identifier,) in stale:
            db.execute("DELETE FROM incident_steps WHERE incident_id = ?", (identifier,))
            db.execute("DELETE FROM incident_events WHERE incident_id = ?", (identifier,))
            db.execute("DELETE FROM incidents WHERE incident_id = ?", (identifier,))
        return len(stale)

    def _prune_requests(self, db: sqlite3.Connection, now: datetime) -> int:
        """RUN-1: past the newest `requests_kept`, or older than `request_days`, a settled request goes; one that still
        waits, or was approved and not yet settled, never does."""
        marks = ",".join("?" * len(SETTLED_REQUEST_STATES))
        cutoff = (now - timedelta(days=self.limits.request_days)).isoformat()
        return db.execute(f"DELETE FROM action_requests WHERE state IN ({marks}) AND (created_at < ? OR action_id NOT IN "
                          "(SELECT action_id FROM action_requests ORDER BY created_at DESC LIMIT ?))",
                          (*SETTLED_REQUEST_STATES, cutoff, self.limits.requests_kept)).rowcount

    def prune(self, now: datetime | None = None) -> dict[str, int]:
        """RUN-1: what the limits allow no longer, pruned now (at start, and as records are saved): how many of each."""
        moment = now or datetime.now(timezone.utc)

        def work(db: sqlite3.Connection) -> dict[str, int]:
            return {"incidents": self._prune_incidents(db, moment), "requests": self._prune_requests(db, moment)}
        return self._run({"incidents": 0, "requests": 0}, work)

    def counts(self) -> dict[str, int]:
        """RUN-1: how many rows the store keeps of what grows."""
        tables = ("incidents", "incident_events", "incident_steps", "action_requests", "decisions", "decision_captures",
                  "operations")

        def work(db: sqlite3.Connection) -> dict[str, int]:
            return {table: int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]) for table in tables}
        return self._run({}, work)

    # ----- flags marked expected (USE-5, D76), on the decision history's chain -----

    def save_mark(self, record: dict[str, Any]) -> bool:
        """Keep one mark, chained like a decision; past MAX_MARKS the oldest go, each pruning chained too."""
        from product.expected import MAX_MARKS

        def work(db: sqlite3.Connection) -> bool:
            head = self._chain_head(db)
            text = _dump(record)
            db.execute("INSERT INTO expected_marks (mark_id, created_at, rule, record) VALUES (?, ?, ?, ?)",
                       (record["mark_id"], record["created_at"], record["rule"], text))
            gone = [row[0] for row in db.execute(
                "SELECT mark_id FROM expected_marks WHERE mark_id NOT IN (SELECT mark_id FROM expected_marks "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?)", (MAX_MARKS,)).fetchall()]
            for mark_id in gone:
                db.execute("DELETE FROM expected_marks WHERE mark_id = ?", (mark_id,))
                head = self._chain_add(db, head, mark_id, "pruned", "", keep=False)
            head = self._chain_add(db, head, record["mark_id"], "saved", chain.record_digest(text), keep=False)
            self._keep_head(db, head)
            return True
        return self._run(False, work) is True

    def marks(self, limit: int = 500) -> list[dict[str, Any]] | None:
        """The marks kept, newest first; None when they can't be read, or the chain is broken."""
        def work(db: sqlite3.Connection) -> list[dict[str, Any]]:
            rows = db.execute("SELECT record FROM expected_marks ORDER BY created_at DESC, rowid DESC LIMIT ?",
                              (max(1, min(limit, 500)),)).fetchall()
            found = [_load(row[0]) for row in rows]
            if not all(type(item) is dict for item in found) or self._verify_chain(db).broken:
                raise ValueError("A mark is unreadable, or the chain is broken.")
            return found
        return self._run(None, work)

    # ----- each day's counts (USE-6) -----

    def count_day(self, key: str, amount: int = 1, at: datetime | None = None) -> bool:
        """Add `amount` to one of the day's counts (its UTC day); past DAILY_DAYS days the oldest go."""
        if type(amount) is not int or amount <= 0 or type(key) is not str or not 0 < len(key) <= 120:
            return False
        day = (at or datetime.now(timezone.utc)).astimezone(timezone.utc).date()

        def work(db: sqlite3.Connection) -> bool:
            db.execute("INSERT INTO daily_counts (day, key, value) VALUES (?, ?, ?) "
                       "ON CONFLICT(day, key) DO UPDATE SET value = value + excluded.value", (day.isoformat(), key, amount))
            db.execute("DELETE FROM daily_counts WHERE day < ?", ((day - timedelta(days=DAILY_DAYS)).isoformat(),))
            return True
        return self._run(False, work) is True

    def daily(self, since: str) -> dict[str, dict[str, int]] | None:
        """Each day's counts from `since` (an ISO day) on: {day: {key: value}}; None when they can't be read."""
        def work(db: sqlite3.Connection) -> dict[str, dict[str, int]]:
            found: dict[str, dict[str, int]] = {}
            for day, key, value in db.execute("SELECT day, key, value FROM daily_counts WHERE day >= ? ORDER BY day",
                                              (since,)).fetchall():
                found.setdefault(day, {})[key] = int(value)
            return found
        return self._run(None, work)

    def add_incident_step(self, incident_id: str, step: dict[str, Any]) -> bool:
        """DASH-2: one agent step on an incident; past MAX_INCIDENT_STEPS the oldest go."""
        def work(db: sqlite3.Connection) -> bool:
            db.execute("INSERT INTO incident_steps (incident_id, at, record) VALUES (?, ?, ?)",
                       (incident_id, step["at"], _dump(step)))
            db.execute("DELETE FROM incident_steps WHERE incident_id = ? AND id NOT IN "
                       "(SELECT id FROM incident_steps WHERE incident_id = ? ORDER BY id DESC LIMIT ?)",
                       (incident_id, incident_id, MAX_INCIDENT_STEPS))
            return True
        return self._run(False, work) is True

    def incident_steps(self, incident_id: str) -> list[dict[str, Any]]:
        return self._run([], lambda db: [_load(row[0]) for row in db.execute(
            "SELECT record FROM incident_steps WHERE incident_id = ? ORDER BY id", (incident_id,)).fetchall()])

    def add_incident_event(self, incident_id: str, event: dict[str, Any]) -> bool:
        def work(db):
            db.execute("INSERT INTO incident_events (incident_id, at, kind, record) VALUES (?, ?, ?, ?)",
                       (incident_id, event["at"], event["kind"], _dump(event)))
            db.execute("DELETE FROM incident_events WHERE incident_id = ? AND id NOT IN "
                       "(SELECT id FROM incident_events WHERE incident_id = ? ORDER BY id DESC LIMIT ?)",
                       (incident_id, incident_id, MAX_INCIDENT_EVENTS))
            return True
        return self._run(False, work)

    def incidents(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._run([], lambda db: db.execute(
            "SELECT record FROM incidents ORDER BY opened_at DESC LIMIT ?",
            (max(1, min(limit, max(MAX_INCIDENTS, self.limits.incidents_kept))),)
        ).fetchall())
        return [record for record in (_load(row[0]) for row in rows) if type(record) is dict]

    def incident_events(self, incident_id: str) -> list[dict[str, Any]]:
        rows = self._run([], lambda db: db.execute(
            "SELECT record FROM incident_events WHERE incident_id = ? ORDER BY id", (incident_id,)).fetchall())
        return [record for record in (_load(row[0]) for row in rows) if type(record) is dict]

    def open_incident(self) -> dict[str, Any] | None:
        row = self._run(None, lambda db: db.execute(
            "SELECT record FROM incidents WHERE status = 'open' ORDER BY opened_at DESC LIMIT 1").fetchone())
        record = None if row is None else _load(row[0])
        return record if type(record) is dict else None
