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
"""

from __future__ import annotations

import json
import sqlite3
import threading
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from product import chain, decision_history, paths

DEFAULT_PATH = paths.runtime_dir() / "agent.sqlite3"  # BRA_RUNTIME_DIR, else the clone's runtime/ (O2a)
SCHEMA_VERSION = 8
MAX_GRAPHS = 4                 # the newest runs' flow graphs kept
MAX_INCIDENTS = 200            # newest kept; older ones and their timelines are pruned
MAX_INCIDENT_EVENTS = 200      # per incident
LEDGER_RETENTION = timedelta(days=2)
AUTONOMY_RETENTION = timedelta(days=7)
MAX_VALUE_BYTES = 256 * 1024   # a JSON value in any column
MAX_OPERATIONS = 500           # settled operations kept, newest first
UNSETTLED = ("started", "dispatched")  # an operation's states before it is settled

MIGRATIONS = {
    1: [
        """CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)""",
        """CREATE TABLE watch_cursor (run_id TEXT PRIMARY KEY, sequence INTEGER NOT NULL,
                                      pending TEXT NOT NULL, resync INTEGER NOT NULL DEFAULT 0,
                                      updated_at TEXT NOT NULL)""",
        """CREATE TABLE restore_offered (run_id TEXT NOT NULL, key TEXT NOT NULL, offered_at TEXT NOT NULL,
                                         PRIMARY KEY (run_id, key))""",
        """CREATE TABLE agent_controls (id INTEGER PRIMARY KEY CHECK (id = 1), controls TEXT NOT NULL,
                                        executions TEXT NOT NULL, updated_at TEXT NOT NULL)""",
        """CREATE TABLE model_ledger (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
                                      kind TEXT NOT NULL, calls INTEGER NOT NULL)""",
        """CREATE TABLE autonomy_ledger (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
                                         proposal_id TEXT NOT NULL, action TEXT NOT NULL, outcome TEXT NOT NULL)""",
        """CREATE TABLE incidents (incident_id TEXT PRIMARY KEY, run_id TEXT, opened_at TEXT NOT NULL,
                                   closed_at TEXT, status TEXT NOT NULL, record TEXT NOT NULL)""",
        """CREATE TABLE incident_events (id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT NOT NULL,
                                         at TEXT NOT NULL, kind TEXT NOT NULL, record TEXT NOT NULL)""",
        "CREATE INDEX incident_events_by_incident ON incident_events (incident_id, id)",
        "CREATE INDEX model_ledger_by_time ON model_ledger (kind, at)",
    ],
    # N5c: the anomaly detector's learned rates, one profile per connector.
    2: [
        """CREATE TABLE metric_profiles (connector TEXT PRIMARY KEY, profile TEXT NOT NULL,
                                         updated_at TEXT NOT NULL)""",
    ],
    # N7: the operations journal and the single-writer lease.
    3: [
        """CREATE TABLE operations (operation_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
                                    state TEXT NOT NULL, record TEXT NOT NULL)""",
        "CREATE INDEX operations_by_state ON operations (state, created_at)",
        """CREATE TABLE lease (name TEXT PRIMARY KEY, holder TEXT NOT NULL, acquired_at TEXT NOT NULL,
                               renewed_at TEXT NOT NULL, expires_at TEXT NOT NULL)""",
    ],
    # S1: the flow graph of each recent run, built by the watch from its scans.
    4: [
        """CREATE TABLE flow_graphs (run_id TEXT PRIMARY KEY, saved_at TEXT NOT NULL, graph TEXT NOT NULL)""",
    ],
    # Q11: every action request and the policy gate's outcome, saved before anything is decided;
    # Q12's inbox and Q13's recommendations read them.
    5: [
        """CREATE TABLE action_requests (action_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
                                         state TEXT NOT NULL, record TEXT NOT NULL)""",
        "CREATE INDEX action_requests_by_state ON action_requests (state, created_at)",
    ],
    # Q20a, Q26a: who answered a request (the dashboard, the terminal or the hub) and a rejection's reason.
    6: [
        "ALTER TABLE action_requests ADD COLUMN source TEXT",
        "ALTER TABLE action_requests ADD COLUMN reason TEXT",
    ],
    # U1 (D49): the decision history, and the captures a replay reads. `caution_at` is when a record last
    # counted against its option (product/decision_history.py): within the longest window it is never pruned.
    7: [
        """CREATE TABLE decisions (decision_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, action TEXT NOT NULL,
                                   state TEXT NOT NULL, caution_at TEXT, record TEXT NOT NULL)""",
        "CREATE INDEX decisions_by_time ON decisions (created_at)",
        "CREATE INDEX decisions_by_action ON decisions (action, created_at)",
        """CREATE TABLE decision_captures (decision_id TEXT PRIMARY KEY, saved_at TEXT NOT NULL,
                                           digest TEXT NOT NULL, capture BLOB NOT NULL)""",
    ],
    # H4 (T50): the decision history's chain. Every record saved, every later step and every record pruned
    # adds an entry with the digest of the record as it then is; the head, sealed, is a setting.
    8: [
        """CREATE TABLE decision_chain (seq INTEGER PRIMARY KEY AUTOINCREMENT, decision_id TEXT NOT NULL,
                                        kind TEXT NOT NULL, record_digest TEXT NOT NULL, prev TEXT NOT NULL,
                                        digest TEXT NOT NULL)""",
    ],
}
CHAIN_HEAD = "decision_chain_head"
CHAIN_LIMIT = 20000            # entries kept; older ones of records no longer kept go, and the base moves on
MAX_ACTION_REQUESTS = 500      # kept, newest first
MAX_DECISIONS, MAX_MONITORING = 1000, 200   # decisions kept, newest first; of continued monitoring, fewer
DECISION_LIMIT = 5000          # with every record that still counts: past it no new one is taken (and no
                               # automatic action runs without its record)
DECISION_RETENTION = timedelta(days=180)
MAX_CAPTURES = 50              # the newest decisions' captures kept for a replay
MAX_CAPTURE_BYTES = 256 * 1024  # one capture, compressed
MAX_CAPTURE_TEXT = 8 * 1024 * 1024  # and as text
REQUEST_STATES = ("requested", "automatic", "approval", "denied", "recommendation", "waiting", "approved",
                  "rejected", "expired", "applied", "failed", "cleared")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _short(value: Any) -> str | None:
    return value[:300] if type(value) is str else None


def history_verdict(path: Path, secret: bytes | None = None) -> chain.Verdict:
    """H4: a store file's decision history against its chain, read only; nothing is created or changed."""
    from contextlib import closing
    if not Path(path).is_file():
        return chain.Verdict("absent")
    try:
        with closing(sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True, timeout=2)) as db:
            names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if "decisions" not in names:
                return chain.Verdict("absent")
            records = dict(db.execute("SELECT decision_id, record FROM decisions").fetchall())
            row = db.execute("SELECT value FROM settings WHERE key = ?", (CHAIN_HEAD,)).fetchone()
            if "decision_chain" not in names or row is None:
                return chain.Verdict("unsigned", 0, "", "no chain yet: the instance begins one with the records it "
                                                         "holds at its next start" if records else "")
            entries = db.execute("SELECT seq, decision_id, kind, record_digest, prev, digest FROM decision_chain "
                                 "ORDER BY seq").fetchall()
    except sqlite3.Error as error:
        return chain.Verdict("broken", 0, "the store", f"it can't be read ({type(error).__name__})")
    return chain.verify_entries(entries, records, _load(row[0]), "decisions", secret)


def _dump(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    if len(text.encode("utf-8")) > MAX_VALUE_BYTES:
        raise ValueError("Stored value exceeds its size limit.")
    return text


def _load(text: str | None, default: Any = None) -> Any:
    if text is None:
        return default
    try:
        return json.loads(text)
    except ValueError:
        return default


class AgentStore:
    """One SQLite database, opened once; every method is safe to call from any thread."""

    def __init__(self, path: Path | str | None = DEFAULT_PATH) -> None:
        self.path = None if path is None else str(path)
        self.problem: str | None = None
        # H4: the key that seals the decision history's head, from the private folder; none for a test's store.
        self._seal = None if self.path in (None, ":memory:") else chain.key()
        self._lock = threading.Lock()
        self._db: sqlite3.Connection | None = None
        if self.path is None:
            self.problem = "Persistence is off for this server."
            return
        try:
            if self.path != ":memory:":
                Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.path, timeout=5, check_same_thread=False, isolation_level=None)
            if self.path != ":memory:":
                db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA foreign_keys=ON")
            self._migrate(db)
            db.execute("BEGIN IMMEDIATE")  # fails on a read-only database: no persistence then
            db.execute("ROLLBACK")
            self._db = db
        except (sqlite3.Error, OSError, ValueError) as error:
            self.problem = f"Bounded Response's database is unavailable ({type(error).__name__}); state won't survive a restart."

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
    def _migrate(db: sqlite3.Connection) -> None:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise ValueError("The store is newer than this build.")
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
        database failure disables the store for the rest of this server's life, and says so.
        """
        with self._lock:
            if self._db is None:
                return default
            try:
                self._db.execute("BEGIN IMMEDIATE")
                try:
                    result = work(self._db)
                    self._db.execute("COMMIT")
                    return result
                except BaseException:
                    self._db.execute("ROLLBACK")
                    raise
            except (ValueError, TypeError):
                return default
            except sqlite3.Error as error:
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

    def _chain_head(self, db: sqlite3.Connection) -> dict[str, Any]:
        """The chain's head; a history from before the chain begins it with the records it holds."""
        row = db.execute("SELECT value FROM settings WHERE key = ?", (CHAIN_HEAD,)).fetchone()
        head = None if row is None else _load(row[0])
        if type(head) is dict:
            return head
        head = {"base": chain.GENESIS, "head": chain.GENESIS, "count": 0}
        for decision_id, text in db.execute("SELECT decision_id, record FROM decisions ORDER BY created_at, rowid"
                                            ).fetchall():
            head = self._chain_add(db, head, decision_id, "existing", chain.record_digest(text), keep=False)
        return self._keep_head(db, head)

    def _chain_add(self, db: sqlite3.Connection, head: dict[str, Any], decision_id: str, kind: str, digest: str,
                   *, keep: bool = True) -> dict[str, Any]:
        following = chain.link(head["head"], chain.entry_payload(decision_id, kind, digest))
        db.execute("INSERT INTO decision_chain (decision_id, kind, record_digest, prev, digest) VALUES (?, ?, ?, ?, ?)",
                   (decision_id, kind, digest, head["head"], following))
        head = {"base": head["base"], "head": following, "count": head["count"] + 1}
        if keep:
            self._keep_head(db, head)
        return head

    def _keep_head(self, db: sqlite3.Connection, head: dict[str, Any]) -> dict[str, Any]:
        if head["count"] > CHAIN_LIMIT:
            head = self._trim_chain(db, head)
        sealed = {**head, "seal": chain.seal(self._seal, "decisions", head)}
        db.execute("INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                   "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                   (CHAIN_HEAD, _dump(sealed), _now()))
        return sealed

    @staticmethod
    def _trim_chain(db: sqlite3.Connection, head: dict[str, Any]) -> dict[str, Any]:
        """Drop the oldest entries, up to the first that is still a kept record's last; the base moves on."""
        kept_last = db.execute("SELECT MIN(last) FROM (SELECT MAX(seq) AS last FROM decision_chain WHERE decision_id "
                               "IN (SELECT decision_id FROM decisions) GROUP BY decision_id)").fetchone()[0]
        first = db.execute("SELECT MIN(seq) FROM decision_chain").fetchone()[0]
        cut = min(kept_last - 1 if kept_last else head["count"], first + head["count"] - CHAIN_LIMIT // 2)
        row = db.execute("SELECT digest FROM decision_chain WHERE seq = ?", (cut,)).fetchone()
        if row is None:
            return head
        removed = db.execute("DELETE FROM decision_chain WHERE seq <= ?", (cut,)).rowcount
        return {"base": row[0], "head": head["head"], "count": head["count"] - removed}

    def history_check(self) -> dict[str, Any]:
        """H4: whether the decision history is the one its chain records (intact, unsigned, broken)."""
        def work(db: sqlite3.Connection) -> dict[str, Any]:
            return self._verify_chain(db).view()
        return self._run(None, work) or {"status": "unavailable", "count": 0, "where": "", "detail": ""}

    def _verify_chain(self, db: sqlite3.Connection) -> chain.Verdict:
        head = self._chain_head(db)
        entries = db.execute("SELECT seq, decision_id, kind, record_digest, prev, digest FROM decision_chain "
                             "ORDER BY seq").fetchall()
        records = dict(db.execute("SELECT decision_id, record FROM decisions").fetchall())
        return chain.verify_entries(entries, records, head, "decisions", self._seal)

    def reseal_history(self) -> dict[str, Any] | None:
        """After a person looked at a broken history: its records, as they are, begin a new chain."""
        def work(db: sqlite3.Connection) -> dict[str, Any]:
            db.execute("DELETE FROM decision_chain")
            db.execute("DELETE FROM settings WHERE key = ?", (CHAIN_HEAD,))
            self._chain_head(db)
            return self._verify_chain(db).view()
        return self._run(None, work)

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
            db.execute("DELETE FROM action_requests WHERE action_id NOT IN (SELECT action_id FROM action_requests "
                       "ORDER BY created_at DESC LIMIT ?)", (MAX_ACTION_REQUESTS,))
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

    @staticmethod
    def _claim(db: sqlite3.Connection, name: str, holder: str, now: datetime, ttl: timedelta) -> tuple[bool, str, str]:
        """Acquire or renew the lease inside the caller's transaction: (held, holder, expires_at)."""
        row = db.execute("SELECT holder, acquired_at, expires_at FROM lease WHERE name = ?", (name,)).fetchone()
        if row is not None and row[0] != holder and datetime.fromisoformat(row[2]) > now:
            return False, row[0], row[2]
        acquired = row[1] if row is not None and row[0] == holder else now.isoformat()
        expires = (now + ttl).isoformat()
        db.execute("INSERT INTO lease (name, holder, acquired_at, renewed_at, expires_at) VALUES (?, ?, ?, ?, ?) "
                   "ON CONFLICT(name) DO UPDATE SET holder = excluded.holder, acquired_at = excluded.acquired_at, "
                   "renewed_at = excluded.renewed_at, expires_at = excluded.expires_at",
                   (name, holder, acquired, now.isoformat(), expires))
        return True, holder, expires

    def claim_lease(self, name: str, holder: str, now: datetime, ttl: timedelta) -> tuple[bool, str, str] | None:
        """Take the lease if it is free or expired, or renew it if `holder` has it. None without a store."""
        return self._run(None, lambda db: self._claim(db, name, holder, now, ttl))

    def release_lease(self, name: str, holder: str) -> bool:
        def work(db):
            return db.execute("DELETE FROM lease WHERE name = ? AND holder = ?", (name, holder)).rowcount == 1
        return self._run(False, work)

    # ----- the operations journal (N7) -----

    def begin_operation(self, record: dict[str, Any]) -> str | None:
        """Write an operation before anything is dispatched. Refused (None) while another operation
        is unsettled: nothing new goes out until an earlier one is accounted for. An operation ID the
        journal already holds (an action request's, Q11) is refused too: the same request never goes
        out twice."""
        def work(db):
            if db.execute("SELECT 1 FROM operations WHERE state IN (?, ?) LIMIT 1", UNSETTLED).fetchone():
                return None
            if db.execute("SELECT 1 FROM operations WHERE operation_id = ?", (record["operation_id"],)).fetchone():
                return None
            db.execute("INSERT INTO operations (operation_id, created_at, state, record) VALUES (?, ?, ?, ?)",
                       (record["operation_id"], record["created_at"], "started", _dump({**record, "state": "started"})))
            return record["operation_id"]
        return self._run(None, work)

    def dispatch_operation(self, operation_id: str, step: dict[str, Any], lease: tuple[str, str, timedelta],
                           now: datetime) -> bool:
        """Record one write as dispatched, in the same transaction that renews the lease: False (and
        nothing written) unless this instance still holds the lease and no other operation is unsettled."""
        name, holder, ttl = lease

        def work(db):
            if not self._claim(db, name, holder, now, ttl)[0]:
                return False
            if db.execute("SELECT 1 FROM operations WHERE state IN (?, ?) AND operation_id != ? LIMIT 1",
                          (*UNSETTLED, operation_id)).fetchone():
                return False
            row = db.execute("SELECT record FROM operations WHERE operation_id = ? AND state IN (?, ?)",
                             (operation_id, *UNSETTLED)).fetchone()
            record = None if row is None else _load(row[0])
            if type(record) is not dict:
                return False
            record = {**record, "state": "dispatched", "dispatched_at": record.get("dispatched_at") or now.isoformat(),
                      "dispatches": [*(record.get("dispatches") or []), step][:8]}
            db.execute("UPDATE operations SET state = 'dispatched', record = ? WHERE operation_id = ?",
                       (_dump(record), operation_id))
            return True
        return self._run(False, work)

    def settle_operation(self, operation_id: str, state: str, fields: dict[str, Any]) -> bool:
        """Settle an operation once: as it ended, or as reconciliation found it."""
        def work(db):
            row = db.execute("SELECT record FROM operations WHERE operation_id = ? AND state IN (?, ?)",
                             (operation_id, *UNSETTLED)).fetchone()
            record = None if row is None else _load(row[0])
            if type(record) is not dict:
                return False
            db.execute("UPDATE operations SET state = ?, record = ? WHERE operation_id = ?",
                       (state, _dump({**record, **fields, "state": state, "ended_at": _now()}), operation_id))
            stale = db.execute("SELECT operation_id FROM operations WHERE state NOT IN (?, ?) "
                               "ORDER BY created_at DESC LIMIT -1 OFFSET ?", (*UNSETTLED, MAX_OPERATIONS)).fetchall()
            for (identifier,) in stale:
                db.execute("DELETE FROM operations WHERE operation_id = ?", (identifier,))
            return True
        return self._run(False, work)

    def unsettled_operations(self) -> list[dict[str, Any]]:
        rows = self._run([], lambda db: db.execute(
            "SELECT record FROM operations WHERE state IN (?, ?) ORDER BY created_at", UNSETTLED).fetchall())
        return [record for record in (_load(row[0]) for row in rows) if type(record) is dict]

    def recent_operations(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._run([], lambda db: db.execute(
            "SELECT record FROM operations ORDER BY created_at DESC LIMIT ?", (max(1, min(limit, 100)),)).fetchall())
        return [record for record in (_load(row[0]) for row in rows) if type(record) is dict]

    # ----- the watch -----

    def load_cursor(self) -> dict[str, Any] | None:
        """The newest saved cursor: {run_id, sequence, pending, resync}, or None.

        `resync` means Bounded Response's own control or probe ran after `sequence`: the next scan skips
        the events that came in between instead of flagging them.
        """
        row = self._run(None, lambda db: db.execute(
            "SELECT run_id, sequence, pending, resync FROM watch_cursor ORDER BY updated_at DESC LIMIT 1"
        ).fetchone())
        if row is None:
            return None
        return {"run_id": row[0], "sequence": int(row[1]), "pending": _load(row[2], []), "resync": bool(row[3])}

    def save_cursor(self, run_id: str, sequence: int, pending: list[dict[str, Any]], resync: bool = False) -> bool:
        def work(db):
            db.execute("DELETE FROM watch_cursor WHERE run_id != ?", (run_id,))
            db.execute("INSERT INTO watch_cursor (run_id, sequence, pending, resync, updated_at) "
                       "VALUES (?, ?, ?, ?, ?) ON CONFLICT(run_id) DO UPDATE SET sequence = excluded.sequence, "
                       "pending = excluded.pending, resync = excluded.resync, updated_at = excluded.updated_at",
                       (run_id, int(sequence), _dump(pending), int(bool(resync)), _now()))
            return True
        return self._run(False, work)

    def load_offered(self, run_id: str) -> set[str]:
        rows = self._run([], lambda db: db.execute(
            "SELECT key FROM restore_offered WHERE run_id = ?", (run_id,)).fetchall())
        return {row[0] for row in rows}

    def add_offered(self, run_id: str, key: str) -> bool:
        def work(db):
            db.execute("DELETE FROM restore_offered WHERE run_id != ?", (run_id,))
            db.execute("INSERT OR IGNORE INTO restore_offered (run_id, key, offered_at) VALUES (?, ?, ?)",
                       (run_id, key, _now()))
            return True
        return self._run(False, work)

    def record_calls(self, at: datetime, calls: int, kind: str = "watch") -> bool:
        if calls <= 0:
            return True
        def work(db):
            db.execute("INSERT INTO model_ledger (at, kind, calls) VALUES (?, ?, ?)", (at.isoformat(), kind, calls))
            db.execute("DELETE FROM model_ledger WHERE at < ?", ((at - LEDGER_RETENTION).isoformat(),))
            return True
        return self._run(False, work)

    def calls_since(self, since: datetime, kind: str = "watch") -> list[tuple[datetime, int]]:
        rows = self._run([], lambda db: db.execute(
            "SELECT at, calls FROM model_ledger WHERE kind = ? AND at >= ? ORDER BY at",
            (kind, since.isoformat())).fetchall())
        return [(datetime.fromisoformat(at), int(calls)) for at, calls in rows]

    # ----- Bounded Response's own controls -----

    def load_controls(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        row = self._run(None, lambda db: db.execute(
            "SELECT controls, executions FROM agent_controls WHERE id = 1").fetchone())
        if row is None:
            return {}, []
        controls, executions = _load(row[0], {}), _load(row[1], [])
        return (controls if type(controls) is dict else {}), (executions if type(executions) is list else [])

    def save_controls(self, controls: dict[str, Any], executions: list[dict[str, Any]]) -> bool:
        def work(db):
            db.execute("INSERT INTO agent_controls (id, controls, executions, updated_at) VALUES (1, ?, ?, ?) "
                       "ON CONFLICT(id) DO UPDATE SET controls = excluded.controls, "
                       "executions = excluded.executions, updated_at = excluded.updated_at",
                       (_dump(controls), _dump(executions), _now()))
            return True
        return self._run(False, work)

    # ----- bounded autonomy -----

    def record_autonomy(self, at: datetime, proposal_id: str, action: str, outcome: str) -> bool:
        def work(db):
            db.execute("INSERT INTO autonomy_ledger (at, proposal_id, action, outcome) VALUES (?, ?, ?, ?)",
                       (at.isoformat(), proposal_id, action, outcome))
            db.execute("DELETE FROM autonomy_ledger WHERE at < ?", ((at - AUTONOMY_RETENTION).isoformat(),))
            return True
        return self._run(False, work)

    def autonomy_since(self, since: datetime) -> list[dict[str, Any]]:
        rows = self._run([], lambda db: db.execute(
            "SELECT at, proposal_id, action, outcome FROM autonomy_ledger WHERE at >= ? ORDER BY at",
            (since.isoformat(),)).fetchall())
        return [{"at": at, "proposal_id": proposal, "action": action, "outcome": outcome}
                for at, proposal, action, outcome in rows]

    # ----- incidents -----

    def save_incident(self, incident: dict[str, Any]) -> bool:
        def work(db):
            db.execute("INSERT INTO incidents (incident_id, run_id, opened_at, closed_at, status, record) "
                       "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(incident_id) DO UPDATE SET "
                       "run_id = excluded.run_id, closed_at = excluded.closed_at, status = excluded.status, "
                       "record = excluded.record",
                       (incident["incident_id"], incident.get("run_id"), incident["opened_at"],
                        incident.get("closed_at"), incident["status"], _dump(incident)))
            stale = db.execute("SELECT incident_id FROM incidents ORDER BY opened_at DESC LIMIT -1 OFFSET ?",
                               (MAX_INCIDENTS,)).fetchall()
            for (identifier,) in stale:
                db.execute("DELETE FROM incident_events WHERE incident_id = ?", (identifier,))
                db.execute("DELETE FROM incidents WHERE incident_id = ?", (identifier,))
            return True
        return self._run(False, work)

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
            "SELECT record FROM incidents ORDER BY opened_at DESC LIMIT ?", (max(1, min(limit, MAX_INCIDENTS)),)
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
