"""`bounded-agent list` and `bounded-agent detach` (Q2e): the attached systems, and removing one.

`list` shows each attached system, where it is, whether its instance runs and on which port, and
which lock pins its manifest. `detach` stops the system's instance and, after asking, removes what
attach made for it in this computer's folders: its settings, tokens, manifest and overrides (the
system's private folder), its runtime folder and its entry in the local lock.
It changes nothing in the system itself: an override the person applied stays in force until they
start the project without it, and detach prints that command.
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Callable

from bounded_agent import agents, systems
from bounded_agent.ask import Asker
from bounded_agent.systems import Attached
from integrations.contract.manifest import load
from product import paths

OVERRIDES = ("compose.identities.yaml", "compose.adapter.yaml", "compose.agent.yaml")


def pin_state(record: Attached) -> str:
    waiting = f"watching; not yet allowed to act (bounded-agent review {record.system})"
    try:
        manifest = load(record.system, local=record.manifest == "local")
    except ValueError:
        return waiting if record.manifest == "local" else "manifest missing"
    if manifest.pinned:
        return f"pinned in {manifest.lock_name}"
    return waiting


def rows() -> list[dict[str, str]]:
    from bounded_agent.pausing import paused

    found = []
    for record in systems.attached():
        state = agents.status(record)
        where = f"project {record.project}" if record.kind == "compose" else record.read_url
        agent = (f"running {state.url}" if state.running else state.detail) + (" (container)" if record.mode == "container" else "")
        if paused(record):
            agent += ", disabled"
        found.append({"system": record.system, "where": where, "instance": agent,
                      "version": instance_version(record), "manifest": f"{record.manifest}, {pin_state(record)}"})
    return found


def instance_version(record: Attached) -> str:
    """RUN-2: the version of Bounded Response that last ran the system's instance, from its store."""
    from product import __version__, agent_store

    found = agent_store.inspect(agents.runtime(record.system) / agents.STORE)
    if found is None:
        return "not run yet"
    if not found["readable"]:
        return "its store doesn't open"
    if found["newer"]:
        return f"{found['version'] or 'newer'}, newer than this {__version__}"
    return found["version"] or f"5.0.0 or older (schema {found['schema']})"


def show(say: Callable[[str], None] = print) -> int:
    found = rows()
    if not found:
        say("No system is attached yet: bounded-agent attach.")
        return 0
    widths = {key: max(len(key), *(len(row[key]) for row in found)) for key in found[0]}
    say("  ".join(key.upper().ljust(widths[key]) for key in widths))
    for row in found:
        say("  ".join(row[key].ljust(widths[key]) for key in widths))
    return 0


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return path.resolve() != root.resolve()


def offer_export(system: str, runtime: Path, asker: Asker, say: Callable[[str], None]) -> None:
    """U1: the decision history goes with the runtime folder, so offer to keep a copy first."""
    from bounded_agent import history

    try:
        found = history.records(runtime / history.STORE)
    except (history.Unreadable, ValueError):
        return
    if not found:
        return
    destination = paths.runtime_root() / "history-exports" / f"{system}-{datetime.now():%Y%m%d-%H%M%S}.jsonl"
    if not asker.yes("export", f"Keep a copy of its {len(found)} decision(s) in {destination}?", default=True):
        return
    try:
        history.export(runtime / history.STORE, destination, kept=found)
    except (OSError, ValueError) as error:
        say(f"The copy couldn't be written ({type(error).__name__}).")
        return
    say(f"Kept {len(found)} decision(s) in {destination}.")


def detach(system: str, asker: Asker, say: Callable[[str], None] = print, *, agent=None) -> int:
    record = systems.load(system)
    if record is None:
        say(f"{system} isn't attached (bounded-agent list).")
        return 1
    if record.mode == "container":
        from bounded_agent.container import service_name
        say(f"Stop its container first: docker compose {' '.join(record.compose_args())} rm -s -f "
            f"{service_name(record)}")
    else:
        from bounded_agent import pausing, terminal
        running = agent or terminal.connect(record)
        if running is not None:  # Q21b: what it leaves in effect, before it stops
            pausing.offer_undos(running, asker, say, later="Once detached, Bounded Response can't undo it: it stays in "
                                                           "the system until it is changed there.")
        state = agents.stop(record)
        say(f"The instance for {system}: {state.detail}.")
        if state.running:
            return 1
    folder, runtime = record.folder, agents.runtime(system)
    applied = [name for name in OVERRIDES if (folder / name).exists()]
    say(f"Detaching removes {folder} (its settings, tokens, manifest and overrides) and {runtime} (its store and "
        "journals). Nothing in the system changes.")
    if not asker.yes("remove", f"Remove {system}'s folders?", default=False):
        say("Kept them.")
        return 0
    offer_export(system, runtime, asker, say)
    left = []
    for path, root in ((folder, paths.systems_dir()), (runtime, paths.runtime_root())):
        if path.exists() and _inside(path, root):
            try:
                shutil.rmtree(path)
            except OSError:  # a file still in use (found live, revision 12): the rest of the detach goes on
                left.append(path)
    from bounded_agent import autostart, consent_command, review
    review.unpin(system)
    consent_command.remove(system)  # REAL-1a: its consent record goes with it; attaching again asks anew
    autostart.sync(say)  # the login entry goes with the last system that wants it (Q21c)
    say(f"Detached {system}." if not left else
        f"Detached {system}, but {' and '.join(map(str, left))} couldn't be removed: a file there is still in use. "
        "Stop any bounded-agent command still running (dashboard, follow, serve), then remove it.")
    if applied and record.project:
        say(f"If you started {record.project} with Bounded Response's override, it stays in force until you start it "
            f"without it: docker compose {' '.join(record.compose_args())} up -d --remove-orphans")
    return 0
