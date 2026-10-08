"""Deterministic MCP dispatch after human approval; no LLM or real controls."""

from __future__ import annotations

import asyncio
from typing import Any, Callable, Mapping

from mcp import Client

from bounded_response.agent import _tool_result_data
from bounded_response.trace import sanitize_trace_value


TOOL_TIMEOUT_SECONDS = 30
ACTORS = {"block_network_flow": "Containment executor", "verify_system_state": "State verifier",
          "rollback_action": "Rollback handler"}


async def execute_approved_response(target: Any, approval: Mapping[str, Any], *,
                                    progress: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    """Execute one bound block, verify actual simulated state, recover on failure.

    The server independently enforces the operator decision and every mutation's
    preconditions. This controller has a fixed three-tool dispatch table, never
    accepts model instructions, and makes zero model/API requests.
    """
    action_id = approval["approval_id"]
    calls: list[dict[str, Any]] = []
    reconciliation_attempted = False

    def notify(event: str, **details: Any) -> None:
        nonlocal progress
        if progress is not None:
            try:
                progress(sanitize_trace_value({"event": event, **details}))
            except Exception:
                progress = None

    def checked(data: Mapping[str, Any]) -> bool:
        record = data.get("execution")
        return (data.get("simulation_only") is True and data.get("action_id") == action_id
            and isinstance(record, Mapping) and record.get("action_id") == action_id
            and record.get("action") == approval["action"] and record.get("asset_id") == approval["asset_id"]
            and record.get("flow_id") == approval["flow_id"] and record.get("destination_ip") == approval["destination_ip"]
            and record.get("source_revision") == approval["source_revision"]
            and isinstance(record.get("before_flows"), Mapping)
            and all(type(value) is bool for value in record["before_flows"].values())
            and record["before_flows"] == approval["before_flows"]
            and type(record.get("state_revision_before")) is int and record["state_revision_before"] == approval["state_revision"])

    async with Client(target, raise_exceptions=False) as client:
        async def call(name: str) -> dict[str, Any]:
            arguments = {"approval_id" if name == "block_network_flow" else "action_id": action_id}
            notify("tool_started", name=name, arguments=arguments, actor=ACTORS[name])
            reply_unavailable = False
            try:
                reply = await asyncio.wait_for(client.call_tool(name, arguments), TOOL_TIMEOUT_SECONDS)
                data = _tool_result_data(reply)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                reply_unavailable = True
                data = {"status": "tool_error", "simulation_only": True,
                        "limitations": [f"Response tool unavailable ({type(error).__name__}); outcome not assumed."]}
            calls.append({"name": name, "arguments": arguments, "result": data,
                          "selected_by": "approved_workflow", "actor": ACTORS[name],
                          "reply_unavailable": reply_unavailable})
            notify("tool_finished", name=name, arguments=arguments, result=data, actor=ACTORS[name])
            return data

        async def recover(reason: str) -> dict[str, Any]:
            rollback = await call("rollback_action")
            record = rollback.get("execution")
            state = rollback.get("state")
            restored = (checked(rollback) and rollback["status"] in {"rolled_back", "already_rolled_back"}
                        and isinstance(record.get("rollback"), Mapping)
                        and record["rollback"].get("restoration_verified") is True
                        and isinstance(state, Mapping) and state.get("status") == "ready"
                        and state.get("simulation_only") is True
                        and state.get("source_revision") == approval["source_revision"]
                        and state.get("asset_id") == approval["asset_id"]
                        and state.get("cooling_monitoring_available") is True
                        and type(state.get("revision")) is int
                        and type(record["rollback"].get("state_revision_after")) is int
                        and state["revision"] == record["rollback"]["state_revision_after"]
                        and isinstance(record.get("before_flows"), Mapping)
                        and state.get("active_flow_ids") == sorted(key for key, active in record["before_flows"].items() if active)
                        and state.get("blocked_flow_ids") == sorted(key for key, active in record["before_flows"].items() if not active))
            return {"status": "rolled_back" if restored else "recovery_failed", "simulation_only": True,
                    "action_id": action_id, "verification_passed": False, "restoration_verified": restored,
                    "human_review_required": True, "limitations": [reason], "tool_calls": calls,
                    "state": rollback.get("state"), "reconciliation_attempted": reconciliation_attempted}

        try:
            applied = await call("block_network_flow")
            if applied.get("status") == "denied":
                return {"status": "denied", "simulation_only": True, "action_id": action_id,
                        "verification_passed": False, "restoration_verified": False, "human_review_required": True,
                        "limitations": applied.get("limitations", []), "tool_calls": calls, "state": applied.get("state")}
            if applied.get("status") != "applied" or not checked(applied):
                return await recover("Execution did not return a valid applied result; containment is not assumed.")
            verified = await call("verify_system_state")
            if calls[-1]["reply_unavailable"]:
                # The server may already have verified the action before its reply
                # was lost. Reobserve that exact action once; never replay a mutation.
                reconciliation_attempted = True
                notify("response_reconciling", actor=ACTORS["verify_system_state"])
                verified = await call("verify_system_state")
            record = verified.get("execution")
            verification = record.get("verification") if isinstance(record, Mapping) else None
            state = verified.get("state")
            expected_flows = {**approval["before_flows"], approval["flow_id"]: False}
            if (checked(verified) and verified.get("status") == "verified"
                    and isinstance(verification, Mapping) and isinstance(state, Mapping)
                    and verification.get("status") == "passed"
                    and all(verification.get(key) is True for key in ("security_contained", "cooling_preserved", "scope_preserved"))
                    and state.get("status") == "ready" and state.get("simulation_only") is True
                    and state.get("cooling_monitoring_available") is True and state.get("threat_contained") is True
                    and state.get("source_revision") == approval["source_revision"]
                    and state.get("asset_id") == approval["asset_id"]
                    and type(record.get("state_revision_after")) is int
                    and type(state.get("revision")) is int and state["revision"] == record.get("state_revision_after")
                    and state["revision"] == approval["state_revision"] + 1
                    and state.get("active_flow_ids") == sorted(key for key, active in expected_flows.items() if active)
                    and state.get("blocked_flow_ids") == sorted(key for key, active in expected_flows.items() if not active)):
                return {"status": "verified", "simulation_only": True, "action_id": action_id,
                        "verification_passed": True, "restoration_verified": False, "human_review_required": False,
                        "limitations": ["Initial verification reply was unavailable; one action-bound read-only recheck verified the result."]
                            if reconciliation_attempted else [],
                        "tool_calls": calls, "state": state, "reconciliation_attempted": reconciliation_attempted}
            return await recover("Security, cooling availability, scope, or verification evidence failed validation.")
        except asyncio.CancelledError:
            # Known action ID permits recovery even when an applied RPC reply was lost.
            # Reset additionally restores the local baseline after this cleanup ends.
            try:
                await asyncio.shield(call("rollback_action"))
            except Exception:
                pass
            raise
