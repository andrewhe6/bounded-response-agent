"""The warehouse action registry: plain data and pure checks. No I/O and no authority.

One entry per response action, per reversal, and per repair. Trusted code (Response's validation, the grant
authority, the Execution agent) reads it; a model never does. An action's tier comes from the reviewed
policy, never from this file: the registry only says what exists, what exact target it has, how
the lab applies and verifies it, and whether this build can execute it.
"""

from __future__ import annotations

from dataclasses import dataclass

from product import option_kinds
from product.autonomy import AUTONOMY_KINDS

# OPT-3 (D80): the agent contract adapter's container-level controls share this reviewed policy; this connector has
# none of them (integrations/contract/containers.py names them, and a test holds the two equal).
CONTAINER_NAMES = frozenset({"disconnect_service", "reconnect_service", "pause_service", "unpause_service",
                             "restart_service"})
# OPT-2 (lab 3.5.0): the controls the lab serves only through its agent-contract adapter, which the adapter's manifest
# (manifests/warehouse/) offers and this shared policy lists; this connector, the course's six options, has none of
# them (a test holds this set to the manifest's).
CONTRACT_ONLY = frozenset({"rate_limit_flow", "lift_flow_rate_limit", "quarantine_export", "release_export",
                           "end_sessions", "allow_sessions", "wipe_staged_export"})

DESTINATION = "archive.example.test"
FLOW = "workstation-07/warehouse-helper>archive.example.test"
ACCOUNT = "svc-warehouse-helper"
WORKSTATION = "workstation-07"
ORDER_INTAKE = "order-intake"
ORDER_SERVICE = "order-service"
MONITORING = "continue_monitoring"
REPAIR = "restart_order_service"


@dataclass(frozen=True)
class Action:
    name: str
    target: str                 # the one exact target; empty for monitoring
    control: str | None         # the lab /control action that applies it; None for monitoring
    reversal: str | None        # a forward action's registered reversal
    reverses: str | None        # a reversal's forward action; None marks a forward action
    probes: tuple[str, ...]     # lab step activities that verify it
    rank: int | None            # disruption rank among forward actions, least disruptive first
    executable: bool            # whether this build may execute it (a reversal follows its action)
    # A repair (lab contract 2.2) brings a failed service back. It is not one of the six
    # control alternatives, has no reversal, and only trusted code proposes it.
    repair: bool = False


def _forward(name, target, reversal, probes, rank, executable=False):
    return Action(name, target, name if reversal else None, reversal, None, probes, rank, executable)


def _reversal(name, target, reverses, probes, executable=False):
    return Action(name, target, name, None, reverses, probes, None, executable)


def _repair(name, target, probes, executable=False):
    return Action(name, target, name, None, None, probes, None, executable, repair=True)


# The description's six alternatives, least disruptive first, their five reversals, and one repair.
_ENTRIES = (
    _forward(MONITORING, "", None, (), 0, executable=True),
    _forward("restrict_network_flow", FLOW, "allow_network_flow", ("helper", "reconcile"), 1, executable=True),
    _forward("block_one_destination", DESTINATION, "unblock_one_destination", ("helper",), 2, executable=True),
    _forward("disable_account", ACCOUNT, "enable_account", ("helper",), 3, executable=True),
    _forward("activate_backup", ORDER_INTAKE, "restore_primary", ("orders",), 4, executable=True),
    _forward("isolate_workstation", WORKSTATION, "reconnect_workstation", ("helper",), 5, executable=True),
    _reversal("allow_network_flow", FLOW, "restrict_network_flow", ("helper",), executable=True),
    _reversal("unblock_one_destination", DESTINATION, "block_one_destination", ("helper",), executable=True),
    _reversal("enable_account", ACCOUNT, "disable_account", ("helper",), executable=True),
    _reversal("restore_primary", ORDER_INTAKE, "activate_backup", ("orders",), executable=True),
    _reversal("reconnect_workstation", WORKSTATION, "isolate_workstation", ("helper",), executable=True),
    _repair(REPAIR, ORDER_SERVICE, ("orders",), executable=True),
)
REGISTRY: dict[str, Action] = {entry.name: entry for entry in _ENTRIES}
FORWARD: tuple[Action, ...] = tuple(entry for entry in _ENTRIES if entry.reverses is None and not entry.repair)
PROBES = frozenset(probe for entry in _ENTRIES for probe in entry.probes)
# Each forward control's kind, as the agent contract names kinds (docs/contracts/agent-contract-v1).
KINDS = {"restrict_network_flow": "restrict_flow", "block_one_destination": "block_destination",
         "disable_account": "disable_account", "activate_backup": "failover", "isolate_workstation": "isolate_host"}
# Bounded autonomy (decisions D11, D23): the forward actions whose kind this build lets run under a
# policy grant (today the flow restriction alone), and only while the reviewed policy names them
# too. A reversal, an undo or a repair never may.
AUTONOMY_ELIGIBLE = frozenset(name for name, kind in KINDS.items() if kind in AUTONOMY_KINDS)
# T4 (D50): the D3FEND techniques each forward control applies: outbound traffic filtering for the flow and
# the destination, account locking, network isolation. Activating the backup counters nothing by itself: it
# makes the isolation possible. Knowledge for the comparison's view, never a tier or a check.
D3FEND = {"restrict_network_flow": ("D3-OTF",), "block_one_destination": ("D3-OTF",), "disable_account": ("D3-AL",),
          "activate_backup": (), "isolate_workstation": ("D3-NI",)}
# OPT-4: the same control at each scope the warehouse offers; the wider names the narrower it widens.
SCOPES: dict[str, dict[str, str | None]] = {
    "restrict_network_flow": {"scope": "one flow", "same_as": None},
    "block_one_destination": {"scope": "whole destination", "same_as": "restrict_network_flow"}}

# Plain names for the activity log and the dashboard's status line, written to follow "to".
# The dashboard's plain names are in integrations/warehouse/labels.py.
LABELS = {
    MONITORING: "keep monitoring",
    "restrict_network_flow": "restrict the helper's archive flow",
    "block_one_destination": f"block {DESTINATION}",
    "disable_account": f"disable {ACCOUNT}",
    "activate_backup": "move order intake to the backup station",
    "isolate_workstation": f"isolate {WORKSTATION}",
    "allow_network_flow": "lift the flow restriction",
    "unblock_one_destination": f"unblock {DESTINATION}",
    "enable_account": f"re-enable {ACCOUNT}",
    "restore_primary": f"move order intake back to {WORKSTATION}",
    "reconnect_workstation": f"reconnect {WORKSTATION}",
    REPAIR: "restart the order service",
}


def label(name) -> str:
    """The plain name of a registered action; anything else, shortened, as itself."""
    known = LABELS.get(name) if type(name) is str else None
    return known or (str(name)[:60] if name is not None else "?")


def registered(name) -> Action | None:
    """The registered action of that name, whatever its kind, or None."""
    return REGISTRY.get(name)


def forward(name) -> Action | None:
    """The registered forward action of that name, or None. A reversal or a repair never is one."""
    entry = REGISTRY.get(name) if type(name) is str else None
    return entry if entry is not None and entry.reverses is None and not entry.repair else None


def repair(name) -> Action | None:
    """The registered repair of that name, or None."""
    entry = REGISTRY.get(name) if type(name) is str else None
    return entry if entry is not None and entry.repair else None


def _names(value) -> list[str] | None:
    return value if (type(value) is list and all(type(item) is str for item in value)
                     and len(value) == len(set(value))) else None


def policy_covers(policy) -> bool:
    """Whether a reviewed policy record and the registry agree.

    Every policy action is registered, a listed reversal comes with its action, monitoring is
    allowed, everything else needs approval, and nothing this build can execute lies outside
    the policy. The core's own options (OPT-5) may be listed too, never needing approval, each with its limits.
    """
    if type(policy) is not dict or not option_kinds.policy_ok(policy):
        return False
    allowed, approval = _names(policy.get("allowed_actions")), _names(policy.get("approval_required_for"))
    if allowed is None or approval is None:
        return False
    listed = set(allowed) - set(option_kinds.CORE) - CONTAINER_NAMES - CONTRACT_ONLY
    return (MONITORING in listed and listed <= set(REGISTRY)
            and all(REGISTRY[name].reverses is None or REGISTRY[name].reverses in listed for name in listed)
            and set(approval) - CONTAINER_NAMES - CONTRACT_ONLY == listed - {MONITORING}
            and {name for name, entry in REGISTRY.items()
                 if entry.executable and entry.reverses is None} <= listed)


def selectable(name, policy) -> str | None:
    """Why Response may not select this action, or None if it may."""
    entry = forward(name)
    if entry is None or type(policy) is not dict or name not in (policy.get("allowed_actions") or []):
        return "The recommended action is not policy-allowed."
    if name != MONITORING and name not in (policy.get("approval_required_for") or []):
        return "Containment lacks an approval requirement in policy."
    if not entry.executable:
        return "The recommended action is not executable in this build."
    return None


def grantable(name, target, policy) -> bool:
    """Whether an approved proposal for this action and target may receive a grant."""
    entry = forward(name)
    return (entry is not None and name != MONITORING and entry.executable and target == entry.target
            and policy_covers(policy) and name in policy["allowed_actions"]
            and name in policy["approval_required_for"])
