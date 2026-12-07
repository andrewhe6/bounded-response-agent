"""contract_kit's helper (O13a): a Python system serves the agent contract through it.

The notes service (tests/support/notes_system.py) is built on it. Every answer validates against the
contract; the identities, the exact targets, the run binding and idempotency hold whatever the
request; and the HTTP listener adds the Host check and nothing else.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import timedelta

import pytest

import contract_kit
from contract_kit.listener import serve
from contract_kit.system import Action, ContractSystem, Health
from notes_system import CONTROL_TOKEN, DESTINATION, FLOW, NotesSystem
from contract_signin import CONTROL, LIMIT, READ, SignIn

def get(notes: NotesSystem, path: str, headers=READ):
    return notes.contract.handle("GET", path, headers)


def post(notes: NotesSystem, path: str, body: dict, headers=CONTROL):
    return notes.contract.handle("POST", path, headers, json.dumps(body).encode())


def control(notes, action, target, operation="OP-000000000001", run=None):
    return post(notes, f"/controls/{action}", {"operation_id": operation, "target": target,
                                              "run_id": run or notes.contract.run_id})


def test_every_read_answers_inside_the_contract():
    notes = NotesSystem()
    notes.read("key-staff")
    notes.export(2048)
    for path, schema in (("/ready", "ready"), ("/capabilities", "capabilities"), ("/events", "events"),
                         ("/health", "health"), ("/controls", "controls"), ("/metrics", "metrics")):
        status, answer = get(notes, path)
        assert status == 200, (path, answer)
        contract_kit.check(answer, schema)
        if path != "/ready":
            assert answer["deployment_id"] == "notes-dep-0001" and answer["run_id"] == notes.contract.run_id
    ready = get(notes, "/ready")[1]
    assert ready["ready"] is True and ready["read_identity"] == "bearer" and ready["system"] == "notes"
    capabilities = get(notes, "/capabilities")[1]
    kinds = {action["name"]: (action["kind"], action["reverses"]) for action in capabilities["actions"]}
    assert kinds["restrict_export_flow"] == ("restrict_flow", None) and kinds["allow_export_flow"] == (
        "reversal", "restrict_export_flow") and kinds["restart_exporter"] == ("repair", None)
    events = get(notes, "/events")[1]["events"]
    assert [event["event_id"] for event in events] == ["nts-000001", "nts-000002", "nts-000003"]
    assert get(notes, "/health")[1]["business"] == {"count": 1, "unit": "reads"}
    assert set(get(notes, "/controls")[1]["controls"]) == {"restrict_export_flow", "revoke_key",
                                                            "block_export_destination", "set_read_only"}


def test_the_read_and_control_identities_are_separate():
    notes = NotesSystem()
    assert get(notes, "/events", {}) == (401, {"error": "unauthorized", "message": "A valid bearer token is required."})
    assert get(notes, "/events", CONTROL)[0] == 403
    assert control(notes, "revoke_key", "key-ops")[0] == 200
    assert post(notes, "/controls/revoke_key", {}, READ)[0] == 403
    assert post(notes, "/controls/revoke_key", {}, {})[0] == 401
    assert get(notes, "/events", {"Authorization": "Bearer wrong-token-wrong-token"})[0] == 401
    with pytest.raises(ValueError):
        ContractSystem("x1", "ab", "dep-0001", "u", lambda: None, control_token="same-token-1234567",
                       read_token="same-token-1234567")
    # A loopback-only system may leave reads open; a control token on a read is still refused.
    open_reads = NotesSystem(read_token=None)
    assert get(open_reads, "/events", {})[0] == 200 and get(open_reads, "/ready", {})[1]["read_identity"] == "none"
    assert get(open_reads, "/events", CONTROL)[0] == 403


def test_a_control_needs_its_exact_target_and_the_current_run_and_records_its_event():
    notes = NotesSystem()
    assert control(notes, "restrict_export_flow", "exporter/other>export.example.test")[1]["error"] == "invalid_target"
    assert control(notes, "restrict_export_flow", FLOW, run="0" * 24)[1]["error"] == "stale_run"
    assert control(notes, "delete_everything", FLOW)[1]["error"] == "unknown_action"
    assert notes.restricted is False and get(notes, "/events")[1]["events"] == []
    status, result = control(notes, "restrict_export_flow", FLOW)
    assert status == 200 and result["status"] == "applied" and result["in_effect"] is True and notes.restricted
    event = get(notes, "/events")[1]["events"][-1]
    assert event["event_id"] == result["control_event_id"] and event["event_type"] == "control_changed"
    assert event["detail"] == {"action": "restrict_export_flow", "target": FLOW, "operation_id": "OP-000000000001",
                               "in_effect": True}
    assert get(notes, "/controls")[1]["controls"]["restrict_export_flow"] == {
        "target": FLOW, "in_effect": True, "changed_event": result["control_event_id"]}
    assert notes.export(512, process="export-helper") == "denied" and notes.export(512) == "allowed"
    again = control(notes, "restrict_export_flow", FLOW, operation="OP-000000000002")[1]
    assert again["status"] == "already_in_effect" and again["control_event_id"] is None
    lifted = control(notes, "allow_export_flow", FLOW, operation="OP-000000000003")[1]
    assert lifted["status"] == "applied" and lifted["in_effect"] is False and not notes.restricted


def test_an_operation_id_is_idempotent_and_can_be_looked_up():
    notes = NotesSystem()
    first = control(notes, "block_export_destination", DESTINATION, operation="OP-00000000000A")
    events = len(get(notes, "/events")[1]["events"])
    assert control(notes, "block_export_destination", DESTINATION, operation="OP-00000000000A") == first
    assert len(get(notes, "/events")[1]["events"]) == events  # no second effect
    conflict = control(notes, "revoke_key", "key-ops", operation="OP-00000000000A")
    assert conflict[0] == 409 and conflict[1]["error"] == "operation_conflict" and "key-ops" not in notes.revoked
    found = get(notes, "/operations/OP-00000000000A")[1]
    assert found["state"] == "applied" and found["in_effect"] is True and found["control_event_id"] == first[1][
        "control_event_id"]
    control(notes, "unblock_export_destination", DESTINATION, operation="OP-00000000000B")
    assert get(notes, "/operations/OP-00000000000A")[1]["in_effect"] is False  # reversed since
    assert get(notes, "/operations/OP-0000000000FF")[1]["state"] == "not_found"
    assert get(notes, "/operations/not-an-id")[0] == 400
    refused = control(notes, "restart_exporter", "exporter", operation="OP-00000000000C")[1]
    assert refused["status"] == "refused" and refused["reason"] == "not_failed"
    assert get(notes, "/operations/OP-00000000000C")[1]["state"] == "refused"


def test_a_repair_and_a_probe():
    notes = NotesSystem()
    notes.crash_exporter()
    assert notes.export(10) == "failed"
    repaired = control(notes, "restart_exporter", "exporter")[1]
    assert repaired["status"] == "applied" and repaired["in_effect"] is False and notes.exporter_up
    control(notes, "revoke_key", "key-ops", operation="OP-000000000002")
    probe = post(notes, "/probes/key_read", {"operation_id": "OP-000000000003", "run_id": notes.contract.run_id})[1]
    assert probe["outcome"] == "denied" and len(probe["event_ids"]) == 1
    events = {event["event_id"]: event for event in get(notes, "/events")[1]["events"]}
    assert events[probe["event_ids"][0]]["outcome"] == "denied"
    assert post(notes, "/probes/key_read", {"operation_id": "OP-000000000003", "run_id": notes.contract.run_id})[1] == probe
    assert post(notes, "/probes/nothing", {"operation_id": "OP-000000000004", "run_id": notes.contract.run_id})[0] == 422


def test_events_page_and_report_what_retention_lost():
    notes = NotesSystem(retained_events=5)
    for _ in range(4):
        notes.read("key-staff")  # two events each
    page = get(notes, "/events?after=0&limit=2")[1]
    assert page["latest_sequence"] == 8 and page["first_retained"] == 4 and page["dropped_events"] == 3
    assert [event["sequence"] for event in page["events"]] == [4, 5] and page["truncated"] is True
    assert get(notes, "/events?after=6&limit=100")[1]["truncated"] is False
    for bad in ("/events?after=-1", "/events?limit=0", "/events?limit=101", "/events?after=x", "/events?other=1",
                "/events?after=1&after=2", "/health?x=1"):
        assert get(notes, bad)[0] == 400, bad
    notes.reset()
    fresh = get(notes, "/events")[1]
    assert fresh["latest_sequence"] == 0 and fresh["first_retained"] == 1 and fresh["events"] == []


def test_the_kit_fails_closed_on_shapes_outside_the_contract():
    notes = NotesSystem()
    with pytest.raises(ValueError):
        notes.contract.record("key_use", "notes-api", "allowed", note="x" * 201)
    with pytest.raises(ValueError):
        notes.contract.record("not_listed", "notes-api")
    with pytest.raises(ValueError):
        notes.contract.add_action(Action("restrict_export_flow", "restrict_flow", FLOW, "again", 1, lambda on: None,
                                         lambda: False, "allow_again"))
    notes.health = lambda: Health(True, "x" * 201, {"notes-api": True})  # an answer outside the contract
    notes.contract.health = notes.health
    assert get(notes, "/health") == (503, {"error": "unavailable",
                                           "message": "The system's answer was outside the contract."})

    def broken():
        raise RuntimeError("secret detail: token=abc")
    notes.contract.health = broken
    status, answer = get(notes, "/health")
    assert status == 503 and "secret" not in json.dumps(answer)
    for series in range(70):
        notes.contract.count("reads", 1, key=f"key-{series}", outcome="allowed")
    metrics = get(notes, "/metrics")[1]
    assert len(metrics["series"]) == 64 and metrics["truncated"] is True


def test_the_listener_serves_http_on_loopback_with_a_host_check():
    notes = NotesSystem()
    server = serve(notes.contract, "127.0.0.1", 0)
    port = server.server_address[1]
    try:
        def request(path, *, method="GET", body=None, headers=READ, host=None):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method=method,
                                         headers={**headers, **({"Host": host} if host else {})})
            try:
                with urllib.request.urlopen(req, timeout=5) as response:
                    return response.status, json.loads(response.read()), dict(response.headers)
            except urllib.error.HTTPError as error:
                return error.code, json.loads(error.read()), dict(error.headers)
        status, answer, headers = request("/ready")
        assert status == 200 and answer["system"] == "notes" and headers["Cache-Control"] == "no-store"
        assert "Access-Control-Allow-Origin" not in headers
        assert request("/ready", host="evil.example:80")[0] == 403
        body = json.dumps({"operation_id": "OP-0000000000AA", "target": "key-ops", "run_id": notes.contract.run_id})
        status, answer, _ = request("/controls/revoke_key", method="POST", body=body.encode(), headers=CONTROL)
        assert status == 200 and answer["status"] == "applied"
        assert request("/controls/revoke_key", method="POST", body=b"x" * 5000, headers=CONTROL)[0] == 400
        assert request("/ready", method="DELETE")[0] == 404
    finally:
        server.shutdown()
        server.server_close()


# ----- 1.1.0 (Q9, D32): targeted, temporary controls, and systems with no actions -----

def test_a_targeted_control_takes_only_an_eligible_target_and_its_bounded_parameters():
    s = SignIn()
    refusals = [("rate_limit_logins", "not-an-address", LIMIT, "invalid_target"),
                ("rate_limit_logins", "203.0.113.9", LIMIT, "invalid_target"),        # not eligible
                ("disable_account", "admin", {}, "invalid_target"),                   # protected
                ("disable_account", "bad name!", {}, "invalid_target"),
                ("rate_limit_logins", "198.51.100.7", {"duration_seconds": 300}, "invalid_parameters"),
                ("rate_limit_logins", "198.51.100.7", {**LIMIT, "parameters": {"per_minute": 31}}, "invalid_parameters"),
                ("rate_limit_logins", "198.51.100.7", {**LIMIT, "parameters": {"per_minute": 3, "burst": 1}},
                 "invalid_parameters"),
                ("rate_limit_logins", "198.51.100.7", {"parameters": {"per_minute": 3}}, "invalid_parameters"),
                ("rate_limit_logins", "198.51.100.7", {**LIMIT, "duration_seconds": 301}, "invalid_parameters"),
                ("disable_account", "demo-bob", {"duration_seconds": 60}, "invalid_parameters")]
    for action, target, extra, error in refusals:
        status, answer = s.control(action, target, **extra)
        assert (status, answer["error"]) == (422, error), (action, target, extra)
    assert s.limited == {} and s.disabled == set() and s.get("/events")["events"] == []
    status, result = s.control("rate_limit_logins", "198.51.100.7", **LIMIT)
    assert status == 200 and result["status"] == "applied" and result["expires_at"] == "2026-11-20T12:05:00.000Z"
    assert result["parameters"] == {"per_minute": 3} and s.limited == {"198.51.100.7": 3}
    event = s.get("/events")["events"][-1]
    assert event["detail"] == {"action": "rate_limit_logins", "target": "198.51.100.7", "operation_id": "OP-000000000001",
                               "in_effect": True, "expires_at": "2026-11-20T12:05:00.000Z"}
    # The same request answers the same; the same ID for another target is refused and changes nothing.
    assert s.control("rate_limit_logins", "198.51.100.7", **LIMIT)[1] == result
    assert s.control("rate_limit_logins", "198.51.100.8", **LIMIT)[1]["error"] == "operation_conflict"
    assert s.control("rate_limit_logins", "198.51.100.8", "OP-000000000002", **LIMIT)[1]["status"] == "applied"
    held = s.get("/controls")["controls"]["rate_limit_logins"]
    assert [item["target"] for item in held["targets"]] == ["198.51.100.7", "198.51.100.8"] and held["in_effect"]
    # A reversal names the target and nothing else, and releases only that target.
    assert s.control("lift_login_limit", "198.51.100.7", "OP-000000000003", **LIMIT)[1]["error"] == "invalid_parameters"
    lifted = s.control("lift_login_limit", "198.51.100.7", "OP-000000000004")[1]
    assert lifted["status"] == "applied" and lifted["in_effect"] is False and lifted["expires_at"] is None
    assert s.limited == {"198.51.100.8": 3}
    # A fixed action takes no parameters.
    notes = NotesSystem()
    answer = post(notes, "/controls/revoke_key", {"operation_id": "OP-000000000001", "target": "key-ops",
                                                  "run_id": notes.contract.run_id, "parameters": {"x": 1}})[1]
    assert answer["error"] == "invalid_parameters" and get(notes, "/events")[1]["events"] == []


def test_a_temporary_control_ends_by_itself_with_no_agent():
    s = SignIn()
    s.control("rate_limit_logins", "198.51.100.7", **{**LIMIT, "duration_seconds": 60})
    s.now += timedelta(seconds=59)
    assert s.contract.sweep() == [] and s.limited == {"198.51.100.7": 3}
    s.now += timedelta(seconds=2)
    # No request reaches the system: its own clock calls sweep, and the limit is lifted.
    expired = s.contract.sweep()
    assert s.limited == {} and len(expired) == 1
    assert expired[0]["detail"] == {"action": "rate_limit_logins", "target": "198.51.100.7",
                                    "operation_id": "OP-000000000001", "in_effect": False, "reason": "expired"}
    operation = s.get("/operations/OP-000000000001")
    assert operation["state"] == "applied" and operation["in_effect"] is False and operation["expires_at"] is None
    assert s.get("/controls")["controls"]["rate_limit_logins"]["targets"][0]["in_effect"] is False
    # Every request sweeps first, so a reader never sees a control past its end.
    s.control("rate_limit_logins", "198.51.100.9", "OP-000000000002", **{**LIMIT, "duration_seconds": 30})
    s.now += timedelta(seconds=31)
    assert s.get("/controls")["controls"]["rate_limit_logins"]["in_effect"] is False and s.limited == {}
    # A new run forgets every target and every end.
    s.control("rate_limit_logins", "198.51.100.9", "OP-000000000003", **LIMIT)
    s.limited.clear()  # the system lifts its own controls before a reset
    s.contract.new_run()
    assert s.get("/controls")["controls"]["rate_limit_logins"]["targets"] == [] and s.contract.sweep() == []


def test_an_observe_only_system_declares_no_actions():
    contract = ContractSystem("authlog", "aut", "dep-auth-1", "logins", lambda: Health(True, "Logs arrive.", {"log": True}),
                              control_token=CONTROL_TOKEN, event_types=["login"])
    contract.new_run()
    capabilities = contract.handle("GET", "/capabilities", {})[1]
    assert capabilities["actions"] == [] and contract.handle("GET", "/controls", {})[1]["controls"] == {}
    body = json.dumps({"operation_id": "OP-000000000001", "target": "x", "run_id": contract.run_id}).encode()
    assert contract.handle("POST", "/controls/anything", CONTROL, body)[1]["error"] == "unknown_action"
    assert contract.handle("GET", "/ready", {})[1]["contract_version"] == "1.5.0"


def test_a_read_of_events_may_wait_for_the_next_one():
    """SPEED-2 (contract 1.4.0): `/events?wait=S` answers as soon as an event after `after` is recorded, or after S
    seconds; at once when one is already there; and never waits longer than MAX_EVENTS_WAIT."""
    import threading
    import time

    notes = NotesSystem()
    notes.read("key-staff")  # two events
    began = time.monotonic()
    status, page = get(notes, "/events?after=0&limit=100&wait=5")
    assert status == 200 and len(page["events"]) == 2 and time.monotonic() - began < 0.5  # one was there: at once
    began = time.monotonic()
    status, page = get(notes, "/events?after=2&wait=1")
    assert status == 200 and page["events"] == [] and 0.9 <= time.monotonic() - began < 2  # none came: its wait
    later = threading.Timer(0.3, lambda: notes.read("key-staff"))
    later.start()
    began = time.monotonic()
    status, page = get(notes, "/events?after=2&wait=5")
    later.join()
    assert status == 200 and [event["sequence"] for event in page["events"]] == [3, 4]
    assert time.monotonic() - began < 2  # woken by the event, not at the end of its wait
    for bad in ("/events?wait=6", "/events?wait=-1", "/events?wait=x", "/events?wait=1&wait=2"):
        assert get(notes, bad)[0] == 400, bad
    assert get(notes, "/ready")[1]["contract_version"] == contract_kit.CONTRACT_VERSION == "1.5.0"


# ----- 1.5.0 (D74, OPT-7): a change with no undo -----

def rotating(notes: NotesSystem) -> list[bool]:
    """The notes service with one more action: a permanent rotation of the ops key, once it is revoked."""
    done: list[bool] = []
    notes.contract.add_action(Action("rotate_ops_key", "rotate_credential", "key-ops", "Rotate the ops key.", 6,
                                     lambda on: done.append(on), lambda: bool(done),
                                     permanent_reason="The old secret is destroyed.", requires="revoke_key"))
    return done


def test_a_permanent_action_runs_only_once_its_reversible_step_holds_and_has_no_undo():
    notes = NotesSystem()
    done = rotating(notes)
    listed = {item["name"]: item for item in get(notes, "/capabilities")[1]["actions"]}
    contract_kit.check(get(notes, "/capabilities")[1], "capabilities")
    assert listed["rotate_ops_key"]["reversal"] is None and listed["rotate_ops_key"]["kind"] == "rotate_credential"
    assert listed["rotate_ops_key"]["permanent_reason"] == "The old secret is destroyed."
    assert listed["rotate_ops_key"]["requires"] == "revoke_key" and "permanent_reason" not in listed["revoke_key"]
    status, answer = control(notes, "rotate_ops_key", "key-ops")
    assert status == 200 and answer["status"] == "refused" and answer["reason"] == "required_step_not_in_effect"
    assert done == [] and get(notes, "/events")[1]["events"] == []
    assert control(notes, "revoke_key", "key-ops", "OP-000000000002")[1]["status"] == "applied"
    status, answer = control(notes, "rotate_ops_key", "key-ops", "OP-000000000003")
    assert status == 200 and answer["status"] == "applied" and done == [True]
    contract_kit.check(answer, "control-result")
    # the reversible step may be lifted after; the rotation stays, and nothing lifts it
    assert control(notes, "restore_key", "key-ops", "OP-000000000004")[1]["status"] == "applied"
    assert control(notes, "rotate_ops_key", "key-ops", "OP-000000000005")[1]["status"] == "already_in_effect"
    with pytest.raises(ValueError):
        notes.contract.end("rotate_ops_key")


@pytest.mark.parametrize("fields", [
    {"kind": "rotate_credential"},                                              # a rotation is permanent
    {"kind": "revoke_credential", "permanent_reason": "x"},                     # only a purge or a rotation is
    {"kind": "rotate_credential", "permanent_reason": "x", "reversal": "back"},  # with no reversal
    {"kind": "rotate_credential", "permanent_reason": "x" * 201},
    {"kind": "rotate_credential", "permanent_reason": "x", "max_duration_seconds": 60},
    {"kind": "rotate_credential", "permanent_reason": "x", "requires": "no_such_action"},
    {"kind": "rotate_credential", "permanent_reason": "x", "requires": "restart_exporter"},  # a repair has no undo
    {"kind": "rotate_credential", "permanent_reason": "x", "requires": "set_read_only"},     # another target
    {"kind": "revoke_credential", "requires": "revoke_key"},                    # only a permanent action requires
])
def test_a_permanent_action_says_why_has_no_reversal_and_requires_a_reversible_step_of_its_target(fields):
    notes = NotesSystem()
    with pytest.raises(ValueError):
        notes.contract.add_action(Action(**{"name": "rotate_ops_key", "target": "key-ops", "description": "Rotate.",
                                            "disruption": 6, "switch": lambda on: None, "state": lambda: False,
                                            **fields}))


def test_a_permanent_action_may_have_no_state():
    notes = NotesSystem()
    notes.contract.add_action(Action("purge_exports", "purge", "exporter", "Purge the staged exports.", 6,
                                     lambda on: None, permanent_reason="The exports are deleted."))
    assert control(notes, "purge_exports", "exporter")[1]["status"] == "applied"
    with pytest.raises(ValueError):  # any other kind still needs its state
        notes.contract.add_action(Action("block_more", "block_destination", "x.example.test", "Block it.", 4,
                                         lambda on: None, reversal="unblock_more"))
