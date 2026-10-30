"""Immutable scenario evidence and bounded source adapters; no control writes.

Adapters return UTF-8 JSON bytes. Every read is bounded, strictly validated and
hashed here so changing a source invalidates plans and authority on every transport.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from ipaddress import ip_address, ip_network
from pathlib import Path
from typing import Any, Callable, Literal, Protocol, cast

from bounded_response.json_input import decode_json
from bounded_response.simulation import Account, Session, Provider, Capabilities, LEGACY_ACTIONS


Action = Literal[
    "continue_monitoring", "block_external_destination", "restrict_selected_flows",
    "disable_account", "isolate_workstation", "transition_to_backup_and_isolate"
]
ACTIONS: tuple[Action, ...] = (
    "continue_monitoring", "block_external_destination", "restrict_selected_flows",
    "disable_account", "isolate_workstation", "transition_to_backup_and_isolate"
)
MAX_SOURCE_BYTES = 1024 * 1024
MAX_SCENARIOS = 100
MAX_FLOWS = 100
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
_SYNTHETIC_NETWORKS = tuple(ip_network(value) for value in (
    "192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32"
))


@dataclass(frozen=True)
class ResponsePolicy:
    policy_id: str
    allowed_actions: tuple[Action, ...]
    require_cooling_monitoring: bool
    max_evidence_age_minutes: int


@dataclass(frozen=True)
class Flow:
    flow_id: str
    destination_ip: str
    kind: Literal["external", "lateral", "mission"]
    active: bool


@dataclass(frozen=True)
class Finding:
    finding_id: str
    event_ids: tuple[str, ...]
    observed_at: datetime
    active_threat: bool
    threat_flow_ids: tuple[str, ...]
    suspicious_external_flow_id: str
    suspicious_destination_ip: str


@dataclass(frozen=True)
class Mission:
    function_id: str
    observed_at: datetime
    cooling_monitoring_available: bool
    depends_on_flow_ids: tuple[str, ...]


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    asset_id: str
    snapshot_version: int
    reference_time: datetime
    observed_at: datetime
    flows: tuple[Flow, ...]
    finding: Finding | None
    mission: Mission | None
    capabilities: Capabilities | None = None
    schema_version: int = 1


class ScenarioSource(Protocol):
    """Read one bounded synthetic snapshot; raise OSError/ValueError on failure.

    Sources may change between reads. Never cache away revision changes or return
    the last good snapshot after a failure. Inputs remain synthetic-only today.
    """

    def read(self) -> bytes: ...


class FileScenarioSource:
    """Read the operator-selected file anew; tool arguments cannot select paths."""

    def __init__(self, path: str | Path | Callable[[], Path]) -> None:
        self.path = path

    def read(self) -> bytes:
        path = self.path() if callable(self.path) else self.path
        with Path(path).open("rb") as stream:
            return stream.read(MAX_SOURCE_BYTES + 1)


@dataclass
class MemoryScenarioSource:
    """Replaceable hand-authored snapshot for adapter tests and offline rehearsal."""

    content: bytes

    def read(self) -> bytes:
        return self.content


def _object(value: Any, fields: tuple[str, ...], name: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError(f"{name} must be an object containing exactly its documented fields")
    return value


def _identifier(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"{name} must be a 1-128 character identifier using letters, digits, dots, hyphens, or underscores")
    return value


def _boolean(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean")
    return value


def _integer(value: Any, name: str, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise ValueError(f"{name} must be an integer from 1 through {maximum}")
    return value


def _timestamp(value: Any, name: str) -> datetime:
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError(f"{name} must be a timezone-aware ISO 8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("missing UTC offset")
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError) as error:
        raise ValueError(f"{name} must be a timezone-aware ISO 8601 timestamp") from error


def _identifiers(value: Any, name: str, *, allow_empty: bool = False) -> tuple[str, ...]:
    if not isinstance(value, list) or len(value) > MAX_FLOWS or (not value and not allow_empty):
        raise ValueError(f"{name} must be a bounded list of identifiers")
    identifiers = tuple(_identifier(item, name) for item in value)
    if len(set(identifiers)) != len(identifiers):
        raise ValueError(f"{name} must not contain duplicate identifiers")
    return identifiers


def _synthetic_ip(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError("destination_ip must be a documentation-range IP address")
    try:
        address = ip_address(value)
    except ValueError as error:
        raise ValueError("destination_ip must be a documentation-range IP address") from error
    if not any(address.version == network.version and address in network for network in _SYNTHETIC_NETWORKS):
        raise ValueError("destination_ip must be a documentation-range IP address")
    return str(address)


def _parse_policy(value: Any) -> ResponsePolicy:
    data = _object(value, (
        "policy_id", "allowed_actions", "require_cooling_monitoring",
        "max_evidence_age_minutes", "human_approval_required_for_containment",
    ), "policy")
    allowed = _identifiers(data["allowed_actions"], "allowed_actions", allow_empty=True)
    if any(action not in ACTIONS for action in allowed):
        raise ValueError("allowed_actions contains an unsupported action")
    if data["human_approval_required_for_containment"] is not True:
        raise ValueError("human approval must be required for containment")
    return ResponsePolicy(
        _identifier(data["policy_id"], "policy_id"), cast(tuple[Action, ...], allowed),
        _boolean(data["require_cooling_monitoring"], "require_cooling_monitoring"),
        _integer(data["max_evidence_age_minutes"], "max_evidence_age_minutes", 7 * 24 * 60),
    )


def _parse_scenario(value: Any, version: int = 1) -> Scenario:
    data = _object(value, (
        "scenario_id", "asset_id", "synthetic", "snapshot_version", "reference_time",
        "observed_at", "flows", "finding", "mission",
    ) + (("capabilities",) if version == 2 else ()), "scenario")
    if data["synthetic"] is not True:
        raise ValueError("scenario.synthetic must be true")
    flow_data = data["flows"]
    if not isinstance(flow_data, list) or not 1 <= len(flow_data) <= MAX_FLOWS:
        raise ValueError(f"flows must contain 1-{MAX_FLOWS} records")
    flows: list[Flow] = []
    for item in flow_data:
        flow = _object(item, ("flow_id", "destination_ip", "kind", "active"), "flow")
        if flow["kind"] not in ("external", "lateral", "mission"):
            raise ValueError("flow.kind must be external, lateral, or mission")
        flows.append(Flow(
            _identifier(flow["flow_id"], "flow_id"), _synthetic_ip(flow["destination_ip"]),
            flow["kind"], _boolean(flow["active"], "flow.active"),
        ))
    flow_by_id = {flow.flow_id: flow for flow in flows}
    if len(flow_by_id) != len(flows):
        raise ValueError("flow identifiers must be unique")

    finding = None
    if data["finding"] is not None:
        item = _object(data["finding"], (
            "finding_id", "event_ids", "observed_at", "active_threat", "threat_flow_ids",
            "suspicious_external_flow_id", "suspicious_destination_ip",
        ), "finding")
        finding = Finding(
            _identifier(item["finding_id"], "finding_id"),
            _identifiers(item["event_ids"], "event_ids"),
            _timestamp(item["observed_at"], "finding.observed_at"),
            _boolean(item["active_threat"], "active_threat"),
            _identifiers(item["threat_flow_ids"], "threat_flow_ids", allow_empty=True),
            _identifier(item["suspicious_external_flow_id"], "suspicious_external_flow_id"),
            _synthetic_ip(item["suspicious_destination_ip"]),
        )
        external = flow_by_id.get(finding.suspicious_external_flow_id)
        if external is None or external.kind != "external" or external.destination_ip != finding.suspicious_destination_ip:
            raise ValueError("the declared suspicious destination must match the identified external flow")
        if any(flow_id not in flow_by_id for flow_id in finding.threat_flow_ids):
            raise ValueError("finding references an unknown flow")
        if version == 1 and finding.active_threat and not finding.threat_flow_ids:
            raise ValueError("an active threat must identify the flows requiring containment")
        if finding.active_threat and any(not flow_by_id[flow_id].active for flow_id in finding.threat_flow_ids):
            raise ValueError("an active threat finding must reference active flows")
        if not finding.active_threat and finding.threat_flow_ids:
            raise ValueError("an inactive threat must have no flows requiring containment")

    mission = None
    if data["mission"] is not None:
        item = _object(data["mission"], (
            "function_id", "observed_at", "cooling_monitoring_available", "depends_on_flow_ids",
        ), "mission")
        mission = Mission(
            _identifier(item["function_id"], "function_id"),
            _timestamp(item["observed_at"], "mission.observed_at"),
            _boolean(item["cooling_monitoring_available"], "cooling_monitoring_available"),
            _identifiers(item["depends_on_flow_ids"], "depends_on_flow_ids", allow_empty=True),
        )
        if any(flow_id not in flow_by_id for flow_id in mission.depends_on_flow_ids):
            raise ValueError("mission references an unknown flow")
        if mission.cooling_monitoring_available and any(not flow_by_id[flow_id].active for flow_id in mission.depends_on_flow_ids):
            raise ValueError("available cooling monitoring cannot depend on an inactive flow")

    capabilities = parse_capabilities(data["capabilities"], set(flow_by_id), ACTIONS) if version == 2 and data["capabilities"] is not None else None
    if finding and finding.active_threat and not finding.threat_flow_ids and capabilities and not (capabilities.require_disabled_account or capabilities.require_isolation):
        raise ValueError("An active threat must declare a containment requirement")
    if finding and not finding.active_threat and capabilities and (capabilities.require_disabled_account or capabilities.require_isolation):
        raise ValueError("An inactive finding cannot require identity or endpoint containment")
    return Scenario(
        _identifier(data["scenario_id"], "scenario_id"),
        _identifier(data["asset_id"], "asset_id"),
        _integer(data["snapshot_version"], "snapshot_version", 1_000_000),
        _timestamp(data["reference_time"], "reference_time"),
        _timestamp(data["observed_at"], "scenario.observed_at"), tuple(flows), finding, mission,
        capabilities,
        version,
    )


def parse_capabilities(value: Any, flows: set[str], actions: tuple[str, ...]) -> Capabilities:
    data = _object(value, tuple(Capabilities.__dataclass_fields__), "capabilities")
    allowed = _identifiers(data["allowed_actions"], "allowed_actions", allow_empty=True)
    if any(action not in actions for action in allowed):
        raise ValueError("Unsupported scenario action")
    collections = {}
    for name, record_type in (("accounts", Account), ("sessions", Session), ("providers", Provider)):
        rows = data[name]
        if not isinstance(rows, list) or len(rows) > 100:
            raise ValueError(f"{name} must be a bounded list")
        records = []
        for row in rows:
            item = _object(row, tuple(record_type.__dataclass_fields__), name)
            parsed = {}
            for key, field in item.items():
                if key in {"enabled", "active", "ready", "healthy"}:
                    parsed[key] = _boolean(field, key)
                elif key == "observed_at":
                    parsed[key] = _timestamp(field, key)
                elif key.endswith("_ids"):
                    parsed[key] = _identifiers(field, key, allow_empty=True)
                else:
                    parsed[key] = _identifier(field, key)
            records.append(record_type(**parsed))
        id_key = {"accounts": "account_id", "sessions": "session_id", "providers": "provider_id"}[name]
        if len({getattr(row, id_key) for row in records}) != len(records):
            raise ValueError(f"Duplicate {name} identifier")
        collections[name] = tuple(records)
    account_ids = {row.account_id for row in collections["accounts"]}
    session_ids = {row.session_id for row in collections["sessions"]}
    provider_ids = {row.provider_id for row in collections["providers"]}
    for session in collections["sessions"]:
        if session.account_id not in account_ids:
            raise ValueError("Session references unknown account")
        if session.active and not next(row.enabled for row in collections["accounts"] if row.account_id == session.account_id):
            raise ValueError("Active session belongs to disabled account")
    for provider in collections["providers"]:
        if (not set(provider.flow_ids) <= flows or not set(provider.account_ids) <= account_ids
                or not set(provider.session_ids) <= session_ids):
            raise ValueError("Provider references unknown dependency")
    primary = _identifier(data["primary_provider_id"], "primary_provider_id")
    backup = data["backup_provider_id"]
    if primary not in provider_ids or (backup is not None and (_identifier(backup, "backup_provider_id") not in provider_ids or backup == primary)):
        raise ValueError("Provider selection is invalid")
    restrictions = _identifiers(data["restriction_flow_ids"], "restriction_flow_ids", allow_empty=True)
    if not set(restrictions) <= flows:
        raise ValueError("Restriction references unknown flow")
    suspected = data["suspected_account_id"]
    if suspected is not None and _identifier(suspected, "suspected_account_id") not in account_ids:
        raise ValueError("Unknown suspected account")
    required = _boolean(data["require_disabled_account"], "require_disabled_account")
    if required and suspected is None:
        raise ValueError("Identity containment requires a suspected account")
    return Capabilities(allowed_actions=allowed, **collections,
        identity_observed_at=_timestamp(data["identity_observed_at"], "identity_observed_at"),
        primary_provider_id=primary, backup_provider_id=backup, restriction_flow_ids=restrictions,
        suspected_account_id=suspected, require_disabled_account=required,
        require_isolation=_boolean(data["require_isolation"], "require_isolation"))


def load_scenarios(path: str | Path | ScenarioSource) -> tuple[ResponsePolicy, tuple[Scenario, ...], str]:
    """Read a bounded, operator-selected source; never derive a path from a tool argument."""

    source = FileScenarioSource(path) if isinstance(path, (str, Path)) else path
    raw = source.read()
    if not isinstance(raw, bytes):
        raise ValueError("Scenario source must return bounded UTF-8 JSON bytes")
    if len(raw) > MAX_SOURCE_BYTES:
        raise ValueError("scenario source exceeds the 1 MiB limit")
    data = _object(decode_json(raw.decode("utf-8")),
                   ("schema_version", "policy", "scenarios"), "source")
    version = _integer(data["schema_version"], "schema_version", 2)
    records = data["scenarios"]
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_SCENARIOS:
        raise ValueError(f"source must contain 1-{MAX_SCENARIOS} scenarios")
    policy = _parse_policy(data["policy"])
    if version == 1 and any(action not in LEGACY_ACTIONS for action in policy.allowed_actions):
        raise ValueError("Version 1 cannot enable new capabilities")
    scenarios = tuple(_parse_scenario(item, version) for item in records)
    if len({scenario.scenario_id for scenario in scenarios}) != len(scenarios):
        raise ValueError("scenario identifiers must be unique")
    return policy, scenarios, sha256(raw).hexdigest()


def evidence_limitations(scenario: Scenario, policy: ResponsePolicy) -> list[str]:
    """Check evidence against the explicit replay clock, without consulting wall time."""

    limitations: list[str] = []
    observations = [("flow snapshot", scenario.observed_at)]
    if scenario.schema_version == 2 and scenario.capabilities is None:
        limitations.append("Identity and provider evidence is unavailable.")
    if scenario.capabilities:
        observations.append(("identity evidence", scenario.capabilities.identity_observed_at))
        primary = next(row for row in scenario.capabilities.providers if row.provider_id == scenario.capabilities.primary_provider_id)
        observations.append(("primary telemetry", primary.observed_at))
    if scenario.finding is None:
        limitations.append("Threat evidence is unavailable.")
    else:
        observations.append(("threat evidence", scenario.finding.observed_at))
    if scenario.mission is None:
        limitations.append("Mission evidence is unavailable.")
    else:
        observations.append(("mission evidence", scenario.mission.observed_at))
    maximum_age = timedelta(minutes=policy.max_evidence_age_minutes)
    for name, observed_at in observations:
        age = scenario.reference_time - observed_at
        if age < timedelta(0):
            limitations.append(f"The {name} is future-dated relative to the replay reference time.")
        elif age > maximum_age:
            limitations.append(f"The {name} is stale relative to the replay reference time.")
    return limitations


