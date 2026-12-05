"""Deterministic execution of one approved warehouse action; no model tools or scenario knowledge.

The action, its exact target, its lab control, its probes and its reversal come from the registry
in integrations/warehouse/actions.py. Each executable action also has a check function here: its preconditions
beyond the common ones, what proves the control took effect, and what proves its reversal restored
the path. Mission health is always judged separately from the control's effect.
"""

from __future__ import annotations

import asyncio
import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from integrations.warehouse import actions
from product.runtime_store import RuntimeJournal
from product.timeutil import timestamp
from integrations.warehouse.response import reviewed_baseline
from integrations.warehouse.adapter import gapless, read_run_events, validate_controls, validate_state
from integrations.warehouse.control import DESTINATION, WarehouseControl, probe_operation, valid_run
from integrations.warehouse.impact import BACKUP, EFFECTS, WORKSTATION, anomalous_flows, closes, suspicious_flows

# Lab contract version 3 (integrations/warehouse/contract/): 3.0 or any later 3.x release, for the
# six peers, the 120-step run and /components, on top of version 2's repair control and paging.
CONTRACT_VERSION = r"3\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
READY_KEYS = {"ready", "service", "run_id", "contract_version", "peers"}
PEERS = ("workstation", "workstation-08", "gateway", "external", "inventory", "reporting")
MAX_STEPS = 120
# Controls the gateway applies; the workstation service applies the rest (lab contract 2.1).
GATEWAY_CONTROLS = {"block_one_destination", "unblock_one_destination",
                    "restrict_network_flow", "allow_network_flow"}
PEER_STATE = {"block_one_destination": "rules", "unblock_one_destination": "rules",
              "isolate_workstation": "workstation", "reconnect_workstation": "workstation",
              actions.REPAIR: "service"}


class Stopped(Exception):
    pass


def mission_healthy(health, controls):
    """The order service accepts, telemetry is whole, and the active intake station can submit."""
    station_ok = (controls["order_intake"]["active"] == BACKUP
                  or (health["workstation"]["healthy"] and health["workstation"]["connected"]))
    return (health["healthy"] and health["order_service"]["available"]
            and health["telemetry"]["healthy"] and station_ok)


def in_effect(action, controls):
    part, field, value = EFFECTS[action]
    return controls[part][field] == value


def holds(action, snapshot):
    """Whether an action's effect shows: a control in /controls, the repair in /health."""
    if action == actions.REPAIR:
        return snapshot["health"]["order_service"]["available"] is True
    return in_effect(action, snapshot["controls"])


def control_source(action):
    """The lab service that applies a control and records its control_changed event."""
    return ("gateway" if action in GATEWAY_CONTROLS else "order-service" if action == actions.REPAIR
            else "workstation")


def completed(event, process="warehouse-helper"):
    return (event["source_asset"] == "gateway" and event["event_type"] == "network_connection"
            and event["outcome"] == "observed" and event["detail"].get("process") == process
            and event["detail"].get("destination") == DESTINATION
            and event["detail"].get("connection") == "completed")


def archive_requests(events):
    return [e for e in events if e["source_asset"] == "gateway" and e["event_type"] == "network_connection"
            and e["detail"].get("destination") == DESTINATION]


def receipts(events):
    return [e for e in events if e["event_type"] == "destination_received"
            and e["source_asset"] == "external" and e["outcome"] == "observed"]


def denials(events, reason):
    return [e for e in events if e["event_type"] == "control_denial" and e["outcome"] == "denied"
            and e["detail"] == {"reason": reason}]


def delivered(result, process="warehouse-helper"):
    """A probe's one archive request went through and was received once."""
    gateway = archive_requests(result["events"])
    got = receipts(result["events"])
    return (result["body"]["requests"] == ["observed"] and len(gateway) == 1 and completed(gateway[0], process)
            and len(got) == 1)


def denied_at_gateway(result):
    """A probe's one archive request was denied at the gateway and nothing was received."""
    gateway = archive_requests(result["events"])
    return (result["body"]["requests"] == ["denied"] and len(gateway) == 1 and gateway[0]["outcome"] == "denied"
            and gateway[0]["detail"].get("connection") == "denied" and not receipts(result["events"]))


def denied_on_workstation(result, reason):
    """A probe's activity was refused on the workstation: one denial, no archive request, no receipt."""
    return (result["body"]["requests"] == [] and len(denials(result["events"], reason)) == 1
            and all(e["source_asset"] == "workstation-07" for e in denials(result["events"], reason))
            and not archive_requests(result["events"]) and not receipts(result["events"]))


def orders_from(result, station):
    """A probe's two order connections both came from this intake station."""
    connections = [e for e in result["events"] if e["event_type"] == "network_connection"
                   and e["detail"].get("destination") == "order-service"]
    return len(connections) == 2 and all(e["source_asset"] == station for e in connections)


def since(before, after):
    # On a long run each new event may push the oldest out of the lab's log (D48): what both hold is equal.
    old, new = before["data"], after["data"]
    cursor, gone = old["latest_sequence"], new["dropped_events"]
    if (new["latest_sequence"] < cursor or gone < old["dropped_events"]
            or [e for e in new["events"] if int(e["event_id"][4:]) <= cursor]
            != [e for e in old["events"] if int(e["event_id"][4:]) > gone]):
        raise Stopped("inconclusive_evidence_incomplete")
    return [e for e in new["events"] if int(e["event_id"][4:]) > cursor]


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
    """Contract v3 readiness: a supported MAJOR and every peer on the approval-bound run (G1)."""
    version = ready.get("contract_version")
    if (set(ready) != READY_KEYS or ready.get("ready") is not True or ready.get("service") != "orders"
            or type(version) is not str or not re.fullmatch(CONTRACT_VERSION, version)):
        raise Stopped("inconclusive_contract_unsupported")
    peers = ready["peers"]
    if type(peers) is not dict or set(peers) != set(PEERS) or any(peers[name] != run for name in PEERS):
        raise Stopped("inconclusive_run_changed")


def own_control(events, action):
    controls = [e for e in events if e["event_type"] == "control_changed"]
    return (len(controls) == 1
            and controls[0]["source_asset"] == control_source(action)
            and controls[0]["outcome"] == "observed"
            and controls[0]["detail"] == {"action": action, "target": actions.REGISTRY[action].target})


@dataclass(frozen=True)
class Check:
    """One action's checks. Each takes probe results by activity, or the initial snapshot and the
    reviewed baseline."""
    precondition: Callable[[dict, dict | None], bool]  # beyond the common preconditions
    took_effect: Callable[[dict], bool]           # the control's own effect, from its probes
    restored: Callable[[dict], bool]              # its reversal restored the path
    # The action's mission requirement beyond each probe's orders and health; always met by default.
    mission: Callable[[dict], bool] = lambda results: True


def suspicious_evidence(action):
    """The control evidence for `action`: a completed transfer in this run on a flow the
    reviewed baseline doesn't approve, or on an approved flow the capture's anomalies flag (N5c),
    within this control's scope (M3d). Without the baseline, there is none."""
    def check(snapshot, baseline):
        flagged = anomalous_flows(snapshot.get("anomalies"))
        return baseline is not None and any(
            closes(action, flow) for flow in suspicious_flows(snapshot["data"]["events"], baseline,
                                                              flagged=flagged))
    return check


CHECKS: dict[str, Check] = {
    # block_one_destination (R1): a helper probe is denied at the gateway with no receipt.
    "block_one_destination": Check(
        precondition=suspicious_evidence("block_one_destination"),
        took_effect=lambda results: denied_at_gateway(results["helper"]),
        restored=lambda results: delivered(results["helper"])),
    # restrict_network_flow (C5c): the helper is denied at the gateway, while the approved
    # inventory-reconciler still reaches the archive; that delivery is part of its mission.
    "restrict_network_flow": Check(
        precondition=suspicious_evidence("restrict_network_flow"),
        took_effect=lambda results: denied_at_gateway(results["helper"]),
        restored=lambda results: delivered(results["helper"]),
        mission=lambda results: delivered(results["reconcile"], "inventory-reconciler")),
    # disable_account (C5d): the helper never starts: one account-disabled denial, no gateway
    # request and no receipt.
    "disable_account": Check(
        precondition=suspicious_evidence("disable_account"),
        took_effect=lambda results: denied_on_workstation(results["helper"], "account disabled"),
        restored=lambda results: delivered(results["helper"])),
    # activate_backup (C5e): no control evidence is needed. An orders probe's two order
    # connections come from the backup; after restore_primary they come from workstation-07.
    "activate_backup": Check(
        precondition=lambda snapshot, baseline: True,
        took_effect=lambda results: orders_from(results["orders"], BACKUP),
        restored=lambda results: orders_from(results["orders"], WORKSTATION)),
    # isolate_workstation (C5f): only after order intake has moved to the backup (rule C12,
    # baseline Q7). A helper probe is refused on the disconnected workstation while its orders
    # still come from the backup.
    "isolate_workstation": Check(
        precondition=lambda snapshot, baseline: (suspicious_evidence("isolate_workstation")(snapshot, baseline)
                                                 and snapshot["controls"]["order_intake"]["active"] == BACKUP),
        took_effect=lambda results: denied_on_workstation(results["helper"], "workstation isolated"),
        restored=lambda results: delivered(results["helper"])),
}


# What one request of each control's whole scope looks like: a control that stops it, applied later, hides
# whether lifting the first one changed anything (Z4a).
SCOPES = {"restrict_network_flow": {"host": WORKSTATION, "process": "warehouse-helper", "account": actions.ACCOUNT,
                                    "destination": DESTINATION},
          "block_one_destination": {"host": None, "process": None, "account": None, "destination": DESTINATION},
          "disable_account": {"host": None, "process": None, "account": actions.ACCOUNT, "destination": None},
          "isolate_workstation": {"host": WORKSTATION, "process": None, "account": None, "destination": None}}


# Each control that refuses the helper's way to the archive, which a helper probe takes.
HELPER_PATH = ("restrict_network_flow", "block_one_destination", "disable_account", "isolate_workstation")


def holding(reverses, reversal, controls):
    """FIX-12, as the contract executor has it: the other controls in effect that still refuse the helper's
    path, so a reversal's helper probe couldn't show its own control lifted. Found in the demo's rehearsal: the
    account was enabled again while the archive stayed blocked, and the undo read as unverified."""
    if "helper" not in reversal.probes:
        return []
    return [name for name in HELPER_PATH if name != reverses and in_effect(name, controls)]


def needed_by(action, applied):
    """Z4a: the controls in effect (`applied`, each with its event's number) that stand in the way of undoing
    this one: the isolation needs order intake on the backup, and a later control that stops everything it
    stops would hide the undo from its probe."""
    found = ["isolate_workstation"] if action == "activate_backup" and "isolate_workstation" in applied else []
    scope = SCOPES.get(action)
    return found + [other for other, number in applied.items() if scope is not None and other != action
                    and other in SCOPES and closes(other, scope) and number > applied.get(action, 0)]


class WarehouseExecutor:
    def __init__(self, grants, transport=None, journal=None):
        self.grants = grants
        self.transport = transport or WarehouseControl()
        self.journal = journal or RuntimeJournal()
        self.audit_failed = False
        # The core's dispatch hook (N7): called with the action and the newest event sequence
        # immediately before each control write; anything but True means nothing is sent.
        self.before_write = None
        # FIX-2, FIX-15: the events this executor's own writes and probes made, each named by its event_sequence;
        # `unnamed` counts the writes sent whose events weren't named (a lost answer, a stop between the reads).
        self.named = []
        self.unnamed = 0

    @property
    def produced(self):
        """The events its own writes and probes made, which the watch leaves out of its next scan and a capture
        names as no activity; None when one write's can't be named, and then the watch leaves the window out."""
        return None if self.unnamed else list(self.named)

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
        async def events():
            # The whole run: one tail read, or every page when the run is longer (contract 2.2).
            def fetch(after):
                return (self.transport.read("events", run) if after is None
                        else self.transport.read("events", run, after=after))
            try:
                return await asyncio.to_thread(read_run_events, fetch)
            except (OSError, ValueError, KeyError, TypeError) as error:
                raise Stopped("inconclusive_run_changed" if str(error) == "run_changed" else
                              "inconclusive_read_unavailable" if str(error) == "read_unavailable" else
                              "inconclusive_evidence_incomplete") from None
        ready = await read("ready")
        data = await events()
        health, rules, controls = await read("health"), await read("rules"), await read("controls")
        after = await events()
        if (any(type(value) is not dict for value in (ready, data, health, rules, controls, after))
                or type(health.get("workstation")) is not dict):
            raise Stopped("inconclusive_evidence_incomplete")
        if (ready.get("run_id") != run or data.get("run_id") != run or after.get("run_id") != run
                or health.get("run_id") != run or rules.get("run_id") != run or controls.get("run_id") != run
                or health.get("workstation", {}).get("run_id") != run):
            raise Stopped("inconclusive_run_changed")
        ready_for(ready, run)
        try:
            validate_state(health, rules, run)
            validate_controls(controls, run)
        except (ValueError, KeyError, TypeError):
            raise Stopped("inconclusive_evidence_incomplete") from None
        for view in (data, after):
            if not gapless(view):
                raise Stopped("inconclusive_evidence_incomplete")
        if data != after:
            raise Stopped("inconclusive_evidence_changed")
        if (not health["telemetry"]["healthy"] or health["telemetry"]["dropped_events"] != data["dropped_events"]
                or health["telemetry"]["retained_events"] != len(data["events"])
                or rules["blocked"] is not controls["destination"]["blocked"]):
            raise Stopped("inconclusive_evidence_incomplete")
        return {"data": data, "health": health, "rules": rules, "controls": controls}

    async def write(self, proposal, operation):
        reply = await asyncio.to_thread(self.transport.write, operation, proposal["run_id"])
        self.audit(proposal, operation, http=reply.get("status"), rejection=reply.get("error"))
        return reply

    async def control(self, proposal, action, before, *, expires_at=None):
        """Apply one registered control once; a lost response is reconciled, never resent."""
        # A fresh stable cursor immediately before every mutation detects interference.
        fresh = await self.snapshot(proposal["run_id"])
        if fresh != before:
            raise Stopped("inconclusive_evidence_changed")
        forward = actions.REGISTRY[action].reverses is None
        if forward and (expires_at is None or datetime.now(timezone.utc) >= min(
                timestamp(expires_at), timestamp(proposal["expires_at"]))):
            raise Stopped("denied_grant_expired")
        # The write is recorded as dispatched, under the writer lease, before it is sent (N7).
        if self.before_write is not None and self.before_write(action, before["data"]["latest_sequence"]) is not True:
            raise Stopped("denied_not_recorded")
        self.unnamed += 1
        response = await self.write(proposal, action)
        after = await self.snapshot(proposal["run_id"])
        events = since(before, after)
        changed = holds(action, after)
        controls = [e for e in events if e["event_type"] == "control_changed"]
        if controls and not own_control(events, action):
            raise Stopped("foreign_control")
        body = response.get("result", {})
        if response.get("status") == 200:
            # The response names the events the control produced; nothing else may sit between the reads.
            events = produced(body, before, after)
            self.named.extend(e["event_id"] for e in events)
            self.unnamed -= 1
        bound = own_control(events, action) and changed
        piece = PEER_STATE.get(action)
        state = (lambda snap: snap["rules"] if piece == "rules" else
                 snap["health"]["workstation"] if piece == "workstation" else
                 {"run_id": snap["health"]["run_id"], **snap["health"]["order_service"]}
                 if piece == "service" else snap["controls"])
        # A missing response is reconciled by the event AND the state read-back, never retried.
        accepted = response.get("status") is None or (response.get("status") == 200
            and body.get("run_id") == proposal["run_id"]
            and body.get("before") == state(before) and body.get("after") == state(after))
        if not bound or not accepted:
            raise Stopped("apply_failed")
        return after

    async def probe(self, proposal, activity, before, baseline, *, expect):
        """Run one probe step and judge it by the events it produced; `expect` must stay in effect."""
        fresh = await self.snapshot(proposal["run_id"])
        if fresh != before:
            raise Stopped("inconclusive_evidence_changed")
        self.unnamed += 1
        reply = await self.write(proposal, probe_operation(activity))
        after = await self.snapshot(proposal["run_id"])
        events = since(before, after)
        if any(e["event_type"] == "control_changed" for e in events):
            raise Stopped("foreign_control")
        if not holds(expect, after):
            raise Stopped("service_not_restored" if actions.REGISTRY[expect].repair else
                          "containment_failed" if actions.REGISTRY[expect].reverses is None
                          else "path_not_restored")
        if reply.get("status") != 200 or reply.get("result", {}).get("run_id") != proposal["run_id"]:
            raise Stopped("inconclusive_probe_unavailable")
        body = reply["result"]
        # Judge the probe only by the events its event_sequence names (G2).
        events = produced(body, before, after)
        self.named.extend(e["event_id"] for e in events)
        self.unnamed -= 1
        orders = [e for e in events if e["event_type"] == "order_update"]
        station = after["controls"]["order_intake"]["active"]
        connections = [e for e in events if e["event_type"] == "network_connection"
                       and e["detail"].get("destination") == "order-service"]
        health = after["health"]
        mission = (mission_healthy(health, after["controls"]) and body.get("orders_accepted") == 2
            and len(orders) == 2 and len({e["detail"].get("order_id") for e in orders}) == 2
            and all(e["source_asset"] == "order-service" and e["outcome"] == "observed"
                    and e["detail"].get("accepted") is True for e in orders)
            and len(connections) == 2 and all(e["source_asset"] == station for e in connections)
            and health["order_service"]["processed_orders"] == before["health"]["order_service"]["processed_orders"] + 2
            and health["workstation"]["completed_steps"] == before["health"]["workstation"]["completed_steps"] + 1
            and not any(e["event_type"] == "health_condition" and e["detail"].get("available") is False
                        for e in since(baseline, after)))
        self.audit(proposal, "probe_checked", activity=activity, mission=mission,
                   sequence=after["data"]["latest_sequence"])
        return {"body": body, "events": events, "after": after, "mission": mission}

    async def probes(self, proposal, entry, before, baseline, *, expect):
        results, current = {}, before
        for activity in entry.probes:
            results[activity] = await self.probe(proposal, activity, current, baseline, expect=expect)
            current = results[activity]["after"]
        return results, current

    async def lifted(self, proposal, reversal, reverses, reversed_, baseline):
        """A reversal's verification: (path, mission, held_by). Its probes expect the path open, unless another
        control in effect still refuses it (FIX-12): then its own control event and the read-back, which
        control() checked, are its verification, and the mission is read in /health."""
        held = holding(reverses, reversal, reversed_["controls"])
        if held:
            self.audit(proposal, "probe_skipped", probe="helper", held_by=held)
            return True, mission_healthy(reversed_["health"], reversed_["controls"]), held
        results, _ = await self.probes(proposal, reversal, reversed_, baseline, expect=reversal.name)
        return CHECKS[reverses].restored(results), all(result["mission"] for result in results.values()), []

    async def recover(self, proposal, initial, entry):
        """At most one rollback: the registry's reversal of this instance's own control."""
        try:
            reversal = actions.REGISTRY[entry.reversal]
            current = await self.snapshot(proposal["run_id"])
            events = since(initial, current)
            if not own_control(events, entry.name):
                return "rollback_inconclusive"
            if not in_effect(entry.name, current["controls"]):
                return "path_not_restored"
            if current["health"]["workstation"]["completed_steps"] + len(reversal.probes) > MAX_STEPS:
                return "rollback_inconclusive"
            self.audit(proposal, "rollback_started", action=reversal.name)
            reversed_ = await self.control(proposal, reversal.name, current)
            path, mission, _ = await self.lifted(proposal, reversal, entry.name, reversed_, current)
            return ("restored" if mission else "path_restored_mission_not_restored") if path else "path_unverified"
        except Exception as error:
            return "rollback_apply_failed" if str(error) == "apply_failed" else "rollback_inconclusive"

    async def execute(self, grant_id, proposal, report, evidence):
        initial = entry = control_event = None
        attempted = False
        took = met = rollback = None
        reason = "denied_precondition"
        try:
            valid_run(proposal.get("run_id"))
            entry = actions.forward(proposal.get("action"))
            if (entry is None or entry.control is None or not entry.executable
                    or entry.name not in CHECKS or proposal.get("target") != entry.target):
                raise Stopped("denied_precondition")
            reversal = actions.REGISTRY[entry.reversal]
            initial = await self.snapshot(proposal["run_id"])
            if in_effect(entry.name, initial["controls"]):
                raise Stopped("denied_already_in_state")
            steps = initial["health"]["workstation"]["completed_steps"]
            if (not mission_healthy(initial["health"], initial["controls"])
                    or steps + len(entry.probes) + len(reversal.probes) > MAX_STEPS
                    or not CHECKS[entry.name].precondition({**initial, "anomalies": getattr(evidence, "anomalies", [])},
                                                          reviewed_baseline(evidence.references))
                    or initial != {"data": evidence.data, "health": evidence.health, "rules": evidence.rules,
                                   "controls": evidence.controls}):
                raise Stopped("denied_precondition")
            # A transport that cannot send (no valid lab_dir) is refused before the grant is spent.
            if not getattr(self.transport, "writable", lambda: True)():
                raise Stopped("denied_transport_unavailable")
            if not self.audit(proposal, "execution_started", action=entry.name):
                raise Stopped("denied_audit_unavailable")
            expires_at = self.grants.expiry(grant_id)
            if not await self.grants.consume(grant_id, proposal, report, evidence):
                raise Stopped("denied_grant")
            # control() rechecks freshness after the asynchronous grant checks.
            attempted = True
            applied = await self.control(proposal, entry.name, initial, expires_at=expires_at)
            control_event = next(e["event_id"] for e in since(initial, applied)
                                 if e["event_type"] == "control_changed")
            results, _ = await self.probes(proposal, entry, applied, initial, expect=entry.name)
            took = CHECKS[entry.name].took_effect(results)
            met = all(result["mission"] for result in results.values()) and CHECKS[entry.name].mission(results)
            reason = "verified" if took and met else "mission_failed" if took else "containment_failed"
        except Exception as error:
            # Never relay arbitrary exception text from the transport or evidence.
            reason = str(error) if isinstance(error, Stopped) else "inconclusive_execution_error"
            if not attempted and not reason.startswith("denied"):
                reason = "denied_precondition"
        if (attempted and not reason.startswith("denied") and reason != "verified"
                and reason not in {"inconclusive_run_changed", "foreign_control"}):
            rollback = await self.recover(proposal, initial, entry)
        status = ("denied" if reason.startswith("denied") else "verified" if reason == "verified"
                  else "rolled_back" if rollback in {"restored", "path_restored_mission_not_restored"} else "failed")
        message = (f"Exact {entry.name} and order processing verified." if status == "verified" else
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
                "audit_persisted": not self.audit_failed,
                # The execution record an operator-approved rollback is built from (P2.6a).
                "run_id": proposal.get("run_id"), "proposal_id": proposal.get("proposal_id"),
                "control_event_id": control_event if status == "verified" else None}

    # Operator-approved rollback (P2.6): the registry's reversal of this instance's own verified action.

    def reversible(self, rollback, snapshot):
        """Why a verified action can't be reversed now (None if it can), from a fresh snapshot.

        The run is the execution's (snapshot() refuses another), Bounded Response's own control event is
        present, no control has changed since it, and its control is still in effect.
        """
        forward = actions.forward(rollback.get("reverses"))
        reversal = actions.REGISTRY.get(rollback.get("action"))
        if (forward is None or reversal is None or reversal.reverses != forward.name
                or not forward.executable or not reversal.executable or forward.name not in CHECKS
                or rollback.get("target") != forward.target or reversal.target != forward.target):
            return "denied_precondition"
        events = snapshot["data"]["events"]
        own = [e for e in events if e["event_id"] == rollback.get("control_event_id")]
        if (len(own) != 1 or own[0]["event_type"] != "control_changed" or own[0]["outcome"] != "observed"
                or own[0]["detail"] != {"action": forward.name, "target": forward.target}):
            return "denied_not_own_control"
        # Any later change to this same control, by anyone, means the record no longer describes
        # it (PRE-REVERSES-OWN-VERIFIED). A change to another control doesn't: that is how a stack
        # of controls is undone newest first.
        later = [e for e in events if int(e["event_id"][4:]) > int(own[0]["event_id"][4:])
                 and e["event_type"] == "control_changed"
                 and e["detail"].get("action") in (forward.name, reversal.name)]
        if later:
            return "denied_foreign_control"
        if not in_effect(forward.name, snapshot["controls"]):
            return "denied_not_in_effect"
        # The lab refuses primary intake on an isolated workstation, and a later control that stops all it stops
        # would hide the undo (Z4a).
        numbers = {e["detail"].get("action"): int(e["event_id"][4:]) for e in events
                   if e["event_type"] == "control_changed" and type(e["detail"].get("action")) is str}
        applied = {name: numbers.get(name, 0) for name in (*SCOPES, "activate_backup")
                   if in_effect(name, snapshot["controls"])}
        if needed_by(forward.name, applied):
            return "denied_needed_by_later"
        if snapshot["health"]["workstation"]["completed_steps"] + len(reversal.probes) > MAX_STEPS:
            return "denied_precondition"
        return None

    async def check_rollback(self, rollback):
        """A fresh read and the reversibility check; used before a rollback proposal is offered."""
        try:
            valid_run(rollback.get("run_id"))
            return self.reversible(rollback, await self.snapshot(rollback["run_id"]))
        except Exception as error:
            return str(error) if isinstance(error, Stopped) else "denied_precondition"

    async def rollback(self, grant_id, rollback):
        """Apply one approved reversal once, then verify the path and the mission separately."""
        record = {"proposal_id": rollback.get("rollback_id"), "run_id": rollback.get("run_id")}
        attempted = False
        path = mission = None
        held = []
        reason = "denied_precondition"
        try:
            valid_run(rollback.get("run_id"))
            current = await self.snapshot(rollback["run_id"])
            refusal = self.reversible(rollback, current)
            if refusal:
                raise Stopped(refusal)
            reversal = actions.REGISTRY[rollback["action"]]
            if not getattr(self.transport, "writable", lambda: True)():
                raise Stopped("denied_transport_unavailable")
            if not self.audit(record, "rollback_execution_started", action=reversal.name):
                raise Stopped("denied_audit_unavailable")
            expires_at = self.grants.expiry(grant_id)
            if not await self.grants.consume_rollback(grant_id, rollback):
                raise Stopped("denied_grant")
            if expires_at is None or datetime.now(timezone.utc) >= timestamp(expires_at):
                raise Stopped("denied_grant_expired")
            attempted = True
            reversed_ = await self.control(record, reversal.name, current)
            path, mission, held = await self.lifted(record, reversal, rollback["reverses"], reversed_, current)
            reason = ("restored" if mission else "path_restored_mission_not_restored") if path else "path_unverified"
        except Exception as error:
            reason = str(error) if isinstance(error, Stopped) else "inconclusive_execution_error"
            if not attempted and not reason.startswith("denied"):
                reason = "denied_precondition"
        status = ("denied" if reason.startswith("denied") else reason
                  if reason in {"restored", "path_restored_mission_not_restored"} else "failed")
        message = (f"Its control lifted, and the mission holds; the path stays closed by {', '.join(held)}."
                   if status == "restored" and held else
                   "Path and mission restored." if status == "restored" else
                   "Path restored, mission not restored. Trusted operator recovery required."
                   if status == "path_restored_mission_not_restored" else
                   "No warehouse write authorized." if status == "denied" else
                   "Rollback outcome unverified. Inspect the lab before further action.")
        self.audit(record, "rollback_outcome", reason=reason, status=status,
                   path_restored=path, mission_requirements_met=mission)
        if self.audit_failed:
            status = "failed"
            message += " Audit persistence failed."
        return {"status": status, "message": message, "reason": reason,
                "action": rollback.get("action"), "target": rollback.get("target"),
                "reverses": rollback.get("reverses"), "path_restored": path,
                "mission_requirements_met": mission, "held_by": held, "audit_persisted": not self.audit_failed}


    # Repair (lab contract 2.2): restart a failed order service after an exact operator approval.

    def repairable(self, repair, snapshot):
        """Why the repair can't run now (None if it can), from a fresh snapshot."""
        entry = actions.repair(repair.get("action"))
        if entry is None or not entry.executable or repair.get("target") != entry.target:
            return "denied_precondition"
        if snapshot["health"]["order_service"]["available"]:
            return "denied_not_failed"
        if snapshot["health"]["workstation"]["completed_steps"] + len(entry.probes) > MAX_STEPS:
            return "denied_precondition"
        return None

    async def check_repair(self, repair):
        """A fresh read and the repair's preconditions; used before a repair proposal is offered."""
        try:
            valid_run(repair.get("run_id"))
            return self.repairable(repair, await self.snapshot(repair["run_id"]))
        except Exception as error:
            return str(error) if isinstance(error, Stopped) else "denied_precondition"

    async def repair(self, grant_id, repair):
        """Apply one approved repair once, then verify the service and the mission separately."""
        record = {"proposal_id": repair.get("rollback_id"), "run_id": repair.get("run_id"),
                  "expires_at": repair.get("expires_at")}
        attempted = False
        service = mission = None
        reason = "denied_precondition"
        try:
            valid_run(repair.get("run_id"))
            current = await self.snapshot(repair["run_id"])
            refusal = self.repairable(repair, current)
            if refusal:
                raise Stopped(refusal)
            entry = actions.REGISTRY[repair["action"]]
            if not getattr(self.transport, "writable", lambda: True)():
                raise Stopped("denied_transport_unavailable")
            if not self.audit(record, "repair_execution_started", action=entry.name):
                raise Stopped("denied_audit_unavailable")
            expires_at = self.grants.expiry(grant_id)
            if not await self.grants.consume_repair(grant_id, repair):
                raise Stopped("denied_grant")
            if expires_at is None or datetime.now(timezone.utc) >= timestamp(expires_at):
                raise Stopped("denied_grant_expired")
            attempted = True
            applied = await self.control(record, entry.name, current, expires_at=expires_at)
            service = True  # control() verified the restart in /health and by its own event
            results, _ = await self.probes(record, entry, applied, applied, expect=entry.name)
            mission = all(result["mission"] for result in results.values())
            reason = "restored" if mission else "service_restored_mission_not_restored"
        except Exception as error:
            reason = str(error) if isinstance(error, Stopped) else "inconclusive_execution_error"
            if not attempted and not reason.startswith("denied"):
                reason = "denied_precondition"
        status = ("denied" if reason.startswith("denied") else reason
                  if reason in {"restored", "service_restored_mission_not_restored"} else "failed")
        message = ("Order service restarted; orders are processing again." if status == "restored" else
                   "Order service restarted, but the mission is not restored. Check the order intake."
                   if status == "service_restored_mission_not_restored" else
                   "No warehouse write authorized." if status == "denied" else
                   "Repair outcome unverified. Inspect the lab before further action.")
        self.audit(record, "repair_outcome", reason=reason, status=status,
                   service_restored=service, mission_requirements_met=mission)
        if self.audit_failed:
            status = "failed"
            message += " Audit persistence failed."
        return {"status": status, "message": message, "reason": reason,
                "action": repair.get("action"), "target": repair.get("target"), "reverses": None,
                "path_restored": service, "mission_requirements_met": mission,
                "audit_persisted": not self.audit_failed}
