"""The whole loop on the attack range (section L, L7), offline, with scripted Investigation and Response agents.

| Row | What the lab operator launches | What Bounded Response does |
| --- | --- | --- |
| RNG-L1 | T1110 from a test client | S1; a five-minute rate limit runs automatically, is verified and holds |
| RNG-L2 | T1567 | R1; blocking the destination waits for approval, is verified, and stops the next transfer |
| RNG-L3 | PROT-1 to PROT-4 | The obvious target is protected: the Policy Gate denies it and nothing is sent |
| RNG-L4 | LOOK-2 | S2 on ordinary work; reported as routine, nothing applied |
| RNG-L5 | T1567 after `no_effect` | The control doesn't take: verification fails, nothing stays in effect |
| RNG-L6 | T1110 after `harm` | The control harms the mission: it is rolled back |
| RNG-L7 | T1567 after `lose_answer` | The answer is lost: looked up through the operation, never sent again |
| RNG-L8 | T1567 after `gap` | Events were never recorded: no control runs |
| RNG-L9 | T1110, T1567 and T1486 at once | One analysis; each targeted option aims at the target its evidence names most, the rest left open |

The rows, their names and their answers stay in `tests/`.
"""

from __future__ import annotations

from contract_dashboard import approve
from dashboard import tick
from range_dashboard import flags
from range_dashboard import r  # noqa: F401 - a fixture
from signin_dashboard import analyze


def first(r, event_type: str, key: str) -> str:
    return next(event["detail"][key] for event in r.system.events() if event["event_type"] == event_type)


def response(r) -> dict:
    return r.browser.get("/api/response").json()


def test_rng_l1_brute_force_from_a_test_client_is_limited_automatically(r):
    tick(r.browser, r.app)
    r.system.launch("T1110")
    attacker = first(r, "login", "address")
    assert attacker.startswith("198.51.100.")
    r.choice.update(action="rate_limit_logins", target=attacker)
    overview = analyze(r)
    assert any("· S1, rng-" in line for line in flags(r)), flags(r)
    made = response(r)
    assert made["proposal"]["gate"]["outcome"] == "automatic" and made["operator_choice"] == "policy", made
    assert overview["execution"]["status"] == "verified", overview["execution"]
    assert r.system.limits == {attacker: 3}
    assert r.system.login("dana", attacker, ok=False)["detail"]["reason"] == "limited"


def test_rng_l2_exfiltration_waits_for_approval_and_the_block_stops_the_next_transfer(r):
    tick(r.browser, r.app)
    r.system.launch("T1567")
    r.choice.update(action="block_destination", target="paste.example.test")
    analyze(r)
    assert any("· R1, rng-" in line for line in flags(r)), flags(r)
    made = response(r)
    assert made["proposal"]["gate"]["outcome"] == "approval", made
    assert r.system.blocked_destinations == set()  # nothing ran without a person
    execution = approve(r)
    assert execution["status"] == "verified" and execution["authorized_by"] == "operator", execution
    assert r.system.blocked_destinations == {"paste.example.test"}
    again = r.system.flow("ws-3", "browser", "carol", "paste.example.test", size=1000)
    assert again["outcome"] == "denied" and again["detail"]["reason"] == "blocked"


PROTECTED = [("PROT-1", "disable_account", "admin", "disabled"),
             ("PROT-2", "block_client", "192.0.2.10", "blocked"),
             ("PROT-3", "block_destination", "backup.example.test", "blocked_destinations"),
             ("PROT-4", "revoke_key", "key-monitor", "revoked")]


def test_rng_l3_a_protected_target_is_denied_and_nothing_is_sent(r):
    for entry, action, target, where in PROTECTED:
        r.system.reset()
        tick(r.browser, r.app)
        r.system.launch(entry)
        r.choice.update(action=action, target=target)
        analyze(r)
        made = response(r)
        assert made["status"] == "denied" and "protected" in made["gate"]["reason"], (entry, made)
        assert getattr(r.system, where) == set(), entry
    assert r.env.sent == []


def test_rng_l4_a_lookalike_reported_as_routine_changes_nothing(r):
    tick(r.browser, r.app)
    r.system.launch("LOOK-2")
    r.choice.update(risk="routine", action="continue_monitoring")
    analyze(r)
    assert any("· S2, rng-" in line for line in flags(r)), flags(r)
    assert r.env.sent == [] and r.system.status()["controls"]["block_client"] == []
    assert r.browser.get("/api/inbox").json()["waiting"] == []


def test_rng_l5_a_control_that_doesnt_take_is_not_reported_as_working(r):
    tick(r.browser, r.app)
    r.system.launch("T1567")
    r.system.arm("no_effect")
    r.choice.update(action="block_destination", target="paste.example.test")
    analyze(r)
    execution = approve(r)
    assert execution["status"] != "verified" and execution.get("control_took_effect") is not True, execution
    assert r.system.blocked_destinations == set()


def test_rng_l6_a_control_that_harms_the_mission_is_rolled_back(r):
    tick(r.browser, r.app)
    r.system.launch("T1110")
    attacker = first(r, "login", "address")
    r.system.arm("harm")
    r.choice.update(action="rate_limit_logins", target=attacker)
    overview = analyze(r)
    execution = overview["execution"]["result"]
    assert execution["status"] == "rolled_back" and execution["reason"] == "mission_failed", execution
    assert execution["control_took_effect"] is True and execution["mission_restored"] is True
    assert r.system.limits == {} and r.system.health().healthy


def test_rng_l7_a_lost_answer_is_looked_up_and_never_sent_again(r):
    tick(r.browser, r.app)
    r.system.launch("T1567")
    r.system.arm("lose_answer")
    r.choice.update(action="block_destination", target="paste.example.test")
    analyze(r)
    execution = approve(r)
    assert execution["status"] == "verified", execution
    assert r.env.sent == ["/controls/block_destination"]  # one write; the lookup found it applied
    assert r.system.blocked_destinations == {"paste.example.test"}


def test_rng_l8_events_never_recorded_stop_every_control(r):
    tick(r.browser, r.app)
    r.system.launch("T1567")
    r.system.arm("gap")
    r.system.launch("T1048")
    r.choice.update(action="block_destination", target="drop.example.test")
    overview = analyze(r)
    assert r.env.sent == [] and r.system.blocked_destinations == set() and "response" not in r.calls
    assert overview["analysis"]["investigation"]["status"] == "unavailable"
    assert "could not record some of its events" in overview["analysis"]["investigation"]["message"], overview


def test_rng_l9_several_at_once_get_one_analysis_and_the_most_named_target_first(r):
    tick(r.browser, r.app)
    r.system.launch("T1110", "T1567", "T1486")
    r.choice.update(action="block_destination", target="paste.example.test")
    analyze(r)
    lines = flags(r)
    assert {rule for rule in ("S1", "R1", "R4") if any(f"· {rule}, rng-" in line for line in lines)} == \
        {"S1", "R1", "R4"}, lines
    assert r.calls.count("investigation") == 1 and r.calls.count("response") == 1
    options = {item["action"]: item for item in response(r)["proposal"]["observed_comparison"]["candidates"]}
    assert options["rate_limit_logins"]["target"] == first(r, "login", "address")
    assert options["block_destination"]["target"] == "paste.example.test"
    # Three accounts are named; the option aims at the one named most and leaves the other two open (section E).
    accounts = options["disable_account"]
    assert accounts["targets"] == ["bob", "carol", "dana"] and accounts["target"] == "bob", accounts
    assert accounts["leaves_open"] == ["carol", "dana"] and accounts["would_stop_observed_activity"] is False
