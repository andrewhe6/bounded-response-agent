"""One-use grants: the only authority a control, an undo or a repair ever runs under.

The authority is generic: it issues, holds and consumes grants, and it knows their kinds and their
lifetimes. Whether a proposal still holds (its bindings to the run, the evidence digest, the policy
digest, the comparison, the action's own preconditions) is the connector's question, answered by
its `GrantChecks` (product/integration.py); the authority asks it when it issues a grant and again
when the grant is consumed, immediately before the executor's one write.

A `human` grant follows an operator's exact approval. A `policy` grant follows bounded autonomy's
deterministic gate (decision D11), with the same bindings, and is consumed only while the kill
switch (`autonomy_allowed`) still allows it. In Observe only mode (`writes_allowed` false, decision
D17) no grant of any kind is issued or consumed: no control, undo or repair. Grants never leave
memory: they are not stored, sent to the browser or shown to a model.
"""

from __future__ import annotations

import secrets
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from threading import Lock
from time import monotonic
from typing import Any, Callable

from product import autonomy
from product.timeutil import timestamp

GRANT_LIFETIME = timedelta(minutes=5)
# An operator's exact approval, or bounded autonomy's policy authorization (decision D11).
GRANT_KINDS = ("human", "policy")


class GrantAuthority:
    """One-use grants over one connector's checks; at most one grant is held at a time."""

    def __init__(self, checks: Any) -> None:
        self.checks = checks
        self._lock = Lock()
        self._grants: dict[str, dict[str, Any]] = {}
        # Bounded autonomy's mode check, set by the server. It is read when a policy grant is
        # issued and once more in consume(), immediately before the Execution agent dispatches the
        # control. Unset, no policy grant is issued or consumed.
        self.autonomy_allowed: Callable[[], bool] = lambda: False
        # The operator's mode, set by the server: false in Observe only (D17), when every grant is
        # refused, at issue and again at consume. Unset, grants follow their own checks.
        self.writes_allowed: Callable[[], bool] = lambda: True

    def _writable(self) -> bool:
        try:
            return self.writes_allowed() is True
        except Exception:
            return False

    def _policy_grantable(self, proposal: dict[str, Any], evidence: Any) -> bool:
        """A policy grant's own conditions: the registry and the reviewed policy both let this
        action run under bounded autonomy, before its review date, and the switch is on."""
        try:
            policy = self.checks.policy_record(evidence)
            return (policy is not None
                    and autonomy.policy_refusal(proposal["action"], policy, datetime.now(timezone.utc).date(),
                                                self.checks.catalog) is None
                    and self.autonomy_allowed() is True)
        except Exception:
            return False

    @staticmethod
    def _unexpired(grant: dict[str, Any]) -> bool:
        """RUN-5: a grant holds while the wall clock is before its expiry and, whatever the wall clock does (a clock
        set back, a computer that slept), no longer than its lifetime by the monotonic clock since it was issued."""
        return (datetime.now(timezone.utc) < timestamp(grant["expires_at"])
                and 0 <= monotonic() - grant["issued"] < GRANT_LIFETIME.total_seconds())

    def clear(self) -> None:
        with self._lock:
            self._grants.clear()

    def expiry(self, grant_id: str) -> str | None:
        with self._lock:
            grant = self._grants.get(grant_id)
            return grant["expires_at"] if grant else None

    async def _current(self, proposal: dict[str, Any], report: dict[str, Any], evidence: Any) -> bool:
        try:
            return await self.checks.current(proposal, report, evidence) is True
        except Exception:
            return False

    async def issue(self, proposal: dict[str, Any], report: dict[str, Any], evidence: Any, *, kind: str = "human") -> str | None:
        if kind not in GRANT_KINDS or not self._writable() or not await self._current(proposal, report, evidence):
            return None
        if kind == "policy" and not self._policy_grantable(proposal, evidence):
            return None
        expires = min(timestamp(proposal["expires_at"]), datetime.now(timezone.utc) + GRANT_LIFETIME)
        if expires <= datetime.now(timezone.utc):
            return None
        grant_id = secrets.token_urlsafe(32)
        with self._lock:
            self._grants.clear()
            self._grants[grant_id] = {"proposal": deepcopy(proposal), "report": deepcopy(report),
                                      "expires_at": expires.isoformat(), "kind": kind, "issued": monotonic()}
        return grant_id

    def kind(self, grant_id: str) -> str | None:
        """A held forward grant's kind (`human` or `policy`), or None; never the grant itself."""
        with self._lock:
            grant = self._grants.get(grant_id)
            return grant.get("kind") if grant and "proposal" in grant else None

    async def consume(self, grant_id: str, proposal: dict[str, Any], report: dict[str, Any], evidence: Any) -> bool:
        with self._lock:
            grant = self._grants.pop(grant_id, None)
        if grant is None:
            return False
        try:
            return (self._unexpired(grant)
                    and grant["kind"] in GRANT_KINDS
                    and grant["proposal"] == proposal and grant["report"] == report
                    and await self._current(proposal, report, evidence)
                    and self._unexpired(grant)
                    # The mode and the mode check, last: the Execution agent dispatches the control right after.
                    and self._writable()
                    and (grant["kind"] == "human" or self._policy_grantable(proposal, evidence)))
        except (KeyError, TypeError, ValueError):
            return False

    # Operator-approved rollback (P2.6b). A rollback grant binds one exact rollback proposal that
    # trusted code built from a verified execution record; it can't execute a forward action, and
    # a forward grant can't execute a rollback.

    def _rollback_current(self, rollback: dict[str, Any], references: Any) -> bool:
        try:
            return self.checks.rollback_current(rollback, references) is True
        except Exception:
            return False

    def issue_rollback(self, rollback: dict[str, Any], references: Any) -> str | None:
        if not self._writable() or not self._rollback_current(rollback, references):
            return None
        expires = min(timestamp(rollback["expires_at"]), datetime.now(timezone.utc) + GRANT_LIFETIME)
        grant_id = secrets.token_urlsafe(32)
        with self._lock:
            self._grants.clear()
            self._grants[grant_id] = {"rollback": deepcopy(rollback), "references": references,
                                      "expires_at": expires.isoformat(), "issued": monotonic()}
        return grant_id

    async def consume_rollback(self, grant_id: str, rollback: dict[str, Any]) -> bool:
        with self._lock:
            grant = self._grants.pop(grant_id, None)
        if grant is None or "rollback" not in grant:
            return False
        try:
            return (self._unexpired(grant)
                    and grant["rollback"] == rollback
                    and self._rollback_current(rollback, grant["references"]) and self._writable())
        except (KeyError, TypeError, ValueError):
            return False

    # Repair: a one-use grant for one exact repair proposal that trusted code built; it runs
    # neither a forward action nor a rollback, and their grants can't run it.

    def _repair_current(self, repair: dict[str, Any], references: Any) -> bool:
        try:
            return self.checks.repair_current(repair, references) is True
        except Exception:
            return False

    def issue_repair(self, repair: dict[str, Any], references: Any) -> str | None:
        if not self._writable() or not self._repair_current(repair, references):
            return None
        expires = min(timestamp(repair["expires_at"]), datetime.now(timezone.utc) + GRANT_LIFETIME)
        grant_id = secrets.token_urlsafe(32)
        with self._lock:
            self._grants.clear()
            self._grants[grant_id] = {"repair": deepcopy(repair), "references": references,
                                      "expires_at": expires.isoformat(), "issued": monotonic()}
        return grant_id

    async def consume_repair(self, grant_id: str, repair: dict[str, Any]) -> bool:
        with self._lock:
            grant = self._grants.pop(grant_id, None)
        if grant is None or "repair" not in grant:
            return False
        try:
            return (self._unexpired(grant)
                    and grant["repair"] == repair
                    and self._repair_current(repair, grant["references"]) and self._writable())
        except (KeyError, TypeError, ValueError):
            return False

    async def available(self, grant_id: str, proposal: dict[str, Any], report: dict[str, Any], evidence: Any) -> bool:
        """Revalidate a held grant without exposing its ID or spending it."""
        with self._lock:
            grant = self._grants.get(grant_id)
        if grant is None:
            return False
        try:
            valid = (grant["proposal"] == proposal and grant["report"] == report
                     and await self._current(proposal, report, evidence))
            with self._lock:
                return (valid and self._grants.get(grant_id) is grant and self._unexpired(grant))
        except (KeyError, TypeError, ValueError):
            return False
