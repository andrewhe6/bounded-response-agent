"""Deterministic, bounded MCP response dispatch. No model calls or real controls."""
from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime
import json
import math
from typing import Any, Awaitable, Callable, Mapping

from mcp import Client
from bounded_response.mcp_transport import tool_result_data as _tool_result_data
from bounded_response.response import SAMPLE_COUNT, SAMPLE_INTERVAL
from bounded_response.simulation import STEPS, apply_step
from bounded_response.trace import sanitize_trace_value

TOOL_TIMEOUT_SECONDS = 30
MAX_RESPONSE_CALLS = 16
ACTORS = {"block_network_flow": "Containment executor", "disable_account": "Identity executor",
    "isolate_endpoint": "Endpoint executor", "transition_to_backup": "Backup executor",
    "verify_system_state": "State verifier", "rollback_action": "Rollback handler",
    "request_operator_approval": "Operator approval", "get_response_audit": "Audit reader"}


def controls_match(value: Any, expected: Mapping[str, Any]) -> bool:
    """Compare a control snapshot without accepting integers as boolean effects."""
    return (isinstance(value, Mapping) and set(value) == set(expected) and value == expected
        and type(value.get("endpoint_isolated")) is bool and isinstance(value.get("active_provider"), str)
        and all(isinstance(value.get(key), Mapping) and all(type(item) is bool for item in value[key].values())
            for key in ("flows", "accounts", "sessions", "provider_health")))


def state_matches(state: Any, expected: Mapping[str, Any]) -> bool:
    return (isinstance(state, Mapping) and state.get("status") == "ready" and state.get("simulation_only") is True
        and state.get("active_flow_ids") == sorted(key for key, value in expected["flows"].items() if value)
        and state.get("blocked_flow_ids") == sorted(key for key, value in expected["flows"].items() if not value)
        and all(state.get(key) == expected[key] for key in ("accounts", "sessions", "endpoint_isolated", "active_provider", "provider_health"))
        and all(isinstance(state.get(key), Mapping) and all(type(value) is bool for value in state[key].values())
            for key in ("accounts", "sessions", "provider_health"))
        and all(type(state.get(key)) is bool for key in ("endpoint_isolated", "cooling_monitoring_available", "threat_contained"))
        and state.get("telemetry_fresh") is True and aware_time(state.get("telemetry_observed_at"))
        and aware_time(state.get("observed_at")))


def aware_time(value: Any) -> bool:
    if not isinstance(value, str) or len(value) > 64:
        return False
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is not None
    except ValueError:
        return False


async def execute_approved_response(target: Any, approval: Mapping[str, Any], *,
        progress: Callable[[dict[str, Any]], None] | None = None,
        sleep: Callable[[float], Awaitable] = asyncio.sleep) -> dict[str, Any]:
    """Execute only the bound sequence, observe three spaced samples, recover once."""
    manual = approval.get("purpose") == "undo"
    action_id = approval["original_action_id"] if manual else approval["approval_id"]
    calls: list[dict[str, Any]] = []
    reconciliation_attempted = False
    expected = approval["before_state"]
    expected_revision = approval["state_revision"]
    verified_steps: list[dict[str, Any]] = []

    def notify(event: str, **details: Any) -> None:
        nonlocal progress
        if progress:
            try:
                progress(sanitize_trace_value({"event": event, **details}))
            except Exception:
                progress = None

    def bound(data: Any) -> bool:
        if not isinstance(data, Mapping):
            return False
        record = data.get("execution")
        state = data.get("state")
        return (data.get("simulation_only") is True and data.get("action_id") == action_id
            and isinstance(record, Mapping) and record.get("action_id") == action_id
            and record.get("asset_id") == approval["asset_id"] and record.get("scenario_id") == approval["scenario_id"]
            and record.get("source_revision") == approval["source_revision"]
            and record.get("scope") == approval["scope"]
            and isinstance(state, Mapping) and state.get("source_revision") == approval["source_revision"]
            and state.get("asset_id") == approval["asset_id"] and state.get("scenario_id") == approval["scenario_id"]
            and type(state.get("revision")) is int
            and (manual or (record.get("action") == approval["action"]
                and controls_match(record.get("before_state"), approval["before_state"]) and record.get("before_flows") == approval["before_flows"]
                and record.get("flow_id") == approval["flow_id"] and record.get("destination_ip") == approval["destination_ip"]
                and type(record.get("state_revision_before")) is int and record["state_revision_before"] == approval["state_revision"])))

    def checkpoint_state(state: Any, final: bool) -> bool:
        return (isinstance(state, Mapping) and state_matches({**state, "status": "ready"}, expected)
            and state.get("source_revision") == approval["source_revision"]
            and state.get("scenario_id") == approval["scenario_id"] and state.get("asset_id") == approval["asset_id"]
            and type(state.get("revision")) is int and state["revision"] == expected_revision
            and state.get("cooling_monitoring_available") is True and (not final or state.get("threat_contained") is True))

    def samples_match(record: Mapping[str, Any], count: int, final: bool) -> bool:
        samples = record.get("samples")
        if not isinstance(samples, list) or len(samples) != count:
            return False
        previous = None
        for index, sample in enumerate(samples):
            if (not isinstance(sample, Mapping) or set(sample) != {
                    "monotonic", "index", "security_contained", "cooling_preserved", "scope_preserved", "state"}
                    or type(sample.get("index")) is not int or sample["index"] != index
                    or type(sample.get("monotonic")) not in {int, float}
                    or not 0 <= sample["monotonic"] <= 2**53 - 1 or not math.isfinite(sample["monotonic"])
                    or previous is not None and sample["monotonic"] - previous < SAMPLE_INTERVAL
                    or sample.get("cooling_preserved") is not True or sample.get("scope_preserved") is not True
                    or type(sample.get("security_contained")) is not bool or final and sample["security_contained"] is not True
                    or not checkpoint_state(sample.get("state"), final)):
                return False
            previous = sample["monotonic"]
        steps = record.get("steps")
        return (isinstance(steps, list) and bool(steps) and isinstance(steps[-1], Mapping)
            and steps[-1].get("samples") == samples)

    def steps_match(record: Mapping[str, Any], index: int, before: Mapping[str, Any]) -> bool:
        steps = record.get("steps")
        return (isinstance(steps, list) and len(steps) == index + 1
            and json.dumps(steps[:-1], sort_keys=True) == json.dumps(verified_steps, sort_keys=True)
            and isinstance(steps[-1], Mapping) and steps[-1].get("tool") == approval["steps"][index]
            and controls_match(steps[-1].get("before_state"), before)
            and type(steps[-1].get("state_revision_after")) is int
            and steps[-1]["state_revision_after"] == expected_revision
            and steps[-1].get("status") == record.get("status"))

    def restoration_steps_match(record: Mapping[str, Any], rollback: Mapping[str, Any]) -> bool:
        steps = record.get("steps")
        action = record.get("action")
        ordered = STEPS.get(action, ()) if isinstance(action, str) else ()
        return (isinstance(steps, list) and 0 < len(steps) <= len(ordered)
            and all(isinstance(step, Mapping) and step.get("tool") == ordered[index] for index, step in enumerate(steps))
            and rollback.get("steps_restored") == list(reversed(ordered[:len(steps)])))

    def outcome(status: str, data: Mapping[str, Any], reason: str | None = None) -> dict[str, Any]:
        return {"status": status, "simulation_only": True, "action_id": action_id,
            "verification_passed": status == "verified", "restoration_verified": status in {"undone", "rolled_back"},
            "human_review_required": status not in {"verified", "undone"}, "state": data.get("state"),
            "limitations": [reason] if reason else [], "tool_calls": calls,
            "reconciliation_attempted": reconciliation_attempted}

    async with Client(target, raise_exceptions=False) as client:
        async def call(name: str, extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
            if len(calls) >= MAX_RESPONSE_CALLS:
                return {"status": "tool_error", "limitations": ["Response call budget exhausted."]}
            arguments = ({"action_id": action_id} if name in {"verify_system_state", "rollback_action"}
                         else {"approval_id": approval["approval_id"]})
            if extra:
                arguments.update(extra)
            notify("tool_started", name=name, arguments=arguments, actor=ACTORS[name])
            unavailable = False
            try:
                reply = await asyncio.wait_for(client.call_tool(name, arguments), TOOL_TIMEOUT_SECONDS)
                data = _tool_result_data(reply)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                unavailable = True
                data = {"status": "tool_error", "simulation_only": True,
                        "limitations": [f"Response unavailable ({type(error).__name__}); outcome not assumed."]}
            calls.append({"name": name, "arguments": arguments, "result": data,
                "selected_by": "approved_workflow", "actor": ACTORS[name], "reply_unavailable": unavailable})
            notify("tool_finished", name=name, arguments=arguments, result=data, actor=ACTORS[name])
            return data

        async def restore(reason: str | None = None) -> dict[str, Any]:
            data = await call("rollback_action", {"approval_id": approval["approval_id"]} if manual else None)
            record = data.get("execution") if isinstance(data.get("execution"), Mapping) else {}
            rollback = record.get("rollback") if isinstance(record.get("rollback"), Mapping) else {}
            target_state = approval["restore_state"] if manual else approval["before_state"]
            good = (bound(data) and data.get("status") in {"undone" if manual else "rolled_back", "already_rolled_back"}
                and rollback.get("restoration_verified") is True and state_matches(data.get("state"), target_state)
                and data["state"].get("cooling_monitoring_available") is True
                and type(rollback.get("state_revision_after")) is int
                and data["state"]["revision"] == rollback["state_revision_after"]
                and controls_match(record.get("before_state"), target_state)
                and rollback.get("approval_id") == (approval["approval_id"] if manual else None)
                and rollback.get("manual") is manual
                and restoration_steps_match(record, rollback))
            return outcome("undone" if manual and good else "rolled_back" if good else "recovery_failed", data, reason)

        try:
            if manual:
                return await restore()
            if tuple(approval.get("steps", ())) != STEPS.get(approval.get("action")):
                return outcome("denied", {}, "The approval does not contain a supported fixed sequence.")
            for index, tool in enumerate(approval["steps"]):
                before = expected
                after = apply_step(expected, approval["scope"], tool)
                expected_revision += int(after != expected)
                expected = after
                data = await call(tool)
                if data.get("status") == "denied" and index == 0:
                    return outcome("denied", data, "Execution preconditions were rejected.")
                if data.get("status") != "applied" or not bound(data):
                    return await restore("Execution did not return a valid applied result; containment is not assumed.")
                final = index == len(approval["steps"]) - 1
                wanted = "verified" if final else "checkpoint_verified"
                observed_count = 0
                for _ in range(SAMPLE_COUNT):
                    if observed_count:
                        await sleep(SAMPLE_INTERVAL)
                    data = await call("verify_system_state")
                    if calls[-1]["reply_unavailable"] and not reconciliation_attempted:
                        reconciliation_attempted = True
                        notify("response_reconciling", actor=ACTORS["verify_system_state"])
                        data = await call("verify_system_state")
                    record = data.get("execution") if isinstance(data.get("execution"), Mapping) else {}
                    verification = record.get("verification") if isinstance(record.get("verification"), Mapping) else {}
                    state = data.get("state") if isinstance(data.get("state"), Mapping) else {}
                    count = verification.get("sample_count")
                    complete = type(count) is int and count == SAMPLE_COUNT
                    good = (bound(data) and type(count) is int and observed_count < count <= SAMPLE_COUNT
                        and data.get("status") == (wanted if complete else "monitoring")
                        and verification.get("status") == ("passed" if complete else "monitoring")
                        and verification.get("final_checkpoint") is final
                        and verification.get("cooling_preserved") is True and verification.get("scope_preserved") is True
                        and (not final or verification.get("security_contained") is True)
                        and state_matches(state, expected) and state.get("cooling_monitoring_available") is True
                        and state.get("revision") == expected_revision
                        and type(record.get("state_revision_after")) is int and record["state_revision_after"] == expected_revision
                        and controls_match(record.get("expected_state"), expected)
                        and checkpoint_state(verification.get("state"), final) and samples_match(record, count, final)
                        and steps_match(record, index, before))
                    if not good:
                        return await restore("Security, cooling, scope, or checkpoint evidence failed validation.")
                    observed_count = count
                    if complete:
                        break
                if data.get("status") != wanted or verification.get("status") != "passed":
                    return await restore("The required observation window did not complete.")
                verified_steps.append(deepcopy(record["steps"][-1]))
            return outcome("verified", data,
                "Initial verification reply was unavailable; one bound read-only recheck verified the result." if reconciliation_attempted else None)
        except asyncio.CancelledError:
            if not manual:
                try:
                    await asyncio.shield(call("rollback_action"))
                except Exception:
                    pass
            raise
