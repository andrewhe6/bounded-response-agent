"""Bounded autonomy (M3g, decision D11): the gate, the policy grant, the kill switch and the switch.

Offline: the vendored lab runs in process, and Monitor and Decision get fake model replies.
"""

import asyncio
import json
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from product import autonomy
from product import monitor
import server
from integrations.warehouse import actions
from integrations.warehouse import read_tools as warehouse_mcp
from product.agent_store import AgentStore
from product.decision import DecisionRunner
from product.monitor import MonitorRunner
from product.reference_store import ReferenceStore
from product.runtime_store import RuntimeJournal
from fakes import FakeModel, final, settings
from test_dashboard_watch import log, tick
from test_warehouse import model_for
from test_warehouse_decision import selection
from test_warehouse_executor import lab  # noqa: F401 - the vendored lab in process
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.decision import WarehouseDecisionEvidence, reviewed_baseline
from integrations.warehouse.executor import WarehouseExecutor
from integrations.warehouse.grant import WarehouseGrantAuthority
from integrations.warehouse.impact import closes, suspicious_flows
from webapp import deps
from integrations.warehouse import deps as warehouse_deps
from warehouse_e2e import propose

REFERENCE = Path(__file__).resolve().parents[1] / "reference" / "warehouse_reference.json"
POLICY = next(record for record in json.loads(REFERENCE.read_text(encoding="utf-8"))["response_policies"]
              if record["id"] == "POL-WH-RESPONSE")
NOW = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)
RESTRICT = "restrict_network_flow"


# ----- the gate, pure -----

def candidate(action=RESTRICT, **changes):
    entry = actions.REGISTRY[action]
    return {"action": action, "target": entry.target, "disruption_rank": entry.rank, "preconditions_hold": True,
            "failed_preconditions": [], "executable": True, "would_stop_observed_activity": True,
            "leaves_open": [], **changes}


def gate_inputs(**changes):
    """Inputs on which every check passes; `changes` breaks one."""
    others = [candidate(name, would_stop_observed_activity=False) for name in ("continue_monitoring",)]
    proposal = {"action": RESTRICT, "target": actions.FLOW,
                "observed_comparison": {"candidates": others + [candidate()], "full_run_in_window": True,
                                        "mission": {"mission_supported": True}}}
    inputs = {"mode": autonomy.ON, "store_available": True, "policy": deepcopy(POLICY), "policy_pinned": True,
              "proposal": proposal, "report": {"risk_level": "needs_review"}, "current": True,
              "executing": False, "ledger": [], "now": NOW, "catalog": actions}
    inputs.update(changes)
    return inputs


def test_every_check_passes_on_eligible_current_evidence():
    result = autonomy.gate(**gate_inputs())
    assert result["authorized"] is True and result["reason"] is None
    assert [item["check"] for item in result["checks"]] == list(autonomy.CHECKS)
    assert all(item["passed"] for item in result["checks"])


def broken(name):
    """Gate inputs with exactly the named check failing."""
    inputs = gate_inputs()
    item = inputs["proposal"]["observed_comparison"]["candidates"][-1]
    if name == "mode":
        inputs["mode"] = autonomy.OFF
    elif name == "policy_pinned":
        inputs["policy_pinned"] = False
    elif name == "review_due":
        inputs["now"] = datetime(2027, 2, 16, tzinfo=timezone.utc)
    elif name == "action_eligible":
        inputs["policy"]["autonomy"]["eligible_actions"] = ["disable_account"]
    elif name == "eligible_now":
        item.update(preconditions_hold=False, failed_preconditions=["mission_healthy"])
    elif name == "stops_activity":
        item.update(would_stop_observed_activity=False, leaves_open=["a > b"])
    elif name == "least_disruptive":
        # A cheaper candidate (rank 0 is monitoring, so give the restriction a lighter rival) stops it too.
        inputs["proposal"]["observed_comparison"]["candidates"].insert(0, candidate(
            "continue_monitoring", disruption_rank=0, would_stop_observed_activity=True))
    elif name == "monitor_needs_review":
        inputs["report"] = {"risk_level": "routine"}
    elif name == "evidence_current":
        inputs["current"] = False
    elif name == "mission_healthy":
        inputs["proposal"]["observed_comparison"]["mission"]["mission_supported"] = False
    elif name == "nothing_executing":
        inputs["executing"] = True
    elif name == "budget":
        inputs["ledger"] = [{"at": (NOW - timedelta(seconds=seconds)).isoformat(), "proposal_id": f"DEC-{seconds}",
                             "action": RESTRICT, "outcome": "authorized"} for seconds in (800, 500, 300)]
    elif name == "cooldown":
        inputs["ledger"] = [{"at": (NOW - timedelta(seconds=30)).isoformat(), "proposal_id": "DEC-1",
                             "action": RESTRICT, "outcome": "authorized"}]
    return inputs


@pytest.mark.parametrize("name", autonomy.CHECKS)
def test_each_failed_check_declines_and_says_why(name):
    result = autonomy.gate(**broken(name))
    failed = [item["check"] for item in result["checks"] if not item["passed"]]
    assert result["authorized"] is False and failed == [name]
    assert result["reason"] == next(item["detail"] for item in result["checks"] if item["check"] == name)


def test_the_registry_and_the_policy_must_both_name_the_action():
    assert actions.AUTONOMY_ELIGIBLE == {RESTRICT} and autonomy.eligible_actions(POLICY, actions) == [RESTRICT]
    widened = deepcopy(POLICY)
    widened["autonomy"]["eligible_actions"] = [RESTRICT, "isolate_workstation"]
    assert autonomy.eligible_actions(widened, actions) == [RESTRICT]  # the policy alone can't widen it
    for action in ("block_one_destination", "allow_network_flow", "restart_order_service"):
        assert "always needs your approval" in autonomy.policy_refusal(action, POLICY, NOW.date(), actions)
    assert autonomy.policy_refusal(RESTRICT, POLICY, NOW.date(), actions) is None


def test_the_ledger_sets_budget_and_cooldown():
    ledger = [{"at": (NOW - timedelta(seconds=seconds)).isoformat(), "proposal_id": "DEC", "action": RESTRICT,
               "outcome": outcome} for seconds, outcome in ((1000, "authorized"), (400, "authorized"),
                                                           (390, "verified"), (20, "authorized"))]
    seen = autonomy.usage(POLICY, ledger, NOW)
    assert seen["used"] == 2 and seen["limit"] == 3 and seen["window_seconds"] == 900
    assert seen["cooldown_until"] == (NOW + timedelta(seconds=40)).isoformat()
    assert autonomy.usage(POLICY, [], NOW)["cooldown_until"] is None


def test_the_stored_switch_is_on_for_a_fresh_store_and_off_without_one():
    store = AgentStore.in_memory()
    assert autonomy.stored_mode(store) == autonomy.ON
    store.set_setting(autonomy.SETTING, autonomy.OFF)
    assert autonomy.stored_mode(store) == autonomy.OFF
    store.set_setting(autonomy.SETTING, "anything else")
    assert autonomy.stored_mode(store) == autonomy.OFF
    assert autonomy.stored_mode(AgentStore(None)) == autonomy.OFF


# ----- the policy grant and the kill switch -----

def test_a_policy_grant_needs_the_switch_at_issue_and_again_at_consume(lab):
    async def run():
        proposal, report, evidence = await propose(lab, RESTRICT)
        grants = WarehouseGrantAuthority()
        assert await grants.issue(proposal, report, evidence, kind="policy") is None  # no switch set
        switch = {"on": True}
        grants.autonomy_allowed = lambda: switch["on"]
        grant = await grants.issue(proposal, report, evidence, kind="policy")
        assert grant is not None and grants.kind(grant) == "policy"
        switch["on"] = False  # the operator switches autonomy off before the control is dispatched
        assert not await grants.consume(grant, proposal, report, evidence)
        # A human grant doesn't depend on the switch, and an unknown kind gets nothing.
        human = await grants.issue(proposal, report, evidence)
        assert grants.kind(human) == "human" and await grants.consume(human, proposal, report, evidence)
        assert await grants.issue(proposal, report, evidence, kind="model") is None
        # A policy grant is spent once; a replay is refused.
        switch["on"] = True
        grant = await grants.issue(proposal, report, evidence, kind="policy")
        assert await grants.consume(grant, proposal, report, evidence)
        assert not await grants.consume(grant, proposal, report, evidence)
    asyncio.run(run())


def test_a_policy_grant_runs_only_its_own_proposal(lab):
    async def run():
        proposal, report, evidence = await propose(lab, RESTRICT)
        other, other_report, other_evidence = await propose(lab, RESTRICT)  # a second analysis
        grants = WarehouseGrantAuthority()
        grants.autonomy_allowed = lambda: True
        grant = await grants.issue(proposal, report, evidence, kind="policy")
        assert other["proposal_id"] != proposal["proposal_id"]
        assert not await grants.consume(grant, other, other_report, other_evidence)
        assert not await grants.consume(grant, proposal, report, evidence)  # one try, then it is spent
    asyncio.run(run())


def test_no_policy_grant_for_an_action_autonomy_may_not_run(lab):
    async def run():
        proposal, report, evidence = await propose(lab, "block_one_destination")
        grants = WarehouseGrantAuthority()
        grants.autonomy_allowed = lambda: True
        assert await grants.issue(proposal, report, evidence, kind="policy") is None
        assert await grants.issue(proposal, report, evidence) is not None
    asyncio.run(run())


def test_the_kill_switch_mid_flight_stops_the_executor_before_any_write(lab):
    async def run():
        proposal, report, evidence = await propose(lab, RESTRICT)
        grants = WarehouseGrantAuthority()
        switch = {"on": True}
        grants.autonomy_allowed = lambda: switch["on"]
        grant = await grants.issue(proposal, report, evidence, kind="policy")
        executor = WarehouseExecutor(grants, lab.transport, lab.journal)
        switch["on"] = False
        return await executor.execute(grant, proposal, report, evidence)
    result = asyncio.run(run())
    assert result["status"] == "denied" and result["reason"] == "denied_grant"
    assert lab.transport.sent == []


# ----- through the dashboard -----

@pytest.fixture
def autonomous(lab, monkeypatch):
    """The dashboard on the lab's three helper steps; Monitor finds they need review, and Decision's
    fake model answers from a queue of actions, citing transfers on the flows the action closes."""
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
    calls, choices = [], []

    async def fake_monitor(client, run_id, minutes, progress):
        calls.append("monitor")
        effective = monitor.capped(replace(settings(), max_api_rounds=8))
        model = model_for(risk_level="needs_review", decision_review=True,
                          assessment="Unapproved helper uploads reached the archive.")
        return await MonitorRunner(model, client, effective, progress).run(run_id=run_id, minutes=minutes)

    async def fake_decision(client, report, digest, progress):
        calls.append("decision")
        effective = monitor.capped(replace(settings(), max_api_rounds=8))
        action = choices.pop(0) if choices else RESTRICT
        flows = suspicious_flows(client.data["events"], reviewed_baseline(refs))
        cited = [event_id for flow in flows if closes(action, flow) for event_id in flow["event_ids"]]
        model = FakeModel(final(selection(action, event_ids=cited[-12:] or ["evt-000001"])))
        return await DecisionRunner(model, client, effective, progress).run(report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_monitor", fake_monitor)
    monkeypatch.setattr(deps, "run_live_decision", fake_decision)
    app = server.create_app(watch_loop=False)
    app.state.watch.reader = lab.transport.reader
    warehouse_mcp.captures.clear()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield browser, app, calls, choices
    warehouse_mcp.captures.clear()


def audits(lab, kind):
    path = lab.journal.directory / "audit.jsonl"
    return [entry for entry in (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())
            if entry["event_type"] == kind]


def analyze(browser, app):
    tick(browser, app)  # the helper steps are flagged
    tick(browser, app)  # settled: one automatic analysis
    task = getattr(app.state, "executor_task", None)
    if task is not None and not task.done():
        browser.portal.call(lambda: task)


def test_an_eligible_restriction_runs_by_policy_and_is_verified(lab, autonomous):
    browser, app, calls, _ = autonomous
    assert browser.get("/api/overview").json()["autonomy"]["mode"] == autonomy.ON  # on by default
    analyze(browser, app)
    assert calls == ["monitor", "decision"]
    overview = browser.get("/api/overview").json()
    decision, execution = overview["decision"], overview["execution"]
    assert decision["status"] == "reviewed" and decision["operator_choice"] == "policy"
    assert decision["autonomy"]["authorized"] is True and len(decision["autonomy"]["checks"]) == len(autonomy.CHECKS)
    assert execution["status"] == "verified" and execution["authorized_by"] == "policy"
    assert [operation for operation, _ in lab.transport.sent if operation in actions.REGISTRY] == [RESTRICT]
    # Audited with its checks; the ledger holds the authorization and the outcome.
    authorized = audits(lab, "autonomy_authorized")
    assert len(authorized) == 1 and authorized[0]["subject_id"] == decision["proposal"]["proposal_id"]
    details = json.loads(authorized[0]["details"])
    assert details["grant"] == "policy" and details["checks"] == list(autonomy.CHECKS)
    assert not audits(lab, "warehouse_decision_approved")  # no operator approval was involved
    ledger = browser.get("/api/autonomy").json()["ledger"]
    assert [entry["outcome"] for entry in ledger] == ["authorized", "verified"]
    assert overview["autonomy"]["used"] == 1 and overview["autonomy"]["cooldown_until"] is not None
    # The incident's pipeline says who authorized it, and the log says so too.
    incident = browser.get(f"/api/incidents/{overview['incident']['incident_id']}").json()
    assert {"authorized", "executing", "verified"} <= set(incident["stages"]) and "approved" not in incident["stages"]
    assert any("bounded autonomy authorized it by policy" in text for text in log(browser, "alert"))
    # Its undo still needs the operator: the restriction is an agent control the undo can name.
    assert RESTRICT in app.state.dashboard.agent_controls


def test_a_block_is_never_run_by_policy(lab, autonomous):
    browser, app, calls, choices = autonomous
    choices.append("block_one_destination")
    analyze(browser, app)
    decision = browser.get("/api/overview").json()["decision"]
    assert decision["status"] == "completed" and decision["operator_choice"] is None
    assert decision["autonomy"]["authorized"] is False and "always needs your approval" in decision["autonomy"]["reason"]
    assert lab.transport.sent == [] and not audits(lab, "autonomy_authorized")


def test_switched_off_the_restriction_waits_for_approval_and_the_choice_persists(lab, autonomous):
    browser, app, calls, _ = autonomous
    for body in ({"mode": "on"}, {"mode": autonomy.OFF, "x": 1}, {}):
        assert browser.post("/api/autonomy", json=body).status_code == 400
    off = browser.post("/api/autonomy", json={"mode": autonomy.OFF})
    assert off.status_code == 200 and off.json()["mode"] == autonomy.OFF and off.json()["recorded"] is True
    assert json.loads(audits(lab, "autonomy_mode_changed")[0]["details"]) == {
        "from": autonomy.ON, "to": autonomy.OFF, "by": "operator"}
    assert app.state.store.get_setting(autonomy.SETTING) == autonomy.OFF
    analyze(browser, app)
    decision = browser.get("/api/overview").json()["decision"]
    assert decision["status"] == "completed" and decision["proposal"]["action"] == RESTRICT
    assert decision["autonomy"]["reason"] == "bounded autonomy is switched off"
    assert lab.transport.sent == [] and "bounded autonomy switched off" in " ".join(log(browser, "agent"))
    assert browser.post("/api/autonomy", json={"mode": autonomy.ON}).json()["mode"] == autonomy.ON
    assert app.state.store.get_setting(autonomy.SETTING) == autonomy.ON


def test_without_a_store_autonomy_is_off_and_cannot_be_switched_on(tmp_path, monkeypatch):
    monkeypatch.setattr(deps, "open_store", lambda: AgentStore(None))
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: RuntimeJournal(tmp_path))
    app = server.create_app(watch_loop=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        view = browser.get("/api/overview").json()["autonomy"]
        assert view["mode"] == autonomy.OFF and view["on"] is False and view["store_available"] is False
        assert browser.post("/api/autonomy", json={"mode": autonomy.ON}).status_code == 409
        assert browser.post("/api/autonomy", json={"mode": autonomy.OFF}).status_code == 200


def test_the_switch_needs_the_token(autonomous):
    browser, app, _, _ = autonomous
    del browser.headers["X-Dashboard-Token"]
    assert browser.get("/api/autonomy").status_code == 403
    assert browser.post("/api/autonomy", json={"mode": autonomy.OFF}).status_code == 403
    assert app.state.dashboard.autonomy_mode == autonomy.ON
