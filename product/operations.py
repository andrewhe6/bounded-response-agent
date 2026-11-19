"""Durable operations and the write lease (decision D17): what the agent sent, and who may send.

Every control, undo and repair is an operation in the agent store, written before anything is
dispatched (`started`), marked `dispatched` immediately before each write reaches the system, and
settled when it ends (`finished`, with the executor's outcome). If the server stops in between, the
operation stays unsettled. The next server reconciles it through the connector's read-only
`lookup`, which says whether the write took effect (`applied`, `reversed`, `not_applied` or
`unknown`), and settles it as `reconciled`: it is never sent again. An operation that was written
but never dispatched settles as `abandoned`, since nothing reached the system. While any operation
is unsettled, nothing new is dispatched.

The lease makes one agent instance the writer. It is held in the store for `LEASE_TTL` and renewed
while the instance runs; a write is recorded as dispatched only in the transaction that renews it.
Another instance on the same store, or an instance whose store can't hold the lease, writes
nothing: it observes, and says why. A clean shutdown releases the lease; after a crash it lapses.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import Any, Callable, Mapping

from product.timeutil import now_utc

LEASE_NAME = "writer"
LEASE_TTL = timedelta(seconds=30)
RENEW_EVERY = timedelta(seconds=5)   # a held lease is renewed at most this often outside a dispatch
KINDS = ("control", "rollback", "repair")
VERDICTS = ("applied", "reversed", "not_applied", "unknown")
SETTLED = ("finished", "abandoned", "reconciled")


class Lease:
    """This instance's claim to be the one that writes."""

    def __init__(self, store: Any, *, clock: Callable[[], datetime] = now_utc, ttl: timedelta = LEASE_TTL) -> None:
        self.store, self.clock, self.ttl = store, clock, ttl
        self.holder = secrets.token_hex(8)
        self.expires_at: datetime | None = None   # when this instance's hold lapses unless renewed
        self.renewed_at: datetime | None = None
        self.other_expires_at: str | None = None  # when another instance's hold lapses, as last seen

    def hold(self) -> bool:
        """Take or renew the lease; whether this instance holds it now."""
        now = self.clock()
        if (self.expires_at is not None and self.renewed_at is not None and now < self.expires_at
                and now - self.renewed_at < RENEW_EVERY):
            return True
        claimed = self.store.claim_lease(LEASE_NAME, self.holder, now, self.ttl) if self.store is not None else None
        if claimed is None:
            self.expires_at = self.renewed_at = None
            self.other_expires_at = None
            return False
        held, _holder, expires = claimed
        if held:
            self.expires_at, self.renewed_at, self.other_expires_at = datetime.fromisoformat(expires), now, None
        else:
            self.expires_at = self.renewed_at = None
            self.other_expires_at = expires
        return held

    def release(self) -> None:
        if self.store is not None and self.expires_at is not None:
            self.store.release_lease(LEASE_NAME, self.holder)
        self.expires_at = self.renewed_at = None

    def binding(self) -> tuple[str, str, timedelta]:
        """What a dispatch renews in its own transaction."""
        return LEASE_NAME, self.holder, self.ttl

    def view(self) -> dict[str, Any]:
        held = self.expires_at is not None and self.clock() < self.expires_at
        return {"held": held, "instance": self.holder[:6],
                "expires_at": self.expires_at.isoformat() if held else None,
                "other_expires_at": None if held else self.other_expires_at}


class OperationLog:
    """The operations journal over the agent store, for one instance and its lease."""

    def __init__(self, store: Any, lease: Lease, *, clock: Callable[[], datetime] = now_utc) -> None:
        self.store, self.lease, self.clock = store, lease, clock

    def begin(self, *, kind: str, subject_id: str, action: str, target: str, run_id: Any,
              authorized_by: str) -> str | None:
        """Write one operation before anything is dispatched; None means it must not run (no store,
        or another operation is still unsettled)."""
        if kind not in KINDS or self.store is None:
            return None
        operation_id = "OP-" + secrets.token_hex(6).upper()
        record = {"operation_id": operation_id, "created_at": self.clock().isoformat(), "kind": kind,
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
            return self.store.dispatch_operation(operation_id, step, self.lease.binding(), now) is True
        return before_write

    def finish(self, operation_id: str, result: Mapping[str, Any] | None) -> bool:
        """Settle an operation as the executor reported it."""
        result = result or {}
        fields = {"outcome": str(result.get("status") or "unknown")[:40],
                  "reason": str(result.get("reason") or "")[:80] or None,
                  "control_event_id": result.get("control_event_id")
                  if type(result.get("control_event_id")) is str else None}
        record = next((row for row in self.store.unsettled_operations() if row.get("operation_id") == operation_id),
                      None)
        state = "abandoned" if record is not None and not record.get("dispatches") else "finished"
        return self.store.settle_operation(operation_id, state, fields)

    def unsettled(self) -> list[dict[str, Any]]:
        return self.store.unsettled_operations() if self.store is not None else []

    def reconcile(self, operation: Mapping[str, Any], found: Mapping[str, Any] | None) -> dict[str, Any]:
        """Settle an operation a stopped server left behind, as the connector's lookup found it; an
        operation never dispatched needs no lookup. Returns what was recorded."""
        if not operation.get("dispatches"):
            fields = {"outcome": "not_dispatched", "verdict": "not_applied",
                      "detail": "written, but never sent: nothing reached the system", "control_event_id": None}
            self.store.settle_operation(operation["operation_id"], "abandoned", fields)
            return fields
        found = found or {}
        verdict = found.get("verdict") if found.get("verdict") in VERDICTS else "unknown"
        fields = {"outcome": "reconciled", "verdict": verdict,
                  "detail": str(found.get("detail") or "the lookup gave no detail")[:240],
                  "control_event_id": found.get("control_event_id")
                  if type(found.get("control_event_id")) is str else None,
                  "in_effect": found.get("in_effect") if type(found.get("in_effect")) is bool else None}
        self.store.settle_operation(operation["operation_id"], "reconciled", fields)
        return fields

    def recent(self, limit: int = 10) -> list[dict[str, Any]]:
        return self.store.recent_operations(limit) if self.store is not None else []
