"""What the store keeps for the writer and the watch (CODE-4, from product/agent_store.py): the writer lease and the
operations journal (D17, N7), the watch's cursor and the undos it offered, the model ledger, the controls in effect,
and the autonomy ledger."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from typing import Any

from product.store_rows import StoreParts, _dump, _load, _now

LEDGER_RETENTION = timedelta(days=2)
AUTONOMY_RETENTION = timedelta(days=7)
MAX_OPERATIONS = 500           # settled operations kept, newest first
UNSETTLED = ("started", "dispatched")  # an operation's states before it is settled


class StoreOperations(StoreParts):
    """The writer lease, the operations journal, and what the watch keeps across a restart."""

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
            # RUN-1: a run that lasts weeks keeps only the newest it offered
            db.execute("DELETE FROM restore_offered WHERE run_id = ? AND key NOT IN (SELECT key FROM restore_offered "
                       "WHERE run_id = ? ORDER BY offered_at DESC LIMIT ?)", (run_id, run_id, self.limits.seen_events_kept))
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
