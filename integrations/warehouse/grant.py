"""One-use warehouse approval grants; no Docker control authority."""

from __future__ import annotations

import hashlib
import json
import secrets
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Callable

from product import autonomy
from integrations.warehouse import actions
from integrations.warehouse.actions import grantable, policy_covers
from integrations.warehouse.adapter import timestamp
from integrations.warehouse.decision import BASELINE_ID, POLICY_ID, comparison, mission_dependencies
from integrations.warehouse.decision import NEEDS_SUSPICIOUS_TRANSFER as NEEDS_SUSPICIOUS_TRANSFER_ACTIONS
from integrations.warehouse.impact import BACKUP, EFFECTS

# Updating the active policy requires deliberate review and a new pinned digest.
REVIEWED_POLICY_SHA256 = "20da1cdb0fc81b05133cd29df0351d9e4750a5af6d247cef363e59142e8dc88b"
REVIEWED_REFERENCE_VERSION = "0.6.0-reviewed"
GRANT_LIFETIME = timedelta(minutes=5)
# An operator's exact approval, or bounded autonomy's policy authorization (decision D11).
GRANT_KINDS = ("human", "policy")
# Containment that needs a suspicious transfer the action stops, cited by the proposal, that no
# approved change covers (reference 0.6.0).
NEEDS_SUSPICIOUS_TRANSFER = set(NEEDS_SUSPICIOUS_TRANSFER_ACTIONS)


def preconditions_hold(proposal: dict, checked: dict, evidence) -> bool:
    """The approved action's own preconditions on the captured evidence (action catalog)."""
    action, controls = proposal["action"], evidence.controls
    part, field, value = EFFECTS[action]
    if controls[part][field] == value:
        return False  # already in effect: a duplicate control would only emit another event (G3)
    if action in NEEDS_SUSPICIOUS_TRANSFER:
        candidate = next(item for item in checked["candidates"] if item["action"] == action)
        if (any(item["scope_supported"] for item in checked["change_records"])
                or not set(candidate["supporting_event_ids"]) & set(proposal["event_ids"])):
            return False
    # Rule C12 and baseline Q7: isolation only while order intake is on the backup.
    return action != "isolate_workstation" or controls["order_intake"]["active"] == BACKUP


def _digest(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                      ensure_ascii=False).encode()).hexdigest()


def pinned_policy(references) -> dict | None:
    """The reviewed response policy, if it is the one this build pins (its digest and the reference
    version); otherwise None."""
    try:
        catalog = references.catalog()
        policy = references.lookup("response_policies", POLICY_ID)
        if (catalog.get("status") == "ok" and policy.get("status") == "ok"
                and catalog["version"] == REVIEWED_REFERENCE_VERSION
                and _digest(policy["record"]) == REVIEWED_POLICY_SHA256):
            return policy["record"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


class WarehouseGrantAuthority:
    """One-use grants. A `human` grant follows the operator's exact approval; a `policy` grant
    (bounded autonomy, decision D11) follows the autonomy gate's checks, with the same bindings."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._grants: dict[str, dict] = {}
        # Bounded autonomy's kill switch, set by the server. It is read when a policy grant is
        # issued and once more in consume(), immediately before the Executor dispatches the
        # control. Unset, no policy grant is issued or consumed.
        self.autonomy_allowed: Callable[[], bool] = lambda: False

    def _policy_grantable(self, proposal: dict, evidence) -> bool:
        """A policy grant's own conditions: the registry and the reviewed policy both let this
        action run under bounded autonomy, before its review date, and the switch is on."""
        try:
            policy = evidence.references.lookup("response_policies", POLICY_ID)
            return (policy.get("status") == "ok"
                    and autonomy.policy_refusal(proposal["action"], policy["record"],
                                                datetime.now(timezone.utc).date()) is None
                    and self.autonomy_allowed() is True)
        except Exception:
            return False

    def clear(self) -> None:
        with self._lock:
            self._grants.clear()

    def expiry(self, grant_id: str) -> str | None:
        with self._lock:
            grant = self._grants.get(grant_id)
            return grant["expires_at"] if grant else None

    async def _current(self, proposal: dict, report: dict, evidence) -> bool:
        try:
            now = datetime.now(timezone.utc)
            catalog = evidence.references.catalog()
            policy = evidence.references.lookup("response_policies", POLICY_ID)
            baseline = evidence.references.lookup("baselines", BASELINE_ID)
            if (proposal.get("mode") != "warehouse" or report.get("mode") != "warehouse"
                    or evidence.mode != "warehouse"
                    or proposal.get("approval_required") is not True
                    or proposal.get("proposal_only") is not True
                    or catalog.get("status") != "ok" or policy.get("status") != "ok"
                    or baseline.get("status") != "ok"
                    or policy["record"]["id"] != POLICY_ID
                    or _digest(policy["record"]) != REVIEWED_POLICY_SHA256
                    or catalog["version"] != REVIEWED_REFERENCE_VERSION
                    # The action is registered, executable, policy-allowed and approval-required.
                    or not grantable(proposal.get("action"), proposal.get("target"), policy["record"])
                    or catalog["sha256"] != policy["sha256"] or catalog["sha256"] != baseline["sha256"]
                    or proposal["policy_sha256"] != catalog["sha256"]
                    or report["reference_sha256"] != catalog["sha256"]
                    or proposal["policy_version"] != catalog["version"]
                    or now >= timestamp(proposal["expires_at"])
                    or proposal["run_id"] != report["run_id"] or proposal["run_id"] != evidence.run_id
                    or proposal["report_id"] != report["report_id"]
                    or proposal["evidence_digest"] != report["warehouse_evidence_digest"]
                    or proposal["evidence_digest"] != evidence.digest()
                    or proposal["event_sequence"] != report["event_sequence"]
                    or proposal["event_sequence"] != str(evidence.data["latest_sequence"])
                    or proposal["window_start"] != report["window_start"]
                    or proposal["window_end"] != report["window_end"]
                    or proposal["window_end"] != evidence.end.isoformat()
                    or report["window_minutes"] != evidence.minutes
                    or evidence.data["truncated"] or evidence.data["dropped_events"]
                    or len(evidence.data["events"]) != evidence.data["latest_sequence"]
                    or any(e["event_id"] != f"evt-{i:06d}" for i, e in enumerate(evidence.data["events"], 1))):
                return False
            events = [item for item in evidence.data["events"]
                      if timestamp(proposal["window_start"]) <= timestamp(item["timestamp"]) <= evidence.end]
            checked = comparison(events, baseline["record"], {
                "latest_sequence": evidence.data["latest_sequence"], "run_id": evidence.run_id,
                "health": evidence.health, "rules": evidence.rules, "controls": evidence.controls,
                "mission_dependencies": mission_dependencies(evidence.references)})
            if (proposal["observed_comparison"] != checked
                    or not checked["full_run_in_window"] or not checked["mission"]["mission_supported"]
                    or not preconditions_hold(proposal, checked, evidence)):
                return False
            return (await evidence.is_current()
                    and datetime.now(timezone.utc) < timestamp(proposal["expires_at"]))
        except (KeyError, TypeError, ValueError, OSError, AttributeError):
            return False

    async def issue(self, proposal: dict, report: dict, evidence, *, kind: str = "human") -> str | None:
        if kind not in GRANT_KINDS or not await self._current(proposal, report, evidence):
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
                                      "expires_at": expires.isoformat(), "kind": kind}
        return grant_id

    def kind(self, grant_id: str) -> str | None:
        """A held forward grant's kind (`human` or `policy`), or None; never the grant itself."""
        with self._lock:
            grant = self._grants.get(grant_id)
            return grant.get("kind") if grant and "proposal" in grant else None

    async def consume(self, grant_id: str, proposal: dict, report: dict, evidence) -> bool:
        with self._lock:
            grant = self._grants.pop(grant_id, None)
        if grant is None:
            return False
        try:
            return (datetime.now(timezone.utc) < timestamp(grant["expires_at"])
                    and grant["kind"] in GRANT_KINDS
                    and grant["proposal"] == proposal and grant["report"] == report
                    and await self._current(proposal, report, evidence)
                    and datetime.now(timezone.utc) < timestamp(grant["expires_at"])
                    # The kill switch, last: the Executor dispatches the control right after this.
                    and (grant["kind"] == "human" or self._policy_grantable(proposal, evidence)))
        except (KeyError, TypeError, ValueError):
            return False

    # Operator-approved rollback (P2.6b). A rollback grant binds one exact rollback proposal that
    # trusted code built from a verified execution record; it can't execute a forward action, and
    # a forward grant can't execute a rollback.

    def _rollback_current(self, rollback: dict, references) -> bool:
        try:
            forward = actions.forward(rollback.get("reverses"))
            reversal = actions.REGISTRY.get(rollback.get("action"))
            catalog = references.catalog()
            policy = references.lookup("response_policies", POLICY_ID)
            return (rollback.get("mode") == "warehouse" and rollback.get("kind") == "rollback"
                    and forward is not None and reversal is not None and reversal.reverses == forward.name
                    and forward.executable and reversal.executable
                    and rollback.get("target") == reversal.target == forward.target
                    and type(rollback.get("rollback_id")) is str and type(rollback.get("control_event_id")) is str
                    and catalog.get("status") == "ok" and policy.get("status") == "ok"
                    and _digest(policy["record"]) == REVIEWED_POLICY_SHA256
                    and catalog["version"] == REVIEWED_REFERENCE_VERSION
                    and policy_covers(policy["record"])
                    and reversal.name in policy["record"]["allowed_actions"]
                    and reversal.name in policy["record"]["approval_required_for"]
                    and datetime.now(timezone.utc) < timestamp(rollback["expires_at"]))
        except (KeyError, TypeError, ValueError, OSError, AttributeError):
            return False

    def issue_rollback(self, rollback: dict, references) -> str | None:
        if not self._rollback_current(rollback, references):
            return None
        expires = min(timestamp(rollback["expires_at"]), datetime.now(timezone.utc) + GRANT_LIFETIME)
        grant_id = secrets.token_urlsafe(32)
        with self._lock:
            self._grants.clear()
            self._grants[grant_id] = {"rollback": deepcopy(rollback), "references": references,
                                      "expires_at": expires.isoformat()}
        return grant_id

    async def consume_rollback(self, grant_id: str, rollback: dict) -> bool:
        with self._lock:
            grant = self._grants.pop(grant_id, None)
        if grant is None or "rollback" not in grant:
            return False
        try:
            return (datetime.now(timezone.utc) < timestamp(grant["expires_at"])
                    and grant["rollback"] == rollback
                    and self._rollback_current(rollback, grant["references"]))
        except (KeyError, TypeError, ValueError):
            return False

    # Repair (lab contract 2.2): a one-use grant for one exact repair proposal that trusted code
    # built; it runs neither a forward action nor a rollback, and their grants can't run it.

    def _repair_current(self, repair: dict, references) -> bool:
        try:
            entry = actions.repair(repair.get("action"))
            catalog = references.catalog()
            policy = references.lookup("response_policies", POLICY_ID)
            return (repair.get("mode") == "warehouse" and repair.get("kind") == "repair"
                    and entry is not None and entry.executable and repair.get("target") == entry.target
                    and type(repair.get("rollback_id")) is str and repair["rollback_id"].startswith("RPR-")
                    and catalog.get("status") == "ok" and policy.get("status") == "ok"
                    and _digest(policy["record"]) == REVIEWED_POLICY_SHA256
                    and catalog["version"] == REVIEWED_REFERENCE_VERSION
                    and policy_covers(policy["record"])
                    and entry.name in policy["record"]["allowed_actions"]
                    and entry.name in policy["record"]["approval_required_for"]
                    and datetime.now(timezone.utc) < timestamp(repair["expires_at"]))
        except (KeyError, TypeError, ValueError, OSError, AttributeError):
            return False

    def issue_repair(self, repair: dict, references) -> str | None:
        if not self._repair_current(repair, references):
            return None
        expires = min(timestamp(repair["expires_at"]), datetime.now(timezone.utc) + GRANT_LIFETIME)
        grant_id = secrets.token_urlsafe(32)
        with self._lock:
            self._grants.clear()
            self._grants[grant_id] = {"repair": deepcopy(repair), "references": references,
                                      "expires_at": expires.isoformat()}
        return grant_id

    async def consume_repair(self, grant_id: str, repair: dict) -> bool:
        with self._lock:
            grant = self._grants.pop(grant_id, None)
        if grant is None or "repair" not in grant:
            return False
        try:
            return (datetime.now(timezone.utc) < timestamp(grant["expires_at"])
                    and grant["repair"] == repair
                    and self._repair_current(repair, grant["references"]))
        except (KeyError, TypeError, ValueError):
            return False

    async def available(self, grant_id: str, proposal: dict, report: dict, evidence) -> bool:
        """Revalidate a held grant without exposing its ID or spending it."""
        with self._lock:
            grant = self._grants.get(grant_id)
        if grant is None:
            return False
        try:
            valid = (grant["proposal"] == proposal and grant["report"] == report
                     and await self._current(proposal, report, evidence))
            with self._lock:
                return (valid and self._grants.get(grant_id) is grant
                        and datetime.now(timezone.utc) < timestamp(grant["expires_at"]))
        except (KeyError, TypeError, ValueError):
            return False
