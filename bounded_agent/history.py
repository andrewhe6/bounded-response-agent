"""`bounded-agent history`: one system's decision history (U1), read from its store.

    bounded-agent history SYSTEM                 the newest decisions, and what came of each
    bounded-agent history SYSTEM DEC-...         one decision's record
    bounded-agent history SYSTEM --export FILE   every record as JSONL (--captures adds the kept captures)

The store is read read-only, whether or not the instance runs; nothing changes in it or in the system.
"""

from __future__ import annotations

import base64
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from bounded_agent import agents
from product import decision_history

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


def captures(path: Path) -> dict[str, dict[str, Any]]:
    """The kept captures by decision, compressed as the store holds them."""
    return {row[0]: {"digest": row[1], "capture_zlib_base64": base64.b64encode(row[2]).decode("ascii")}
            for row in _read(path, "SELECT decision_id, digest, capture FROM decision_captures")}


def line(item: dict[str, Any], now: datetime) -> str:
    target = f" -> {item['target']}" if item.get("target") else ""
    caution = f"; counts against it: {decision_history.KIND_WORDS[item['caution']['kind']]}" if item.get("caution") else ""
    return (f"{item['created_at'][:16].replace('T', ' ')}  {item['decision_id']}  {item['action']}{target}: "
            f"{decision_history.outcome_words(item, now)}{caution}")


def export(path: Path, destination: Path, *, with_captures: bool = False, kept: list[dict[str, Any]] | None = None) -> int:
    """Write every record as one JSONL line; with captures, each record's own beside it. How many."""
    found = kept if kept is not None else records(path)
    held = captures(path) if with_captures else {}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="\n") as target:
        for item in reversed(found):  # oldest first, as it happened
            text = decision_history.exported(item)
            if item["decision_id"] in held:
                text = json.dumps({**json.loads(text), **held[item["decision_id"]]}, ensure_ascii=False,
                                  separators=(",", ":"))
            target.write(text + "\n")
    return len(found)


def history(system: str, decision_id: str | None = None, *, destination: Path | None = None, with_captures: bool = False,
            limit: int = SHOWN, say: Callable[[str], None] = print) -> int:
    path = agents.runtime(system) / STORE
    try:
        found = records(path)
        if destination is not None:
            count = export(path, destination, with_captures=with_captures, kept=found)
            say(f"Wrote {count} decision(s) to {destination}."
                + (" The captures hold the system's own events: keep the file private." if with_captures else ""))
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
