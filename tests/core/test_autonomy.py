"""Bounded autonomy (M3g, decision D11): the gate, the policy grant, the mode check and the switch.

Offline: the vendored lab runs in process, and Investigation and Response get fake model replies.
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
from product import investigation
import server
from integrations.warehouse import actions
from integrations.warehouse import read_tools as warehouse_mcp
from product.agent_store import AgentStore
from product.response import ResponseRunner
from product.investigation import InvestigationRunner
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from product.runtime_store import RuntimeJournal
from fakes import FakeModel, final, settings
from dashboard import log, tick
from warehouse_reads import model_for
from warehouse_selection import selection
from signin_dashboard import ATTACKER as SIGNIN_ATTACKER, OTHER as SIGNIN_OTHER
from signin_dashboard import s  # noqa: F401 - a fixture
from warehouse_lab import lab  # noqa: F401 - a fixture
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence, reviewed_baseline
from integrations.warehouse.executor import WarehouseExecutor
from warehouse_grants import WarehouseGrantAuthority
from integrations.warehouse.impact import closes, suspicious_flows
from webapp import deps
from integrations.warehouse import deps as warehouse_deps
from warehouse_e2e import propose

REFERENCE = Path(__file__).resolve().parents[2] / "reference" / "warehouse_reference.json"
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
                                        "mission": {"mission_supported": True}},
                # S4: the flow review found no unreviewed flow the restriction would cut.
                "flow_review": {"status": "ok", "options": {RESTRICT: {"flows": [], "ids": [], "note": None}}}}
    inputs = {"mode": autonomy.ON, "store_available": True, "policy": deepcopy(POLICY), "policy_pinned": True,
              "proposal": proposal, "report": {"risk_level": "needs_review"}, "current": True,
              "executing": False, "ledger": [], "now": NOW, "catalog": actions,
              "history": {"recorded": True, "caution": None}}  # U3: the history has nothing against it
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
    elif name == "within_limits":
        # Q11: the policy gate judged the request outside its automatic limits.
        inputs["proposal"]["gate"] = {"outcome": "approval", "reason": "198.51.100.9 isn't an eligible client"}
    elif name == "eligible_now":
        item.update(preconditions_hold=False, failed_preconditions=["mission_healthy"])
    elif name == "stops_activity":
        item.update(would_stop_observed_activity=False, leaves_open=["a > b"])
    elif name == "least_disruptive":
        # A cheaper option (rank 0 is monitoring, so give the restriction a lighter rival) stops it too.
        inputs["proposal"]["observed_comparison"]["candidates"].insert(0, candidate(
            "continue_monitoring", disruption_rank=0, would_stop_observed_activity=True))
    elif name == "flows_reviewed":
        inputs["proposal"]["flow_review"]["options"][RESTRICT] = {
            "flows": ["workstation-08/label-sync/? > labels.example.test"], "ids": ["E-0000000001"], "note": "x"}
    elif name == "history_clear":
        inputs["history"] = {"recorded": True, "caution": {"text": "you rejected it for the same unit", "until": "later"}}
    elif name == "investigation_needs_review":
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


def test_without_a_flow_review_the_gate_fails_closed():
    # S4: whether the restriction would cut an unreviewed flow is unknown without the graph's review.
    for review in (None, {"status": "unavailable", "options": {}}, {"status": "ok", "options": {}}):
        inputs = gate_inputs()
        inputs["proposal"]["flow_review"] = review
        result = autonomy.gate(**inputs)
        assert result["authorized"] is False
        assert [item["check"] for item in result["checks"] if not item["passed"]] == ["flows_reviewed"]
    inputs = broken("flows_reviewed")
    assert autonomy.gate(**inputs)["reason"].startswith("may interrupt an unreviewed flow: workstation-08/label-sync")


def test_without_the_decision_history_the_gate_fails_closed():
    # U3: whether the option was rejected or failed before is unknown without it.
    for history, reason in ((None, "the decision history is unavailable"), ({}, "the decision history is unavailable"),
                            ({"recorded": False, "problem": "this decision couldn't be recorded"},
                             "this decision couldn't be recorded"), ({"recorded": "yes"}, "the decision history is unavailable")):
        result = autonomy.gate(**gate_inputs(history=history))
        assert [item["check"] for item in result["checks"] if not item["passed"]] == ["history_clear"]
        assert result["authorized"] is False and result["reason"] == reason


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


# ----- the policy grant and the mode check -----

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
    """The dashboard on the lab's three helper steps; Investigation finds they need review, and Response's
    fake model answers from a queue of actions, citing transfers on the flows the action closes."""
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
    calls, choices = [], []

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        model = model_for(risk_level="needs_review", response_review=True,
                          assessment="Unapproved helper uploads reached the archive.")
        return await InvestigationRunner(model, client, effective, progress).run(run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest, progress):
        calls.append("response")
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        action = choices.pop(0) if choices else RESTRICT
        flows = suspicious_flows(client.data["events"], reviewed_baseline(refs))
        cited = [event_id for flow in flows if closes(action, flow) for event_id in flow["event_ids"]]
        model = FakeModel(final(selection(action, event_ids=cited[-12:] or ["evt-000001"])))
        return await ResponseRunner(model, client, effective, progress).run(report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation)
    monkeypatch.setattr(deps, "run_live_response", fake_response)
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
    assert calls == ["investigation", "response"]
    overview = browser.get("/api/overview").json()
    response, execution = overview["response"], overview["execution"]
    assert response["status"] == "reviewed" and response["operator_choice"] == "policy"
    assert response["autonomy"]["authorized"] is True and len(response["autonomy"]["checks"]) == len(autonomy.CHECKS)
    assert execution["status"] == "verified" and execution["authorized_by"] == "policy"
    assert [operation for operation, _ in lab.transport.sent if operation in actions.REGISTRY] == [RESTRICT]
    # Audited with its checks; the ledger holds the authorization and the outcome.
    authorized = audits(lab, "autonomy_authorized")
    assert len(authorized) == 1 and authorized[0]["subject_id"] == response["proposal"]["proposal_id"]
    details = json.loads(authorized[0]["details"])
    assert details["grant"] == "policy" and details["checks"] == list(autonomy.CHECKS)
    assert not audits(lab, "warehouse_response_approved")  # no operator approval was involved
    ledger = browser.get("/api/autonomy").json()["ledger"]
    assert [entry["outcome"] for entry in ledger] == ["authorized", "verified"]
    assert overview["autonomy"]["used"] == 1 and overview["autonomy"]["cooldown_until"] is not None
    # The incident's pipeline says who authorized it, and the log says so too.
    incident = browser.get(f"/api/incidents/{overview['incident']['incident_id']}").json()
    assert {"authorized", "executing", "verified"} <= set(incident["stages"]) and "approved" not in incident["stages"]
    assert any("authorized automatically by policy" in text for text in log(browser, "alert"))
    # Its undo still needs the operator: the restriction is an instance control the undo can name.
    assert RESTRICT in app.state.dashboard.agent_controls


def test_a_block_is_never_run_by_policy(lab, autonomous):
    browser, app, calls, choices = autonomous
    choices.append("block_one_destination")
    analyze(browser, app)
    response = browser.get("/api/overview").json()["response"]
    assert response["status"] == "completed" and response["operator_choice"] is None
    assert response["autonomy"]["authorized"] is False and "always needs your approval" in response["autonomy"]["reason"]
    assert lab.transport.sent == [] and not audits(lab, "autonomy_authorized")


def test_switched_off_the_restriction_waits_for_approval_and_the_choice_persists(lab, autonomous):
    browser, app, calls, _ = autonomous
    for body in ({"mode": "on"}, {"mode": autonomy.OFF, "x": 1}, {}):
        assert browser.post("/api/autonomy", json=body).status_code == 400
    off = browser.post("/api/autonomy", json={"mode": autonomy.OFF})
    assert off.status_code == 200 and off.json()["mode"] == autonomy.OFF and off.json()["recorded"] is True
    assert json.loads(audits(lab, "autonomy_mode_changed")[0]["details"]) == {
        "from": autonomy.ON, "to": autonomy.OFF, "by": "operator", "source": "dashboard"}
    assert app.state.store.get_setting(autonomy.SETTING) == autonomy.OFF
    analyze(browser, app)
    response = browser.get("/api/overview").json()["response"]
    assert response["status"] == "completed" and response["proposal"]["action"] == RESTRICT
    assert response["autonomy"]["reason"] == "Bounded autonomy is switched off"
    assert lab.transport.sent == [] and "Bounded autonomy switched off" in " ".join(log(browser, "agent"))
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


# ----- the three modes and revocation (N6, decision D17) -----

class RefusingJournal:
    def __init__(self, journal):
        self.journal = journal

    def append(self, kind, record):
        raise OSError("disk full")

    def tail(self, kind, limit):
        return self.journal.tail(kind, limit)


def exact(proposal, choice="approve", **extra):
    return {"proposal_id": proposal["proposal_id"], "action": proposal["action"], "target": proposal["target"],
            "choice": choice, **extra}


def test_observe_only_refuses_every_grant_at_issue_and_at_consume(lab):
    async def run():
        proposal, report, evidence = await propose(lab, RESTRICT)
        grants = WarehouseGrantAuthority()
        grants.autonomy_allowed = lambda: True
        mode = {"writes": False}
        grants.writes_allowed = lambda: mode["writes"]
        refused = [await grants.issue(proposal, report, evidence, kind=kind) for kind in ("human", "policy")]
        mode["writes"] = True
        grant = await grants.issue(proposal, report, evidence)
        mode["writes"] = False  # the operator switches to Observe only before the Execution agent runs
        executor = WarehouseExecutor(grants, lab.transport, lab.journal)
        return refused, grant, await executor.execute(grant, proposal, report, evidence)
    refused, grant, result = asyncio.run(run())
    assert refused == [None, None] and grant is not None
    assert result["status"] == "denied" and result["reason"] == "denied_grant" and lab.transport.sent == []
    broken = WarehouseGrantAuthority()
    broken.writes_allowed = lambda: 1 / 0  # an unreadable mode refuses too
    assert broken._writable() is False
    assert broken.issue_rollback({}, None) is None and broken.issue_repair({}, None) is None


def test_observe_only_watches_and_proposes_but_nothing_runs(lab, autonomous, monkeypatch):
    browser, app, calls, _ = autonomous
    switched = browser.post("/api/autonomy", json={"mode": autonomy.OBSERVE})
    assert switched.status_code == 200 and switched.json()["mode"] == autonomy.OBSERVE
    assert switched.json()["writes_allowed"] is False and switched.json()["modes"] == list(autonomy.MODES)
    assert app.state.store.get_setting(autonomy.SETTING) == autonomy.OBSERVE
    analyze(browser, app)
    assert calls == ["investigation", "response"]
    response = browser.get("/api/overview").json()["response"]
    assert response["status"] == "completed" and response["proposal"]["action"] == RESTRICT
    assert response["autonomy"]["reason"] == "Bounded Response observes only, so no control runs"
    assert response["approval_request"] is None  # none requested: nothing could approve it
    assert any(text.startswith("Observe only: restrict_network_flow is proposed for the record")
               for text in log(browser, "agent"))
    assert any("kept for the record, since Bounded Response observes only" in text for text in log(browser, "alert"))
    assert not any("awaiting your approval" in text for text in log(browser, "alert"))
    activity = browser.get("/api/overview").json()["activity"]
    assert activity["kind"] == "scan" and activity["text"].startswith("Observing only: the proposal to")
    refused = browser.post("/api/response/review", json=exact(response["proposal"], execute=True))
    assert refused.status_code == 409 and "Observe only" in refused.json()["error"]
    assert app.state.grants._grants == {} and lab.transport.sent == []
    # Back to Approval only: the switch lets Bounded Response do more, so it waits for its record.
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: RefusingJournal(lab.journal))
    assert browser.post("/api/autonomy", json={"mode": autonomy.OFF}).status_code == 503
    assert app.state.dashboard.autonomy_mode == autonomy.OBSERVE
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: lab.journal)
    assert browser.post("/api/autonomy", json={"mode": autonomy.OFF}).json()["mode"] == autonomy.OFF
    approved = browser.post("/api/response/review", json=exact(response["proposal"], execute=True))
    assert approved.status_code == 200, approved.text
    task = app.state.executor_task
    browser.portal.call(lambda: task)
    assert browser.get("/api/overview").json()["execution"]["status"] == "verified"
    assert [json.loads(entry["details"])["to"] for entry in audits(lab, "autonomy_mode_changed")] == [
        autonomy.OBSERVE, autonomy.OFF]


def test_switching_to_observe_only_withdraws_an_approval_and_its_held_grant(lab, autonomous):
    browser, app, _, _ = autonomous
    assert browser.post("/api/autonomy", json={"mode": autonomy.OFF}).status_code == 200
    analyze(browser, app)
    proposal = browser.get("/api/response").json()["proposal"]
    assert browser.get("/api/response").json()["approval_request"]["status"] == "pending"
    held = browser.post("/api/response/review", json=exact(proposal))  # approved, not yet executed
    assert held.status_code == 200 and app.state.grants._grants
    assert browser.post("/api/autonomy", json={"mode": autonomy.OBSERVE}).status_code == 200
    overview = browser.get("/api/overview").json()
    assert overview["response"]["status"] == "stale_evidence"
    assert overview["response"]["stale_reason"] == "authority_revoked"
    assert overview["response"]["proposal"] is None and overview["execution"]["status"] == "blocked"
    assert app.state.grants._grants == {} and app.state.dashboard.grant is None
    revoked = audits(lab, "authority_revoked")
    assert len(revoked) == 1 and revoked[0]["subject_id"] == proposal["proposal_id"]
    assert json.loads(revoked[0]["details"]) == {"reason": "the operator switched Bounded Response to Observe only",
                                                 "withdrawn": ["the held grant", proposal["proposal_id"]]}
    assert any(text.startswith("pending authority withdrawn (the held grant, DEC-") for text in log(browser, "warn"))
    assert browser.post("/api/executor/start", json={"proposal_id": proposal["proposal_id"]}).status_code in (400, 409)
    assert lab.transport.sent == []


def edit_reference(lab, change):
    data = json.loads(lab.refs.read_text(encoding="utf-8"))
    change(data)
    lab.refs.write_text(json.dumps(data, indent=2), encoding="utf-8")


@pytest.mark.parametrize("change,reason", [
    (lambda data: data.update(reviewed_on="2026-11-19; re-reviewed"), "the reviewed reference changed"),
    (lambda data: data["response_policies"][0]["constraints"].__setitem__(0, "A constraint this build does not pin."),
     "the reviewed policy is no longer the one this build pins"),
], ids=["reference", "policy"])
def test_a_reference_change_revokes_a_waiting_approval(lab, autonomous, change, reason):
    browser, app, _, _ = autonomous
    assert browser.post("/api/autonomy", json={"mode": autonomy.OFF}).status_code == 200
    analyze(browser, app)
    proposal = browser.get("/api/response").json()["proposal"]
    assert browser.get("/api/overview").json()["response"]["status"] == "completed"  # nothing changed yet
    edit_reference(lab, change)
    response = browser.get("/api/overview").json()["response"]
    assert response["status"] == "stale_evidence" and response["stale_reason"] == "authority_revoked"
    assert response["message"].startswith(f"Withdrawn: {reason}.")
    request = response["approval_request"]
    assert request["status"] == "expired" and request["limitations"][0] == f"Withdrawn: {reason}."
    assert json.loads(audits(lab, "authority_revoked")[0]["details"])["reason"] == reason
    refused = browser.post("/api/response/review", json=exact(proposal))
    assert refused.status_code == 409 and app.state.grants._grants == {} and lab.transport.sent == []
    tick(browser, app)  # the watch neither re-analyzes on its own nor logs it as an expiry
    assert not any("expired without a decision" in text for text in log(browser))
    assert app.state.watch.pending == []


# ----- Q18e: analyses with no dashboard open, acting only within the automatic limits (D39) -----


def headless(s):
    """One scan with no dashboard open; an analysis or a control it starts runs to its end."""
    watch = s.app.state.watch
    watch.last_seen = None
    s.browser.portal.call(watch.tick)
    for name in ("analysis_task", "executor_task"):
        task = getattr(s.app.state, name, None)
        if task is not None and not task.done():
            s.browser.portal.call(lambda: task)


def test_a_headless_analysis_applies_a_control_within_the_automatic_limits(s):
    watch = s.app.state.watch
    watch.settings = replace(watch.settings, analyze_headless=True)
    headless(s)
    s.system.failures(SIGNIN_ATTACKER, 6)
    headless(s)
    headless(s)
    assert s.calls == ["investigation", "response"] and not watch.dashboard_open()
    assert s.system.limits == {SIGNIN_ATTACKER: 3}  # a five-minute limit in the test range: no one needed


def test_a_headless_proposal_outside_the_automatic_limits_waits_for_a_person(s):
    watch = s.app.state.watch
    watch.settings = replace(watch.settings, analyze_headless=True)
    headless(s)
    s.choice.update(target=SIGNIN_OTHER)  # a client outside the policy's test range
    s.system.failures(SIGNIN_OTHER, 6)
    headless(s)
    headless(s)
    assert s.calls == ["investigation", "response"]
    proposal = s.browser.get("/api/response").json()["proposal"]
    assert proposal["gate"]["outcome"] == "approval" and s.system.limits == {}
    assert [item["operation"] for item in s.app.state.store.requests(("approval",))] == ["rate_limit_logins"]
