"""Operators, their roles and their sessions (TRUST-1, decision D77), offline.

The list is a file in the private folder that only the terminal writes; each password is kept as a scrypt hash; a
session lives in one process's memory and ends when idle, at its lifetime, at sign-out, or when its operator leaves
the list or changes password; failed sign-ins slow down. A fake clock stands in for time.
"""

from __future__ import annotations

import json
import os

import pytest

from product import operators

PASSWORD = "correct horse battery"


@pytest.fixture
def listed(tmp_path, monkeypatch):
    monkeypatch.setenv("BRA_CONFIG_DIR", str(tmp_path / "conf"))
    operators.add("ada", "admin", PASSWORD)
    operators.add("bo", "approver", PASSWORD + " 2")
    operators.add("cy", "viewer", PASSWORD + " 3")
    return operators.path()


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_the_list_keeps_a_hash_never_the_password_and_is_this_users_alone(listed):
    text = listed.read_text(encoding="utf-8")
    assert PASSWORD not in text
    data = json.loads(text)
    assert data["local"] == "ada" and {name: entry["role"] for name, entry in data["operators"].items()} == {
        "ada": "admin", "bo": "approver", "cy": "viewer"}
    assert data["operators"]["ada"]["scrypt"]["n"] == 2 ** 15 and len(data["operators"]["ada"]["scrypt"]["salt"]) == 24
    if os.name == "posix":
        assert listed.stat().st_mode & 0o777 == 0o600
    assert operators.matches(PASSWORD, data["operators"]["ada"]["scrypt"])
    assert not operators.matches(PASSWORD + "!", data["operators"]["ada"]["scrypt"])


def test_the_first_operator_is_an_admin_and_names_follow_the_rules(tmp_path, monkeypatch):
    monkeypatch.setenv("BRA_CONFIG_DIR", str(tmp_path))
    with pytest.raises(operators.OperatorError, match="first operator is an admin"):
        operators.add("bo", "approver", PASSWORD)
    for name in ("Ada", "1ada", "a" * 33, "ad a", "ad/a", ""):
        with pytest.raises(operators.OperatorError, match="a name is"):
            operators.add(name, "admin", PASSWORD)
    with pytest.raises(operators.OperatorError, match="12 to 200"):
        operators.add("ada", "admin", "short")
    with pytest.raises(operators.OperatorError, match="a role is"):
        operators.add("ada", "root", PASSWORD)
    operators.add("ada", "admin", PASSWORD)
    with pytest.raises(operators.OperatorError, match="listed already"):
        operators.add("ada", "viewer", PASSWORD)


def test_the_last_admin_stays_while_anyone_else_is_listed_and_the_last_one_turns_sign_in_off(listed):
    with pytest.raises(operators.OperatorError, match="last admin"):
        operators.remove("ada")
    operators.add("di", "admin", PASSWORD, local=True)
    assert operators.read()["local"] == "di"
    operators.remove("di")
    assert operators.read()["local"] == "ada"  # the computer's own moves to an admin that is left
    for name in ("bo", "cy", "ada"):
        operators.remove(name)
    assert operators.read()["operators"] == {} and not operators.Roster().on()


def test_a_list_that_cant_be_read_is_refused_never_taken_as_none(listed):
    roster = operators.Roster()
    assert roster.on()
    listed.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        roster.on()
    listed.write_text(json.dumps({"operators": {"ada": {"role": "root"}}}), encoding="utf-8")
    with pytest.raises(ValueError):
        roster.on()


def test_the_terminal_acts_as_the_computers_own_operator(listed):
    roster = operators.Roster()
    assert roster.local() == operators.Operator("ada", "admin")
    operators.set_local("cy")
    assert roster.local() == operators.Operator("cy", "viewer")  # the list is read again once it changed


def test_roles_go_up_from_viewer_to_admin():
    viewer, approver, admin = (operators.Operator("x", role) for role in operators.ROLES)
    assert viewer.may("viewer") and not viewer.may("approver") and not viewer.may("admin")
    assert approver.may("approver") and not approver.may("admin")
    assert admin.may("viewer") and admin.may("approver") and admin.may("admin")
    assert admin.label() == "x (admin)"


def test_a_session_signs_in_once_and_ends_when_idle_or_at_its_lifetime(listed):
    clock = Clock()
    sessions = operators.Sessions(operators.Roster(), clock=clock)
    token, operator, waiting = sessions.sign_in("bo", PASSWORD + " 2")
    assert token and operator == operators.Operator("bo", "approver") and waiting == 0
    assert sessions.operator(token) == operator and sessions.operator("another") is None
    clock.now += operators.IDLE_SECONDS - 1
    assert sessions.operator(token) == operator  # in use: idle starts again
    clock.now += operators.IDLE_SECONDS + 1
    assert sessions.operator(token) is None and sessions.sessions == {}

    token, _, _ = sessions.sign_in("bo", PASSWORD + " 2")
    for _ in range(int(operators.LIFETIME_SECONDS // (operators.IDLE_SECONDS - 60)) + 1):
        clock.now += operators.IDLE_SECONDS - 60
        sessions.operator(token)
    assert sessions.operator(token) is None  # 12 hours at most, however busy
    token, _, _ = sessions.sign_in("bo", PASSWORD + " 2")
    sessions.sign_out(token)
    assert sessions.operator(token) is None


def test_a_session_ends_when_its_operator_leaves_or_changes_password_and_follows_a_new_role(listed):
    sessions = operators.Sessions(operators.Roster(), clock=Clock())
    token, _, _ = sessions.sign_in("cy", PASSWORD + " 3")
    data = operators.read()
    data["operators"]["cy"]["role"] = "approver"
    operators.write(data)
    assert sessions.operator(token) == operators.Operator("cy", "approver")  # the role as the list says now
    operators.set_password("cy", PASSWORD + " new")
    assert sessions.operator(token) is None
    token, _, _ = sessions.sign_in("cy", PASSWORD + " new")
    operators.remove("cy")
    assert sessions.operator(token) is None


def test_failed_sign_ins_slow_down_by_name_and_for_everyone(listed, monkeypatch):
    monkeypatch.setattr(operators, "matches", lambda password, stored: password == "right password!")
    clock = Clock()
    sessions = operators.Sessions(operators.Roster(), clock=clock)
    for _ in range(operators.NAME_FAILURES):
        assert sessions.sign_in("bo", "wrong password!") == (None, None, 0)
    token, _, waiting = sessions.sign_in("bo", "right password!")
    assert token is None and waiting > 0  # even the right password waits now
    clock.now += waiting
    assert sessions.sign_in("bo", "wrong password!")[2] == 0
    assert sessions.sign_in("bo", "right password!")[2] > 1  # each failure waits longer
    assert sessions.sign_in("ada", "right password!")[0]  # another name doesn't wait for bo's

    clock.now += operators.MAX_WAIT_SECONDS
    for index in range(operators.GLOBAL_FAILURES):
        sessions.sign_in(f"guess{index}", "wrong password!")  # names nobody lists count too
    assert sessions.sign_in("ada", "right password!")[2] > 0  # everyone waits a minute
    clock.now += 61
    assert sessions.sign_in("ada", "right password!")[0]


def test_an_unlisted_name_costs_as_much_as_a_listed_one(listed, monkeypatch):
    checked = []
    real = operators.matches
    monkeypatch.setattr(operators, "matches", lambda password, stored: checked.append(stored) or real(password, stored))
    assert operators.Roster().check("nobody", PASSWORD) is None and checked == [operators.DUMMY]


def test_the_cookie_is_http_only_strict_and_named_for_its_port():
    assert operators.cookie(8010, "abc") == "bra_session_8010=abc; Path=/; HttpOnly; SameSite=Strict"
    assert "Max-Age=0" in operators.cleared(8010) and operators.cookie_name(8011) != operators.cookie_name(8010)


def test_the_current_operator_is_named_in_the_audit_journal(tmp_path):
    from product.runtime_store import RuntimeJournal
    journal = RuntimeJournal(tmp_path)
    entry = {"audit_id": "AUD-1", "created_at": "2026-12-05T00:00:00+00:00", "event_type": "x", "subject_id": "y",
             "details": "{}"}
    journal.append("audit", entry)
    acting = operators.CURRENT.set(operators.Operator("bo", "approver"))
    try:
        journal.append("audit", {**entry, "audit_id": "AUD-2"})
    finally:
        operators.CURRENT.reset(acting)
    found = {item["audit_id"]: item for item in journal.tail("audit", 5)}
    assert "operator" not in found["AUD-1"] and found["AUD-2"]["operator"] == "bo (approver)"
