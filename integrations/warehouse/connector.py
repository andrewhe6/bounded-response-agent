"""The warehouse lab connector (decision D15): `product.integration.Connector` for bounded-response-docker.

The lab (`warehouse/` in bounded-response-docker, contract 3) is read over its loopback read
listener and changed only through the fixed `docker compose exec` control program, after a grant.
Every member here delegates to the warehouse modules beside it; this class is the one place the
core reaches them, through `product.registry`.
"""

from __future__ import annotations

import asyncio
from typing import Any, Mapping, Sequence

from integrations.warehouse import (actions, control_tools, deps, flows, labels, metrics, operations, read_tools,
                                    topology, watch)
from integrations.warehouse.profile import history_complete
from integrations.warehouse.response import (BASELINE_ID, POLICY_ID, ReplayedEvidence, ReplayedResponseEvidence, carry,
                                             reviewed_baseline)
from integrations.warehouse.grant import WarehouseGrantChecks, pinned_policy
from integrations.warehouse.executor import needed_by
from integrations.warehouse.impact import BaselineView, anomalous_flows, simulate_response, suspicious_flows
from integrations.warehouse.watch import _sequence as sequence
from integrations.warehouse.settings import SUPPORTED_CONTRACT, load_warehouse_settings
from product import consent
from product.carried import activity
from product.techniques import limit_tags


class WarehouseConnector:
    """The warehouse lab, as the core sees it."""

    id = "warehouse"
    interface = 2
    title = "Warehouse lab"
    policy_id = POLICY_ID
    baseline_id = BASELINE_ID
    catalog = actions
    problem_kinds = frozenset(watch.LAB_DOWN)
    transient_problems = frozenset(watch.TRANSIENT)
    # R6, a failed order service, is answered by the repair, never by an analysis.
    repair_rules = frozenset({"R6"})
    # The warehouse lab: its data is synthetic (REAL-1a, D78). This connector reaches only the warehouse lab, so it is
    # always one; a system that isn't a lab attaches through the agent contract.
    synthetic_data = True

    def standing(self) -> consent.Standing:
        return consent.SYNTHETIC_STANDING
    analyze_at_once: frozenset[str] = frozenset()  # SPEED-2: every flag settles first
    wording = watch.Wording()

    # ----- identity

    def describe(self, scan: Mapping[str, Any] | None = None, problem: str | None = None) -> dict[str, Any]:
        """The lab's connection as the dashboard shows it. No secret, and no lab read: it reports
        what the watch's latest scan and problem already say."""
        try:
            source = load_warehouse_settings().read_url
        except ValueError:
            source, problem = None, problem or "settings"
        return {"id": self.id, "title": self.title, "contract": f"{SUPPORTED_CONTRACT}.x", "source": source,
                "deployment": (scan or {}).get("run_id"),
                "compatible": problem not in {"incompatible", "settings"},
                "status": problem or ("connected" if scan else "waiting for the first scan"),
                "business": dict(labels.BUSINESS), "mission": labels.MISSION, "labels": labels.labels()}

    def system_key(self) -> str:
        """The lab this connector reads: its read listener's loopback address."""
        try:
            return load_warehouse_settings().read_url
        except ValueError:
            return "settings-invalid"

    # ----- the watch's model-free scan

    def scanner(self) -> watch.Scanner:
        return watch.Scanner()

    def system_check(self) -> list[Any]:
        """D71 (DASH-6a): the lab's live setup checks, read-only, as `bounded-agent check` runs them."""
        from integrations.warehouse.setup import WarehouseSetup
        return WarehouseSetup().checks(live=True)

    def reader(self):
        return deps.read_docker

    def reviewed_baseline(self) -> dict[str, Any] | None:
        return watch.reviewed_baseline()

    def baseline_view(self, baseline: Any) -> BaselineView:
        return baseline if isinstance(baseline, BaselineView) else BaselineView(baseline)

    def classify(self, event: Mapping[str, Any], view: Any) -> tuple[str, str, str] | None:
        return watch.classify(dict(event), self.baseline_view(view))

    def technique_tags(self, baseline: Any) -> dict[str, dict[str, Any]]:
        """Section T (D50): the techniques the reviewed rules, counted series and limits list."""
        return {"rules": watch.pack_for(self.baseline_view(baseline)).techniques,
                "series": {name: rule.techniques for name, rule in metrics.SCOPE.items()},
                "limits": limit_tags(metrics.limits(baseline if type(baseline) is dict else None))}

    def applied_controls(self, controls: Mapping[str, Any]) -> list[str]:
        return watch.applied_controls(dict(controls))

    def own_controls(self, agent: Mapping[str, Any], scan: Mapping[str, Any],
                     names: Sequence[str] | None = None) -> dict[str, int]:
        if names is None:
            return watch.own_controls(dict(agent), dict(scan))
        return watch.own_controls(dict(agent), dict(scan), tuple(names))

    def contained(self, flagged: list[dict[str, Any]], own: Mapping[str, int], view: Any) -> list[str] | None:
        return watch.contained(flagged, dict(own), self.baseline_view(view))

    def read_problem(self, error: Exception) -> Exception:
        return watch.read_problem(error)

    def business_count(self, scan: Mapping[str, Any]) -> int | None:
        return watch.business_count(dict(scan))

    # ----- the anomaly detector's view of the lab's counters (lab contract 3.1.0)

    def metric_scope(self) -> dict[str, Any]:
        return dict(metrics.SCOPE)

    def metric_ignore(self) -> dict[str, tuple[str, ...]]:
        return dict(metrics.IGNORE)

    def describe_series(self, name: str, labels: Mapping[str, str]) -> tuple[str, str]:
        return metrics.describe(name, labels)

    def metric_limits(self, baseline: Any) -> list[dict[str, Any]]:
        return metrics.limits(baseline)

    # ----- the flow graph (S1)

    def flow_evidence(self, events: Sequence[Mapping[str, Any]], metrics: Mapping[str, Any] | None = None,
                      runtime: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """The lab's flows in these events and counters (flows.py); it has no container reads."""
        return flows.evidence(events, metrics, self.reviewed_baseline())

    def pinned_map(self) -> dict[str, Any]:
        """The lab's own connector keeps no reviewed map: the Mapper agent drafts one, and a flow no
        reviewed baseline covers only adds caution (S4). The lab's map is pinned for its
        agent-contract adapter (manifests/warehouse/)."""
        return {"status": "none", "map": None, "digest": None,
                "detail": "The warehouse connector keeps no reviewed map; its adapter's manifest does."}

    # ----- evidence and analysis

    async def capture(self, minutes: int, *, end: Any = None, anomalies: Any = None, carried: Any = None):
        options = {key: value for key, value in (("end", end), ("anomalies", anomalies),
                                                 ("carried", carried if any((carried or {}).values()) else None)) if value}
        return await deps.WarehouseEvidence().capture(minutes, **options)

    def carry(self, notes: Any, scan: Mapping[str, Any]) -> dict[str, Any]:
        """Z5c: what the watch keeps of a run: its approved changes and its counts (response.py)."""
        return carry(notes, scan)

    async def response_capture(self, minutes: int, *, end: Any, anomalies: Any = None, carried: Any = None):
        options = {key: value for key, value in (("anomalies", anomalies), (
            "carried", carried if any((carried or {}).values()) else None)) if value}
        return await deps.WarehouseResponseEvidence().capture(minutes, end=end, **options)

    def references(self) -> Any:
        return deps.WarehouseEvidence().references

    def replay(self, saved: Mapping[str, Any], digest: str | None = None, *, response: bool = False) -> Any:
        """A kept capture as evidence (U5): ValueError when it isn't of this reference, or doesn't match its
        digest. It reads nothing."""
        try:
            return (ReplayedResponseEvidence if response else ReplayedEvidence)(
                references=self.references()).restore(saved, digest)
        except (KeyError, TypeError, AttributeError):
            raise ValueError("The kept capture is malformed.") from None

    def evidence_client(self, session: Any, evidence: Any) -> read_tools.WarehouseMcpClient:
        return read_tools.WarehouseMcpClient(session, read_tools.captures.register(evidence))

    async def proposal_current(self, proposal: dict, report: dict, evidence: Any) -> bool:
        """The proposal's bindings to its capture, the capture's completeness, the reviewed policy,
        and a fresh read of the lab that still equals the capture."""
        try:
            if evidence is None or evidence.mode != self.id:
                return False
            captured, health = evidence.data, evidence.health
            catalog = evidence.references.catalog()
            policy = evidence.references.lookup("response_policies", POLICY_ID)
            entry = actions.forward(proposal["action"])
            return (proposal.get("proposal_only") is True
                    and entry is not None and proposal["target"] == entry.target
                    and bool(proposal["mission_impact"])
                    and report["report_id"] == proposal["report_id"]
                    and report["run_id"] == proposal["run_id"] == evidence.run_id
                    and report["evidence_digest"] == proposal["evidence_digest"] == evidence.digest()
                    and report["event_sequence"] == proposal["event_sequence"] == str(captured["latest_sequence"])
                    and report["window_end"] == proposal["window_end"] == evidence.end.isoformat()
                    and report["window_start"] == proposal["window_start"]
                    and report["window_minutes"] == evidence.minutes
                    and bool(captured["events"]) and history_complete(captured, {"health": health}, {})
                    and catalog.get("status") == policy.get("status") == "ok"
                    and report["reference_sha256"] == proposal["policy_sha256"] == catalog["sha256"]
                    == policy["sha256"]
                    and proposal["policy_version"] == catalog["version"]
                    and policy["record"]["id"] == POLICY_ID
                    and proposal["action"] in policy["record"]["allowed_actions"]
                    and await evidence.is_current())
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            return False

    def pinned_policy(self, references: Any) -> dict | None:
        return pinned_policy(references)

    def proposal_effect(self, proposal: dict, evidence: Any) -> dict | None:
        """What approving the proposal would change, from the same pure simulation Response
        compared (`simulate_response`), on the proposal's own capture. It changes nothing."""
        if not proposal or evidence is None or proposal.get("mode") != self.id:
            return None
        try:
            flows = suspicious_flows(activity(evidence.window_events(), getattr(evidence, "carried", None)),
                                     reviewed_baseline(evidence.references),
                                     flagged=anomalous_flows(getattr(evidence, "anomalies", None)))
            predicted = simulate_response(proposal["action"], {
                "controls": evidence.controls,
                "order_service_available": evidence.health["order_service"]["available"]}, flows=flows)
            if predicted.get("status") != "ok":
                return None
            return {"action": proposal["action"], "controls_before": predicted["controls_before"],
                    "controls_after": predicted["controls_after"], "flows": predicted.get("flows", []),
                    "mission_requirement_met": predicted["mission_requirement_met"]}
        except (KeyError, TypeError, ValueError, AttributeError):
            return None

    # ----- authority and execution

    def grant_checks(self) -> WarehouseGrantChecks:
        return WarehouseGrantChecks()

    def executor(self, grants: Any, journal: Any, before_write: Any = None):
        executor = deps.WarehouseExecutor(grants, journal=journal)
        executor.before_write = before_write
        return executor

    async def lookup(self, operation: Mapping[str, Any]) -> dict[str, Any]:
        reader = deps.WarehouseEvidence().reader
        return await asyncio.to_thread(operations.lookup, reader, dict(operation))

    def control_tool_call(self, action: str, grant_id: str, proposal_id: str, target: str) -> tuple[str, dict]:
        return control_tools.tool_call(action, grant_id, proposal_id, target)

    def register_tools(self, mcp: Any) -> None:
        """The reviewed policy, the capture-bound read tools (P2.3a, C7a), the approval request (C6a)
        and the grant-bound control tools (C7b). No control tool is ever offered to a model."""
        read_tools.register_policy_tool(mcp)
        read_tools.register_tools(mcp)
        control_tools.register_tools(mcp)

    def live_executions(self, scan: Mapping[str, Any], executions: list[dict[str, Any]]) -> list[dict]:
        """A record stops counting once a scan after its control event shows the control gone (an
        undo from the lab CLI, or a reset): the scan must have seen the event to judge it."""
        run, applied = scan.get("run_id"), scan.get("applied") or []
        return [record for record in executions if not scan or (
            record["run_id"] == run and (record["action"] in applied
                                         or scan["sequence"] < int(record["control_event_id"][4:])))]

    def restore_candidates(self, scan: Mapping[str, Any], executions: list[dict[str, Any]]) -> list[dict]:
        run = scan.get("run_id")
        found = []
        if scan.get("service_down_event"):
            entry = actions.REGISTRY[actions.REPAIR]
            found.append({"key": scan["service_down_event"], "kind": "repair", "origin": "agent",
                          "action": entry.name, "target": entry.target, "reverses": None,
                          "run_id": run, "proposal_id": None})
        applied = {name: sequence(event_id) for name, event_id in (
            *((scan.get("outside_events") or {}).items()),
            *((record["action"], record["control_event_id"]) for record in executions)) if event_id}
        for record in reversed(executions):  # Z4a: each of Bounded Response's own, newest first
            found.append({"key": record["control_event_id"], "kind": "rollback", "origin": "agent",
                          "action": record["reversal"], "target": record["target"], "reverses": record["action"],
                          "run_id": record["run_id"], "proposal_id": record["proposal_id"],
                          "auto": True, "ends_at": None, "needed_by": needed_by(record["action"], applied)})
        mine = {record["action"] for record in executions}
        for name, event_id in (scan.get("outside_events") or {}).items():
            outside = actions.forward(name)
            if event_id and outside is not None and name not in mine:
                found.append({"key": event_id, "kind": "rollback", "origin": "outside",
                              "action": outside.reversal, "target": outside.target, "reverses": name,
                              "run_id": run, "proposal_id": None, "auto": True, "ends_at": None,
                              "needed_by": needed_by(name, applied)})
        return found

    # ----- presentation

    def flagged_rows(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows = []
        for item in items:
            event, anomaly = item.get("event"), item.get("anomaly")
            if event is None and type(anomaly) is dict:
                # An anomaly in the counters (N5c): its labels name the host and the destination.
                labels = anomaly.get("labels") or {}
                rows.append({"event_id": None, "anomaly_id": anomaly.get("anomaly_id"), "rule": item.get("rule"),
                             "host": labels.get("host") or labels.get("station"),
                             "destination": labels.get("destination")})
                continue
            if event is None:
                continue
            detail = event.get("detail") or {}
            rows.append({"event_id": event.get("event_id"), "rule": item.get("rule"),
                         "host": event.get("workstation_id") if event.get("source_asset") == "gateway"
                         else detail.get("host") or event.get("source_asset"),
                         "destination": detail.get("destination")})
        return rows

    def topology(self) -> dict[str, Any]:
        return topology.topology()

    def map_view(self, *, scan: Mapping[str, Any] | None, components: Any, flagged: list[dict[str, Any]],
                 proposal: Mapping[str, Any] | None, effect: Mapping[str, Any] | None,
                 business_per_minute: Any) -> dict[str, Any]:
        return topology.map_view(scan=scan, components=components, flagged=flagged, proposal=proposal,
                                 effect=effect, orders_per_minute=business_per_minute)
