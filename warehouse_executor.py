"""Deterministic exact-block execution; no model tools or scenario knowledge."""

from __future__ import annotations

import asyncio
import json
import re
import secrets
from datetime import datetime, timezone

from warehouse_adapter import timestamp, validate_events, validate_state
from warehouse_control import BLOCK, UNBLOCK, DESTINATION, WarehouseControl, valid_run
from runtime_store import RuntimeJournal

# Lab contract version 2 (integrations/warehouse/contract/): any 2.x release is supported.
CONTRACT_VERSION = r"2\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
READY_KEYS = {"ready", "service", "run_id", "contract_version", "peers"}
PEERS = ("workstation", "gateway", "external")


class Stopped(Exception):
    pass


def healthy(health):
    return (health["healthy"] and health["order_service"]["available"]
            and health["workstation"]["healthy"] and health["workstation"]["connected"]
            and health["telemetry"]["healthy"])


def completed(event):
    return (event["source_asset"] == "gateway" and event["event_type"] == "network_connection"
            and event["outcome"] == "observed"
            and event["detail"].get("destination") == DESTINATION
            and event["detail"].get("connection") == "completed")


def since(before, after):
    old, new = before["data"], after["data"]
    cursor = old["latest_sequence"]
    if new["latest_sequence"] < cursor or new["events"][:cursor] != old["events"]:
        raise Stopped("inconclusive_evidence_incomplete")
    return new["events"][cursor:]


def produced(reply, before, after):
    """The events a control or probe produced, bounded by its event_sequence (G2).

    The lab runs control and operator requests one at a time, so the range must start at the
    fresh read taken just before the call and end at the read taken just after it. Anything
    else means other activity happened, or the read is behind the lab.
    """
    sequence = reply["event_sequence"]
    if sequence["after"] != before["data"]["latest_sequence"]:
        raise Stopped("inconclusive_evidence_changed")
    if sequence["last"] > after["data"]["latest_sequence"]:
        raise Stopped("inconclusive_evidence_incomplete")
    if sequence["last"] != after["data"]["latest_sequence"]:
        raise Stopped("inconclusive_evidence_changed")
    return [e for e in since(before, after)
            if sequence["after"] < int(e["event_id"][4:]) <= sequence["last"]]


def ready_for(ready, run):
    """Contract v2 readiness: a supported MAJOR and every peer on the approval-bound run (G1)."""
    version = ready.get("contract_version")
    if (set(ready) != READY_KEYS or ready.get("ready") is not True or ready.get("service") != "orders"
            or type(version) is not str or not re.fullmatch(CONTRACT_VERSION, version)):
        raise Stopped("inconclusive_contract_unsupported")
    peers = ready["peers"]
    if type(peers) is not dict or set(peers) != set(PEERS) or any(peers[name] != run for name in PEERS):
        raise Stopped("inconclusive_run_changed")


def own_control(events, action):
    controls = [e for e in events if e["event_type"] == "control_changed"]
    return (len(controls) == 1 and controls[0]["source_asset"] == "gateway"
            and controls[0]["outcome"] == "observed"
            and controls[0]["detail"] == {"action": action, "target": DESTINATION})


class WarehouseExecutor:
    def __init__(self, grants, transport=None, journal=None):
        self.grants = grants
        self.transport = transport or WarehouseControl()
        self.journal = journal or RuntimeJournal()
        self.audit_failed = False

    def audit(self, proposal, phase, **details):
        # Fixed fields and bounded IDs only; never persist transport output/errors.
        payload = {"run": proposal.get("run_id"), "phase": phase, **details}
        encoded = json.dumps(payload, separators=(",", ":"))
        try:
            if len(encoded) > 500:
                raise ValueError("Audit details too long.")
            self.journal.append("audit", {"audit_id": "AUD-" + secrets.token_hex(6).upper(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "event_type": "warehouse_execution", "subject_id": proposal["proposal_id"],
                "details": encoded})
            return True
        except (OSError, ValueError):
            self.audit_failed = True
            return False

    async def snapshot(self, run):
        async def read(route):
            try:
                return await asyncio.to_thread(self.transport.read, route, run)
            except (OSError, ValueError) as error:
                raise Stopped("inconclusive_run_changed" if str(error) == "run_changed"
                              else "inconclusive_read_unavailable") from None
        ready = await read("ready")
        data = await read("events")
        health, rules = await read("health"), await read("rules")
        after = await read("events")
        if (any(type(value) is not dict for value in (ready, data, health, rules, after))
                or type(health.get("workstation")) is not dict):
            raise Stopped("inconclusive_evidence_incomplete")
        if (ready.get("run_id") != run or data.get("run_id") != run or after.get("run_id") != run
                or health.get("run_id") != run or rules.get("run_id") != run
                or health.get("workstation", {}).get("run_id") != run):
            raise Stopped("inconclusive_run_changed")
        ready_for(ready, run)
        try:
            validate_events(data)
            validate_events(after)
            validate_state(health, rules, run)
        except (ValueError, KeyError, TypeError):
            raise Stopped("inconclusive_evidence_incomplete") from None
        for view in (data, after):
            if (view["truncated"] or view["dropped_events"]
                    or len(view["events"]) != view["latest_sequence"]
                    or any(e["event_id"] != f"evt-{i:06d}" for i, e in enumerate(view["events"], 1))):
                raise Stopped("inconclusive_evidence_incomplete")
        if data != after:
            raise Stopped("inconclusive_evidence_changed")
        if (not health["telemetry"]["healthy"] or health["telemetry"]["dropped_events"]
                or health["telemetry"]["retained_events"] != len(data["events"])):
            raise Stopped("inconclusive_evidence_incomplete")
        return {"data": data, "health": health, "rules": rules}

    async def write(self, proposal, operation):
        reply = await asyncio.to_thread(self.transport.write, operation, proposal["run_id"])
        self.audit(proposal, operation, http=reply.get("status"), rejection=reply.get("error"))
        return reply

    async def control(self, proposal, action, before, *, expires_at=None):
        # A fresh stable cursor immediately before every mutation detects interference.
        fresh = await self.snapshot(proposal["run_id"])
        if fresh != before:
            raise Stopped("inconclusive_evidence_changed")
        if action == BLOCK and (expires_at is None or datetime.now(timezone.utc) >= min(
                timestamp(expires_at), timestamp(proposal["expires_at"]))):
            raise Stopped("denied_grant_expired")
        response = await self.write(proposal, action)
        after = await self.snapshot(proposal["run_id"])
        events = since(before, after)
        changed = after["rules"]["blocked"] is (action == BLOCK)
        controls = [e for e in events if e["event_type"] == "control_changed"]
        if controls and not own_control(events, action):
            raise Stopped("foreign_control")
        body = response.get("result", {})
        if response.get("status") == 200:
            # The response names the events the control produced; nothing else may sit between the reads.
            events = produced(body, before, after)
        bound = own_control(events, action) and changed
        # A missing response is reconciled by the event AND rule read-back, never retried.
        accepted = response.get("status") is None or (response.get("status") == 200
            and body.get("run_id") == proposal["run_id"]
            and body.get("before") == before["rules"] and body.get("after") == after["rules"])
        if not bound or not accepted:
            raise Stopped("apply_failed")
        return after

    async def probe(self, proposal, before, baseline, *, blocked):
        fresh = await self.snapshot(proposal["run_id"])
        if fresh != before:
            raise Stopped("inconclusive_evidence_changed")
        reply = await self.write(proposal, "probe")
        after = await self.snapshot(proposal["run_id"])
        events = since(before, after)
        if any(e["event_type"] == "control_changed" for e in events):
            raise Stopped("foreign_control")
        if after["rules"]["blocked"] is not blocked:
            raise Stopped("containment_failed" if blocked else "path_not_restored")
        if reply.get("status") != 200 or reply.get("result", {}).get("run_id") != proposal["run_id"]:
            raise Stopped("inconclusive_probe_unavailable")
        body = reply["result"]
        # Judge the probe only by the events its event_sequence names (G2).
        events = produced(body, before, after)
        gateway = [e for e in events if e["source_asset"] == "gateway"
                   and e["event_type"] == "network_connection"
                   and e["detail"].get("destination") == DESTINATION]
        receipts = [e for e in events if e["event_type"] == "destination_received"]
        if blocked:
            path = (body.get("requests") == ["denied"] and len(gateway) == 1
                    and gateway[0]["outcome"] == "denied"
                    and gateway[0]["detail"].get("connection") == "denied" and not receipts)
        else:
            path = (body.get("requests") == ["observed"] and len(gateway) == 1
                    and completed(gateway[0]) and len(receipts) == 1
                    and receipts[0]["source_asset"] == "external" and receipts[0]["outcome"] == "observed")
        orders = [e for e in events if e["event_type"] == "order_update"]
        health = after["health"]
        mission = (healthy(health) and body.get("orders_accepted") == 2
            and len(orders) == 2 and len({e["detail"].get("order_id") for e in orders}) == 2
            and all(e["source_asset"] == "order-service" and e["outcome"] == "observed"
                    and e["detail"].get("accepted") is True for e in orders)
            and health["order_service"]["processed_orders"] == baseline["health"]["order_service"]["processed_orders"] + 2
            and health["workstation"]["completed_steps"] == before["health"]["workstation"]["completed_steps"] + 1
            and not any(e["event_type"] == "health_condition" and e["detail"].get("available") is False
                        for e in since(baseline, after)))
        self.audit(proposal, "probe_checked", blocked=blocked, path=path, mission=mission,
                   sequence=after["data"]["latest_sequence"])
        return path, mission, after

    async def recover(self, proposal, initial):
        try:
            current = await self.snapshot(proposal["run_id"])
            events = since(initial, current)
            if not own_control(events, BLOCK):
                return "rollback_inconclusive"
            if not current["rules"]["blocked"]:
                return "path_not_restored"
            if current["health"]["workstation"]["completed_steps"] >= 12:
                return "rollback_inconclusive"
            self.audit(proposal, "rollback_started")
            unblocked = await self.control(proposal, UNBLOCK, current)
            path, mission, _ = await self.probe(proposal, unblocked, current, blocked=False)
            return ("restored" if mission else "path_restored_mission_not_restored") if path else "path_unverified"
        except Exception as error:
            return "rollback_apply_failed" if str(error) == "apply_failed" else "rollback_inconclusive"

    async def execute(self, grant_id, proposal, report, evidence):
        initial = None
        attempted = False
        took = met = rollback = None
        reason = "denied_precondition"
        try:
            valid_run(proposal.get("run_id"))
            if proposal.get("action") != BLOCK or proposal.get("target") != DESTINATION:
                raise Stopped("denied_precondition")
            initial = await self.snapshot(proposal["run_id"])
            if initial["rules"]["blocked"]:
                raise Stopped("denied_already_in_state")
            if (not healthy(initial["health"]) or initial["health"]["workstation"]["completed_steps"] > 10
                    or not any(completed(e) for e in initial["data"]["events"])
                    or initial != {"data": evidence.data, "health": evidence.health, "rules": evidence.rules}):
                raise Stopped("denied_precondition")
            # A transport that cannot send (no valid lab_dir) is refused before the grant is spent.
            if not getattr(self.transport, "writable", lambda: True)():
                raise Stopped("denied_transport_unavailable")
            if not self.audit(proposal, "execution_started"):
                raise Stopped("denied_audit_unavailable")
            expires_at = self.grants.expiry(grant_id)
            if not await self.grants.consume(grant_id, proposal, report, evidence):
                raise Stopped("denied_grant")
            # control() rechecks freshness after the asynchronous grant checks.
            attempted = True
            applied = await self.control(proposal, BLOCK, initial, expires_at=expires_at)
            path, met, _ = await self.probe(proposal, applied, initial, blocked=True)
            took = path
            reason = "verified" if path and met else "mission_failed" if path else "containment_failed"
        except Exception as error:
            # Never relay arbitrary exception text from the transport or evidence.
            reason = str(error) if isinstance(error, Stopped) else "inconclusive_execution_error"
            if not attempted and not reason.startswith("denied"):
                reason = "denied_precondition"
        if (attempted and not reason.startswith("denied") and reason != "verified"
                and reason not in {"inconclusive_run_changed", "foreign_control"}):
            rollback = await self.recover(proposal, initial)
        status = ("denied" if reason.startswith("denied") else "verified" if reason == "verified"
                  else "rolled_back" if rollback in {"restored", "path_restored_mission_not_restored"} else "failed")
        message = ("Exact block and order processing verified." if status == "verified" else
                   "Path restored, mission not restored. Trusted operator recovery required."
                   if rollback == "path_restored_mission_not_restored" else
                   "Path and mission restored." if rollback == "restored" else
                   "No warehouse write authorized." if status == "denied" else
                   "Warehouse outcome unverified. Inspect the lab before further action.")
        if self.audit_failed:
            status = "failed"
        self.audit(proposal, "outcome", reason=reason, rollback=rollback, status=status,
                   control_took_effect=took, mission_requirements_met=met)
        if self.audit_failed:
            status = "failed"
            message += " Audit persistence failed."
        return {"status": status, "message": message, "reason": reason, "rollback": rollback,
                "action": proposal.get("action"), "target": proposal.get("target"),
                "control_took_effect": took, "mission_requirements_met": met,
                "mission_restored": None if rollback is None else rollback == "restored",
                "audit_persisted": not self.audit_failed}
