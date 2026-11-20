"""The warehouse's half of a grant: whether a proposal, an undo or a repair still holds, and the pins.

The generic authority (product/grants.py) issues, holds and consumes one-use grants; it asks
`WarehouseGrantChecks` whether what it is about to grant, or about to spend, still matches the lab,
the reviewed policy and the checked comparison. `WarehouseGrantAuthority` is that authority over
these checks. Nothing here holds Docker control authority.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from integrations.warehouse import actions
from integrations.warehouse.actions import grantable, policy_covers
from integrations.warehouse.decision import BASELINE_ID, POLICY_ID, comparison, mission_dependencies
from integrations.warehouse.decision import NEEDS_SUSPICIOUS_TRANSFER as NEEDS_SUSPICIOUS_TRANSFER_ACTIONS
from integrations.warehouse.impact import BACKUP, EFFECTS
from product.grants import GRANT_KINDS, GRANT_LIFETIME, GrantAuthority  # noqa: F401  (re-exported)
from product.timeutil import timestamp

# Updating the active policy requires deliberate review and a new pinned digest.
REVIEWED_POLICY_SHA256 = "fda0fbfa06e87bf383900f13ccf62e2bef62f915619675cac5ad657a004b3cc0"
REVIEWED_REFERENCE_VERSION = "0.8.0-reviewed"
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


class WarehouseGrantChecks:
    """`product.integration.GrantChecks` for the warehouse lab."""

    catalog = actions

    def policy_record(self, evidence) -> dict | None:
        """The capture's reviewed response policy record, for a policy grant's own conditions."""
        policy = evidence.references.lookup("response_policies", POLICY_ID)
        return policy["record"] if policy.get("status") == "ok" else None

    async def current(self, proposal: dict, report: dict, evidence) -> bool:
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
                    or proposal["evidence_digest"] != report["evidence_digest"]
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
                "mission_dependencies": mission_dependencies(evidence.references),
                "anomalies": getattr(evidence, "anomalies", [])})
            if (proposal["observed_comparison"] != checked
                    or not checked["full_run_in_window"] or not checked["mission"]["mission_supported"]
                    or not preconditions_hold(proposal, checked, evidence)):
                return False
            return (await evidence.is_current()
                    and datetime.now(timezone.utc) < timestamp(proposal["expires_at"]))
        except (KeyError, TypeError, ValueError, OSError, AttributeError):
            return False

    # Operator-approved rollback (P2.6b): a rollback grant binds one exact rollback proposal that
    # trusted code built from a verified execution record, or from a control applied outside the agent.

    def rollback_current(self, rollback: dict, references) -> bool:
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

    # Repair (lab contract 2.2): one exact repair proposal that trusted code built.

    def repair_current(self, repair: dict, references) -> bool:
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


class WarehouseGrantAuthority(GrantAuthority):
    """The generic grant authority over the warehouse lab's checks."""

    def __init__(self) -> None:
        super().__init__(WarehouseGrantChecks())
