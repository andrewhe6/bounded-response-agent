"""Countermeasures it works out itself (section T, T4 and T8; D50, D51).

Beside the comparison, trusted code says what each option counters from D3FEND, works out plans of the
declared operations that counter what was seen, and names what the system doesn't offer. None of it is
authority: a plan the Response agent proposes from it is its own option and waits for a person.
"""

from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from fakes import FakeModel, final_report, settings
from product import countermeasures, investigation, techniques
from product.investigation import InvestigationRunner
from product.response import ResponseRunner, _own_option, response_schema
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture
from webapp import deps

OTHER = "198.51.100.8"
KINDS = {"rate_limit_logins": ("rate_limit", "client", 1), "block_client": ("block_client", "client", 2),
         "end_sessions": ("end_sessions", "account", 2), "reset_credential": ("reset_credential", "account", 3),
         "disable_account": ("disable_account", "account", 4)}
SEEN = [{"id": "T1110", "from": ["S2"], "event_ids": ["sgn-000004"]},
        {"id": "T1078", "from": ["S2"], "event_ids": ["sgn-000004"]}]


def option(action, targets, **changes):
    kind, target_type, rank = KINDS[action]
    return {"action": action, "target": targets[0], "targets": sorted(targets), "target_type": target_type,
            "disruption_rank": rank, "executable": True, "preconditions_hold": True,
            "parameters": {"per_minute": 3} if action == "rate_limit_logins" else {},
            "duration_seconds": 300 if action in {"rate_limit_logins", "block_client", "end_sessions"} else None, **changes}


def profile():
    vetted = techniques.knowledge()
    entries = {name: SimpleNamespace(targeting={"target_type": target_type, "target_format":
                                                "ip_address" if target_type == "client" else "identifier"})
               for name, (_, target_type, _) in KINDS.items()}
    return SimpleNamespace(monitoring_action="continue_monitoring",
                           applies=lambda action: vetted.kind(KINDS[action][0]) if action in KINDS else None,
                           catalog=SimpleNamespace(forward=entries.get))


def comparison():
    return {"candidates": [{"action": "continue_monitoring", "target": "", "disruption_rank": 0, "executable": True,
                            "preconditions_hold": True},
                           option("rate_limit_logins", [ATTACKER, OTHER]), option("block_client", [ATTACKER, OTHER]),
                           option("end_sessions", ["dana"]), option("reset_credential", ["dana"]),
                           option("disable_account", ["dana"])]}


POLICY = {"limits": {"protected": {"client": ["127.0.0.1"], "account": ["admin"]},
                     "plans": {"automatic_steps": 1, "max_disruption": 6}}}


def test_each_option_says_what_it_counters_in_part_or_leaves_open():
    view = countermeasures.view(comparison(), SEEN, None, profile(), POLICY)
    options = view["options"]
    assert options["rate_limit_logins"] == {"d3fend": ["D3-ITF"], "partial": techniques.knowledge().kind("rate_limit")["partial"],
                                            "counters": [], "in_part": ["T1110"], "leaves_open": ["T1078"]}
    assert options["block_client"]["counters"] == ["T1110"] and options["end_sessions"]["counters"] == ["T1078"]
    assert options["disable_account"]["counters"] == ["T1110", "T1078"]
    assert options["continue_monitoring"]["leaves_open"] == ["T1110", "T1078"]
    assert [item["basis"] for item in view["techniques"]] == ["tag", "tag"] and "never an approval" in view["note"]


def test_it_works_out_lighter_steps_together_each_target_and_a_further_step():
    view = countermeasures.view(comparison(), SEEN, None, profile(), POLICY)
    plans = {plan["kind"]: plan for plan in view["plans"]}
    together = plans["together"]
    assert [(step["operation"], step["target"], step["when"]) for step in together["steps"]] == [
        ("block_client", ATTACKER, "now"), ("end_sessions", "dana", "after")]
    assert together["counters"] == ["T1110", "T1078"] and together["leaves_open"] == [] and together["disruption"] == 4
    each = next(plan for plan in view["plans"] if plan["kind"] == "each_target")
    assert [(step["operation"], step["target"]) for step in each["steps"]] == [("rate_limit_logins", ATTACKER),
                                                                             ("rate_limit_logins", OTHER)]
    assert each["steps"][0]["parameters"] == [{"name": "per_minute", "value": 3}]
    further = plans["further_if_continues"]
    assert [(step["operation"], step["target"], step["when"], step["within_seconds"]) for step in further["steps"]] == [
        ("rate_limit_logins", ATTACKER, "now", None), ("block_client", ATTACKER, "if_continues", 300)]
    assert len(view["plans"]) <= 4 and [plan["plan_id"] for plan in view["plans"]] == [
        f"PLAN-{n}" for n in range(1, len(view["plans"]) + 1)]
    assert all("approves it the first time" in plan["needs_approval"] for plan in view["plans"])


def test_no_plan_holds_a_protected_target_or_goes_past_the_policys_disruption():
    protected = {**POLICY, "limits": {**POLICY["limits"], "protected": {"client": [OTHER], "account": ["admin"]}}}
    view = countermeasures.view(comparison(), SEEN, None, profile(), protected)
    assert all(step["target"] != OTHER for plan in view["plans"] for step in plan["steps"])
    tight = {**POLICY, "limits": {**POLICY["limits"], "plans": {"max_disruption": 3}}}
    assert all(plan["disruption"] <= 3 for plan in countermeasures.view(comparison(), SEEN, None, profile(), tight)["plans"])
    # With nothing seen there is nothing to counter, and so no plan.
    assert countermeasures.view(comparison(), [], None, profile(), POLICY)["plans"] == []


def test_a_hypothesis_counts_as_weaker_evidence_and_what_is_missing_is_named():
    report = {"techniques": [{"id": "T1078", "event_ids": ["sgn-000004"], "why": "the sign-in worked", "tagged": False}]}
    view = countermeasures.view(comparison(), SEEN[:1], report, profile(), POLICY)
    assert [(item["id"], item["basis"]) for item in view["techniques"]] == [("T1110", "tag"), ("T1078", "hypothesis")]
    assert view["plans"][0]["basis"] == "tags and hypotheses"
    missing = {item["technique"]: [entry["id"] for entry in item["countermeasures"]] for item in view["missing"]}
    assert missing["T1110"][0] == "D3-MFA" and "D3-ITF" not in missing["T1110"]  # what the system offers isn't missing


def test_lines_and_a_matching_plan_say_it_in_words():
    view = countermeasures.view(comparison(), SEEN, None, profile(), POLICY)
    plan = view["plans"][0]
    assert countermeasures.matching_plan(view, plan["steps"]) == plan["plan_id"]
    assert countermeasures.matching_plan(view, plan["steps"][:1]) is None
    proposal = {"action": plan["steps"][0]["operation"], "target": plan["steps"][0]["target"], "steps": plan["steps"],
                "derived_plan": plan["plan_id"], "techniques": view}
    said = countermeasures.lines(proposal)
    assert said[0] == "consistent with: T1110 Brute Force (S2); T1078 Valid Accounts (S2)"
    assert said[1].startswith(f"plan {plan['plan_id']}, worked out from D3FEND: block_client {ATTACKER}, then end_sessions dana")
    assert said[2] == "it counters T1110, T1078" and said[3].startswith("not offered here: D3-MFA")
    assert countermeasures.lines({"action": "x"}) == []


def test_a_recommendation_may_name_a_vetted_d3fend_technique_only():
    schema = response_schema(SimpleNamespace(actions=("continue_monitoring",), plan_next_options=()))
    assert "d3fend" in schema["properties"]["recommendations"]["items"]["required"]
    catalog = SimpleNamespace(forward=lambda name: None)
    base = {"option": "listed", "steps": [], "action": "continue_monitoring"}
    good = {**base, "recommendations": [{"operation": "multi_factor_authentication", "target": "", "why": "a second factor",
                                         "d3fend": "D3-MFA"}, {"operation": "x_y", "target": "", "why": "w", "d3fend": None}]}
    _own_option(good, {"candidates": []}, SimpleNamespace(catalog=catalog, monitoring_action="continue_monitoring"))
    assert good["recommendations"][1] == {"operation": "x_y", "target": "", "why": "w"}
    with pytest.raises(ValueError):
        _own_option({**base, "recommendations": [{"operation": "a", "target": "", "why": "w", "d3fend": "D3-NOPE"}]},
                    {"candidates": []}, SimpleNamespace(catalog=catalog, monitoring_action="continue_monitoring"))


class PlanModel:
    """The Response agent's model, scripted: it proposes trusted code's first plan as its own option, with a
    recommendation for what the system doesn't offer."""

    def __init__(self):
        self.requests = []
        self.responses = self

    async def create(self, **request):
        self.requests.append(request)
        sent = json.loads(request["input"])
        plan = sent["techniques"]["plans"][0]
        first = plan["steps"][0]
        missing = sent["techniques"]["missing"][0]["countermeasures"][0]
        body = {"action": first["operation"], "target": first["target"], "reason": plan["why"],
                "alternatives": [{"action": name, "tradeoff": "synthetic"} for name in sent["exact_targets"]
                                 if name != first["operation"]],
                "mission_impact": "One client and one account only.", "uncertainties": ["Intent is not established."],
                "preconditions": ["Recheck the evidence."], "event_ids": sent["allowed_citations"]["event_ids"][-4:],
                "reference_ids": ["BASE-SIGNIN", "POL-SIGNIN-RESPONSE"], "anomaly_ids": [], "plan_next": None,
                "parameters": first["parameters"], "duration_seconds": first["duration_seconds"], "option": "own",
                "steps": plan["steps"], "why_more_disruptive": None,
                "recommendations": [{"operation": "multi_factor_authentication", "target": "", "why": "a second factor",
                                     "d3fend": missing["id"]}]}
        return SimpleNamespace(id="response-plan", status="completed", output=[], output_text=json.dumps(body))


def test_a_guessed_password_used_gets_a_plan_nobody_wrote_and_it_waits_for_a_person(s, monkeypatch):
    model = PlanModel()

    async def respond(client, report, digest, progress):
        return await ResponseRunner(model, client, investigation.capped(replace(settings(), max_api_rounds=8)),
                                    progress).run(report=report, evidence_digest=digest)

    async def investigate(client, run_id, minutes, progress):
        cited = [client.evidence.data["events"][-1]["event_id"]]
        reply = final_report(event_ids=cited, reference_ids=["BASE-SIGNIN"], risk_level="needs_review",
                             response_review=True)
        return await InvestigationRunner(FakeModel(reply), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(run_id=run_id, minutes=minutes)
    monkeypatch.setattr(deps, "run_live_response", respond)
    monkeypatch.setattr(deps, "run_live_investigation", investigate)
    s.system.failures(ATTACKER, 3, user="dana")
    s.system.sign_in("dana", "dana-pass", ATTACKER)
    overview = analyze(s)
    proposal = overview["response"]["proposal"]
    assert "When the input holds techniques" in model.requests[0]["instructions"]
    assert proposal["option"] == "own" and proposal["derived_plan"] == "PLAN-1", proposal.get("derived_plan")
    assert [item["id"] for item in proposal["techniques"]["techniques"]] == ["T1110", "T1078"]
    assert proposal["recommendations"][0]["d3fend"].startswith("D3-")
    # Its own option: the gate never lets it run without a person the first time.
    assert proposal["gate"]["outcome"] == "approval"
    assert any("made itself needs your approval" in line for line in proposal["gate"]["reasons"])
    assert s.system.limits == {} and s.system.disabled == set()  # nothing was sent
    record = s.app.state.store.decision(proposal["proposal_id"])
    assert record["countermeasures"]["plan"] == "PLAN-1" and record["option"] == "own"
