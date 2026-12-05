"""The decision history's chain in the store (CODE-4, from product/agent_store.py; H4): each record saved, each later
step and each record pruned adds an entry, the head is sealed with the records key, and the chain is checked and,
after a person looks, sealed again."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from product import chain
from product.store_rows import StoreParts, _dump, _load, _now

CHAIN_HEAD = "decision_chain_head"
CHAIN_LIMIT = 20000            # entries kept; older ones of records no longer kept go, and the base moves on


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
            records = chained(db)
            row = db.execute("SELECT value FROM settings WHERE key = ?", (CHAIN_HEAD,)).fetchone()
            if "decision_chain" not in names or row is None:
                return chain.Verdict("unsigned", 0, "", "no chain yet: the instance begins one with the records it "
                                                         "holds at its next start" if records else "")
            entries = db.execute("SELECT seq, decision_id, kind, record_digest, prev, digest FROM decision_chain "
                                 "ORDER BY seq").fetchall()
    except sqlite3.Error as error:
        return chain.Verdict("broken", 0, "the store", f"it can't be read ({type(error).__name__})")
    return chain.verify_entries(entries, records, _load(row[0]), "decisions", secret)


def chained(db: sqlite3.Connection) -> dict[str, str]:
    """What the chain covers: each decision's record, and each mark's (USE-5), by ID."""
    records = dict(db.execute("SELECT decision_id, record FROM decisions").fetchall())
    if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'expected_marks'").fetchone():
        records.update(db.execute("SELECT mark_id, record FROM expected_marks").fetchall())
    return records


class StoreChain(StoreParts):
    """The decision history's chain: its entries, its sealed head, its check."""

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
        if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'expected_marks'").fetchone():
            for mark_id, text in db.execute("SELECT mark_id, record FROM expected_marks ORDER BY created_at, rowid"
                                            ).fetchall():
                head = self._chain_add(db, head, mark_id, "existing", chain.record_digest(text), keep=False)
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
                               "IN (SELECT decision_id FROM decisions UNION SELECT mark_id FROM expected_marks) "
                               "GROUP BY decision_id)").fetchone()[0]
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
        return chain.verify_entries(entries, chained(db), head, "decisions", self._seal)

    def reseal_history(self) -> dict[str, Any] | None:
        """After a person looked at a broken history: its records, as they are, begin a new chain."""
        def work(db: sqlite3.Connection) -> dict[str, Any]:
            db.execute("DELETE FROM decision_chain")
            db.execute("DELETE FROM settings WHERE key = ?", (CHAIN_HEAD,))
            self._chain_head(db)
            return self._verify_chain(db).view()
        return self._run(None, work)
