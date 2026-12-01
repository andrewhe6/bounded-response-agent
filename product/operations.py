"""Durable operations and the write lease (decision D17): what Bounded Response sent, and who may send.

Every control, undo and repair is an operation in the store, written before anything is
dispatched (`started`), marked `dispatched` immediately before each write reaches the system, and
settled when it ends (`finished`, with the executor's outcome). If the server stops in between, the
operation stays unsettled. The next server reconciles it through the connector's read-only
`lookup`, which says whether the write took effect (`applied`, `reversed`, `not_applied` or
`unknown`), and settles it as `reconciled`: it is never sent again. An operation that was written
but never dispatched settles as `abandoned`, since nothing reached the system. While any operation
is unsettled, nothing new is dispatched.

The lease makes one instance the writer. It is held in the store for `LEASE_TTL` and renewed
while the instance runs; a write is recorded as dispatched only in the transaction that renews it.
Another instance on the same store, or an instance whose store can't hold the lease, writes
nothing: it observes, and says why. A clean shutdown releases the lease; after a crash it lapses.

O2b: the lease is named for its connector and the system that connector is configured for
(`lease_name`), and a system lock (`SystemLock`) extends it across runtime folders: an exclusive
OS lock on a file named the same way, in a folder every instance of this user on this computer shares.
Instances for two systems both write; a second instance for the same system observes, whatever its
runtime folder. The OS releases the lock when the process ends, so a crash leaves nothing behind.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Mapping

from product.timeutil import now_utc

if TYPE_CHECKING:
    from product.agent_store import AgentStore

LEASE_NAME = "writer"
LEASE_TTL = timedelta(seconds=30)
RENEW_EVERY = timedelta(seconds=5)   # a held lease is renewed at most this often outside a dispatch
KINDS = ("control", "rollback", "repair")
OPERATION_ID = re.compile(r"^OP-[0-9A-F]{12}$")
VERDICTS = ("applied", "reversed", "not_applied", "unknown")


def system_name(connector: str, system_key: str) -> str:
    """A name for one system: its connector and a short digest of the key that connector gives
    for it (an address, never a secret), so the key itself is never written anywhere."""
    return f"{connector}-{hashlib.sha256(system_key.encode('utf-8')).hexdigest()[:16]}"


def lease_name(connector: str, system_key: str) -> str:
    """The writer lease's name for one system (O2b)."""
    return f"{LEASE_NAME}:{system_name(connector, system_key)}"


class SystemLock:
    """One writing agent per system on this computer, whatever its runtime folder (O2b).

    An exclusive, non-blocking OS lock on `<folder>/<connector>-<digest>.lock`, held for the life
    of the instance that writes and released by the OS if the process ends. The file holds nothing.
    """

    def __init__(self, connector: str, system_key: str, folder: Path) -> None:
        self.path = Path(folder) / f"{system_name(connector, system_key)}.lock"
        self._file: Any = None

    @property
    def held(self) -> bool:
        return self._file is not None

    def acquire(self) -> bool:
        if self._file is not None:
            return True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle = open(self.path, "a+b")
        except OSError:
            return False
        try:
            handle.seek(0)
            if sys.platform == "win32":  # pragma: no cover - Windows only: a run measures one platform's branch
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:  # pragma: no cover - Linux and macOS: the suite on Linux (CODE-3) runs it
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._file = handle
        return True

    def release(self) -> None:
        handle, self._file = self._file, None
        if handle is None:
            return
        try:
            handle.seek(0)
            if sys.platform == "win32":  # pragma: no cover - Windows only: a run measures one platform's branch
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:  # pragma: no cover - Linux and macOS: the suite on Linux (CODE-3) runs it
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass  # closing the file releases it anyway
        finally:
            handle.close()


class Lease:
    """This instance's claim to be the one that writes: the store's lease for its system and,
    when given, the system lock that keeps other instances for the same system out."""

    def __init__(self, store: AgentStore | None, *, clock: Callable[[], datetime] = now_utc, ttl: timedelta = LEASE_TTL,
                 name: str = LEASE_NAME, lock: SystemLock | None = None) -> None:
        self.store, self.clock, self.ttl, self.name, self.lock = store, clock, ttl, name, lock
        self.holder = secrets.token_hex(8)
        self.expires_at: datetime | None = None   # when this instance's hold lapses unless renewed
        self.renewed_at: datetime | None = None
        self.other_expires_at: str | None = None  # when another instance's hold lapses, as last seen
        self.locked_out = False                   # another instance for this system holds its lock

    def hold(self) -> bool:
        """Take or renew the lease; whether this instance holds it now."""
        now = self.clock()
        if (self.expires_at is not None and self.renewed_at is not None and now < self.expires_at
                and now - self.renewed_at < RENEW_EVERY):
            return True
        store = self.store
        claimed = store.claim_lease(self.name, self.holder, now, self.ttl) if store is not None else None
        self.locked_out = False
        if store is None or claimed is None:
            self.expires_at = self.renewed_at = None
            self.other_expires_at = None
            return False
        held, _holder, expires = claimed
        other: str | None = expires
        if held and self.lock is not None and not self.lock.acquire():
            # The store's lease is free, but another instance (another runtime folder) writes to this system.
            store.release_lease(self.name, self.holder)
            held, other, self.locked_out = False, None, True
        if held:
            self.expires_at, self.renewed_at, self.other_expires_at = datetime.fromisoformat(expires), now, None
        else:
            self.expires_at = self.renewed_at = None
            self.other_expires_at = other
            if self.lock is not None and not self.locked_out:
                self.lock.release()  # another instance on this store writes; let it keep the system
        return held

    def release(self) -> None:
        if self.store is not None and self.expires_at is not None:
            self.store.release_lease(self.name, self.holder)
        self.expires_at = self.renewed_at = None
        if self.lock is not None:
            self.lock.release()

    def binding(self) -> tuple[str, str, timedelta]:
        """What a dispatch renews in its own transaction."""
        return self.name, self.holder, self.ttl

    def view(self) -> dict[str, Any]:
        held = self.expires_at is not None and self.clock() < self.expires_at
        return {"held": held, "instance": self.holder[:6],
                "expires_at": self.expires_at.isoformat() if held and self.expires_at is not None else None,
                "other_expires_at": None if held else self.other_expires_at,
                "other_agent": bool(self.locked_out and not held)}


class OperationLog:
    """The operations journal over the store, for one instance and its lease."""

    def __init__(self, store: AgentStore | None, lease: Lease, *, clock: Callable[[], datetime] = now_utc) -> None:
        self.store, self.lease, self.clock = store, lease, clock

    def _journal(self) -> AgentStore:
        """The store that holds the journal. An operation exists only where there is one: `begin`
        writes none without it."""
        if self.store is None:
            raise RuntimeError("no store holds the operations journal")
        return self.store

    def begin(self, *, kind: str, subject_id: str, action: str, target: str, run_id: Any,
              authorized_by: str, operation_id: str | None = None) -> str | None:
        """Write one operation before anything is dispatched; None means it must not run (no store,
        or another operation is still unsettled). `operation_id` is an action request's ID (Q11),
        so the system sees it and the same request is never dispatched twice: an ID the journal
        already holds is refused."""
        if kind not in KINDS or self.store is None:
            return None
        if operation_id is None or not OPERATION_ID.fullmatch(str(operation_id)):
            operation_id = "OP-" + secrets.token_hex(6).upper()
        record: dict[str, Any] = {"operation_id": operation_id, "created_at": self.clock().isoformat(), "kind": kind,
                  "subject_id": str(subject_id)[:64], "action": str(action)[:64], "target": str(target)[:200],
                  "run_id": run_id if type(run_id) is str else None, "authorized_by": str(authorized_by)[:16],
                  "instance": self.lease.holder[:6], "dispatched_at": None, "dispatches": []}
        return self.store.begin_operation(record)

    def dispatcher(self, operation_id: str) -> Callable[[str, int], bool]:
        """The executor's hook, called immediately before each write: True only once the write is
        recorded as dispatched, under the lease. `sequence` is the system's newest event before it."""
        def before_write(action: str, sequence: int) -> bool:
            now = self.clock()
            step = {"action": str(action)[:64], "sequence": int(sequence), "at": now.isoformat()}
            return self._journal().dispatch_operation(operation_id, step, self.lease.binding(), now) is True
        # A system that is idempotent on an operation ID (the agent contract) is sent this one, so a
        # lost answer is reconciled by it (O8).
        setattr(before_write, "operation_id", operation_id)
        return before_write

    def finish(self, operation_id: str, result: Mapping[str, Any] | None) -> bool:
        """Settle an operation as the executor reported it."""
        result = result or {}
        fields = {"outcome": str(result.get("status") or "unknown")[:40],
                  "reason": str(result.get("reason") or "")[:80] or None,
                  "control_event_id": result.get("control_event_id")
                  if type(result.get("control_event_id")) is str else None}
        journal = self._journal()
        record = next((row for row in journal.unsettled_operations() if row.get("operation_id") == operation_id),
                      None)
        state = "abandoned" if record is not None and not record.get("dispatches") else "finished"
        return journal.settle_operation(operation_id, state, fields)

    def unsettled(self) -> list[dict[str, Any]]:
        return self.store.unsettled_operations() if self.store is not None else []

    def reconcile(self, operation: Mapping[str, Any], found: Mapping[str, Any] | None) -> dict[str, Any]:
        """Settle an operation a stopped server left behind, as the connector's lookup found it; an
        operation never dispatched needs no lookup. Returns what was recorded."""
        if not operation.get("dispatches"):
            fields = {"outcome": "not_dispatched", "verdict": "not_applied",
                      "detail": "written, but never sent: nothing reached the system", "control_event_id": None}
            self._journal().settle_operation(operation["operation_id"], "abandoned", fields)
            return fields
        found = found or {}
        verdict = found.get("verdict") if found.get("verdict") in VERDICTS else "unknown"
        fields = {"outcome": "reconciled", "verdict": verdict,
                  "detail": str(found.get("detail") or "the lookup gave no detail")[:240],
                  "control_event_id": found.get("control_event_id")
                  if type(found.get("control_event_id")) is str else None,
                  "in_effect": found.get("in_effect") if type(found.get("in_effect")) is bool else None}
        self._journal().settle_operation(operation["operation_id"], "reconciled", fields)
        return fields

    def recent(self, limit: int = 10) -> list[dict[str, Any]]:
        return self.store.recent_operations(limit) if self.store is not None else []
