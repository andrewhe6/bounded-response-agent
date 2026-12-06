"""`bounded-agent operator` (TRUST-1, decision D77): the list of operators, written from the terminal only.

A password is typed twice at a prompt that doesn't echo it: never an argument, and never at a prompt with no
terminal. The first operator is an admin and turns sign-in on; removing the last turns it off.
"""

from __future__ import annotations

import pytest

from bounded_agent import cli, operator_command
from product import operators

PASSWORD = "a long enough password"
ASK = operator_command.ask_password  # the real prompt, with its questions answered here


def run(capsys, *argv):
    code = cli.main(["operator", *argv])
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_the_first_operator_is_an_admin_and_turns_sign_in_on(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BRA_CONFIG_DIR", str(tmp_path / "conf"))
    answers = iter([PASSWORD] * 4)  # two operators, each typed twice: a refused one asks nothing
    monkeypatch.setattr(operator_command, "ask_password",
                        lambda name: operator_command_ask(name, answers))
    code, said = run(capsys, "list")
    assert code == 0 and "sign-in is off" in said
    code, said = run(capsys, "add", "bo", "--role", "approver")
    assert code == 2 and "first operator is an admin" in said
    code, said = run(capsys, "add", "ada", "--role", "admin")
    assert code == 0 and "Sign-in is on" in said and "this computer's own operator" in said
    code, said = run(capsys, "add", "bo", "--role", "approver")
    assert code == 0 and "Sign-in is on" not in said
    code, said = run(capsys, "list")
    assert "ada: admin, this computer's" in said and "bo: approver," in said
    assert PASSWORD not in operators.path().read_text(encoding="utf-8")


def operator_command_ask(name, answers):
    return ASK(name, prompt=lambda question: next(answers), interactive=lambda: True)


def test_a_password_is_typed_twice_at_a_terminal_only():
    with pytest.raises(operators.OperatorError, match="at a terminal only"):
        operator_command.ask_password("ada", prompt=lambda question: PASSWORD, interactive=lambda: False)
    answers = iter([PASSWORD, PASSWORD + "!"])
    with pytest.raises(operators.OperatorError, match="differ"):
        operator_command.ask_password("ada", prompt=lambda question: next(answers), interactive=lambda: True)


def test_removing_the_last_admin_is_refused_and_the_last_one_turns_sign_in_off(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BRA_CONFIG_DIR", str(tmp_path / "conf"))
    operators.add("ada", "admin", PASSWORD)
    operators.add("cy", "viewer", PASSWORD)
    code, said = run(capsys, "remove", "ada")
    assert code == 2 and "last admin" in said
    assert run(capsys, "remove", "cy")[0] == 0
    code, said = run(capsys, "remove", "ada")
    assert code == 0 and "sign-in is off" in said


def test_local_names_whom_the_terminal_acts_as(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BRA_CONFIG_DIR", str(tmp_path / "conf"))
    operators.add("ada", "admin", PASSWORD)
    operators.add("bo", "approver", PASSWORD)
    assert run(capsys, "local", "bo") == (0, "The terminal now acts as bo.\n")
    assert operators.Roster().local() == operators.Operator("bo", "approver")
    code, said = run(capsys, "local", "nobody")
    assert code == 2 and "isn't listed" in said


def test_a_password_change_asks_twice(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BRA_CONFIG_DIR", str(tmp_path / "conf"))
    operators.add("ada", "admin", PASSWORD)
    answers = iter(["another long password", "another long password"])
    monkeypatch.setattr(operator_command, "ask_password", lambda name: operator_command_ask(name, answers))
    code, said = run(capsys, "password", "ada")
    assert code == 0 and "sessions end" in said
    assert operators.Roster().check("ada", "another long password") is not None
