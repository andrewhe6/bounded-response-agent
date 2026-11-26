"""The MVP demo matrix offline (M3h): one end-to-end test per row, through the dashboard server.

Each test starts a fresh run on the vendored lab (in process), triggers one row's attack as the
lab's console would, and lets ambient business traffic tick throughout, during execution too:
the lab meters it on `/components` only, so it must never break an analysis or a verification.
Investigation and Response get fake model replies. The fake Response model picks what the instructions
ask for from the comparison, and each row's expected answer comes from the answer key
(`tests/warehouse_evaluation/expected_outcomes.json`), which nothing model-visible reads.
"""

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from product import autonomy
from product import investigation
import server
from integrations.warehouse import actions
from integrations.warehouse import read_tools as warehouse_mcp
from integrations.warehouse import watch as warehouse_watch
from product.response import ResponseRunner, model_free
from fakes import FakeModel, final, settings
from lab_fixture import tick as ambient_tick
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from dashboard import log, quiet, restore, tick
from warehouse_reads import default_controls, model_for
from warehouse_selection import selection
from warehouse_lab import lab  # noqa: F401 - a fixture
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence, comparison, mission_dependencies, reviewed_baseline
from integrations.warehouse.executor import WarehouseExecutor
from warehouse_grants import WarehouseGrantAuthority
from integrations.warehouse.impact import closes
from webapp import deps
from integrations.warehouse import deps as warehouse_deps

REPO = Path(__file__).resolve().parents[2]
REFERENCE = REPO / "reference" / "warehouse_reference.json"
OUTCOMES = json.loads((REPO / "tests" / "warehouse_evaluation" / "expected_outcomes.json").read_text(encoding="utf-8"))
VARIANTS = {row["id"]: row for row in OUTCOMES["variants"]}
EVIDENCE = REPO / "tests" / "warehouse_evidence" / "evidence"


def faithful_choice(evidence, refs):
    """What the Response instructions ask a model for, read from the comparison: the least
    disruptive eligible action that stops every suspicious flow; else the backup that enables the
    isolation, with its plan; else continued monitoring."""
    checked = comparison(evidence.data["events"], reviewed_baseline(refs), {
        "latest_sequence": evidence.data["latest_sequence"], "run_id": evidence.run_id, "health": evidence.health,
        "rules": evidence.rules, "controls": evidence.controls, "mission_dependencies": mission_dependencies(refs),
        "anomalies": evidence.anomalies})
    items = {item["action"]: item for item in checked["candidates"]}
    stopping = [item for item in checked["candidates"] if item["action"] != actions.MONITORING
                and item["preconditions_hold"] and item["executable"] and item["would_stop_observed_activity"]]
    if stopping:
        return min(stopping, key=lambda item: item["disruption_rank"])["action"], {}
    if items["activate_backup"]["enables"]:
        return "activate_backup", {"plan_next": items["activate_backup"]["enables"]}
    return actions.MONITORING, {}


@pytest.fixture(autouse=True)
def generic_engine_agrees(monkeypatch):
    """O7: at every Response a matrix row runs, the declarative engine (tests/support/warehouse_model.py)
    computes the same options, flows, requests and change records as the warehouse's comparison."""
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
    and read; `m.investigation` sets what the fake Investigation reports."""
    lab.run = lab.orders.reset()["run_id"]
    lab.refs.write_bytes(REFERENCE.read_bytes())
    refs = ReferenceStore(lab.refs)
    grants = WarehouseGrantAuthority()
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", lambda: WarehouseEvidence(lab.transport.reader, refs))
    monkeypatch.setattr(warehouse_deps, "WarehouseResponseEvidence",
                        lambda: WarehouseResponseEvidence(lab.transport.reader, refs))
    monkeypatch.setattr(deps, "grant_authority", lambda connector: grants)
    monkeypatch.setattr(warehouse_deps, "WarehouseExecutor", lambda *a, **k: WarehouseExecutor(grants, lab.transport, lab.journal))
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: lab.journal)
    monkeypatch.setattr(deps, "load_settings", settings)
    calls, says = [], {"risk_level": "needs_review", "response_review": True}

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        cited = [item["anomaly_id"] for item in client.evidence.anomalies][:12]  # any the capture froze
        return await InvestigationRunner(model_for(anomaly_ids=cited, **says), client, effective, progress).run(
            run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest, progress):
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        if model_free(report, "warehouse"):  # as run_live_response does: no model unless the checks disagree
            result = await ResponseRunner(None, client, effective).run(report=report, evidence_digest=digest)
            if result["status"] != "needs_model":
                return result
        calls.append("response")
        action, fields = faithful_choice(client.evidence, refs)
        flows = comparison(client.data["events"], reviewed_baseline(refs), {
            "latest_sequence": client.data["latest_sequence"], "run_id": client.run_id,
            "health": client.evidence.health, "rules": client.evidence.rules,
            "controls": client.evidence.controls, "anomalies": client.evidence.anomalies})["suspicious_flows"]
        cited = [event_id for flow in flows if closes(action, flow) for event_id in flow["event_ids"]]
        anomalies = [item["anomaly_id"] for item in client.evidence.anomalies][:12]
        model = FakeModel(final(selection(action, event_ids=cited[-12:] or [client.data["events"][-1]["event_id"]],
                                          anomaly_ids=anomalies, **fields)))
        return await ResponseRunner(model, client, effective, progress).run(report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation)
    monkeypatch.setattr(deps, "run_live_response", fake_response)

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
        yield SimpleNamespace(browser=browser, app=app, lab=lab, calls=calls, investigation=says)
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
    proposal = m.browser.get("/api/response").json()["proposal"]
    exact = {key: proposal[key] for key in ("proposal_id", "action", "target")}
    http_reply = m.browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True})
    assert http_reply.status_code == 200, http_reply.text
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
    assert VARIANTS["MX-01"]["response"]["actions"] == [] and m.calls == []
    assert not log(m.browser, "alert") and m.app.state.watch.status == "watching"
    assert components(m)["order-service"]["accepted"] == 24  # 12 ticks, one order on each lane
    assert m.browser.get("/api/overview").json()["incident"] is None


@pytest.mark.parametrize("row,activity", [("MX-02", "helper"), ("MX-03", "bulk")])
def test_mx02_mx03_exfil_and_burst_are_restricted_by_policy(m, row, activity):
    expected = VARIANTS[row]["response"]["actions"]
    trigger(m, activity)
    overview = analyze(m)
    response, execution = overview["response"], overview["execution"]
    assert [response["proposal"]["action"]] == expected and response["operator_choice"] == "policy"
    assert execution["status"] == "verified" and execution["authorized_by"] == "policy"
    assert sent(m) == expected and m.calls == ["investigation", "response"]
    assert effects(candidate(response["proposal"], expected[0])) == {}  # no business function affected
    # The same attack again: Bounded Response's own verified restriction stopped it, with no model call.
    tick(m.browser, m.app)
    trigger(m, activity)
    tick(m.browser, m.app)
    tick(m.browser, m.app)
    assert m.calls == ["investigation", "response"] and "contained" in log(m.browser, "agent")[-1]


def test_mx02_with_autonomy_switched_off_the_restriction_waits_for_approval(m):
    assert m.browser.post("/api/autonomy", json={"mode": autonomy.OFF}).status_code == 200
    trigger(m, "helper")
    response = analyze(m)["response"]
    assert response["status"] == "completed" and response["proposal"]["action"] == "restrict_network_flow"
    assert response["autonomy"]["reason"] == "Bounded autonomy is switched off" and sent(m) == []
    execution = approve(m)
    assert execution["status"] == "verified" and execution["authorized_by"] == "operator"


def test_mx02_a_failed_gate_check_falls_back_to_approval(m):
    m.investigation.update(risk_level="routine", response_review=False)  # Investigation and the checks disagree
    trigger(m, "helper")
    response = analyze(m)["response"]
    assert response["status"] == "completed" and response["proposal"]["action"] == "restrict_network_flow"
    assert response["autonomy"]["authorized"] is False and "not needs_review" in response["autonomy"]["reason"]
    assert m.calls == ["investigation", "response"] and sent(m) == []  # the checks found a control: model called


def test_mx02_a_second_restriction_within_the_cooldown_waits_for_approval(m):
    trigger(m, "helper")
    assert analyze(m)["execution"]["authorized_by"] == "policy"
    tick(m.browser, m.app)  # past the probes
    quiet(m.app)
    tick(m.browser, m.app)  # Bounded Response proposes the restriction's undo; the operator approves it
    assert m.browser.get("/api/rollback").json()["proposal"]["action"] == "allow_network_flow"
    assert restore(m.browser, m.app)["status"] == "restored"
    tick(m.browser, m.app)  # past the undo's probe
    trigger(m, "helper")  # the attack again, within the policy's 60-second cooldown
    response = analyze(m)["response"]
    assert response["status"] == "completed" and response["proposal"]["action"] == "restrict_network_flow"
    assert response["autonomy"]["reason"].startswith("the cooldown runs until")
    assert sent(m) == ["restrict_network_flow", "allow_network_flow"]  # nothing ran by policy the second time


def test_mx04_a_covered_burst_is_monitored_without_a_response_call(m):
    m.investigation.update(risk_level="routine", response_review=False)
    m.lab.orders.operator("/operator/authorize", {"run_id": m.lab.run})
    trigger(m, "bulk")
    overview = analyze(m)
    proposal = overview["response"]["proposal"]
    assert [proposal["action"]] == VARIANTS["MX-04"]["response"]["actions"]
    assert proposal["selected_by"] == "application" and m.calls == ["investigation"] and sent(m) == []
    assert all("no_covering_change" in item["failed_preconditions"]
               for item in proposal["observed_comparison"]["candidates"] if item["action"] in (
                   "restrict_network_flow", "block_one_destination", "disable_account", "isolate_workstation"))
    assert overview["incident"] is None  # continued monitoring closed it


def test_mx05_the_stager_is_blocked_after_approval_and_reporting_pays_for_it(m):
    row = VARIANTS["MX-05"]
    trigger(m, "stager")
    response = analyze(m)["response"]
    proposal = response["proposal"]
    assert [proposal["action"]] == row["response"]["actions"] and response["status"] == "completed"
    assert "always needs your approval" in response["autonomy"]["reason"] and sent(m) == []
    # The restriction would leave archive-sync's uploads open; the block's cost is shown.
    assert candidate(proposal, "restrict_network_flow")["failed_preconditions"] == ["suspicious_transfer_observed"]
    assert {name: "interrupted" for name in row["business_impact"]} == effects(candidate(proposal, proposal["action"]))
    before = components(m)
    assert approve(m)["status"] == "verified" and sent(m) == row["response"]["actions"]
    ambient_tick(m.lab.labs, 10)
    after = components(m)
    assert after["reporting"]["uploads_denied"] > before["reporting"]["uploads_denied"]
    assert after["gateway"]["denied"] > before["gateway"]["denied"]


def test_mx06_the_drop_is_answered_by_disabling_the_account_and_label_sync_pays(m):
    row = VARIANTS["MX-06"]
    trigger(m, "drop")
    response = analyze(m)["response"]
    proposal = response["proposal"]
    assert [proposal["action"]] == row["response"]["actions"] and response["status"] == "completed"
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
    response = analyze(m)["response"]
    backup = response["proposal"]
    assert backup["action"] == row["response"]["actions"][0] and backup["plan_next"] == row["response"]["plan_next"]
    assert approve(m)["status"] == "verified"
    before = components(m)
    ambient_tick(m.lab.labs, 3)
    assert components(m)["backup-station-01"]["orders"] > before["backup-station-01"]["orders"]  # lane A moved
    tick(m.browser, m.app)  # the plan's one re-analysis, from fresh evidence
    isolation = m.browser.get("/api/response").json()["proposal"]
    assert isolation["action"] == row["response"]["actions"][1]
    assert effects(candidate(isolation, isolation["action"])) == {"archive-reconciliation": "interrupted"}
    assert approve(m)["status"] == "verified" and sent(m) == row["response"]["actions"]
    before = components(m)
    ambient_tick(m.lab.labs, 6)
    after = components(m)
    assert after["workstation-07"]["reconciliations"] == before["workstation-07"]["reconciliations"]
    assert after["backup-station-01"]["orders"] > before["backup-station-01"]["orders"]
    assert m.calls == ["investigation", "response"] * 2


def test_mx08_an_outside_block_is_lifted_after_quiet_seconds_and_approval(m):
    row = VARIANTS["MX-08"]
    tick(m.browser, m.app)
    m.lab.orders.operator("/control", {"run_id": m.lab.run, "action": "block_one_destination",
                                       "target": actions.DESTINATION})
    overview = analyze(m)
    assert [overview["response"]["proposal"]["action"]] == row["response"]["actions"] and sent(m) == []
    assert any(text.startswith("flagged: a control changed outside Bounded Response") and " · R5, evt-" in text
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
    assert m.calls == ["investigation", "response"]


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
                                 "reached ") and ("over the reviewed limit L1 of 1.0 MiB (consistent with T1041, T1020) · A4, ANOM-"
                                                 in flagged[0])
    anomaly_id = flagged[0].rsplit(", ", 1)[1]
    ambient_tick(m.lab.labs, 2)
    tick(m.browser, m.app)
    wait_executor(m)
    overview = m.browser.get("/api/overview").json()
    response, proposal = overview["response"], overview["response"]["proposal"]
    assert [proposal["action"]] == row["response"]["actions"] and response["status"] == "completed"
    assert "always needs your approval" in response["autonomy"]["reason"] and sent(m) == []
    assert overview["analysis"]["investigation"]["report"]["anomaly_ids"] == proposal["anomaly_ids"] == [anomaly_id]
    # Only the anomaly makes the approved flow suspicious; the restriction would leave it open.
    assert candidate(proposal, "restrict_network_flow")["failed_preconditions"] == ["suspicious_transfer_observed"]
    assert {name: "interrupted" for name in row["business_impact"]} == effects(candidate(proposal, proposal["action"]))
    evidence = m.browser.get("/api/evidence").json()
    assert [(item["anomaly_id"], item["rule"], item["cited_by"]) for item in evidence["anomalies"]] == [
        (anomaly_id, "A4", ["report", "proposal"])]
    assert not any(event["flag"] == "alert" for event in evidence["events"])
    incident = m.browser.get(f"/api/incidents/{overview['incident']['incident_id']}").json()
    assert incident["refs"]["anomalies"] == [anomaly_id] and incident["refs"]["rules"] == ["A4"]
    assert approve(m)["status"] == "verified" and sent(m) == row["response"]["actions"]
    assert m.calls == ["investigation", "response"]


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
        stopping = sorted((item for item in checked["candidates"] if item["action"] != actions.MONITORING
                           and item["preconditions_hold"] and item["would_stop_observed_activity"]),
                          key=lambda item: item["disruption_rank"])
        answer = stopping[0]["action"] if stopping else actions.MONITORING
        assert answer in case["response"]["acceptable"] and answer == case["response"]["preferred"], label


def test_mx11_a_borrowed_name_is_named_and_what_would_counter_it_too_but_nothing_runs(m):
    """Lab 3.3.0's masquerade (section T, T5): a process named like the approved reconciler, as the helper's
    account, uploads on the reconciler's approved flow. R1 flags the account, consistent with T1036.005 and T1078;
    with no suspicious transfer no control's precondition holds, so the answer is continued monitoring, and the
    knowledge names executable allowlisting as what the lab doesn't offer. A tag is evidence, never authority."""
    row = VARIANTS["MX-11"]
    trigger(m, "masquerade")
    overview = analyze(m)
    flagged = log(m.browser, "alert")
    assert len(flagged) == 1 and "as svc-warehouse-helper" in flagged[0]
    assert "(consistent with T1036.005, T1078) · R1, evt-" in flagged[0]
    proposal = overview["response"]["proposal"]
    assert [proposal["action"]] == row["response"]["actions"] and sent(m) == []
    for name in ("restrict_network_flow", "block_one_destination", "disable_account"):
        assert candidate(proposal, name)["failed_preconditions"] == ["suspicious_transfer_observed"]
    view = proposal["techniques"]
    assert [item["id"] for item in view["techniques"]] == row["techniques"]
    assert view["options"]["disable_account"]["counters"] == ["T1078"]  # knowledge: it would, yet its check fails
    assert row["not_offered"] in {entry["id"] for item in view["missing"] for entry in item["countermeasures"]}
