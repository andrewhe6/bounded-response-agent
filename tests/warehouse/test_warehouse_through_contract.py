"""The warehouse lab through the contract connector, beside its own connector (O16b, D19).

The lab's agent-contract adapter (lab 3.2.0, vendored in tests/fixtures/warehouse_adapter/) serves
the agent contract over the lab's own API, and manifests/warehouse/ is the warehouse's reviewed
model as data: the same checks, rules, counters and comparison the warehouse connector codes, with
the lab's `workstation_id` read where the adapter puts it, `detail.host`, and the same reviewed
reference byte for byte. Both connectors must agree: the same flags on every recorded event and
edge case, the same comparison on every recorded checkpoint, and the same answers end to end.
The warehouse's Python connector stays.
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import json
import re
from copy import deepcopy
from pathlib import Path

import pytest

from integrations.warehouse import actions, rules
from integrations.warehouse.response import comparison, mission_dependencies
from integrations.warehouse.impact import BaselineView
from integrations.warehouse.reference import WarehouseReferenceStore
from integrations.warehouse.watch import classify
from product.comparison import Model
from comparison_cases import CASES, control_states
from warehouse_checks import WAREHOUSE_CHECKS, WAREHOUSE_COMPUTED
from recorded_events import edge_events, recorded_events
from warehouse_adapter_fixture import FIXTURE, adapter_module, start_adapted_lab
from warehouse_model import ACTIONS, COMPARISON, decisive, state

REPO = Path(__file__).resolve().parents[2]
FOLDER = REPO / "manifests" / "warehouse"
MANIFEST = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
REFERENCES = WarehouseReferenceStore()
BASELINE = REFERENCES.lookup("baselines", "BASE-WH-ORDERS")["record"]
translate = adapter_module().Adapter._event


def adapted(value):
    """The lab's paths as the adapter serves them: `workstation_id` is `detail.host`."""
    if isinstance(value, dict):
        return {("detail.host" if key == "workstation_id" else key): adapted(item) for key, item in value.items()}
    if isinstance(value, list):
        return [adapted(item) for item in value]
    return "detail.host" if value == "workstation_id" else value


def contract_comparison(model):
    """The comparison as the contract connector reads it: the adapter's paths, and no request run in a
    change's scope, since every event of a contract capture belongs to the run its pages name."""
    found = adapted(deepcopy(model))
    found["changes"]["scope"].pop("run_id")
    return found


def test_the_vendored_adapter_matches_its_source():
    record = json.loads((FIXTURE / "SOURCE.json").read_text(encoding="utf-8"))
    assert set(record) == {"repository", "path", "tag", "tag_status", "commit", "sha256_lf"}
    assert record["path"] == "warehouse/adapter/" and re.fullmatch(r"warehouse-v\d+\.\d+\.\d+", record["tag"])
    lab = json.loads((REPO / "tests" / "fixtures" / "warehouse_lab" / "SOURCE.json").read_text(encoding="utf-8"))
    assert (record["tag"], record["commit"]) == (lab["tag"], lab["commit"])
    assert {path.name for path in FIXTURE.iterdir() if path.is_file() and path.name != "SOURCE.json"} == set(
        record["sha256_lf"])
    for name, digest in record["sha256_lf"].items():
        data = (FIXTURE / name).read_bytes()
        assert b"\r\n" not in data and hashlib.sha256(data).hexdigest() == digest, name


def test_the_manifest_is_the_warehouse_model_as_reviewed_data():
    assert MANIFEST["checks"] == adapted(WAREHOUSE_CHECKS) and MANIFEST["computed"] == WAREHOUSE_COMPUTED
    assert MANIFEST["rules"] == rules.DEFAULT_RULES and MANIFEST["comparison"] == contract_comparison(COMPARISON)
    forward = {item["name"]: item for item in MANIFEST["actions"]}
    for action in ACTIONS:
        entry = forward[action["name"]]
        assert (entry["kind"], entry["target"], entry["disruption"]) == (action["kind"], action["target"],
                                                                          action["disruption"])
        assert all(entry.get(key) == adapted(action[key]) for key in ("stops", "needs_suspicious", "requires",
                                                                      "target_observed") if key in action)
        assert actions.REGISTRY[action["name"]].reversal == entry["reversal"]
    # OPT-2: the controls the lab serves only through the adapter are the manifest's own (D81: its flow rate limit
    # may run automatically too); the six options are the warehouse connector's, alike.
    assert {name for name, item in forward.items() if item["autonomy"]} - actions.CONTRACT_ONLY == set(
        actions.AUTONOMY_ELIGIBLE)
    assert set(forward) == set(actions.REGISTRY) - {actions.MONITORING} - {
        name for name, entry in actions.REGISTRY.items() if entry.reverses} | {
        name for name in actions.CONTRACT_ONLY if forward.get(name)}
    # One reviewed reference: the contract connector's copy is the warehouse connector's, byte for byte.
    assert (FOLDER / "reference.json").read_bytes() == (REPO / "reference" / "warehouse_reference.json").read_bytes()


def test_both_connectors_flag_every_recorded_event_and_edge_case_alike(tmp_path, monkeypatch):
    connector = start_adapted_lab(tmp_path, monkeypatch).connector
    assert connector.manifest.pinned and connector.title == "Warehouse lab"
    view, flagged = BaselineView(BASELINE), 0
    events = recorded_events() + edge_events()
    for event in events:
        expected = classify(event, view)
        assert connector.classify(translate(event, {}), BASELINE) == expected, event
        flagged += expected is not None
    assert len(events) > 300 and flagged > 50


@pytest.mark.parametrize("label,events,health,rules_view", CASES, ids=[case[0] for case in CASES])
def test_both_comparisons_agree_on_every_recorded_checkpoint(label, events, health, rules_view):
    # The six options and the repair: the adapter's own controls (OPT-2) are compared in this file's matrix rows.
    native = [action for action in MANIFEST["actions"] if action["name"] not in actions.CONTRACT_ONLY]
    model = Model(MANIFEST["comparison"], native, monitoring=actions.MONITORING, policy_id="POL-WH-RESPONSE")
    translated = [translate(event, {}) for event in events["events"]]
    run, dependencies = health["run_id"], mission_dependencies(REFERENCES)
    for controls, deps in itertools.product(list(control_states(run)), (dependencies, [])):
        context = {"latest_sequence": events["latest_sequence"], "run_id": run, "health": health, "rules": rules_view,
                   "controls": controls, "mission_dependencies": deps, "anomalies": None}
        expected = decisive(comparison(events["events"], BASELINE, deepcopy(context)))
        found = model.compare(translated, BASELINE, {
            "state": state(context), "run_id": run, "latest_sequence": events["latest_sequence"],
            "dependencies": deps, "anomalies": None, "controls": controls})
        assert decisive(found) == expected, (label, controls)


@pytest.fixture
def w(tmp_path, monkeypatch):
    """A dashboard over the contract connector, the adapter and the in-process lab, with fake models:
    the fake Response proposes what the instructions ask for from the comparison."""
    from dataclasses import replace
    from types import SimpleNamespace

    from starlette.testclient import TestClient

    from fakes import FakeModel, final, final_report, proposal, settings
    from integrations.contract import tools as contract_tools
    from product import investigation
    from product.response import ResponseRunner, model_free
    from product.investigation import InvestigationRunner
    from product.runtime_store import RuntimeJournal
    from contract_dashboard import faithful
    from dashboard import tick
    from webapp import create_app, deps

    env = start_adapted_lab(tmp_path, monkeypatch)
    journal, calls = RuntimeJournal(tmp_path / "journal"), []
    says = {"risk_level": "needs_review", "response_review": True}  # what the fake Investigation reports
    from lab_fixture import tick as ambient_tick

    # Ambient business traffic ticks after every request the adapter makes, during analyses and
    # executions too, as in the warehouse connector's matrix: it must never break either.
    lab_call = env.module.lab_call

    def busy(url, body=None, token=None):
        answer = lab_call(url, body, token)
        ambient_tick(env.labs)
        return answer
    monkeypatch.setattr(env.module, "lab_call", busy)

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        report = final_report(event_ids=[client.evidence.data["events"][-1]["event_id"]],
                              reference_ids=["BASE-WH-ORDERS"], **says)
        return await InvestigationRunner(FakeModel(report), client, investigation.capped(replace(settings(), max_api_rounds=8)),
                                   progress).run(run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest, progress):
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        if model_free(report, "contract"):
            result = await ResponseRunner(None, client, effective).run(report=report, evidence_digest=digest)
            if result["status"] != "needs_model":
                return result
        calls.append("response")
        action, target, cited = faithful(env.connector, client.evidence)
        fields = {}
        if action == actions.MONITORING:  # nothing stops it all: the backup that enables the isolation, with its plan
            evidence = client.evidence
            checked = env.connector.comparison(evidence.data["events"], BASELINE, {
                "latest_sequence": evidence.data["latest_sequence"], "run_id": evidence.run_id,
                "health": evidence.health, "controls": evidence.controls, "mission_dependencies": [],
                "anomalies": evidence.anomalies})
            backup = next(item for item in checked["candidates"] if item["action"] == "activate_backup")
            if backup["enables"] and backup["preconditions_hold"]:
                action, target, fields = "activate_backup", backup["target"], {"plan_next": backup["enables"]}
        chosen = proposal(action=action, target=target, event_ids=cited,
                          reference_ids=["BASE-WH-ORDERS", "POL-WH-RESPONSE"], **fields)
        chosen["other_options"] = [{"action": other, "would_stop": "Synthetic", "why_not": f"Synthetic impact of {other}"}
                                  for other in env.connector.profile.actions if other != action]
        return await ResponseRunner(FakeModel(final(chosen)), client, effective, progress).run(
            report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation)
    monkeypatch.setattr(deps, "run_live_response", fake_response)
    monkeypatch.setattr(deps, "load_settings", settings)
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)
    app = create_app(watch_loop=False, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    contract_tools.captures._captures.clear()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        tick(browser, app)
        yield SimpleNamespace(browser=browser, app=app, env=env, calls=calls, tick=tick, says=says)
    contract_tools.captures._captures.clear()


def step(w, activity):
    run = w.env.labs["orders"].run_id
    return w.env.request("http://orders:8001/operator/step", {"run_id": run, "activity": activity}, True)


def test_mx01_through_the_adapter_ambient_traffic_is_never_analyzed(w):
    from lab_fixture import tick as ambient_tick

    for _ in range(3):
        ambient_tick(w.env.labs, 3)
        w.tick(w.browser, w.app)
    assert w.calls == [] and w.app.state.watch.pending == []


@pytest.mark.parametrize("row,activity,action,policy", [
    ("MX-02", "helper", "restrict_network_flow", True),
    ("MX-03", "bulk", "restrict_network_flow", True),
    # OPT-2 (lab 3.5.0): the adapter offers controls the course's six don't, and each of these is less disruptive than
    # the warehouse connector's answer: the stager's staged export quarantined (not the whole archive blocked), and the
    # helper's sessions on workstation-07 ended (not its account disabled, which stops the label sync too).
    ("MX-05", "stager", "quarantine_export", False),
    ("MX-06", "drop", "end_sessions", False)])
def test_matrix_rows_through_the_adapter_get_the_warehouse_connectors_answers(w, row, activity, action, policy):
    """The warehouse connector's tier and verification for its rows in test_matrix.py; its answer too, unless one of
    the adapter's own controls stops the same activity with less disruption."""
    from lab_fixture import tick as ambient_tick
    from contract_dashboard import analyze, approve

    ambient_tick(w.env.labs, 2)
    step(w, activity)
    overview = analyze(w)
    proposal_ = overview["response"]["proposal"]
    assert proposal_ is not None and proposal_["action"] == action, (row, overview["response"])
    if policy:
        assert overview["response"]["operator_choice"] == "policy"
        execution = overview["execution"]
    else:
        assert overview["execution"]["status"] != "verified"
        execution = approve(w)
    assert execution["status"] == "verified", (row, execution)
    assert execution["authorized_by"] == ("policy" if policy else "operator")
    controls, more = w.env.labs["orders"].controls(), w.env.labs["orders"].more_controls()
    applied = {"restrict_network_flow": controls["flow"]["restricted"], "block_one_destination":
               controls["destination"]["blocked"], "disable_account": not controls["account"]["enabled"],
               "quarantine_export": more["export"]["quarantined"], "end_sessions": more["sessions"]["ended"]}
    assert applied[action] is True and w.calls == ["investigation", "response"]


def test_mx04_through_the_adapter_a_covered_burst_is_monitored_without_a_response_call(w):
    from contract_dashboard import analyze

    w.says.update(risk_level="routine", response_review=False)
    w.env.request("http://orders:8001/operator/authorize", {"run_id": w.env.labs["orders"].run_id}, True)
    step(w, "bulk")
    overview = analyze(w)
    proposal_ = overview["response"]["proposal"]
    assert proposal_ is not None, (overview["response"], overview["analysis"])
    assert proposal_["action"] == actions.MONITORING and proposal_["selected_by"] == "application", overview["response"]
    assert all("no_covering_change" in item["failed_preconditions"]
               for item in proposal_["observed_comparison"]["candidates"] if item["action"] in (
                   "restrict_network_flow", "block_one_destination", "disable_account", "isolate_workstation"))
    assert w.calls == ["investigation"]


def test_mx09_through_the_adapter_a_fault_rolls_the_restriction_back_and_the_repair_waits(w):
    from dashboard import restore

    w.env.request("http://orders:8001/operator/fault", {"run_id": w.env.labs["orders"].run_id,
                                                        "operation": "arm_after_action"}, True)
    step(w, "helper")
    from contract_dashboard import analyze

    execution = analyze(w)["execution"]
    assert execution["status"] == "rolled_back" and execution["authorized_by"] == "policy", execution
    ledger = [entry["outcome"] for entry in w.browser.get("/api/autonomy").json()["ledger"]]
    assert ledger == ["authorized", "rolled_back"]
    w.tick(w.browser, w.app)
    pending = w.browser.get("/api/rollback").json()["proposal"]
    assert pending and (pending["kind"], pending["action"]) == ("repair", "restart_order_service"), pending
    result = restore(w.browser, w.app)
    assert result["status"] == "restored", result
    assert w.env.labs["orders"].controls()["flow"]["restricted"] is False and w.calls == ["investigation", "response"]


def test_mx08_through_the_adapter_an_outside_block_is_lifted_after_quiet_seconds_and_approval(w):
    from contract_dashboard import analyze
    from dashboard import log, quiet, restore

    run = w.env.labs["orders"].run_id
    w.env.request("http://orders:8001/control", {"run_id": run, "action": "block_one_destination",
                                                 "target": "archive.example.test"}, True)
    overview = analyze(w)
    assert overview["response"]["proposal"]["action"] == actions.MONITORING, overview["response"]
    assert any(text.startswith("flagged: a control changed outside Bounded Response") and " · R5, evt-" in text
               for text in log(w.browser, "alert")), log(w.browser)
    quiet(w.app)
    w.tick(w.browser, w.app)
    pending = w.browser.get("/api/rollback").json()["proposal"]
    assert pending and (pending["action"], pending["origin"]) == ("unblock_one_destination", "outside"), pending
    assert restore(w.browser, w.app)["status"] == "restored"
    assert w.env.labs["gateway"].blocked is False


def test_mx10_through_the_adapter_the_siphon_is_flagged_by_its_volume_and_blocked_after_approval(w):
    """No rule matches the approved reconciler on its approved flow; the reviewed limit L1 on the
    lab's counters flags the volume, and the block waits for approval, as through the lab's own connector."""
    from contract_dashboard import analyze, approve
    from dashboard import log

    w.tick(w.browser, w.app)  # the counters' starting point: a rate needs two scans
    step(w, "siphon")
    w.tick(w.browser, w.app)
    flagged = log(w.browser, "alert")
    assert len(flagged) == 1 and " · R" not in flagged[0], flagged
    assert "over the reviewed limit L1 of 1.0 MiB (consistent with T1041, T1020) · A4, ANOM-" in flagged[0], flagged
    overview = analyze(w)
    response, proposal_ = overview["response"], overview["response"]["proposal"]
    assert proposal_["action"] == "block_one_destination" and response["status"] == "completed", response
    assert "always needs your approval" in response["autonomy"]["reason"]
    assert approve(w)["status"] == "verified" and w.env.labs["gateway"].blocked is True
    assert w.calls == ["investigation", "response"]


def test_mx07_through_the_adapter_a_compromise_moves_intake_then_isolates(w):
    """The two-step plan: the backup intake first, then, from fresh evidence, the isolation it enables."""
    from contract_dashboard import analyze, approve

    step(w, "compromise")
    backup = analyze(w)["response"]["proposal"]
    assert backup["action"] == "activate_backup" and backup["plan_next"] == "isolate_workstation", backup
    assert approve(w)["status"] == "verified"
    w.tick(w.browser, w.app)  # the plan's one re-analysis
    isolation = w.browser.get("/api/response").json()["proposal"]
    assert isolation["action"] == "isolate_workstation", isolation
    assert approve(w)["status"] == "verified"
    controls = w.env.labs["orders"].controls()
    assert controls["order_intake"]["active"] == "backup-station-01" and controls["workstation"]["connected"] is False
    assert w.calls == ["investigation", "response"] * 2


def test_the_adapter_passes_the_system_check(tmp_path, monkeypatch):
    from integrations.contract.conformance import verify as verify_system

    env = start_adapted_lab(tmp_path, monkeypatch)
    step_run = env.labs["orders"].run_id
    env.request("http://orders:8001/operator/step", {"run_id": step_run, "activity": "orders"}, True)
    results = verify_system(env.settings, env.connector.client, env.connector.manifest)
    assert [check for check in results if check.status != "OK"] == [], results


def test_the_adapter_serves_the_lab_to_the_contract_connector(tmp_path, monkeypatch):
    env = start_adapted_lab(tmp_path, monkeypatch)
    connector = env.connector
    scan = connector.scanner().scan(connector.reader())
    assert scan["healthy"] is True and scan["run_id"] == env.labs["orders"].run_id
    env.request("http://orders:8001/operator/step", {"run_id": env.labs["orders"].run_id, "activity": "helper"}, True)
    scan = connector.scanner().scan(connector.reader())
    flags = [found[0] if found else None for found in (connector.classify(event, BASELINE) for event in scan["new"])]
    assert "R1" in flags and "R2" in flags
    evidence = asyncio.run(connector.capture(15))
    checked = connector.comparison(evidence.data["events"], BASELINE, {
        "latest_sequence": evidence.data["latest_sequence"], "run_id": evidence.run_id, "health": evidence.health,
        "controls": evidence.controls, "mission_dependencies": [], "anomalies": None})
    best = min((item for item in checked["candidates"] if item["action"] != actions.MONITORING
                and item["preconditions_hold"] and item["would_stop_observed_activity"]),
               key=lambda item: item["disruption_rank"])
    assert best["action"] == "restrict_network_flow"  # what the warehouse connector proposes for a helper step


def test_an_undo_whose_path_another_control_still_closes_is_checked_by_its_own_effect(w):
    """FIX-12: found live (LIVE-3), the helper's account enabled again read "unverified" because its check probed
    the helper's path, which the archive's block still closed. Now its own effect is its check, and it says why."""
    from contract_dashboard import analyze, approve
    from dashboard import restore

    run = w.env.labs["orders"].run_id
    w.env.request("http://orders:8001/control", {"run_id": run, "action": "block_one_destination",
                                                 "target": "archive.example.test"}, True)
    analyze(w)  # the outside block is flagged (R5) and monitored
    step(w, "drop")
    overview = analyze(w)
    assert overview["response"]["proposal"]["action"] == "end_sessions", overview["response"]  # OPT-2, as MX-06
    assert approve(w)["status"] == "verified"
    w.tick(w.browser, w.app)
    account = next(item for item in w.browser.get("/api/rollback").json()["candidates"]
                   if item["action"] == "allow_sessions")
    reply = w.browser.post("/api/rollback/request", json={key: account[key] for key in ("key", "action", "target")})
    assert reply.status_code in (200, 202), reply.text
    result = restore(w.browser, w.app)
    assert result["status"] == "restored", result
    assert result["message"] == ("Its control lifted, and the mission holds; the path stays closed by "
                                 "block_one_destination.")
    assert result["result"]["held_by"] == ["block_one_destination"]
    controls, more = w.env.labs["orders"].controls(), w.env.labs["orders"].more_controls()
    assert more["sessions"]["ended"] is False and controls["destination"]["blocked"] is True


def chosen(w, action: str, target: str) -> dict:
    """The operator picks another option of the comparison trusted code checked (Q13), and it waits for approval."""
    proposal_ = w.browser.get("/api/response").json()["proposal"]
    reply = w.browser.post("/api/response/choose", json={"proposal_id": proposal_["proposal_id"], "action": action,
                                                         "target": target})
    assert reply.status_code == 200, reply.text
    return reply.json()["proposal"]


def approved(w, proposal_: dict, **extra) -> tuple[int, dict | None]:
    exact = {key: proposal_[key] for key in ("proposal_id", "action", "target")}
    reply = w.browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True, **extra})
    if reply.status_code != 200:
        return reply.status_code, reply.json()
    w.browser.portal.call(lambda: w.app.state.executor_task)
    return 200, w.browser.get("/api/overview").json()["execution"]


def test_opt2_the_helpers_flow_rate_limited_through_the_adapter_and_the_gateways_own_lift_is_no_outside_change(w):
    """OPT-2 (lab 3.5.0, D81): the flow rate limit is an option beside the restriction, on the same flow, verified by the
    helper's probe; the gateway lifts it by itself, and that lift is never flagged as a change made outside."""
    from contract_dashboard import analyze
    from lab_fixture import tick as ambient_tick

    assert w.browser.post("/api/autonomy", json={"mode": "approval_only"}).status_code == 200
    ambient_tick(w.env.labs, 2)
    step(w, "helper")
    overview = analyze(w)
    candidates = {item["action"]: item for item in overview["response"]["proposal"]["observed_comparison"]["candidates"]}
    limit = candidates["rate_limit_flow"]
    assert limit["would_stop_observed_activity"] and limit["target"] == actions.FLOW
    assert limit["disruption_rank"] >= candidates["restrict_network_flow"]["disruption_rank"]  # the restriction first
    assert list(candidates).index("restrict_network_flow") < list(candidates).index("rate_limit_flow")
    proposal_ = chosen(w, "rate_limit_flow", actions.FLOW)
    assert proposal_["gate"]["outcome"] == "approval"
    status, execution = approved(w, proposal_)
    assert status == 200 and execution["status"] == "verified", execution
    held = w.env.labs["orders"].more_controls()["flow_rate_limit"]
    assert held["limited"] is True and held["id"] == actions.FLOW
    lift = {"event_type": "control_changed", "source_asset": "gateway", "outcome": "observed",
            "detail": {"action": "lift_flow_rate_limit", "target": actions.FLOW}}
    assert w.env.connector.classify(lift, BASELINE) is None
    assert classify(lift, BaselineView(BASELINE)) is None  # the warehouse connector reads the same pack
    applied = {**lift, "detail": {"action": "rate_limit_flow", "target": actions.FLOW}}
    assert w.env.connector.classify(applied, BASELINE)[0] == "R5"  # one applied outside Bounded Response still is
    assert w.env.connector.classify({**lift, "source_asset": "coordinator"}, BASELINE)[0] == "R5"


def test_opt7_the_staged_export_is_wiped_only_once_quarantined_and_only_with_the_acknowledgement(w):
    """OPT-7 (D74, lab 3.5.0): the wipe has no undo. It is no option until the quarantine holds; then a person may
    choose it, approve it only with the acknowledgement, and it is verified, with no undo offered."""
    from contract_dashboard import analyze, approve

    step(w, "stager")
    overview = analyze(w)
    candidates = {item["action"]: item for item in overview["response"]["proposal"]["observed_comparison"]["candidates"]}
    wipe = candidates["wipe_staged_export"]
    assert not wipe["preconditions_hold"] and wipe["failed_preconditions"] == ["required_step_not_in_effect"]
    assert wipe["disruption_rank"] == max(item["disruption_rank"] for item in candidates.values())  # ranks last
    assert overview["response"]["proposal"]["action"] == "quarantine_export"
    assert approve(w)["status"] == "verified"
    step(w, "stager")  # refused by the quarantine
    overview = analyze(w)
    wipe = next(item for item in overview["response"]["proposal"]["observed_comparison"]["candidates"]
                if item["action"] == "wipe_staged_export")
    assert wipe["preconditions_hold"] and not wipe["would_stop_observed_activity"]  # a person's choice, never a pick
    assert overview["response"]["proposal"]["action"] != "wipe_staged_export"
    proposal_ = chosen(w, "wipe_staged_export", "workstation-07/stock-export")
    assert proposal_["gate"]["outcome"] == "approval" and "can't be undone" in proposal_["gate"]["reason"]
    status, answer = approved(w, proposal_)
    assert status == 409 and answer["acknowledge"] is True
    assert w.env.labs["orders"].more_controls()["export"]["wiped"] is False
    status, execution = approved(w, proposal_, acknowledged=True)
    assert status == 200 and execution["status"] == "verified", execution
    assert w.env.labs["orders"].more_controls()["export"] == {"id": "workstation-07/stock-export", "quarantined": True,
                                                              "wiped": True}
    w.tick(w.browser, w.app)
    assert "wipe_staged_export" not in {item["action"] for item in w.browser.get("/api/rollback").json()["candidates"]}
