"""Synthetic control effects behind a small trusted adapter interface.

The authority controller owns state, locking, preconditions, revision tracking and
observations. Adapters cannot grant approval. A partial write followed by an error
must remain visible in state so owned changes can be audited and recovered.
There is deliberately no network implementation or runtime adapter selector.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping, Protocol

from bounded_response.simulation import SimulationState


class ControlBackend(Protocol):
    """Apply one checked step or restore one checked before-state, in place.

    Calls are serialized by ResponseControls. Raise on failure; returning does
    not establish success. Independent observation and exact scope checks follow.
    Implementations in this demo may modify only the supplied synthetic state.
    """

    def apply(self, state: SimulationState, scope: Mapping[str, Any], tool: str) -> None: ...

    def restore(self, state: SimulationState, before: SimulationState) -> None: ...


class SyntheticControlBackend:
    """In-memory effects, independently implemented from planning predictions."""

    def apply(self, state: SimulationState, scope: Mapping[str, Any], tool: str) -> None:
        if tool == "block_network_flow":
            for flow_id in scope["flow_ids"]:
                state["flows"][flow_id] = False
        elif tool == "disable_account":
            state["accounts"][scope["account_id"]] = False
            for session_id in scope["session_ids"]:
                state["sessions"][session_id] = False
        elif tool == "isolate_endpoint":
            state["endpoint_isolated"] = True
            for flow_id in state["flows"]:
                state["flows"][flow_id] = False
        elif tool == "transition_to_backup":
            state["active_provider"] = scope["backup_provider_id"]
        else:
            raise ValueError("Unsupported synthetic control step")

    def restore(self, state: SimulationState, before: SimulationState) -> None:
        state.clear()
        state.update(deepcopy(before))
