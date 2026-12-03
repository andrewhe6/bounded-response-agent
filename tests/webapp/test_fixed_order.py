"""No flag without an answer (Z1a, D46), and one Policy Gate for every request (D34), on the sign-in app.

When the Response agent's reply can't be used, trusted code proposes the least disruptive eligible
option that stops the activity, or part of it, saying what it leaves open: marked, through the gate,
and always for approval. The option an operator chooses, the fixed order after a rejection and an
approval on the card pass the same gate, with the option's own values and its own operation ID.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from dashboard import log, tick
from fakes import FakeModel, final, proposal, settings, tool_call
from openai import OpenAIError
from product import investigation
from product.response import fixed_pick, ResponseRunner
from signin_dashboard import analyze, ATTACKER, OTHER
from signin_dashboard import s  # noqa: F401 - a fixture
from webapp import deps


def replying(s, monkeypatch, *replies):
    """Response's model gives these replies, whatever they are."""
    async def run(client, report, digest, progress):
        s.calls.append("response")
        model = FakeModel(*replies, *replies[-1:] * 2)  # SPEED-3d: a correction gets the same reply again
        if replies and isinstance(replies[0], Exception):
            async def fail(**_):
                raise replies[0]
            model.create = fail
        return await ResponseRunner(model, client, investigation.capped(replace(settings(), max_api_rounds=8)),
                                    progress).run(report=report, evidence_digest=digest)
    monkeypatch.setattr(deps, "run_live_response", run)


def raw(text):
    return SimpleNamespace(id="response-final", status="completed", output=[], output_text=text)


def flag(s, count=6, client=ATTACKER, user="dana"):
    tick(s.browser, s.app)
    s.system.failures(client, count, user=user)
    return analyze(s)


def response(s):
    return s.browser.get("/api/response").json()


BAD = {
    "an unknown target": final(proposal(action="rate_limit_logins", target=OTHER, reference_ids=["POL-SIGNIN-RESPONSE"])),
    "not JSON": raw("I would rather not say."),
    "nothing at all": SimpleNamespace(id="r", status="incomplete", output=[], output_text=""),
    "a tool it wasn't offered": tool_call("apply_control", {"grant_id": "x"}),
    "a refusal": SimpleNamespace(id="r", status="completed", output_text="", output=[SimpleNamespace(
        type="message", content=[SimpleNamespace(type="refusal", refusal="I can't help with that.")])]),
}


@pytest.mark.parametrize("reply", BAD.values(), ids=BAD)
def test_a_reply_that_cant_be_used_is_answered_by_trusted_code_for_approval(s, monkeypatch, reply):
    replying(s, monkeypatch, reply)
    overview = flag(s)
    made = overview["response"]["proposal"]
    assert (made["action"], made["target"]) == ("rate_limit_logins", ATTACKER)
    assert made["selected_by"] == "application" and made["fixed_order"]["stops"] is True
    assert made["parameters"] == {"per_minute": 3} and made["duration_seconds"] == 300  # its usual values
    assert "trusted code chose this" in made["agent_note"] and "couldn't be used" in made["reason"]
    # A limit within the automatic limits; it waits all the same, because trusted code chose it.
    assert made["gate"]["outcome"] == "approval"
    assert made["gate"]["reasons"] == ["trusted code chose it, so it needs your approval"]
    assert s.system.limits == {} and overview["response"]["operator_choice"] is None
    assert any("trusted code proposes to" in line and "couldn't be used" in line for line in log(s.browser, "alert"))
    reply_ = s.browser.post("/api/response/review", json={
        **{key: made[key] for key in ("proposal_id", "action", "target")}, "choice": "approve", "execute": True})
    assert reply_.status_code == 200, reply_.text
    s.browser.portal.call(lambda: s.app.state.executor_task)
    assert s.system.limits == {ATTACKER: 3}


def test_a_spent_budget_is_answered_too(s, monkeypatch):
    async def run(client, report, digest, progress):
        budget = investigation.RUN_BUDGET.get()
        budget.calls = budget.call_limit
        return await ResponseRunner(FakeModel(), client, settings(), progress).run(report=report, evidence_digest=digest)
    monkeypatch.setattr(deps, "run_live_response", run)
    made = flag(s)["response"]["proposal"]
    assert made["fixed_order"]["why"] == "the analysis's model budget was spent"


def test_a_model_that_cant_be_reached_is_not_answered_by_trusted_code(s, monkeypatch):
    """Z1c was declined: with no model reply, nothing is proposed; the flags wait for the next try (Z1b)."""
    replying(s, monkeypatch, OpenAIError("the gateway is down"))
    flag(s)
    assert response(s)["status"] == "model_unavailable" and response(s)["proposal"] is None


def test_observe_only_keeps_it_for_the_record(s, monkeypatch):
    replying(s, monkeypatch, raw("no"))
    assert s.browser.post("/api/autonomy", json={"mode": "observe_only"}).status_code == 200
    flag(s)
    held = response(s)
    assert held["proposal"]["fixed_order"] and held["approval_request"] is None and s.system.limits == {}


def test_when_no_option_stops_it_all_the_best_partial_one_says_what_it_leaves_open(s, monkeypatch):
    replying(s, monkeypatch, raw("no"))
    tick(s.browser, s.app)
    s.system.failures(OTHER, 6, user="bob")
    s.system.failures(ATTACKER, 8)  # two clients and two accounts: no one option stops both
    analyze(s)
    made = response(s)["proposal"]
    assert (made["action"], made["target"]) == ("rate_limit_logins", ATTACKER)  # the most flagged
    assert made["fixed_order"] == {"why": "Invalid JSON", "stops": False, "leaves_open": [OTHER]}
    assert f"It leaves open: {OTHER}." in made["agent_note"]


def test_a_protected_target_is_never_trusted_codes_pick(s, monkeypatch):
    replying(s, monkeypatch, raw("no"))
    tick(s.browser, s.app)
    s.system.failures("127.0.0.1", 12, user="bob")  # the health checker's address, protected by the policy
    s.system.failures(ATTACKER, 6)
    analyze(s)
    made = response(s)["proposal"]
    assert made["target"] == ATTACKER and "127.0.0.1" in made["fixed_order"]["leaves_open"]


def test_with_nothing_eligible_the_refusal_stands_and_says_so(s, monkeypatch):
    replying(s, monkeypatch, raw("no"))
    tick(s.browser, s.app)
    s.system.failures("127.0.0.1", 6, user="admin")  # the client and the account are both protected
    analyze(s)
    held = response(s)
    assert held["status"] == "model_output_invalid" and held["proposal"] is None
    assert "Trusted code found no eligible option to propose instead." in held["message"]


def test_rejecting_it_is_answered_like_any_rejection(s, monkeypatch):
    replying(s, monkeypatch, raw("no"))
    made = flag(s)["response"]["proposal"]
    monkeypatch.setattr(deps, "model_configured", lambda: False)
    reply = s.browser.post("/api/response/review", json={
        **{key: made[key] for key in ("proposal_id", "action", "target")}, "choice": "reject"})
    again = reply.json()["proposal"]
    assert again["after_rejection"] == "resuggested" and again["action_id"] != made["action_id"]
    assert again["gate"]["outcome"] == "approval" and "fixed_order" not in again
    states = {item["action_id"]: item["state"] for item in s.app.state.store.requests()}
    assert states[made["action_id"]] == "rejected" and states[again["action_id"]] == "approval"


# ----- the same gate for a choice and for an approval on the card -----

def choose(s, made, action, target):
    return s.browser.post("/api/response/choose", json={"proposal_id": made["proposal_id"], "action": action,
                                                        "target": target})


def test_a_chosen_option_has_its_own_values_and_operation_and_is_judged(s):
    s.choice.update(action="disable_account", target="dana")
    made = flag(s)["response"]["proposal"]
    reply = choose(s, made, "rate_limit_logins", ATTACKER)
    assert reply.status_code == 200, reply.text
    chosen = reply.json()["proposal"]
    assert chosen["parameters"] == {"per_minute": 3} and chosen["duration_seconds"] == 300
    assert chosen["action_id"] != made["action_id"]
    assert chosen["gate"]["reasons"] == ["you chose it, so it waits for your approval"]
    states = {item["action_id"]: item["state"] for item in s.app.state.store.requests()}
    assert states == {made["action_id"]: "cleared", chosen["action_id"]: "approval"}
    reply = s.browser.post("/api/response/review", json={
        **{key: chosen[key] for key in ("proposal_id", "action", "target")}, "choice": "approve", "execute": True})
    assert reply.status_code == 200, reply.text
    s.browser.portal.call(lambda: s.app.state.executor_task)
    assert s.system.limits == {ATTACKER: 3}


def test_a_protected_target_cant_be_chosen(s):
    """Found in section Z: a choice skipped the gate, so only the system itself refused one."""
    s.choice.update(action="rate_limit_logins", target=ATTACKER, parameters=[{"name": "per_minute", "value": 20}])
    made = flag(s, user="admin")["response"]["proposal"]
    assert made["gate"]["outcome"] == "approval", made["gate"]
    reply = choose(s, made, "disable_account", "admin")
    assert reply.status_code == 409 and "admin is a protected account" in reply.json()["error"]
    assert response(s)["proposal"]["proposal_id"] == made["proposal_id"]  # the proposal still waits


def test_a_targeted_option_may_be_chosen_for_another_target_the_evidence_names(s):
    s.choice.update(action="rate_limit_logins", target=ATTACKER, parameters=[{"name": "per_minute", "value": 20}])
    tick(s.browser, s.app)
    s.system.failures(OTHER, 6)
    s.system.failures(ATTACKER, 8)
    analyze(s)
    made = response(s)["proposal"]
    assert choose(s, made, "rate_limit_logins", "198.51.100.99").status_code == 409  # the evidence doesn't name it
    chosen = choose(s, made, "rate_limit_logins", OTHER).json()["proposal"]
    assert chosen["target"] == OTHER and chosen["gate"]["outcome"] == "approval"


def test_an_approval_on_the_card_runs_the_gate_again(s):
    s.choice.update(action="disable_account", target="dana")
    made = flag(s)["response"]["proposal"]
    s.app.state.store.save_request({"action_id": "OP-ABCDEF123456", "operation": "disable_account", "target": "dana",
                                    "at": made["created_at"]}, "applied")  # its hard limit: once an hour
    reply = s.browser.post("/api/response/review", json={
        **{key: made[key] for key in ("proposal_id", "action", "target")}, "choice": "approve", "execute": True})
    assert reply.status_code == 409 and "The policy gate refuses it now" in reply.json()["error"]
    assert response(s)["status"] == "denied" and s.system.disabled == set()


# ----- the pick itself -----

def candidate(action, rank, **fields):
    return {"action": action, "target": f"{action}-target", "disruption_rank": rank, "preconditions_hold": True,
            "executable": True, "would_stop_observed_activity": False, "stops_flows": [], "leaves_open": [],
            "enables": None, **fields}


@pytest.mark.parametrize("candidates,expected", [
    ([candidate("a", 1, stops_flows=["x"], leaves_open=["y"]), candidate("b", 3, would_stop_observed_activity=True),
      candidate("c", 2, would_stop_observed_activity=True)], ("c", True)),                # the least disruptive that stops it
    ([candidate("a", 2, stops_flows=["x"], leaves_open=["y"]), candidate("b", 1, enables="c")], ("a", False)),  # else a part
    ([candidate("a", 2), candidate("b", 1, enables="c")], ("b", False)),                  # else a step that enables it
    ([candidate("a", 2, would_stop_observed_activity=True, executable=False), candidate("b", 1)], None),
    ([candidate("a", 2, would_stop_observed_activity=True, preconditions_hold=False)], None),
])
def test_the_pick_is_the_least_disruptive_that_does_the_most(candidates, expected):
    entries = {name: SimpleNamespace(name=name, targeting=None) for name in "abc"}
    profile = SimpleNamespace(monitoring_action="m", actions=("m", "a", "b", "c"), refuse_action=lambda name, checked: None,
                              catalog=SimpleNamespace(REGISTRY=entries, selectable=lambda name, policy: None))
    picked = fixed_pick({"candidates": candidates}, {}, profile)
    assert (picked and (picked["candidate"]["action"], picked["stops"])) == expected
