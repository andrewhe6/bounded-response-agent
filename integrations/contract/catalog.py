"""A contract system's action registry, from its pinned manifest (O5): what exists, never who may run it.

The same checks the warehouse registry offers (product.integration's `catalog`), over the
manifest's actions: monitoring, each forward control with its exact target and disruption rank,
its reversal, and a repair. A targeted action (Q11, contract 1.1.0) has no exact target: it takes
one in its format, from the evidence (`target_ok`), with its bounded parameters. An action's tier
comes from the reviewed policy; a manifest that isn't pinned makes nothing grantable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from contract_kit.system import FORMATS
from product import option_kinds
from integrations.contract import containers
from integrations.contract.manifest import AUTONOMY_KINDS, MONITORING, Manifest


@dataclass(frozen=True)
class Entry:
    name: str
    target: str               # the one exact target; empty for monitoring
    control: str | None       # the contract action that applies it; None for monitoring
    reversal: str | None      # a forward action's reversal
    reverses: str | None      # a reversal's forward action; None marks a forward action
    rank: int | None          # disruption rank among forward actions, least disruptive first
    executable: bool
    repair: bool = False
    kind: str = "monitoring"
    # A targeted action and its reversal (Q11): the target's type, format and event path, the
    # parameters' bounds and usual values, and a temporary control's longest and usual durations.
    targeting: dict[str, Any] | None = None
    # OPT-7 (D74): a change with no undo says why, and names the reversible action that must hold on its target first.
    permanent: str | None = None
    required_step: str | None = None
    # OPT-3 (D80): a container-level control's service and network; None for the system's own actions
    container: dict[str, str] | None = None
    # OPT-2: an exact action the system holds for this many seconds and then lifts itself (contract 1.1.0 lets an exact
    # action be temporary); every apply sends it, and nobody chooses it
    duration: int | None = None

    @property
    def targeted(self) -> bool:
        return self.targeting is not None

    @property
    def temporary(self) -> bool:
        if self.targeting is None:
            return self.duration is not None
        return self.targeting.get("max_duration_seconds") is not None


class Catalog:
    """The registry of one manifest."""

    MONITORING = MONITORING

    def __init__(self, manifest: Manifest) -> None:
        self.pinned = manifest.pinned
        entries = [Entry(MONITORING, "", None, None, None, 0, True)]
        self._labels = {MONITORING: "keep monitoring"}
        for action in manifest.actions:
            repair = action["kind"] == "repair"
            targeting: dict[str, Any] | None = (
                {key: action[key] for key in ("target_type", "target_format", "target_from", "parameters",
                                              "max_duration_seconds", "default_duration_seconds")
                 if key in action} if "target_type" in action else None)
            entries.append(Entry(action["name"], action["target"], action["name"], action["reversal"], None,
                                 None if repair else action["disruption"], action["executable"], repair,
                                 action["kind"], targeting, action.get("permanent_reason"),
                                 action.get("required_step"), duration=action.get("duration_seconds")))
            self._labels[action["name"]] = action["label"][0].lower() + action["label"][1:]
            if action["reversal"]:
                entries.append(Entry(action["reversal"], action["target"], action["reversal"], None, action["name"],
                                     None, action["executable"], False, "reversal", targeting,
                                     duration=action.get("duration_seconds")))
                label = action["reversal_label"]
                self._labels[action["reversal"]] = label[0].lower() + label[1:]
        # OPT-3 (D80): the container-level controls of one opted-in service, after the system's own; executable only
        # once pinned on a system whose data is synthetic, and never automatic
        spec: dict[str, Any] = manifest.data.get("container_controls") or {}
        self.CONTAINER_REPAIR: str | None = None
        for action in containers.actions(spec) if spec else ():
            where = {"service": spec["service"], "network": spec["network"]}
            usable = manifest.pinned and manifest.synthetic
            repair = action["kind"] == "repair"
            entries.append(Entry(action["name"], action["target"], action["name"], action["reversal"], None,
                                 action["disruption"], usable, repair, action["kind"], container=where))
            self._labels[action["name"]] = action["label"][0].lower() + action["label"][1:]
            if repair:
                self.CONTAINER_REPAIR = action["name"]
            else:
                entries.append(Entry(action["reversal"], action["target"], action["reversal"], None, action["name"],
                                     None, usable, False, "reversal", container=where))
                label = action["reversal_label"]
                self._labels[action["reversal"]] = label[0].lower() + label[1:]
        self.REGISTRY: dict[str, Entry] = {entry.name: entry for entry in entries}
        self.FORWARD: tuple[Entry, ...] = tuple(sorted(
            (entry for entry in entries if entry.reverses is None and not entry.repair),
            key=lambda entry: (entry.rank, entry.name)))
        repairs = [entry.name for entry in entries if entry.repair and entry.container is None]
        self.REPAIR = repairs[0] if repairs else None
        # Decision D23: an action of an allowed kind that the pinned manifest lists for autonomy. The
        # reviewed policy must list it too (the core's gate checks that).
        self.AUTONOMY_ELIGIBLE = frozenset(
            action["name"] for action in manifest.actions
            if manifest.pinned and action["autonomy"] and action["kind"] in AUTONOMY_KINDS)

    def forward(self, name: Any) -> Entry | None:
        entry = self.REGISTRY.get(name) if type(name) is str else None
        return entry if entry is not None and entry.reverses is None and not entry.repair else None

    def repair(self, name: Any) -> Entry | None:
        entry = self.REGISTRY.get(name) if type(name) is str else None
        return entry if entry is not None and entry.repair else None

    def label(self, name: Any) -> str:
        known = self._labels.get(name) if type(name) is str else None
        return known or (str(name)[:60] if name is not None else "?")

    def policy_covers(self, policy: Any) -> bool:
        """The reviewed policy and the registry agree: every policy action is registered, a reversal
        comes with its action, monitoring is allowed, everything else needs approval, and nothing
        executable lies outside the policy. The core's own options (OPT-5) may be listed too, never needing
        approval, each with its limits."""
        if type(policy) is not dict or not option_kinds.policy_ok(policy):
            return False
        allowed, approval = policy.get("allowed_actions"), policy.get("approval_required_for")
        if type(allowed) is not list or type(approval) is not list:
            return False
        allowed = [name for name in allowed if name not in option_kinds.CORE]
        if not set(allowed) <= set(self.REGISTRY) or MONITORING not in allowed:
            return False
        if set(allowed) - {MONITORING} != set(approval) - {MONITORING} or MONITORING in approval:
            return False
        for name in allowed:
            entry = self.REGISTRY[name]
            if entry.reverses is not None and entry.reverses not in allowed:
                return False
        executable = {entry.name for entry in self.REGISTRY.values() if entry.executable}
        return executable <= set(allowed)

    def selectable(self, name: Any, policy: Any) -> str | None:
        entry = self.forward(name)
        if entry is None or type(policy) is not dict or name not in (policy.get("allowed_actions") or []):
            return "The recommended action is not policy-allowed."
        if name != MONITORING and name not in (policy.get("approval_required_for") or []):
            return "Containment lacks an approval requirement in policy."
        if not entry.executable:
            return "The recommended action is not executable in this build."
        return None

    def target_ok(self, name: Any, target: Any) -> bool:
        """Whether `target` is one `name` may take: its exact target, or for a targeted action any
        target in its format (the reviewed policy's limits and the system's own check come after)."""
        entry = self.REGISTRY.get(name) if type(name) is str else None
        if entry is None or type(target) is not str:
            return False
        if entry.targeting is None:
            return target == entry.target
        return 0 < len(target) <= 200 and FORMATS[entry.targeting["target_format"]](target)

    def grantable(self, name: Any, target: Any, policy: Any) -> bool:
        entry = self.forward(name)
        return (self.pinned and entry is not None and name != MONITORING and entry.executable
                and self.target_ok(name, target)
                and self.policy_covers(policy) and name in policy["allowed_actions"]
                and name in policy["approval_required_for"]
                # REAL-1b (D78): on a real system, only what its owner agreed may be changed
                and name in policy.get("consented_actions", [name]))
