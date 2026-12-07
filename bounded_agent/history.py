"""`bounded-agent history`: one system's decision history (U1), read from its store.

    bounded-agent history SYSTEM                 the newest decisions, and what came of each
    bounded-agent history SYSTEM DEC-...         one decision's record
    bounded-agent history SYSTEM --export FILE   every record as JSONL (--captures adds the kept captures)
    bounded-agent history SYSTEM --reseal        after a person looked at a broken chain: begin a new one

The store is read read-only, whether or not the instance runs; nothing changes in it or in the system. The export
checks the history's chain (section H, H4) and says where it breaks: a broken history keeps every action waiting
for a person, until `--reseal`, after a yes, begins a new chain with the records as they are, and audits it.
"""

from __future__ import annotations

import base64
import json
import sqlite3
import zlib
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from bounded_agent import agents, systems
from product import agent_store, chain, decision_history

STORE = "agent.sqlite3"
SHOWN = 20


class Unreadable(Exception):
    """The store has no decision history, or it can't be read; the message says which."""


def _read(path: Path, query: str, values: tuple[Any, ...] = ()) -> list[tuple]:
    if not path.is_file():
        raise Unreadable("There is no store yet, so no decision history.")
    try:
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=2)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'decisions'").fetchone():
                raise Unreadable("This store has no decision history yet: start its instance with this version once.")
            return db.execute(query, values).fetchall()
    except sqlite3.Error as error:
        raise Unreadable(f"The store can't be read ({type(error).__name__}).") from None


def records(path: Path) -> list[dict[str, Any]]:
    """Every decision kept, newest first."""
    found = [json.loads(row[0]) for row in _read(path, "SELECT record FROM decisions ORDER BY created_at DESC, rowid DESC")]
    return [item for item in found if type(item) is dict]


def captures(path: Path, *, redacted: bool = False) -> dict[str, dict[str, Any]]:
    """The kept captures by decision, compressed as the store holds them; `redacted` (REAL-1c), each one's secrets,
    tokens and email addresses replaced first (one that can't be read is left out)."""
    found = {}
    for row in _read(path, "SELECT decision_id, digest, capture FROM decision_captures"):
        packed = row[2]
        if redacted:
            from product import redact
            try:
                packed = zlib.compress(json.dumps(redact.deep(json.loads(zlib.decompress(packed)))).encode("utf-8"))
            except (zlib.error, ValueError, TypeError):
                continue
        found[row[0]] = {"digest": row[1], "capture_zlib_base64": base64.b64encode(packed).decode("ascii")}
    return found


def line(item: dict[str, Any], now: datetime) -> str:
    target = f" -> {item['target']}" if item.get("target") else ""
    caution = f"; counts against it: {decision_history.KIND_WORDS[item['caution']['kind']]}" if item.get("caution") else ""
    return (f"{item['created_at'][:16].replace('T', ' ')}  {item['decision_id']}  {item['action']}{target}: "
            f"{decision_history.outcome_words(item, now)}{caution}")


def export(path: Path, destination: Path, *, with_captures: bool = False, kept: list[dict[str, Any]] | None = None,
           redacted: bool = False) -> int:
    """Write every record as one JSONL line; with captures, each record's own beside it. How many. `redacted`
    (REAL-1c, a real system's): every secret, token and email address in them replaced, captures included."""
    from product import redact

    found = kept if kept is not None else records(path)
    held = captures(path, redacted=redacted) if with_captures else {}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="\n") as target:
        for item in reversed(found):  # oldest first, as it happened
            text = decision_history.exported(item)
            if item["decision_id"] in held:
                text = json.dumps({**json.loads(text), **held[item["decision_id"]]}, ensure_ascii=False,
                                  separators=(",", ":"))
            if redacted:
                text = json.dumps(redact.deep(json.loads(text)), ensure_ascii=False, separators=(",", ":"))
            target.write(text + "\n")
    return len(found)


def redacted_for(system: str) -> bool:
    """Whether an export of the system's records is redacted: when its data isn't known to be synthetic (D78)."""
    from bounded_agent import consent_command

    record = systems.load(system)
    return record is None or not consent_command.standing_of(record).synthetic


def reseal(system: str, asker: Any, say: Callable[[str], None] = print) -> int:
    """After a person looked at a broken chain: the records as they are begin a new one, and the audit says so."""
    from product.runtime_store import RuntimeJournal
    import secrets as random

    path = agents.runtime(system) / STORE
    verdict = agent_store.history_verdict(path, chain.key(create=False))
    if verdict.status == "absent":
        say(f"{system} has no decision history yet.")
        return 1
    say(f"{system}'s decision history: {verdict.status}" + (f" ({verdict.where}): {verdict.detail}" if verdict.broken else "."))
    if not asker.yes("reseal", "Begin a new chain with the records as they are now? Do this only once you have looked "
                               "at what changed", default=asker.assume_yes):
        say("Nothing changed.")
        return 1
    store = agent_store.AgentStore(path)
    try:
        sealed = store.reseal_history()
    finally:
        store.close()
    if sealed is None:
        say("The store couldn't be changed: stop the instance (bounded-agent stop) and try again.")
        return 1
    RuntimeJournal(agents.runtime(system)).append("audit", {
        "audit_id": "AUD-" + random.token_hex(6).upper(), "created_at": datetime.now(timezone.utc).isoformat(),
        "event_type": "history_resealed", "subject_id": system,
        "details": json.dumps({"before": verdict.view(), "after": sealed}, separators=(",", ":"))[:1000]})
    say(f"A new chain begins with {sealed['count']} record(s); the audit records it.")
    return 0


def history(system: str, decision_id: str | None = None, *, destination: Path | None = None, with_captures: bool = False,
            limit: int = SHOWN, say: Callable[[str], None] = print) -> int:
    path = agents.runtime(system) / STORE
    try:
        found = records(path)
        if destination is not None:
            redacted = redacted_for(system)
            count = export(path, destination, with_captures=with_captures, kept=found, redacted=redacted)
            verdict = agent_store.history_verdict(path, chain.key(create=False))
            say(f"Wrote {count} decision(s) to {destination}; its chain is {verdict.status}."
                + (" The captures hold the system's own events: keep the file private." if with_captures else ""))
            if verdict.broken:
                say(f"The chain breaks at {verdict.where}: {verdict.detail}. The file holds the records as they are "
                    f"now; once you have looked: bounded-agent history {system} --reseal")
                return 1
            return 0
    except (Unreadable, ValueError) as problem:
        say(str(problem))
        return 1
    except OSError as error:
        say(f"The file couldn't be written ({type(error).__name__}).")
        return 1
    now = datetime.now(timezone.utc)
    if decision_id is not None:
        item = next((entry for entry in found if entry["decision_id"] == decision_id), None)
        if item is None:
            say(f"{system} has no decision {decision_id} (bounded-agent history {system}).")
            return 1
        say(line(item, now))
        say(json.dumps(json.loads(decision_history.exported(item)), indent=2, ensure_ascii=False))
        return 0
    if not found:
        say("No decision yet.")
        return 0
    for item in found[:limit]:
        say(line(item, now))
    if len(found) > limit:
        say(f"{len(found) - limit} older: bounded-agent history {system} --limit N, or --export FILE.")
    return 0
