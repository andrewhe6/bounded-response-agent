"""The contract connector's executor and grant checks (O8): one control, verified, rolled back once.

What an execution does, from the manifest alone:

1. **Preconditions.** A fresh read of the run, without a gap, that still equals the capture the
   proposal was made on, as far as the system still holds it; the control not already in effect; the
   mission healthy. Then the audit entry, then the one-use grant, consumed through the core's authority.
2. **One write.** `POST /controls/{action}` with the exact target, the run, and the operation ID the
   operations journal recorded before dispatch (`before_write`, called immediately before the
   write). A lost answer is never resent: `GET /operations/{id}` says what became of it.
3. **Verification.** The control's own `control_changed` event (and no one else's), the readback on
   `/controls` (or, for a repair, the service on `/health`), the manifest's probe with the outcome it
   expects, and the mission on `/health`. Control effect and mission are reported separately.
4. **At most one rollback**, when verification fails: the reversal, verified the same way.

An operator-approved undo of a verified control, and a repair of a failed service, run the same way
under their own grants. Nothing here retries a write.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
from datetime import datetime, timezone
from typing import Any, Mapping

from integrations.contract import containers
from integrations.contract.client import ContractProblem
from integrations.contract.evidence import (EVENT_KEYS, controls_agree, dependencies, extends, focused, history_complete,
                                            same_health, state_of, steady)
from integrations.contract.scan import sequence
from product.comparison import INCOMPLETE
from product.runtime_store import RuntimeJournal
from product.timeutil import timestamp

RUN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{5,63}$")
EVENT_ID = re.compile(r"^[a-z][a-z0-9]{1,7}-[0-9]{6,12}$")  # the agent contract's


def unchanged(before: Mapping[str, Any], fresh: Mapping[str, Any]) -> bool:
    """A fresh snapshot still describes `before`: its events extend them, with no control changed
    since, and the health and the controls are equal."""
    new = [event for event in fresh["data"]["events"] if event["sequence"] > before["data"]["latest_sequence"]]
    return (extends(before["data"], fresh["data"]) and same_health(fresh["health"], before["health"])
            and fresh["controls"] == before["controls"]
            and not any(event["event_type"] == "control_changed" for event in new))


def targeted_ok(entry: Any, proposal: Mapping[str, Any], candidate: Mapping[str, Any]) -> bool:
    """A targeted proposal (Q11) names a target the evidence names, each of the action's parameters
    within its bounds, and, for a temporary control, a duration within its longest."""
    targeting, parameters = entry.targeting, proposal.get("parameters")
    longest = targeting.get("max_duration_seconds")
    duration = proposal.get("duration_seconds")
    return (proposal.get("target") in (candidate.get("targets") or []) and type(parameters) is dict
            and set(parameters) == set(targeting["parameters"])
            and all(type(value) is int and targeting["parameters"][name]["minimum"] <= value
                    <= targeting["parameters"][name]["maximum"] for name, value in parameters.items())
            and ((longest is None and duration is None)
                 or (longest is not None and type(duration) is int and 1 <= duration <= longest)))


class Stopped(Exception):
    """An execution that stops, with its reason."""


# FIX-10: what a refusal means, in place of "No write authorized." Each says that nothing was sent.
REFUSED = {
    "denied_precondition": "Nothing was sent: the system, its controls or the evidence changed since it was proposed, "
                           "or the action isn't offered now.",
    "denied_already_in_state": "Nothing was sent: it is already in effect.",
    "denied_audit_unavailable": "Nothing was sent: the audit journal can't be written.",
    "denied_grant": "Nothing was sent: its one-use grant was already used or doesn't match.",
    "denied_grant_expired": "Nothing was sent: its approval expired before it could run.",
    "denied_not_recorded": "Nothing was sent: the operations journal couldn't record it first.",
    "denied_ended": "Nothing was undone: the control had already ended by itself.",
    "denied_foreign_control": "Nothing was undone: the control was changed outside Bounded Response since it applied it.",
    "denied_not_own_control": "Nothing was undone: the control in effect isn't the one Bounded Response applied.",
    "denied_not_in_effect": "Nothing was undone: the control is no longer in effect.",
    "denied_needed_by_later": "Nothing was undone yet: a later control needs it, so that one is undone first.",
    "denied_not_failed": "Nothing was repaired: the service is running.",
}


def refused(reason: str) -> str:
    return REFUSED.get(reason, "Nothing was sent: it wasn't authorized.")


def derived(operation_id: str, suffix: str) -> str:
    """A second write's own operation ID within one journaled operation (a rollback, a probe)."""
    return "OP-" + hashlib.sha256(f"{operation_id}:{suffix}".encode()).hexdigest()[:12].upper()


class ContractExecutor:
    """One executor run over a contract system, under the core's grant authority."""

    def __init__(self, connector: Any, grants: Any, journal: Any = None, before_write: Any = None) -> None:
        self.connector, self.grants = connector, grants
        self.client, self.catalog = connector.client, connector.catalog
        self.journal = journal or RuntimeJournal()
        self.before_write = before_write
        self.operation_id = getattr(before_write, "operation_id", None) or "OP-" + secrets.token_hex(6).upper()
        self.audit_failed = False
        # FIX-2: the events this run's own writes and probes made, which the watch leaves out of its next scan;
        # None when they can't all be named (a probe's list was cut short).
        self.produced: list[str] | None = []

    def own(self, event_ids: Any, complete: bool = True) -> None:
        if self.produced is None:
            return
        if not complete:
            self.produced = None
            return
        self.produced.extend(item for item in event_ids if type(item) is str)

    def spec(self, name: str) -> Mapping[str, Any]:
        """The manifest's action; a container-level control (D80) has none, and no probe: its readback verifies it."""
        forward = self.catalog.REGISTRY[name].reverses or name
        return next((action for action in self.connector.manifest.actions if action["name"] == forward), {})

    def audit(self, record: Mapping[str, Any], phase: str, **details: Any) -> bool:
        payload = json.dumps({"run": record.get("run_id"), "phase": phase, **details}, separators=(",", ":"))
        try:
            if len(payload) > 500:
                raise ValueError("Audit details too long.")
            self.journal.append("audit", {"audit_id": "AUD-" + secrets.token_hex(6).upper(),
                                          "created_at": datetime.now(timezone.utc).isoformat(),
                                          "event_type": "contract_execution", "subject_id": record["proposal_id"],
                                          "details": payload})
            return True
        except (OSError, ValueError):
            self.audit_failed = True
            return False

    # ----- reads -----

    async def snapshot(self, run: str) -> dict[str, Any]:
        """The run's events that the system holds, without a gap, its health and its controls, stable,
        or Stopped."""
        def read() -> dict[str, Any]:
            ready = self.client.read("/ready")
            if ready["run_id"] != run:
                raise Stopped("inconclusive_run_changed")
            page = self.client.held_events(run)
            health, controls = steady(self.client.read("/health")), self.client.read("/controls")
            again = self.client.held_events(run)
            if health["run_id"] != run or controls["run_id"] != run:
                raise Stopped("inconclusive_run_changed")
            # RUN-4: one deployment throughout; a system deployed again on the same run is another system
            if any(answer["deployment_id"] != ready["deployment_id"] for answer in (page, health, controls, again)):
                raise Stopped("inconclusive_run_changed")
            data = {key: page[key] for key in EVENT_KEYS}
            if not history_complete(data, {"health": health}, {}) or not controls_agree(data, controls):
                raise Stopped("inconclusive_evidence_incomplete")  # RUN-4: /controls must agree with the events
            if not extends(page, again):
                raise Stopped("inconclusive_evidence_changed")
            return {"data": data, "health": health, "controls": controls, "deployment": ready["deployment_id"]}
        def with_containers() -> dict[str, Any]:
            found = read()
            # OPT-3 (D80): the opted-in container, read back with the system's own reads
            found["containers"] = self.connector.containers.read() if self.connector.containers is not None else None
            return found
        try:
            return await asyncio.to_thread(with_containers)
        except ContractProblem as problem:
            raise Stopped("inconclusive_run_changed" if problem.kind == "between_runs"
                          else "inconclusive_read_unavailable") from None

    @staticmethod
    def since(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[dict[str, Any]]:
        mark = before["data"]["latest_sequence"]
        return [event for event in after["data"]["events"] if event["sequence"] > mark]

    def in_effect(self, name: str, snapshot: Mapping[str, Any], target: str | None = None) -> bool | None:
        """Whether a control holds: on its exact target, or for a targeted action (Q11) on `target`; a
        container-level control (D80) by the container's readback."""
        if self.catalog.REGISTRY[name].container is not None:
            return containers.in_effect(name, snapshot.get("containers"))
        entry = snapshot["controls"]["controls"].get(name)
        if entry is None:
            return None
        if self.catalog.REGISTRY[name].targeted:
            return any(item["target"] == target and item["in_effect"] for item in entry.get("targets") or [])
        return entry["in_effect"]

    def body(self, action: str, operation: str, record: Mapping[str, Any]) -> dict[str, Any]:
        """The control request: its exact target, or for a targeted action the record's target, with
        its parameters and, applying a temporary control, its duration (contract 1.1.0)."""
        entry = self.catalog.REGISTRY[action]
        if not entry.targeted:
            body = {"operation_id": operation, "target": entry.target, "run_id": record["run_id"]}
            if entry.reverses is None and entry.duration is not None:  # OPT-2: an exact control the system lifts
                body["duration_seconds"] = entry.duration
            return body
        body = {"operation_id": operation, "target": record["target"], "run_id": record["run_id"]}
        if entry.reverses is None:
            body["parameters"] = dict(record.get("parameters") or {})
            if entry.temporary:
                body["duration_seconds"] = record["duration_seconds"]
        return body

    @staticmethod
    def healthy(snapshot: Mapping[str, Any]) -> bool:
        return snapshot["health"]["healthy"] is True

    def holding(self, name: str, snapshot: Mapping[str, Any]) -> list[str]:
        """FIX-12: the other controls in effect that the same probe would find refusing, as `action` or `action on
        target`. While one holds, that probe can't show `name` lifted: the path stays closed by the other."""
        verify = self.spec(name).get("verify") or {}
        probe = verify.get("probe")
        if probe is None:
            return []
        held = []
        for action in self.connector.manifest.actions:
            other, check = action["name"], action.get("verify") or {}
            if other == name or check.get("probe") != probe or check.get("applied") != "denied":
                continue
            entry = snapshot["controls"]["controls"].get(other) or {}
            known = self.catalog.REGISTRY.get(other)
            if known is not None and known.targeted:
                held += [f"{other} on {item['target']}" for item in entry.get("targets") or [] if item.get("in_effect")]
            elif entry.get("in_effect") is True:
                held.append(other)
        return held

    async def lifted(self, record: Mapping[str, Any], name: str, after: Mapping[str, Any], operation: str
                     ) -> tuple[Mapping[str, Any], list[str]]:
        """The undo's verification: its own control event and the readback, which `send` checked, then the
        manifest's probe expecting the path open, unless another control in effect still closes it (FIX-12); then
        the undo's own effect is its verification, the mission is read on `/health`, and the result says which."""
        verify = self.spec(name).get("verify") or {}
        held = self.holding(name, after)
        if held:
            self.audit(record, "probe_skipped", probe=verify.get("probe"), held_by=held[:4])
            return after, held
        return await self.probe(record, verify.get("probe"), verify.get("lifted"), after, operation), held

    # ----- writes -----

    async def send(self, record: Mapping[str, Any], action: str, before: Mapping[str, Any], operation: str
                   ) -> tuple[dict[str, Any], str]:
        """Apply one control once, under the journal's dispatch record; a lost answer is looked up."""
        fresh = await self.snapshot(record["run_id"])
        if fresh.get("deployment") != before.get("deployment"):  # RUN-4: deployed again since the first read
            raise Stopped("inconclusive_run_changed")
        if not unchanged(before, fresh):
            raise Stopped("inconclusive_evidence_changed")
        before = fresh
        if self.before_write is not None and self.before_write(action, before["data"]["latest_sequence"]) is not True:
            raise Stopped("denied_not_recorded")
        entry = self.catalog.REGISTRY[action]
        if entry.container is not None:
            return await self.send_container(record, entry, before, operation)
        body = self.body(action, operation, record)
        try:
            answer = await asyncio.to_thread(self.client.send, "controls", action, body)
        except ContractProblem as problem:
            if problem.kind == "between_runs":
                raise Stopped("inconclusive_run_changed") from None
            try:  # the answer was lost: ask, never resend
                found = await asyncio.to_thread(self.client.read, f"/operations/{operation}")
            except ContractProblem:
                raise Stopped("inconclusive_lost_response") from None
            if found["state"] != "applied":
                raise Stopped("apply_failed") from None
            answer = None
        self.audit(record, action, operation=operation, status=answer["status"] if answer else "looked_up")
        if answer is not None and answer["status"] != "applied":
            raise Stopped("apply_refused" if answer["status"] == "refused" else "apply_failed")
        after = await self.snapshot(record["run_id"])
        changes = [event for event in self.since(before, after) if event["event_type"] == "control_changed"]
        own = [event for event in changes if event["detail"].get("operation_id") == operation]
        if len(own) != len(changes):
            raise Stopped("foreign_control")
        if len(own) != 1 or (answer is not None and answer["control_event_id"] != own[0]["event_id"]):
            raise Stopped("apply_failed")
        self.own([own[0]["event_id"]])
        forward = entry.reverses or action
        if entry.repair:
            done = after["health"]["services"].get(entry.target, {}).get("available") is True
        else:
            done = self.in_effect(forward, after, record.get("target")) is (entry.reverses is None)
        if not done:
            raise Stopped("apply_failed")
        return after, own[0]["event_id"]

    async def send_container(self, record: Mapping[str, Any], entry: Any, before: Mapping[str, Any], operation: str
                             ) -> tuple[dict[str, Any], str]:
        """OPT-3 (D80): one container-level control, once, through the local docker CLI's fixed commands, verified by
        the container's readback; the system's own events must show no control change meanwhile. Its record is named
        for the system's latest event (`ctr-<sequence>`): no event of the system's is its own."""
        if self.connector.containers is None or not entry.executable:
            raise Stopped("denied_precondition")
        try:
            await asyncio.to_thread(self.connector.containers.apply, entry.name)
        except containers.ContainerProblem:
            self.audit(record, entry.name, operation=operation, status="failed")
            raise Stopped("apply_failed") from None
        self.audit(record, entry.name, operation=operation, status="applied")
        after = await self.snapshot(record["run_id"])
        if any(event["event_type"] == "control_changed" for event in self.since(before, after)):
            raise Stopped("foreign_control")
        if entry.repair:
            done = after.get("containers") is not None and after["containers"]["running"] is True
        else:
            done = self.in_effect(entry.reverses or entry.name, after) is (entry.reverses is None)
        if not done:
            raise Stopped("apply_failed")
        return after, f"ctr-{after['data']['latest_sequence']:06d}"

    async def probe(self, record: Mapping[str, Any], name: str | None, expect: str | None, before: Mapping[str, Any],
                    operation: str) -> Mapping[str, Any]:
        """The manifest's probe, once, expecting its outcome; it may change no control."""
        if name is None or expect is None:
            return before
        fresh = await self.snapshot(record["run_id"])
        if not unchanged(before, fresh):
            raise Stopped("inconclusive_evidence_changed")
        before = fresh
        try:
            answer = await asyncio.to_thread(self.client.send, "probes", name,
                                             {"operation_id": operation, "run_id": record["run_id"]})
        except ContractProblem:
            raise Stopped("inconclusive_probe_unavailable") from None
        after = await self.snapshot(record["run_id"])
        if any(event["event_type"] == "control_changed" for event in self.since(before, after)):
            raise Stopped("foreign_control")
        produced = answer.get("event_ids")
        # The kit lists at most 8: a full list may have been cut short, so then nothing is named as its own.
        self.own(produced or [], complete=type(produced) is list and len(produced) < 8)
        self.audit(record, "probe_checked", probe=name, outcome=answer["outcome"], expected=expect)
        if answer["outcome"] != expect:
            raise Stopped("verification_failed")
        return after

    # ----- a forward control -----

    async def execute(self, grant_id: str, proposal: dict, report: dict, evidence: Any) -> dict[str, Any]:
        entry: Any = None
        initial = control_event = None
        attempted = False
        took = met = rollback = None
        reason = "denied_precondition"
        try:
            entry = self.catalog.forward(proposal.get("action"))
            if (entry is None or entry.control is None or not entry.executable or not self.connector.manifest.pinned
                    or not self.catalog.target_ok(entry.name, proposal.get("target"))
                    or not RUN.fullmatch(str(proposal.get("run_id")))):
                raise Stopped("denied_precondition")
            initial = await self.snapshot(proposal["run_id"])
            if self.in_effect(entry.name, initial, proposal.get("target")):
                raise Stopped("denied_already_in_state")
            # The capture's events are unchanged as far as the system still holds them (new ones may
            # follow: Q12), and its health and controls are unchanged.
            if (not self.healthy(initial) or not extends(evidence.data, initial["data"])
                    or not same_health(initial["health"], evidence.health)
                    or focused(initial["controls"], self.connector.focus(proposal))
                    != focused(evidence.controls, self.connector.focus(proposal))):
                raise Stopped("denied_precondition")
            if not self.audit(proposal, "execution_started", action=entry.name):
                raise Stopped("denied_audit_unavailable")
            expires_at = self.grants.expiry(grant_id)
            if not await self.grants.consume(grant_id, proposal, report, evidence):
                raise Stopped("denied_grant")
            if expires_at is None or datetime.now(timezone.utc) >= timestamp(expires_at):
                raise Stopped("denied_grant_expired")
            attempted = True
            applied, control_event = await self.send(proposal, entry.name, initial, self.operation_id)
            verify = self.spec(entry.name).get("verify") or {}
            probed = await self.probe(proposal, verify.get("probe"), verify.get("applied"), applied,
                                      derived(self.operation_id, "probe"))
            took, met = True, self.healthy(probed)
            reason = "verified" if met else "mission_failed"
        except Stopped as stop:
            reason = str(stop)
            if reason == "verification_failed":
                took, reason = False, "containment_failed"
        except Exception:  # noqa: BLE001 - never relay a transport's or the evidence's text
            reason = "inconclusive_execution_error"
        if not attempted and not reason.startswith("denied"):
            reason = "denied_precondition"
        if attempted and reason not in {"verified", "inconclusive_run_changed", "foreign_control"} \
                and not reason.startswith("denied"):
            rollback = await self.recover(proposal, entry)
        status = ("denied" if reason.startswith("denied") else "verified" if reason == "verified"
                  else "rolled_back" if rollback in {"restored", "path_restored_mission_not_restored"} else "failed")
        message = (f"Exact {entry.name} verified, and the mission holds." if status == "verified" else
                   "Path restored, mission not restored. Trusted operator recovery required."
                   if rollback == "path_restored_mission_not_restored" else
                   "Path and mission restored." if rollback == "restored" else
                   refused(reason) if status == "denied" else
                   "Outcome unverified. Inspect the system before further action.")
        self.audit(proposal, "outcome", reason=reason, rollback=rollback, status=status, control_took_effect=took,
                   mission_requirements_met=met)
        if self.audit_failed:
            status, message = "failed", message + " Audit persistence failed."
        return {"status": status, "message": message, "reason": reason, "rollback": rollback,
                "action": proposal.get("action"), "target": proposal.get("target"), "control_took_effect": took,
                "mission_requirements_met": met, "mission_restored": None if rollback is None else rollback == "restored",
                "audit_persisted": not self.audit_failed, "run_id": proposal.get("run_id"),
                "proposal_id": proposal.get("proposal_id"),
                "control_event_id": control_event if status == "verified" else None}

    async def recover(self, proposal: Mapping[str, Any], entry: Any) -> str:
        """At most one rollback: the reversal of this run's own control, verified the same way. A change with no undo
        (D74) has none: it is reported as it is, for a person."""
        if not entry.reversal:
            return "no_undo"
        try:
            current = await self.snapshot(proposal["run_id"])
            if not self.in_effect(entry.name, current, proposal.get("target")):
                return "path_not_restored"
            self.audit(proposal, "rollback_started", action=entry.reversal)
            reversed_, _ = await self.send(proposal, entry.reversal, current, derived(self.operation_id, "rollback"))
            probed, _ = await self.lifted(proposal, entry.name, reversed_, derived(self.operation_id, "rollback-probe"))
            return "restored" if self.healthy(probed) else "path_restored_mission_not_restored"
        except Stopped as stop:
            return "rollback_apply_failed" if str(stop) in {"apply_failed", "apply_refused"} else (
                "path_unverified" if str(stop) == "verification_failed" else "rollback_inconclusive")
        except Exception:  # noqa: BLE001
            return "rollback_inconclusive"

    # ----- an operator-approved undo -----

    def reversible(self, rollback: Mapping[str, Any], snapshot: Mapping[str, Any]) -> str | None:
        forward = self.catalog.forward(rollback.get("reverses"))
        reversal = self.catalog.REGISTRY.get(rollback.get("action"))
        if (forward is None or reversal is None or reversal.reverses != forward.name or not forward.executable
                or not reversal.executable or not self.catalog.target_ok(forward.name, rollback.get("target"))
                or reversal.target != forward.target or not self.connector.manifest.pinned):
            return "denied_precondition"
        target = rollback.get("target")
        if forward.container is not None:  # OPT-3 (D80): no system event is its own; its readback decides
            return None if self.in_effect(forward.name, snapshot) else "denied_not_in_effect"
        control_event: Any = rollback.get("control_event_id")
        events = snapshot["data"]["events"]
        own = [event for event in events if event["event_id"] == control_event]
        if not own and self.left_the_log(control_event, events):
            # D45: the control's event left a long run's log. `/controls` still names the event that last
            # changed the control: ours, or the control was changed since.
            if self.changed_event(forward, snapshot, target) != control_event:
                return "denied_foreign_control"
            mark = sequence(control_event)
        elif (len(own) != 1 or own[0]["event_type"] != "control_changed" or own[0]["detail"].get("action") != forward.name
                or own[0]["detail"].get("in_effect") is not True or own[0]["detail"].get("target") != target):
            return "denied_not_own_control"
        else:
            mark = own[0]["sequence"]
        # A later change of the same control, on the same target for a targeted action (Q11).
        later = [event for event in events if event["event_type"] == "control_changed" and event["sequence"] > mark
                 and event["detail"].get("action") in (forward.name, reversal.name)
                 and (not forward.targeted or event["detail"].get("target") == target)]
        if later:
            # FIX-10: the system ended it itself (an expiry, or its own end), which isn't someone else's change.
            ended = all(event["detail"].get("action") == forward.name and event["detail"].get("in_effect") is False
                        and type(event["detail"].get("reason")) is str for event in later)
            return "denied_ended" if ended else "denied_foreign_control"
        if not self.in_effect(forward.name, snapshot, target):
            return "denied_not_in_effect"
        # Z4a: an older control that a later one, or the mission, needs is undone after it.
        state = state_of(snapshot["controls"], snapshot["health"])
        changed = {name: entry.get("changed_event") for name, entry in snapshot["controls"]["controls"].items()}
        if state is not None and not forward.targeted and self.connector.needed_by(forward.name, state, changed):
            return "denied_needed_by_later"
        return None

    @staticmethod
    def left_the_log(event_id: Any, events: list[dict[str, Any]]) -> bool:
        """An event of this run that the system no longer holds: the same prefix as the events it
        holds, and an older sequence."""
        if type(event_id) is not str or not events or not EVENT_ID.fullmatch(event_id):
            return False
        return (event_id.rsplit("-", 1)[0] == events[0]["event_id"].rsplit("-", 1)[0]
                and sequence(event_id) < events[0]["sequence"])

    def changed_event(self, forward: Any, snapshot: Mapping[str, Any], target: str | None) -> str | None:
        """The event that last changed a control, as `/controls` reports it: for a targeted action, on
        the target."""
        entry = snapshot["controls"]["controls"].get(forward.name) or {}
        if forward.targeted:
            entry = next((item for item in entry.get("targets") or [] if item["target"] == target), {})
        return entry.get("changed_event")

    async def check_rollback(self, rollback: dict) -> str | None:
        try:
            return self.reversible(rollback, await self.snapshot(rollback["run_id"]))
        except Stopped as stop:
            return str(stop)
        except Exception:  # noqa: BLE001
            return "denied_precondition"

    async def rollback(self, grant_id: str, rollback: dict) -> dict[str, Any]:
        # A targeted control's undo names the target it was applied to (found by Q21b).
        record = {"proposal_id": rollback.get("rollback_id"), "run_id": rollback.get("run_id"),
                  "target": rollback.get("target")}
        attempted, path, mission = False, None, None
        held: list[str] = []
        reason = "denied_precondition"
        try:
            if not RUN.fullmatch(str(rollback.get("run_id"))):
                raise Stopped("denied_precondition")
            current = await self.snapshot(rollback["run_id"])
            refusal = self.reversible(rollback, current)
            if refusal:
                raise Stopped(refusal)
            if not self.audit(record, "rollback_execution_started", action=rollback["action"]):
                raise Stopped("denied_audit_unavailable")
            expires_at = self.grants.expiry(grant_id)
            if not await self.grants.consume_rollback(grant_id, rollback):
                raise Stopped("denied_grant")
            if expires_at is None or datetime.now(timezone.utc) >= timestamp(expires_at):
                raise Stopped("denied_grant_expired")
            attempted = True
            reversed_, _ = await self.send(record, rollback["action"], current, self.operation_id)
            path = True
            probed, held = await self.lifted(record, rollback["reverses"], reversed_, derived(self.operation_id, "probe"))
            mission = self.healthy(probed)
            reason = "restored" if mission else "path_restored_mission_not_restored"
        except Stopped as stop:
            reason = "path_unverified" if str(stop) == "verification_failed" else str(stop)
        except Exception:  # noqa: BLE001
            reason = "inconclusive_execution_error"
        if not attempted and not reason.startswith("denied"):
            reason = "denied_precondition"
        status = ("denied" if reason.startswith("denied") else reason
                  if reason in {"restored", "path_restored_mission_not_restored"} else "failed")
        message = (f"Its control lifted, and the mission holds; the path stays closed by {', '.join(held)}."
                   if status == "restored" and held else
                   "Path and mission restored." if status == "restored" else
                   "Path restored, mission not restored. Trusted operator recovery required."
                   if status == "path_restored_mission_not_restored" else
                   refused(reason) if status == "denied" else
                   "Rollback outcome unverified. Inspect the system before further action.")
        self.audit(record, "rollback_outcome", reason=reason, status=status, path_restored=path,
                   mission_requirements_met=mission)
        if self.audit_failed:
            status, message = "failed", message + " Audit persistence failed."
        return {"status": status, "message": message, "reason": reason, "action": rollback.get("action"),
                "target": rollback.get("target"), "reverses": rollback.get("reverses"), "path_restored": path,
                "mission_requirements_met": mission, "held_by": held, "audit_persisted": not self.audit_failed}

    # ----- an operator-approved repair -----

    def repairable(self, repair: Mapping[str, Any], snapshot: Mapping[str, Any]) -> str | None:
        entry = self.catalog.repair(repair.get("action"))
        if (entry is None or not entry.executable or repair.get("target") != entry.target
                or not self.connector.manifest.pinned):
            return "denied_precondition"
        if entry.container is not None:  # OPT-3 (D80): the container's restart, only while the system isn't healthy
            return None if snapshot["health"]["healthy"] is not True else "denied_not_failed"
        service = snapshot["health"]["services"].get(entry.target)
        if service is None or service["available"]:
            return "denied_not_failed"
        return None

    async def check_repair(self, repair: dict) -> str | None:
        try:
            return self.repairable(repair, await self.snapshot(repair["run_id"]))
        except Stopped as stop:
            return str(stop)
        except Exception:  # noqa: BLE001
            return "denied_precondition"

    async def repair(self, grant_id: str, repair: dict) -> dict[str, Any]:
        record = {"proposal_id": repair.get("rollback_id"), "run_id": repair.get("run_id")}
        attempted, service, mission = False, None, None
        reason = "denied_precondition"
        try:
            if not RUN.fullmatch(str(repair.get("run_id"))):
                raise Stopped("denied_precondition")
            current = await self.snapshot(repair["run_id"])
            refusal = self.repairable(repair, current)
            if refusal:
                raise Stopped(refusal)
            if not self.audit(record, "repair_execution_started", action=repair["action"]):
                raise Stopped("denied_audit_unavailable")
            expires_at = self.grants.expiry(grant_id)
            if not await self.grants.consume_repair(grant_id, repair):
                raise Stopped("denied_grant")
            if expires_at is None or datetime.now(timezone.utc) >= timestamp(expires_at):
                raise Stopped("denied_grant_expired")
            attempted = True
            applied, _ = await self.send(record, repair["action"], current, self.operation_id)
            service = True
            verify = self.spec(repair["action"]).get("verify") or {}
            probed = await self.probe(record, verify.get("probe"), verify.get("applied"), applied,
                                      derived(self.operation_id, "probe"))
            mission = self.healthy(probed)
            reason = "restored" if mission else "service_restored_mission_not_restored"
        except Stopped as stop:
            reason = "service_unverified" if str(stop) == "verification_failed" else str(stop)
        except Exception:  # noqa: BLE001
            reason = "inconclusive_execution_error"
        if not attempted and not reason.startswith("denied"):
            reason = "denied_precondition"
        status = ("denied" if reason.startswith("denied") else reason
                  if reason in {"restored", "service_restored_mission_not_restored"} else "failed")
        message = ("Service and mission restored." if status == "restored" else
                   "Service restored, mission not restored. Trusted operator recovery required."
                   if status == "service_restored_mission_not_restored" else
                   refused(reason) if status == "denied" else
                   "Repair outcome unverified. Inspect the system before further action.")
        self.audit(record, "repair_outcome", reason=reason, status=status, service_restored=service,
                   mission_requirements_met=mission)
        if self.audit_failed:
            status, message = "failed", message + " Audit persistence failed."
        return {"status": status, "message": message, "reason": reason, "action": repair.get("action"),
                "target": repair.get("target"), "path_restored": service, "mission_requirements_met": mission,
                "audit_persisted": not self.audit_failed}


class ContractGrantChecks:
    """The connector's half of a grant: whether a proposal, an undo or a repair still holds."""

    def __init__(self, connector: Any) -> None:
        self.connector = connector
        self.catalog = connector.catalog

    def _policy(self, references: Any) -> dict[str, Any] | None:
        return self.connector.pinned_policy(references)

    def policy_record(self, evidence: Any) -> dict | None:
        return self._policy(evidence.references)

    async def current(self, proposal: dict, report: dict, evidence: Any) -> bool:
        connector = self.connector
        try:
            now = datetime.now(timezone.utc)
            policy = self._policy(evidence.references)
            catalog = evidence.references.catalog()
            baseline = evidence.references.lookup("baselines", connector.baseline_id)
            if (policy is None or proposal.get("mode") != "contract" or report.get("mode") != "contract"
                    or evidence.mode != "contract" or evidence.manifest.digest != connector.manifest.digest
                    or proposal.get("approval_required") is not True or proposal.get("proposal_only") is not True
                    or baseline.get("status") != "ok"
                    or not self.catalog.grantable(proposal.get("action"), proposal.get("target"), policy)
                    or proposal["policy_sha256"] != catalog["sha256"] or report["reference_sha256"] != catalog["sha256"]
                    or proposal["policy_version"] != catalog["version"] or now >= timestamp(proposal["expires_at"])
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
                    or not history_complete(evidence.data, {"health": evidence.health}, {})
                    or not controls_agree(evidence.data, evidence.controls)):
                return False
            events = [item for item in evidence.data["events"]
                      if timestamp(proposal["window_start"]) <= timestamp(item["timestamp"]) <= evidence.end]
            checked = connector.comparison(events, baseline["record"], {
                "latest_sequence": evidence.data["latest_sequence"], "run_id": evidence.run_id,
                "health": evidence.health, "controls": evidence.controls, "history": evidence.history(),
                "mission_dependencies": dependencies(evidence.references), "anomalies": evidence.anomalies,
                "carried": evidence.carried})
            candidate = next(item for item in checked["candidates"] if item["action"] == proposal["action"])
            entry = self.catalog.forward(proposal["action"])
            if entry.targeted and not targeted_ok(entry, proposal, candidate):
                return False
            if (proposal["observed_comparison"] != checked or checked["history"] == INCOMPLETE
                    or not checked["mission"]["mission_supported"] or not candidate["preconditions_hold"]
                    or (proposal["action"] in connector.profile.needs_suspicious_transfer
                        and not set(candidate["supporting_event_ids"]) & set(proposal["event_ids"]))):
                return False
            return (await evidence.is_current(connector.focus(proposal))
                    and datetime.now(timezone.utc) < timestamp(proposal["expires_at"]))
        except (KeyError, TypeError, ValueError, OSError, AttributeError, StopIteration):
            return False

    def _restore_current(self, item: dict, references: Any, kind: str) -> bool:
        try:
            policy = self._policy(references)
            if kind == "rollback":
                forward = self.catalog.forward(item.get("reverses"))
                entry = self.catalog.REGISTRY.get(item.get("action"))
                shaped = (forward is not None and entry is not None and entry.reverses == forward.name
                          and forward.executable and type(item.get("control_event_id")) is str
                          and entry.target == forward.target and self.catalog.target_ok(forward.name, item.get("target")))
            else:
                entry = self.catalog.repair(item.get("action"))
                shaped = entry is not None and item.get("target") == entry.target and str(
                    item.get("rollback_id")).startswith("RPR-")
            return (policy is not None and item.get("mode") == "contract" and item.get("kind") == kind and shaped
                    and entry.executable and type(item.get("rollback_id")) is str
                    and self.catalog.policy_covers(policy) and entry.name in policy["allowed_actions"]
                    and entry.name in policy["approval_required_for"]
                    and entry.name in policy.get("consented_actions", [entry.name])  # REAL-1b (D78)
                    and datetime.now(timezone.utc) < timestamp(item["expires_at"]))
        except (KeyError, TypeError, ValueError, OSError, AttributeError):
            return False

    def rollback_current(self, rollback: dict, references: Any) -> bool:
        return self._restore_current(rollback, references, "rollback")

    def repair_current(self, repair: dict, references: Any) -> bool:
        return self._restore_current(repair, references, "repair")
