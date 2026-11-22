"""`bounded-agent disable` and `enable`, and what an agent leaves in effect (Q21a, Q21b; decision D40).

    bounded-agent disable SYSTEM     pause the system's agent in place: no scan, analysis or control
    bounded-agent enable SYSTEM      resume it from where it left off

A running agent is asked over loopback, as the terminal asks it (`POST /api/agent/pause`); a stopped
one has the setting written in its store, so it starts paused. Before an agent pauses (and before
`detach` stops it), the command lists the controls it applied that are still in effect: a temporary
one ends by itself; for each lasting one it asks whether to undo it now, and on a yes asks for the
undo and for its approval right there, through the gate and a grant like any undo, and waits for its
verified outcome. What the person declines stays in effect. Nothing here prints a token.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
import time
from typing import Callable

from bounded_agent import agents, systems, terminal
from bounded_agent.ask import Asker
from bounded_agent.systems import Attached

SETTING = "paused"  # webapp/pause.py's setting in the agent store
STORE = "agent.sqlite3"


def paused(record: Attached) -> bool:
    """Whether the system's agent is paused, from its store (read-only); False when it has none."""
    path = agents.runtime(record.system) / STORE
    if not path.is_file():
        return False
    try:
        # closing(): a connection's own `with` only ends a transaction, and on Windows an open one keeps
        # the file locked (found live, revision 12: the hub held a detached system's store open).
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=2)) as db:
            row = db.execute("SELECT value FROM settings WHERE key = ?", (SETTING,)).fetchone()
    except sqlite3.Error:
        return False
    try:
        return row is not None and json.loads(row[0]) is True
    except ValueError:
        return False


def store_setting(record: Attached, key: str, value: object) -> bool:
    """One setting, written in the agent's store (made if it has none yet)."""
    from product.agent_store import AgentStore

    folder = agents.runtime(record.system)
    folder.mkdir(parents=True, exist_ok=True)
    store = AgentStore(folder / STORE)
    try:
        return store.available and store.set_setting(key, value)
    finally:
        store.close()


def store_paused(record: Attached, value: bool) -> bool:
    """The setting, written in a stopped agent's store."""
    return store_setting(record, SETTING, value)


def offer_undos(agent: terminal.Agent, asker: Asker, say: Callable[[str], None], *, later: str,
                sleep: Callable[[float], None] = time.sleep) -> None:
    """Q21b: the controls the agent left in effect; the undo of each lasting one, if the person wants
    it now, requested and approved right here. `later` says how to undo a declined one."""
    try:
        controls = agent.get("/api/controls").get("controls") or []
    except terminal.Unreachable as problem:
        say(str(problem))
        return
    if not controls:
        return
    say(f"The agent for {agent.system} applied these controls, still in effect:")
    for item in controls:
        ends = (f"ends by itself at {item['expires_at']}" if item.get("expires_at") else "ends by itself") \
            if item.get("temporary") else "lasts until it is undone"
        say(f"  {item.get('action_id') or '?'}  {item.get('label') or item['action']} on {item['target']} ({ends})")
    for item in controls:
        if item.get("temporary") or not item.get("action_id"):
            continue
        if not asker.yes(f"undo.{item['action_id']}", f"Undo {item['action']} on {item['target']} now?", default=False):
            say(f"  It stays in effect. {later.format(action_id=item['action_id'], system=agent.system)}")
            continue
        row, error = terminal.request_undo(agent, item["action_id"])
        if row is None:
            say(f"  The undo couldn't be proposed: {error}")
            continue
        terminal.show(row, say)
        if asker.yes(f"approve.{row['id']}", f"Approve the undo {row['id']} exactly as shown?", default=False):
            terminal.answer(agent, row, "approve", say, sleep=sleep)
        else:
            say(f"  The undo waits for your approval: bounded-agent approve {row['id']}")


def disable(system: str, asker: Asker, say: Callable[[str], None] = print, *, agent: terminal.Agent | None = None,
            sleep: Callable[[float], None] = time.sleep) -> int:
    record = systems.load(system)
    if record is None:
        say(f"{system} isn't attached (bounded-agent list).")
        return 1
    agent = agent or terminal.connect(record)
    if agent is None:
        if not store_paused(record, True):
            say(f"{system}'s agent store can't be written: nothing changed.")
            return 1
        say(f"Disabled {system}: its agent isn't running, and it starts paused (bounded-agent enable {system}).")
        return 0
    offer_undos(agent, asker, say, sleep=sleep,
                later="Undo it later: bounded-agent enable {system}, then bounded-agent undo {action_id}")
    status, reply = agent.call("POST", "/api/agent/pause", {"paused": True})
    if status != 200:
        say(f"Not paused: {(reply or {}).get('error', 'the agent refused it') if type(reply) is dict else 'no answer'}")
        return 1
    say(f"Paused {system}: it scans, analyzes and sends nothing, and refuses every grant, until bounded-agent enable "
        f"{system}. It stays paused across a restart.")
    return 0


def enable(system: str, say: Callable[[str], None] = print, *, agent: terminal.Agent | None = None,
           wait: float = 15.0, sleep: Callable[[float], None] = time.sleep) -> int:
    record = systems.load(system)
    if record is None:
        say(f"{system} isn't attached (bounded-agent list).")
        return 1
    agent = agent or terminal.connect(record)
    if agent is None:
        if not store_paused(record, False):
            say(f"{system}'s agent store can't be written: nothing changed.")
            return 1
        say(f"Enabled {system}. Its agent isn't running: bounded-agent start {system}")
        return 0
    before = agent.get("/api/overview?log_after=0").get("log_next", 0)
    status, reply = agent.call("POST", "/api/agent/pause", {"paused": False})
    if status != 200:
        say(f"Not resumed: {(reply or {}).get('error', 'the agent refused it') if type(reply) is dict else 'no answer'}")
        return 1
    say(f"Resumed {system}: the watch goes on from where it left off.")
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:  # its first scan says what it missed
        lines = [entry.get("text", "") for entry in agent.get(f"/api/overview?log_after={before}").get("log") or []]
        found = next((line for line in lines if line.startswith("resumed at event")), None)
        if found:
            say(found[0].upper() + found[1:] + ".")
            break
        sleep(0.5)
    return 0


def state_text(record: Attached, running: bool) -> str:
    """How `list`, `status` and `requests` name an agent's state: running, paused or not running."""
    if paused(record):
        return "paused" + ("" if running else ", not running")
    return "running" if running else "not running"
