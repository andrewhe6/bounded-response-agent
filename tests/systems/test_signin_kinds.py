"""The sign-in app's 1.1.0 controls through Bounded Response (section T, T9; decision D52), offline.

The app's shipped manifest (`manifests/signin/`) offers agent contract 1.3.0's three kinds beside its rate limit
and its account disable. Each always needs a person's approval, is verified from the app's own state, and is
undone. With all five, trusted code works out a lighter plan for a guessed password that worked (T8): refuse the
client, then end the account's sessions, where only a reset or a disable would counter both alone.

| Row | What the lab operator does | Flags | What Bounded Response does |
| --- | --- | --- | --- |
| SGN-T9a | Six wrong passwords for `dana` from one client | S1 | Each new kind, chosen, waits for approval, is verified and is undone |
| SGN-T9b | Three wrong passwords for `dana`, then the right one | S2 | Works out PLAN-1: `block_client`, then `end_sessions`; it waits for you |
"""

from __future__ import annotations

from pathlib import Path

import pytest

import signin_dashboard
from contract_dashboard import approve
from dashboard import quiet, restore, tick
from product import countermeasures
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture

REPO = Path(__file__).resolve().parents[2]
STATE = {"block_client": ("blocked", ATTACKER, 300, "unblock_client"),
         "end_sessions": ("held", "dana", 300, "lift_session_hold"),
         "reset_credential": ("reset_required", "dana", None, "cancel_reset")}


@pytest.fixture
def shipped(monkeypatch):
    from webapp import mcp_tools
    monkeypatch.setattr(signin_dashboard, "MANIFESTS", REPO / "manifests")
    # The MCP server is built once per system: one built over the test manifest holds that catalog.
    monkeypatch.setattr(mcp_tools, "_servers", {})


@pytest.fixture
def k(shipped, s):  # noqa: F811 - the sign-in dashboard, over the manifest this build ships
    return s


@pytest.mark.parametrize("kind", sorted(STATE))
def test_sgn_t9a_each_new_kind_waits_for_approval_is_verified_and_undone(k, kind):
    where, target, duration, reversal = STATE[kind]
    assert k.env.connector.manifest.pinned and kind in k.env.connector.profile.actions
    tick(k.browser, k.app)
    k.choice.update(action=kind, target=target, duration_seconds=duration, parameters=[])
    k.system.failures(ATTACKER, 6, user="dana")
    overview = analyze(k)
    proposal = overview["response"]["proposal"]
    assert (proposal["action"], proposal["target"]) == (kind, target), overview["response"]
    assert proposal["gate"]["outcome"] == "approval" and "always needs your approval" in " ".join(
        proposal["gate"]["reasons"])
    assert getattr(k.system, where) == set()  # nothing ran without a person
    execution = approve(k)
    assert execution["status"] == "verified" and execution["authorized_by"] == "operator", execution
    assert getattr(k.system, where) == {target}
    if kind == "end_sessions":
        assert k.system.sign_in("dana", "dana-pass", "198.51.100.30") == "denied"  # held
    state = k.browser.get("/api/rollback").json()
    if state.get("status") != "proposed":
        quiet(k.app)
        tick(k.browser, k.app)
        state = k.browser.get("/api/rollback").json()
    if state.get("status") != "proposed":  # a temporary control is lifted early only when a person asks
        candidate = next(item for item in state["candidates"] if item["action"] == reversal and item["target"] == target)
        reply = k.browser.post("/api/rollback/request", json={key: candidate[key] for key in ("key", "action", "target")})
        assert reply.status_code == 200, reply.text
    undone = restore(k.browser, k.app)
    assert getattr(k.system, where) == set(), undone


def test_sgn_t9b_a_guessed_password_that_worked_gets_a_lighter_plan_nobody_wrote(k, monkeypatch):
    from dataclasses import replace

    from fakes import settings
    from plan_model import PlanModel
    from product import investigation
    from product.response import ResponseRunner
    from webapp import deps

    model = PlanModel()

    async def respond(client, report, digest, progress):
        return await ResponseRunner(model, client, investigation.capped(replace(settings(), max_api_rounds=8)),
                                    progress).run(report=report, evidence_digest=digest)
    monkeypatch.setattr(deps, "run_live_response", respond)
    tick(k.browser, k.app)
    k.system.failures(ATTACKER, 3, user="dana")
    k.system.sign_in("dana", "dana-pass", ATTACKER)
    overview = analyze(k)
    proposal = overview["response"]["proposal"]
    view = proposal["techniques"]
    plan = view["plans"][0]
    assert plan["kind"] == "together" and [(step["operation"], step["target"]) for step in plan["steps"]] == [
        ("block_client", ATTACKER), ("end_sessions", "dana")]
    assert plan["counters"] == ["T1110", "T1078"] and plan["leaves_open"] == []
    # Each step is lighter than the one option that counters both alone.
    assert view["options"]["reset_credential"]["counters"] == ["T1110", "T1078"]
    assert proposal["option"] == "own" and proposal["derived_plan"] == plan["plan_id"]
    assert proposal["gate"]["outcome"] == "approval" and k.system.blocked == set()
    said = countermeasures.lines(proposal)
    assert said[1].startswith(f"plan {plan['plan_id']}, worked out from D3FEND: block_client {ATTACKER}, then "
                              "end_sessions dana")
