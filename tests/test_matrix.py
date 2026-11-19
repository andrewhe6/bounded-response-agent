"""The MVP demo matrix offline (M3h): one end-to-end test per row, through the dashboard server.

Each test starts a fresh run on the vendored lab (in process), triggers one row's attack as the
lab's console would, and lets ambient business traffic tick throughout, during execution too:
the lab meters it on `/components` only, so it must never break an analysis or a verification.
Monitor and Decision get fake model replies. The fake Decision model picks what the instructions
ask for from the checked comparison, and each row's expected answer comes from the answer key
(`tests/warehouse_evaluation/expected_outcomes.json`), which nothing model-visible reads.
"""

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from product import autonomy
from product import monitor
import server
from integrations.warehouse import actions
from integrations.warehouse import read_tools as warehouse_mcp
from integrations.warehouse import watch as warehouse_watch
from product.decision import DecisionRunner, model_free
from fakes import FakeModel, final, settings
from lab_fixture import tick as ambient_tick
from product.monitor import MonitorRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from test_dashboard_watch import log, quiet, restore, tick
from test_warehouse import default_controls, model_for
from test_warehouse_decision import selection
from test_warehouse_executor import lab  # noqa: F401 - the vendored lab in process
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.decision import WarehouseDecisionEvidence, comparison, mission_dependencies, reviewed_baseline
from integrations.warehouse.executor import WarehouseExecutor
from integrations.warehouse.grant import WarehouseGrantAuthority
from integrations.warehouse.impact import closes
from webapp import deps
from integrations.warehouse import deps as warehouse_deps

REPO = Path(__file__).resolve().parents[1]
REFERENCE = REPO / "reference" / "warehouse_reference.json"
OUTCOMES = json.loads((REPO / "tests" / "warehouse_evaluation" / "expected_outcomes.json").read_text(encoding="utf-8"))
VARIANTS = {row["id"]: row for row in OUTCOMES["variants"]}
EVIDENCE = REPO / "warehouse" / "evidence"


def faithful_choice(evidence, refs):
    """What the Decision instructions ask a model for, read from the checked comparison: the least
    disruptive eligible action that stops every suspicious flow; else the backup that enables the
    isolation, with its plan; else continued monitoring."""
    checked = comparison(evidence.data["events"], reviewed_baseline(refs), {
        "latest_sequence": evidence.data["latest_sequence"], "run_id": evidence.run_id, "health": evidence.health,
        "rules": evidence.rules, "controls": evidence.controls, "mission_dependencies": mission_dependencies(refs),
        "anomalies": evidence.anomalies})
    items = {item["action"]: item for item in checked["candidates"]}
    stopping = [item for item in checked["candidates"] if item["action"] != actions.MONITOR
                and item["preconditions_hold"] and item["executable"] and item["would_stop_observed_activity"]]
    if stopping:
        return min(stopping, key=lambda item: item["disruption_rank"])["action"], {}
    if items["activate_backup"]["enables"]:
        return "activate_backup", {"plan_next": items["activate_backup"]["enables"]}
    return actions.MONITOR, {}


@pytest.fixture(autouse=True)
def generic_engine_agrees(monkeypatch):
    """O7: at every Decision a matrix row runs, the declarative engine (tests/warehouse_model.py)
    computes the same candidates, flows, requests and change records as the warehouse's comparison."""
    from integrations.warehouse.profile import PROFILE
    from warehouse_model import decisive, generic_comparison
    coded, checked = PROFILE.comparison, []

    def both(events, baseline, context, analyses=None):
        result = coded(events, baseline, context, analyses)
        assert decisive(generic_comparison(events, baseline, context)) == decisive(result)
        checked.append(result)
        return result
    monkeypatch.setattr(PROFILE, "comparison", both)
    yield checked


@pytest.fixture
def m(lab, monkeypatch):
    """The dashboard on a fresh lab run, with ambient traffic ticking during every control write
    and read; `m.monitor` sets what the fake Monitor reports."""
    lab.run = lab.orders.reset()["run_id"]
    lab.refs.write_bytes(REFERENCE.read_bytes())
    refs = ReferenceStore(lab.refs)
    grants = WarehouseGrantAuthority()
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", lambda: WarehouseEvidence(lab.transport.reader, refs))
    monkeypatch.setattr(warehouse_deps, "WarehouseDecisionEvidence",
                        lambda: WarehouseDecisionEvidence(lab.transport.reader, refs))
    monkeypatch.setattr(deps, "grant_authority", lambda connector: grants)
    monkeypatch.setattr(warehouse_deps, "WarehouseExecutor", lambda *a, **k: WarehouseExecutor(grants, lab.transport, lab.journal))
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: lab.journal)
    monkeypatch.setattr(deps, "load_settings", settings)
    calls, says = [], {"risk_level": "needs_review", "decision_review": True}

    async def fake_monitor(client, run_id, minutes, progress):
        calls.append("monitor")
        effective = monitor.capped(replace(settings(), max_api_rounds=8))
        cited = [item["anomaly_id"] for item in client.evidence.anomalies][:12]  # any the capture froze
        return await MonitorRunner(model_for(anomaly_ids=cited, **says), client, effective, progress).run(
            run_id=run_id, minutes=minutes)

    async def fake_decision(client, report, digest, progress):
        effective = monitor.capped(replace(settings(), max_api_rounds=8))
        if model_free(report, "warehouse"):  # as run_live_decision does: no model unless the checks disagree
            result = await DecisionRunner(None, client, effective).run(report=report, evidence_digest=digest)
            if result["status"] != "needs_model":
                return result
        calls.append("decision")
        action, fields = faithful_choice(client.evidence, refs)
        flows = comparison(client.data["events"], reviewed_baseline(refs), {
            "latest_sequence": client.data["latest_sequence"], "run_id": client.run_id,
            "health": client.evidence.health, "rules": client.evidence.rules,
            "controls": client.evidence.controls, "anomalies": client.evidence.anomalies})["suspicious_flows"]
        cited = [event_id for flow in flows if closes(action, flow) for event_id in flow["event_ids"]]
        anomalies = [item["anomaly_id"] for item in client.evidence.anomalies][:12]
        model = FakeModel(final(selection(action, event_ids=cited[-12:] or [client.data["events"][-1]["event_id"]],
                                          anomaly_ids=anomalies, **fields)))
        return await DecisionRunner(model, client, effective, progress).run(report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_monitor", fake_monitor)
    monkeypatch.setattr(deps, "run_live_decision", fake_decision)

    def busy_write(operation, reply):
        ambient_tick(lab.labs)
        return reply

    def busy_read(route, result):
        ambient_tick(lab.labs)
        return result
    lab.transport.after_write, lab.transport.after_read = busy_write, busy_read
    app = server.create_app(watch_loop=False)
    app.state.watch.reader = lab.transport.reader
    warehouse_mcp.captures.clear()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield SimpleNamespace(browser=browser, app=app, lab=lab, calls=calls, monitor=says)
    warehouse_mcp.captures.clear()


def trigger(m, *activities):
    for activity in activities:
        m.lab.orders.operator("/operator/step", {"run_id": m.lab.run, "activity": activity})


def components(m):
    return m.lab.orders.get("/components", {})["components"]


def sent(m):
    return [operation for operation, _ in m.lab.transport.sent if operation in actions.REGISTRY]


def wait_executor(m):
    task = getattr(m.app.state, "executor_task", None)
    if task is not None and not task.done():
        m.browser.portal.call(lambda: task)


def analyze(m):
    """The watch flags the new activity, ambient traffic goes on, then one automatic analysis runs."""
    tick(m.browser, m.app)
    ambient_tick(m.lab.labs, 2)
    tick(m.browser, m.app)
    wait_executor(m)
    return m.browser.get("/api/overview").json()


def approve(m):
    proposal = m.browser.get("/api/decision").json()["proposal"]
    exact = {key: proposal[key] for key in ("proposal_id", "action", "target")}
    response = m.browser.post("/api/decision/review", json={**exact, "choice": "approve", "execute": True})
    assert response.status_code == 200, response.text
    wait_executor(m)
    return m.browser.get("/api/overview").json()["execution"]


def candidate(proposal, action):
    return next(item for item in proposal["observed_comparison"]["candidates"] if item["action"] == action)


def effects(item):
    return {entry["function"]: entry["effect"] for entry in item["affected_functions"]}


def test_mx01_ambient_traffic_alone_is_never_analyzed(m):
    for _ in range(3):
        ambient_tick(m.lab.labs, 4)
        tick(m.browser, m.app)
    assert VARIANTS["MX-01"]["decision"]["actions"] == [] and m.calls == []
    assert not log(m.browser, "alert") and m.app.state.watch.status == "watching"
    assert components(m)["order-service"]["accepted"] == 24  # 12 ticks, one order on each lane
    assert m.browser.get("/api/overview").json()["incident"] is None


@pytest.mark.parametrize("row,activity", [("MX-02", "helper"), ("MX-03", "bulk")])
def test_mx02_mx03_exfil_and_burst_are_restricted_by_policy(m, row, activity):
    expected = VARIANTS[row]["decision"]["actions"]
    trigger(m, activity)
    overview = analyze(m)
    decision, execution = overview["decision"], overview["execution"]
    assert [decision["proposal"]["action"]] == expected and decision["operator_choice"] == "policy"
    assert execution["status"] == "verified" and execution["authorized_by"] == "policy"
    assert sent(m) == expected and m.calls == ["monitor", "decision"]
    assert effects(candidate(decision["proposal"], expected[0])) == {}  # no business function affected
    # The same attack again: the agent's own verified restriction stopped it, with no model call.
    tick(m.browser, m.app)
    trigger(m, activity)
    tick(m.browser, m.app)
    tick(m.browser, m.app)
    assert m.calls == ["monitor", "decision"] and "contained" in log(m.browser, "agent")[-1]


def test_mx02_with_autonomy_switched_off_the_restriction_waits_for_approval(m):
    assert m.browser.post("/api/autonomy", json={"mode": autonomy.OFF}).status_code == 200
    trigger(m, "helper")
    decision = analyze(m)["decision"]
    assert decision["status"] == "completed" and decision["proposal"]["action"] == "restrict_network_flow"
    assert decision["autonomy"]["reason"] == "bounded autonomy is switched off" and sent(m) == []
    execution = approve(m)
    assert execution["status"] == "verified" and execution["authorized_by"] == "operator"


def test_mx02_a_failed_gate_check_falls_back_to_approval(m):
    m.monitor.update(risk_level="routine", decision_review=False)  # Monitor and the checks disagree
    trigger(m, "helper")
    decision = analyze(m)["decision"]
    assert decision["status"] == "completed" and decision["proposal"]["action"] == "restrict_network_flow"
    assert decision["autonomy"]["authorized"] is False and "not needs_review" in decision["autonomy"]["reason"]
    assert m.calls == ["monitor", "decision"] and sent(m) == []  # the checks found a containment: model called


def test_mx02_a_second_restriction_within_the_cooldown_waits_for_approval(m):
    trigger(m, "helper")
    assert analyze(m)["execution"]["authorized_by"] == "policy"
    tick(m.browser, m.app)  # past the probes
    quiet(m.app)
    tick(m.browser, m.app)  # the agent proposes the restriction's undo; the operator approves it
    assert m.browser.get("/api/rollback").json()["proposal"]["action"] == "allow_network_flow"
    assert restore(m.browser, m.app)["status"] == "restored"
    tick(m.browser, m.app)  # past the undo's probe
    trigger(m, "helper")  # the attack again, within the policy's 60-second cooldown
    decision = analyze(m)["decision"]
    assert decision["status"] == "completed" and decision["proposal"]["action"] == "restrict_network_flow"
    assert decision["autonomy"]["reason"].startswith("the cooldown runs until")
    assert sent(m) == ["restrict_network_flow", "allow_network_flow"]  # nothing ran by policy the second time


def test_mx04_a_covered_burst_is_monitored_without_a_decision_call(m):
    m.monitor.update(risk_level="routine", decision_review=False)
    m.lab.orders.operator("/operator/authorize", {"run_id": m.lab.run})
    trigger(m, "bulk")
    overview = analyze(m)
    proposal = overview["decision"]["proposal"]
    assert [proposal["action"]] == VARIANTS["MX-04"]["decision"]["actions"]
    assert proposal["selected_by"] == "application" and m.calls == ["monitor"] and sent(m) == []
    assert all("no_covering_change" in item["failed_preconditions"]
               for item in proposal["observed_comparison"]["candidates"] if item["action"] in (
                   "restrict_network_flow", "block_one_destination", "disable_account", "isolate_workstation"))
    assert overview["incident"] is None  # continued monitoring closed it


def test_mx05_the_stager_is_blocked_after_approval_and_reporting_pays_for_it(m):
    row = VARIANTS["MX-05"]
    trigger(m, "stager")
    decision = analyze(m)["decision"]
    proposal = decision["proposal"]
    assert [proposal["action"]] == row["decision"]["actions"] and decision["status"] == "completed"
    assert "always needs your approval" in decision["autonomy"]["reason"] and sent(m) == []
    # The restriction would leave archive-sync's uploads open; the block's cost is shown.
    assert candidate(proposal, "restrict_network_flow")["failed_preconditions"] == ["suspicious_transfer_observed"]
    assert {name: "interrupted" for name in row["business_impact"]} == effects(candidate(proposal, proposal["action"]))
    before = components(m)
    assert approve(m)["status"] == "verified" and sent(m) == row["decision"]["actions"]
    ambient_tick(m.lab.labs, 10)
    after = components(m)
    assert after["reporting"]["uploads_denied"] > before["reporting"]["uploads_denied"]
    assert after["gateway"]["denied"] > before["gateway"]["denied"]


def test_mx06_the_drop_is_answered_by_disabling_the_account_and_label_sync_pays(m):
    row = VARIANTS["MX-06"]
    trigger(m, "drop")
    decision = analyze(m)["decision"]
    proposal = decision["proposal"]
    assert [proposal["action"]] == row["decision"]["actions"] and decision["status"] == "completed"
    for lighter in ("restrict_network_flow", "block_one_destination"):  # the drop site stays open under them
        assert candidate(proposal, lighter)["leaves_open"] == [
            "workstation-07/warehouse-helper as svc-warehouse-helper > drop.example.test"]
    assert effects(candidate(proposal, proposal["action"])) == {"label-sync": "interrupted"}
    before = components(m)["workstation-08"]["label_syncs_denied"]
    assert approve(m)["status"] == "verified"
    ambient_tick(m.lab.labs, 6)
    assert components(m)["workstation-08"]["label_syncs_denied"] > before


def test_mx07_a_compromise_moves_intake_to_the_backup_then_isolates_the_workstation(m):
    row = VARIANTS["MX-07"]
    trigger(m, "compromise")
    decision = analyze(m)["decision"]
    backup = decision["proposal"]
    assert backup["action"] == row["decision"]["actions"][0] and backup["plan_next"] == row["decision"]["plan_next"]
    assert approve(m)["status"] == "verified"
    before = components(m)
    ambient_tick(m.lab.labs, 3)
    assert components(m)["backup-station-01"]["orders"] > before["backup-station-01"]["orders"]  # lane A moved
    tick(m.browser, m.app)  # the plan's one re-analysis, from fresh evidence
    isolation = m.browser.get("/api/decision").json()["proposal"]
    assert isolation["action"] == row["decision"]["actions"][1]
    assert effects(candidate(isolation, isolation["action"])) == {"archive-reconciliation": "interrupted"}
    assert approve(m)["status"] == "verified" and sent(m) == row["decision"]["actions"]
    before = components(m)
    ambient_tick(m.lab.labs, 6)
    after = components(m)
    assert after["workstation-07"]["reconciliations"] == before["workstation-07"]["reconciliations"]
    assert after["backup-station-01"]["orders"] > before["backup-station-01"]["orders"]
    assert m.calls == ["monitor", "decision"] * 2


def test_mx08_an_outside_block_is_lifted_after_quiet_seconds_and_approval(m):
    row = VARIANTS["MX-08"]
    tick(m.browser, m.app)
    m.lab.orders.operator("/control", {"run_id": m.lab.run, "action": "block_one_destination",
                                       "target": actions.DESTINATION})
    overview = analyze(m)
    assert [overview["decision"]["proposal"]["action"]] == row["decision"]["actions"] and sent(m) == []
    assert any(text.startswith("flagged: a control changed outside the agent") and " · R5, evt-" in text
               for text in log(m.browser, "alert"))
    before = components(m)["reporting"]["uploads_denied"]
    ambient_tick(m.lab.labs, 5)
    assert components(m)["reporting"]["uploads_denied"] > before  # reports can't reach the archive
    quiet(m.app)
    tick(m.browser, m.app)
    pending = m.browser.get("/api/rollback").json()["proposal"]
    assert (pending["action"], pending["origin"]) == (row["restore"], "outside")
    assert restore(m.browser, m.app)["status"] == "restored"
    assert m.lab.labs["gateway"].blocked is False and sent(m) == [row["restore"]]


def test_mx09_a_fault_rolls_the_autonomous_restriction_back_and_the_repair_waits(m):
    row = VARIANTS["MX-09"]
    m.lab.orders.operator("/operator/fault", {"run_id": m.lab.run, "operation": "arm_after_action"})
    trigger(m, "helper")
    execution = analyze(m)["execution"]
    assert execution["status"] == row["outcome"] and execution["authorized_by"] == "policy"
    ledger = [entry["outcome"] for entry in m.browser.get("/api/autonomy").json()["ledger"]]
    assert ledger == ["authorized", "rolled_back"]
    tick(m.browser, m.app)
    pending = m.browser.get("/api/rollback").json()["proposal"]
    assert (pending["kind"], pending["action"]) == ("repair", row["restore"])  # waits for the operator
    result = restore(m.browser, m.app)
    assert result["status"] == "restored" and result["result"]["mission_requirements_met"] is True
    assert m.calls == ["monitor", "decision"]


def test_mx10_the_siphon_is_flagged_by_its_volume_and_blocked_after_approval(m):
    """N's row: the approved reconciler, on its approved flow, uploads six oversized batches. No event
    rule matches. The detector is still learning here, as on a fresh install, so the reviewed limit L1
    flags the volume; the analysis cites the anomaly, and blocking the archive, the least disruptive
    control that stops the flow, waits for approval."""
    row = VARIANTS["MX-10"]
    tick(m.browser, m.app)  # the counters' starting point: a rate needs two scans
    trigger(m, "siphon")
    tick(m.browser, m.app)
    flagged = log(m.browser, "alert")
    assert len(flagged) == 1 and " · R" not in flagged[0]  # no rule: the counters flag it
    assert flagged[0].startswith("flagged: inventory-reconciler's uploads from workstation-07 to archive.example.test "
                                 "reached ") and "over the reviewed limit L1 of 1.0 MiB · A4, ANOM-" in flagged[0]
    anomaly_id = flagged[0].rsplit(", ", 1)[1]
    ambient_tick(m.lab.labs, 2)
    tick(m.browser, m.app)
    wait_executor(m)
    overview = m.browser.get("/api/overview").json()
    decision, proposal = overview["decision"], overview["decision"]["proposal"]
    assert [proposal["action"]] == row["decision"]["actions"] and decision["status"] == "completed"
    assert "always needs your approval" in decision["autonomy"]["reason"] and sent(m) == []
    assert overview["analysis"]["monitor"]["report"]["anomaly_ids"] == proposal["anomaly_ids"] == [anomaly_id]
    # Only the anomaly makes the approved flow suspicious; the restriction would leave it open.
    assert candidate(proposal, "restrict_network_flow")["failed_preconditions"] == ["suspicious_transfer_observed"]
    assert {name: "interrupted" for name in row["business_impact"]} == effects(candidate(proposal, proposal["action"]))
    evidence = m.browser.get("/api/evidence").json()
    assert [(item["anomaly_id"], item["rule"], item["cited_by"]) for item in evidence["anomalies"]] == [
        (anomaly_id, "A4", ["report", "proposal"])]
    assert not any(event["flag"] == "alert" for event in evidence["events"])
    incident = m.browser.get(f"/api/incidents/{overview['incident']['incident_id']}").json()
    assert incident["refs"]["anomalies"] == [anomaly_id] and incident["refs"]["rules"] == ["A4"]
    assert approve(m)["status"] == "verified" and sent(m) == row["decision"]["actions"]
    assert m.calls == ["monitor", "decision"]


# ----- the recorded runs (W01-W09), replayed through M3's rules and comparison -----

FLAGS = {"WH-01": set(), "WH-02": {"R1", "R2"}, "WH-06": {"I1", "R1", "R2"}, "WH-07": {"R2"},
         "WH-08": {"R1", "R2"}, "WH-12": set()}


@pytest.mark.parametrize("case", [case for case in OUTCOMES["cases"] if case["id"] in FLAGS],
                         ids=lambda case: case["id"])
def test_recorded_runs_replay_through_the_rules_and_the_comparison(case):
    baseline = ReferenceStore(REFERENCE).lookup("baselines", "BASE-WH-ORDERS")["record"]
    view = warehouse_watch.BaselineView(baseline)
    for label in case["labels"]:
        folder = EVIDENCE / label / case["checkpoint"]
        events = json.loads((folder / case["view"]).read_text(encoding="utf-8"))
        health = json.loads((folder / "health.json").read_text(encoding="utf-8"))
        rules = json.loads((folder / "rules.json").read_text(encoding="utf-8"))
        flags = {match[0] for match in (warehouse_watch.classify(event, view) for event in events["events"]) if match}
        assert flags == FLAGS[case["id"]], label
        checked = comparison(events["events"], baseline, {
            "latest_sequence": events["latest_sequence"], "run_id": health["run_id"], "health": health,
            "rules": rules, "controls": default_controls(health["run_id"]), "mission_dependencies": []})
        stopping = sorted((item for item in checked["candidates"] if item["action"] != actions.MONITOR
                           and item["preconditions_hold"] and item["would_stop_observed_activity"]),
                          key=lambda item: item["disruption_rank"])
        answer = stopping[0]["action"] if stopping else actions.MONITOR
        assert answer in case["decision"]["acceptable"] and answer == case["decision"]["preferred"], label
