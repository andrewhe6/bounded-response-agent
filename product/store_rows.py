"""The store's tables and its rows (CODE-4, from product/agent_store.py): the migrations that make each schema, how a
value is written to a row and read back, and what each part of the store reads of the store itself."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any


MAX_VALUE_BYTES = 256 * 1024   # a JSON value in any column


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
    # DASH-2 (D70): each agent's steps as trusted code records them, kept with their incident and bounded
    9: [
        """CREATE TABLE IF NOT EXISTS incident_steps (id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT NOT NULL,
                                                      at TEXT NOT NULL, record TEXT NOT NULL)""",
        "CREATE INDEX IF NOT EXISTS incident_steps_by_incident ON incident_steps (incident_id, id)",
    ],
    # USE-5 (D76): flags an operator marked as expected, on the decision history's chain
    10: [
        """CREATE TABLE IF NOT EXISTS expected_marks (mark_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
                                                      rule TEXT NOT NULL, record TEXT NOT NULL)""",
    ],
    # USE-6: each day's counts (flags by rule, how requests ended, times, follow-ups, model use), which RUN-1's
    # pruning of the records they came from leaves in place
    11: [
        """CREATE TABLE IF NOT EXISTS daily_counts (day TEXT NOT NULL, key TEXT NOT NULL, value INTEGER NOT NULL,
                                                    PRIMARY KEY (day, key))""",
    ],
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _short(value: Any) -> str | None:
    return value[:300] if type(value) is str else None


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


class StoreParts:
    """What each part of the store (its operations journal and lease, its decision chain) reads of the store itself:
    declared for the type checker, and defined by `AgentStore` (product/agent_store.py). Nothing here runs."""

    _seal: bytes | None
    limits: Any  # RUN-1: the [storage] settings (product/integration_settings.py)

    if TYPE_CHECKING:
        def _run(self, default: Any, work: Any) -> Any: ...
