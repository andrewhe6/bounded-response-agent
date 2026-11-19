"""The contract connector (decisions D19, D20; O5): one connector for every system that serves the
agent contract, configured by that system's reviewed, pinned manifest.

It reads the system only through the agent contract (`client.py`), checks every answer against
the contract's schemas and the run, and describes the system to the core from its manifest: its
actions and their exact targets, its wording, its map, its labels. Settings name the system and
where it listens (`[contract]`, settings.py). A manifest that isn't pinned observes only: no grant,
human or policy, is ever issued for it.

This build reads, scans, captures and analyzes a contract system. Comparing containments (O7)
and executing them (O8) come next; until then its grant checks refuse every grant.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Sequence

from integrations.contract import scan as scanning
from integrations.contract.catalog import Catalog
from integrations.contract.client import ContractClient, Transport, http_transport
from integrations.contract.detection import Detection, describe_series
from integrations.contract.evidence import ContractEvidence, history_complete
from integrations.contract.manifest import MONITOR, Manifest, load
from integrations.contract.settings import ContractSettings, load_contract_settings
from integrations.contract.tools import ContractMcpClient, captures, register_tools
from product.reference_store import ReferenceStore

ROUTINE_REASON = ("Monitor found routine activity and asked for no Decision review, and the application's own checks "
                  "found no eligible containment that would stop observed activity, so the Decision model was not "
                  "called. Trusted code proposes continued monitoring, the least disruptive alternative; an operator "
                  "may still choose another eligible one. Monitor's assessment: ")


def _records(manifest: Manifest):
    """The reference's own records, as the manifest needs them: its policy and its baseline."""
    def check(data: dict[str, Any]) -> None:
        reference = manifest.data["reference"]
        if not any(record["id"] == reference["policy_id"] for record in data["response_policies"]):
            raise ValueError("The reference lacks the manifest's policy.")
        if not any(record["id"] == reference["baseline_id"] for record in data["baselines"]):
            raise ValueError("The reference lacks the manifest's baseline.")
    return check


class ContractGrantChecks:
    """The connector's half of a grant. Until O8 executes contract controls, it holds no grant."""

    def __init__(self, catalog: Catalog) -> None:
        self.catalog = catalog

    async def current(self, proposal: dict, report: dict, evidence: Any) -> bool:
        return False

    def rollback_current(self, rollback: dict, references: Any) -> bool:
        return False

    def repair_current(self, repair: dict, references: Any) -> bool:
        return False

    def policy_record(self, evidence: Any) -> dict | None:
        return None


class ContractExecutor:
    """Refuses: nothing is written to a contract system before O8's executor."""

    def __init__(self, grants: Any, journal: Any, before_write: Any = None) -> None:
        self.grants, self.journal, self.before_write = grants, journal, before_write

    async def execute(self, grant_id: str, proposal: dict, report: dict, evidence: Any) -> dict:
        return {"status": "denied", "reason": "not_executable", "message": "This build doesn't execute contract "
                "controls yet.", "control_took_effect": False, "mission_requirements_met": None}

    async def rollback(self, grant_id: str, rollback: dict) -> dict:
        return await self.execute(grant_id, rollback, {}, None)

    async def repair(self, grant_id: str, repair: dict) -> dict:
        return await self.execute(grant_id, repair, {}, None)

    async def check_rollback(self, rollback: dict) -> str | None:
        return "This build doesn't execute contract controls yet."

    async def check_repair(self, repair: dict) -> str | None:
        return "This build doesn't execute contract controls yet."


class ContractConnector:
    """A system that serves the agent contract, as the core sees it."""

    id = "contract"
    interface = 1
    problem_kinds = scanning.DOWN
    transient_problems = scanning.TRANSIENT
    repair_rules: frozenset[str] = frozenset()

    def __init__(self, settings: ContractSettings | None = None, *, transport: Transport = http_transport,
                 manifests: Path | None = None) -> None:
        self.settings = settings or load_contract_settings()
        # The clone's reviewed manifests; only a test names another folder.
        self.manifest = load(self.settings.system, manifests)
        self.client = ContractClient(self.settings, transport)
        self.catalog = Catalog(self.manifest)
        self.title = self.manifest.data["title"]
        self.system = self.manifest.system
        self.policy_id = self.manifest.data["reference"]["policy_id"]
        self.baseline_id = self.manifest.data["reference"]["baseline_id"]
        self.wording = scanning.Wording(self.manifest)
        self.detection = Detection(self.manifest.data, self.catalog.label)
        self._references = ReferenceStore(self.manifest.reference_path, _records(self.manifest))
        self.profile = SimpleNamespace(
            mode=self.id, event_id_pattern=self.manifest.data["event_id_pattern"],
            monitor_instructions=self.manifest.data["instructions"]["monitor"],
            decision_instructions=self.manifest.data["instructions"]["decision"], routine_reason=ROUTINE_REASON,
            actions=(MONITOR,), monitor_action=MONITOR, plan_next_options=(), plan_next_rule="plan_next is null.",
            policy_id=self.policy_id, baseline_id=self.baseline_id, analysis_tools=(),
            needs_suspicious_transfer=(), catalog=self.catalog, comparison=self.comparison,
            history_complete=history_complete, refuse_action=lambda action, comparison: None,
            routine_mission_impact=lambda comparison: "No control changes; monitoring neither helps nor harms the "
                                                      "mission.")

    # ----- identity

    def describe(self, scan: Mapping[str, Any] | None = None, problem: str | None = None) -> dict[str, Any]:
        labels = {"actions": {name: entry for name, entry in (
            *((action["name"], action["label"]) for action in self.manifest.actions),
            *((action["reversal"], action["reversal_label"]) for action in self.manifest.actions if action["reversal"]))},
                  "rules": dict(self.manifest.data["labels"].get("rules", {})),
                  "preconditions": dict(self.manifest.data["labels"].get("preconditions", {})),
                  "functions": {item["id"]: item["label"] for item in self.manifest.data["functions"]}}
        status = problem or ("connected" if scan else "waiting for the first scan")
        if not self.manifest.pinned and not problem:
            status += " (manifest not pinned: observing only)"
        return {"id": self.id, "title": self.title, "system": self.system, "contract": "1.x",
                "source": self.settings.read_url, "deployment": (scan or {}).get("run_id"),
                "compatible": problem not in {"incompatible", "settings"}, "status": status,
                "pinned": self.manifest.pinned, "business": dict(self.manifest.data["business"]),
                "mission": self.manifest.data["mission"], "labels": labels}

    def system_key(self) -> str:
        return f"{self.system}@{self.settings.read_url}"

    # ----- the watch's scan

    def scanner(self) -> scanning.Scanner:
        return scanning.Scanner(self.manifest)

    def reader(self) -> ContractClient:
        return self.client

    def references(self) -> ReferenceStore:
        return self._references

    def reviewed_baseline(self) -> dict[str, Any] | None:
        result = self._references.lookup("baselines", self.baseline_id)
        return result["record"] if result.get("status") == "ok" else None

    def baseline_view(self, baseline: Any) -> Any:
        return baseline

    def classify(self, event: Mapping[str, Any], view: Any) -> tuple[str, str, str] | None:
        """The reviewed baseline's rule pack (or the manifest's default) over the manifest's checks."""
        return self.detection.classify(event, view)

    def applied_controls(self, controls: Mapping[str, Any]) -> list[str]:
        return scanning.applied(self.manifest, controls)

    def own_controls(self, agent: Mapping[str, Any], scan: Mapping[str, Any],
                     names: Sequence[str] | None = None) -> dict[str, int]:
        return scanning.own(self.manifest, agent, scan, names)

    def contained(self, flagged: list[dict[str, Any]], own: Mapping[str, int], view: Any) -> list[str] | None:
        return None   # every flag is analyzed until the comparison knows what each control stops (O7)

    def read_problem(self, error: Exception) -> Exception:
        return scanning.problem(error)

    def business_count(self, scan: Mapping[str, Any]) -> int | None:
        count = scan.get("business")
        return count if type(count) is int else None

    def metric_scope(self) -> dict[str, Any]:
        return dict(self.detection.scope)

    def metric_ignore(self) -> dict[str, tuple[str, ...]]:
        return dict(self.detection.ignore)

    def describe_series(self, name: str, labels: Mapping[str, str]) -> tuple[str, str]:
        return describe_series(self.detection.describe, name, labels)

    def metric_limits(self, baseline: Any) -> list[dict[str, Any]]:
        value = baseline.get("metric_limits") if type(baseline) is dict else None
        return list(value) if type(value) is list else []

    # ----- evidence and analysis

    def _evidence(self) -> ContractEvidence:
        return ContractEvidence(self.manifest, self.client, self._references, self.profile)

    async def capture(self, minutes: int, *, end: Any = None, anomalies: Any = None) -> ContractEvidence:
        return await self._evidence().capture(minutes, end=end, anomalies=anomalies)

    async def decision_capture(self, minutes: int, *, end: Any, anomalies: Any = None) -> ContractEvidence:
        return await self._evidence().capture(minutes, end=end, anomalies=anomalies)

    def evidence_client(self, session: Any, evidence: Any) -> ContractMcpClient:
        return ContractMcpClient(session, captures.register(evidence))

    def comparison(self, events: list[dict[str, Any]], baseline: Mapping[str, Any], context: Mapping[str, Any],
                   analyses: Any = None) -> dict[str, Any]:
        """Until O7: monitoring is the only candidate."""
        health = context["health"]
        return {"baseline_id": baseline["id"], "policy_id": self.policy_id, "provisional": True,
                "mission": {"mission_supported": health["healthy"]}, "controls": context["controls"],
                "full_run_in_window": len(events) == context["latest_sequence"], "change_records": [],
                "candidates": [{"action": MONITOR, "target": "", "disruption_rank": 0, "exact_target_observed": None,
                                "supporting_event_ids": [], "stops_flows": [], "leaves_open": [],
                                "would_stop_observed_activity": False, "enables": None,
                                "mission_requirement_met": health["healthy"], "affected_functions": [],
                                "preconditions_hold": True, "failed_preconditions": [], "executable": True,
                                "could_stop": "nothing", "mission_disruption": "none", "limitations": []}],
                "uncertainties": ["This build doesn't compare containments for contract systems yet."]}

    async def proposal_current(self, proposal: dict, report: dict, evidence: Any) -> bool:
        try:
            return (evidence is not None and evidence.mode == self.id and proposal.get("proposal_only") is True
                    and report["report_id"] == proposal["report_id"]
                    and report["run_id"] == proposal["run_id"] == evidence.run_id
                    and report["evidence_digest"] == proposal["evidence_digest"] == evidence.digest()
                    and await evidence.is_current())
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            return False

    def pinned_policy(self, references: Any) -> dict | None:
        if not self.manifest.pinned:
            return None
        result = references.lookup("response_policies", self.policy_id)
        return result["record"] if result.get("status") == "ok" else None

    def proposal_effect(self, proposal: dict, evidence: Any) -> dict | None:
        return None

    # ----- authority and execution

    def grant_checks(self) -> ContractGrantChecks:
        return ContractGrantChecks(self.catalog)

    def executor(self, grants: Any, journal: Any, before_write: Any = None) -> ContractExecutor:
        return ContractExecutor(grants, journal, before_write)

    async def lookup(self, operation: Mapping[str, Any]) -> dict[str, Any]:
        """What became of an unsettled operation, from `/operations/{id}` (read-only)."""
        found = await asyncio.to_thread(self.client.read, f"/operations/{operation['operation_id']}")
        if found["state"] == "pending":
            return {"verdict": "unknown", "detail": "the system has the operation but no outcome yet",
                    "control_event_id": None, "in_effect": None}
        if found["state"] in {"not_found", "refused"}:
            return {"verdict": "not_applied", "detail": f"the system reports it {found['state'].replace('_', ' ')}",
                    "control_event_id": None, "in_effect": None}
        reversed_since = found["in_effect"] is False and self.catalog.forward(found["action"]) is not None
        return {"verdict": "reversed" if reversed_since else "applied", "detail": "the system recorded it",
                "control_event_id": found["control_event_id"], "in_effect": found["in_effect"]}

    def control_tool_call(self, action: str, grant_id: str, proposal_id: str, target: str) -> tuple[str, dict]:
        raise ValueError("This build doesn't execute contract controls yet.")

    def register_tools(self, mcp: Any) -> None:
        register_tools(mcp, self)

    def live_executions(self, scan: Mapping[str, Any], executions: list[dict[str, Any]]) -> list[dict]:
        run, applied = scan.get("run_id"), scan.get("applied") or []
        return [record for record in executions if not scan or (
            record["run_id"] == run and (record["action"] in applied
                                         or scan["sequence"] < scanning.sequence(record["control_event_id"])))]

    def restore_candidates(self, scan: Mapping[str, Any], executions: list[dict[str, Any]]) -> list[dict]:
        return []

    # ----- presentation

    def flagged_rows(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows = []
        for item in items:
            event = item.get("event") or {}
            detail = event.get("detail") or {}
            rows.append({"event_id": event.get("event_id"), "rule": item.get("rule"),
                         "host": detail.get("host") or event.get("source_asset"),
                         "destination": detail.get("destination")})
        return rows

    def topology(self) -> dict[str, Any]:
        drawn = self.manifest.data.get("map")
        if drawn:
            return dict(drawn)
        return {"title": self.title, "view_box": "0 0 240 120", "node_size": [180, 66],
                "nodes": {"system": {"label": self.title, "x": 30, "y": 27, "external": False}},
                "edges": [], "legend": []}

    def map_view(self, *, scan: Mapping[str, Any] | None, components: Any, flagged: list[dict[str, Any]],
                 proposal: Mapping[str, Any] | None, effect: Mapping[str, Any] | None,
                 business_per_minute: Any) -> dict[str, Any]:
        drawn = self.topology()
        hosts = {row.get("host") for row in self.flagged_rows(flagged)}
        nodes = {name: {"counts": [], "classes": ["flagged"] if name in hosts or node["label"] in hosts else [],
                        "badges": []} for name, node in drawn["nodes"].items()}
        applied = self.applied_controls((scan or {}).get("controls") or {})
        summary = (f"{self.title}: {'healthy' if (scan or {}).get('healthy') else 'unhealthy' if scan else 'not read yet'}"
                   f"; controls in effect: {', '.join(self.catalog.label(name) for name in applied) or 'none'}.")
        return {"now": {"nodes": nodes, "edges": {edge["id"]: {"classes": ["active"], "label": edge["label"]}
                                                  for edge in drawn["edges"]}, "summary": summary},
                "after": None, "caption": f"{self.title}, as its manifest draws it."}
