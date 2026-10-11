"""Pure synthetic identity, endpoint and mission state. No external controls."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any, TypedDict


@dataclass(frozen=True)
class Account:
    account_id: str
    enabled: bool


@dataclass(frozen=True)
class Session:
    session_id: str
    account_id: str
    active: bool


@dataclass(frozen=True)
class Provider:
    provider_id: str
    endpoint_id: str
    ready: bool
    healthy: bool
    observed_at: datetime
    flow_ids: tuple[str, ...]
    account_ids: tuple[str, ...]
    session_ids: tuple[str, ...]


@dataclass(frozen=True)
class Capabilities:
    allowed_actions: tuple[str, ...]
    accounts: tuple[Account, ...]
    sessions: tuple[Session, ...]
    identity_observed_at: datetime
    providers: tuple[Provider, ...]
    primary_provider_id: str
    backup_provider_id: str | None
    restriction_flow_ids: tuple[str, ...]
    suspected_account_id: str | None
    require_disabled_account: bool
    require_isolation: bool


class SimulationState(TypedDict):
    flows: dict[str, bool]
    accounts: dict[str, bool]
    sessions: dict[str, bool]
    endpoint_isolated: bool
    active_provider: str
    provider_health: dict[str, bool]


STEPS = {
    "continue_monitoring": (),
    "block_external_destination": ("block_network_flow",),
    "restrict_selected_flows": ("block_network_flow",),
    "disable_account": ("disable_account",),
    "isolate_workstation": ("isolate_endpoint",),
    "transition_to_backup_and_isolate": ("transition_to_backup", "isolate_endpoint"),
}
LEGACY_ACTIONS = ("continue_monitoring", "block_external_destination", "isolate_workstation")


def json_record(value: Any) -> Any:
    if hasattr(value, "__dataclass_fields__"):
        value = asdict(value)
    if isinstance(value, dict):
        return {key: json_record(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_record(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat().replace("+00:00", "Z")
    return value


def baseline(scenario: Any) -> SimulationState:
    cap = scenario.capabilities
    legacy = scenario.schema_version == 1
    return {"flows": {flow.flow_id: flow.active for flow in scenario.flows},
        "accounts": {row.account_id: row.enabled for row in cap.accounts} if cap else {},
        "sessions": {row.session_id: row.active for row in cap.sessions} if cap else {},
        "endpoint_isolated": False, "active_provider": cap.primary_provider_id if cap else "legacy-primary" if legacy else "unavailable",
        "provider_health": {row.provider_id: row.healthy for row in cap.providers} if cap else {"legacy-primary": True} if legacy else {"unavailable": False}}


def validate_state(scenario: Any, state: Any) -> SimulationState:
    expected = baseline(scenario)
    if not isinstance(state, dict) or set(state) != set(expected):
        raise ValueError("Simulation state fields are invalid")
    for name in ("flows", "accounts", "sessions", "provider_health"):
        if (not isinstance(state[name], dict) or set(state[name]) != set(expected[name])
                or any(type(value) is not bool for value in state[name].values())):
            raise ValueError("Simulation state is incomplete or invalid")
    if (type(state["endpoint_isolated"]) is not bool or not isinstance(state["active_provider"], str)
            or state["active_provider"] not in expected["provider_health"]):
        raise ValueError("Invalid endpoint or provider state")
    if state["endpoint_isolated"] and any(state["flows"].values()):
        raise ValueError("Isolated endpoint cannot retain connectivity")
    if scenario.capabilities and any(state["sessions"][row.session_id] and not state["accounts"][row.account_id] for row in scenario.capabilities.sessions):
        raise ValueError("Disabled account cannot retain active sessions")
    return deepcopy(state)


def provider_available(scenario: Any, state: SimulationState, provider_id: str, max_age: int) -> bool:
    cap = scenario.capabilities
    if cap is None:
        return bool(scenario.mission and scenario.mission.cooling_monitoring_available and
            state["provider_health"].get(provider_id) is True and
            all(state["flows"].get(key) is True for key in scenario.mission.depends_on_flow_ids))
    provider = next((row for row in cap.providers if row.provider_id == provider_id), None)
    return bool(provider and provider.ready and state["provider_health"].get(provider_id) is True
        and timedelta(0) <= scenario.reference_time - provider.observed_at <= timedelta(minutes=max_age)
        and not (state["endpoint_isolated"] and provider.endpoint_id == scenario.asset_id)
        and all(state["flows"].get(key) is True for key in provider.flow_ids)
        and all(state["accounts"].get(key) is True for key in provider.account_ids)
        and all(state["sessions"].get(key) is True for key in provider.session_ids))


def observe(scenario: Any, state: SimulationState, max_age: int) -> dict[str, Any]:
    validate_state(scenario, state)
    cap, finding, mission = scenario.capabilities, scenario.finding, scenario.mission
    cooling = bool(mission and mission.cooling_monitoring_available and
        provider_available(scenario, state, state["active_provider"], max_age))
    if cap and state["active_provider"] == cap.primary_provider_id:
        cooling = cooling and all(state["flows"].get(key) is True for key in mission.depends_on_flow_ids) if mission else False
    contained = bool(finding and (not finding.active_threat or not any(state["flows"].get(key) is True for key in finding.threat_flow_ids)))
    if cap and finding and finding.active_threat:
        if cap.require_disabled_account:
            contained = contained and state["accounts"].get(cap.suspected_account_id) is False and not any(
                state["sessions"][row.session_id] for row in cap.sessions if row.account_id == cap.suspected_account_id)
        if cap.require_isolation:
            contained = contained and state["endpoint_isolated"]
    provider = next((row for row in cap.providers if row.provider_id == state["active_provider"]), None) if cap else None
    telemetry_at = provider.observed_at if provider else mission.observed_at if mission else None
    return {"cooling_monitoring_available": cooling, "threat_contained": contained,
        "telemetry_observed_at": json_record(telemetry_at),
        "telemetry_fresh": bool(telemetry_at and timedelta(0) <= scenario.reference_time - telemetry_at <= timedelta(minutes=max_age)),
        "active_provider": state["active_provider"], "endpoint_isolated": state["endpoint_isolated"],
        "active_flow_ids": sorted(key for key, value in state["flows"].items() if value),
        "blocked_flow_ids": sorted(key for key, value in state["flows"].items() if not value),
        "accounts": deepcopy(state["accounts"]), "sessions": deepcopy(state["sessions"]),
        "provider_health": deepcopy(state["provider_health"])}


def scope_for(scenario: Any, action: str) -> dict[str, Any]:
    cap = scenario.capabilities
    return {"asset_id": scenario.asset_id,
        "flow_ids": ([scenario.finding.suspicious_external_flow_id] if action == "block_external_destination" and scenario.finding
            else list(cap.restriction_flow_ids) if action == "restrict_selected_flows" and cap
            else [row.flow_id for row in scenario.flows] if action in {"isolate_workstation", "transition_to_backup_and_isolate"} else []),
        "account_id": cap.suspected_account_id if action == "disable_account" and cap else None,
        "session_ids": [row.session_id for row in cap.sessions if row.account_id == cap.suspected_account_id] if action == "disable_account" and cap else [],
        "backup_provider_id": cap.backup_provider_id if action == "transition_to_backup_and_isolate" and cap else None}


def apply_step(state: SimulationState, scope: dict[str, Any], tool: str) -> SimulationState:
    result = deepcopy(state)
    if tool == "block_network_flow":
        for key in scope["flow_ids"]:
            result["flows"][key] = False
    elif tool == "disable_account":
        if scope["account_id"] is None:
            raise ValueError("No declared account")
        result["accounts"][scope["account_id"]] = False
        for key in scope["session_ids"]:
            result["sessions"][key] = False
    elif tool == "isolate_endpoint":
        result["endpoint_isolated"] = True
        result["flows"] = {key: False for key in result["flows"]}
    elif tool == "transition_to_backup":
        if scope["backup_provider_id"] is None:
            raise ValueError("No declared backup")
        result["active_provider"] = scope["backup_provider_id"]
    else:
        raise ValueError("Unsupported simulated step")
    return result
