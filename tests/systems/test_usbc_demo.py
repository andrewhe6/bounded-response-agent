"""The USB-C plan's verification, offline (Q16): each claim and the test that shows it.

| Claim | Where |
| --- | --- |
| Repeated failed sign-ins are detected, investigated, answered with a rate limit applied automatically and verified, and the result recorded | `tests/core/test_gate.py::test_repeated_failed_sign_ins_are_limited_automatically_and_the_app_lifts_the_limit` |
| A higher-impact action waits for approval while new events are processed (and another limit applied) | `tests/webapp/test_inbox.py::test_a_waiting_request_lets_the_agent_go_on_and_is_approved_later` |
| An unsupported proposal is saved for review | `tests/core/test_options.py::test_an_own_plan_needs_approval_first_and_goes_on_only_if_the_activity_does` |
| A protected target is denied | here, and `tests/core/test_gate.py::test_protected_targets_and_hard_limits_are_denied` |
| A retry with the same action ID changes nothing | here, and `tests/contract/test_contract_kit.py` (idempotent operation IDs) |
| The app lifts a limit itself, with no instance | `tests/contract/test_contract_kit.py::test_a_temporary_control_ends_by_itself_with_no_agent` |
| The Linux auth-log source is flagged by the same rule, Observe only | `tests/systems/test_authlog.py::test_the_same_rule_flags_the_host_and_the_agent_only_watches` |
"""

from __future__ import annotations

from datetime import datetime, timezone

from product.agent_store import AgentStore
from product.operations import Lease, OperationLog
from dashboard import tick
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture


def test_a_protected_account_is_denied_on_the_dashboard(s):
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="admin")
    s.system.failures(ATTACKER, 6, user="admin")  # the evidence names the admin account
    analyze(s)
    response = s.browser.get("/api/response").json()
    assert response["status"] == "denied" and "protected account" in response["gate"]["reason"], response
    assert s.system.disabled == set()
    assert [(item["operation"], item["target"], item["state"]) for item in s.app.state.store.requests()] == [
        ("disable_account", "admin", "denied")]
    assert s.browser.get("/api/inbox").json()["decided"][0]["state"] == "denied"


def test_the_same_action_id_is_never_dispatched_twice(tmp_path):
    store = AgentStore(tmp_path / "agent.sqlite3")
    lease = Lease(store, clock=lambda: datetime.now(timezone.utc))
    assert lease.hold()
    operations = OperationLog(store, lease, clock=lambda: datetime.now(timezone.utc))
    first = operations.begin(kind="control", subject_id="DEC-1", action="rate_limit_logins", target=ATTACKER,
                             run_id="run-000001", authorized_by="policy", operation_id="OP-0000000000A1")
    assert first == "OP-0000000000A1"
    assert operations.finish(first, {"status": "verified"})
    again = operations.begin(kind="control", subject_id="DEC-1", action="rate_limit_logins", target=ATTACKER,
                             run_id="run-000001", authorized_by="policy", operation_id="OP-0000000000A1")
    assert again is None and store.available  # refused, and the store goes on working
    other = operations.begin(kind="control", subject_id="DEC-2", action="rate_limit_logins", target=ATTACKER,
                             run_id="run-000001", authorized_by="policy", operation_id="OP-0000000000A2")
    assert other == "OP-0000000000A2"


def test_new_events_between_investigation_and_response_leave_the_analysis_current(s):
    """Found live (Q16): the demo app's ambient sign-ins arrive every few seconds; Response reads the
    capture Investigation read, so an event in between no longer makes the analysis stale."""
    tick(s.browser, s.app)
    s.choice.update(ambient_between=True)
    s.system.failures(ATTACKER, 6)
    overview = analyze(s)
    assert s.browser.get("/api/response").json()["operator_choice"] == "policy"
    assert overview["execution"]["status"] == "verified" and s.system.limits == {ATTACKER: 3}


def test_a_listed_option_named_as_its_own_single_step_is_accepted(s):
    """Found live (Q16): the model filled the required `steps` with the proposal itself."""
    tick(s.browser, s.app)
    s.choice.update(option="listed", steps=[{"operation": "rate_limit_logins", "target": ATTACKER, "parameters": [],
                                             "duration_seconds": None, "when": "now", "within_seconds": None}])
    s.system.failures(ATTACKER, 6)
    analyze(s)
    made = s.browser.get("/api/response").json()["proposal"]
    assert made["steps"] == [] and made["gate"]["outcome"] == "automatic" and s.system.limits == {ATTACKER: 3}


def test_a_client_already_limited_leaves_the_option_for_the_next_one(s):
    """Found live (Q16): with one client limited, the option aims at the next client the evidence
    names, and limits it too."""
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    assert s.system.limits == {ATTACKER: 3}
    tick(s.browser, s.app)  # the watch's next scan after the Execution agent
    s.choice.update(target="198.51.100.8")
    s.system.failures("198.51.100.8", 6)
    analyze(s)
    made = s.browser.get("/api/response").json()["proposal"]
    limit = next(item for item in made["observed_comparison"]["candidates"] if item["action"] == "rate_limit_logins")
    assert limit["target"] == "198.51.100.8" and limit["targets"] == ["198.51.100.8"] and limit["preconditions_hold"]
    assert s.system.limits == {ATTACKER: 3, "198.51.100.8": 3}


def test_stray_values_on_continued_monitoring_are_dropped(s):
    """Found live (Q16): the model gave continued monitoring a duration; monitoring changes nothing."""
    tick(s.browser, s.app)
    s.choice.update(action="continue_monitoring", target="", duration_seconds=120,
                    parameters=[{"name": "per_minute", "value": 3}])
    s.system.failures(ATTACKER, 6)
    analyze(s)
    response = s.browser.get("/api/response").json()
    assert response["status"] == "completed" and response["proposal"]["action"] == "continue_monitoring"
    assert (response["proposal"]["parameters"], response["proposal"]["duration_seconds"]) == ({}, None)
