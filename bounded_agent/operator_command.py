"""`bounded-agent operator`: the operators who may sign in, and their roles (TRUST-1, decision D77).

    bounded-agent operator list
    bounded-agent operator add <name> --role viewer|approver|admin [--local]
    bounded-agent operator password <name>
    bounded-agent operator local <name>
    bounded-agent operator remove <name>

The list is `operators.json` in the private folder, for every attached system and the hub on this computer. Only the
terminal writes it, and a password is typed at a prompt that doesn't echo it, twice: never an argument, an
environment variable or a page. The first operator is an admin, and adding them turns sign-in on for every
dashboard and the hub (each reads the list again when it changes). The terminal acts as the computer's own operator
(`local`: the first admin, or the one `--local` names). Removing the last operator turns sign-in off.
"""

from __future__ import annotations

import getpass
import sys
from typing import Callable

from product import operators

PROG = "bounded-agent operator"


def ask_password(name: str, *, prompt: Callable[[str], str] = getpass.getpass,
                 interactive: Callable[[], bool] = lambda: sys.stdin.isatty()) -> str:
    if not interactive():
        raise operators.OperatorError("a password is typed at a terminal only")
    first = prompt(f"Password for {name} ({operators.MIN_PASSWORD} characters or more): ")
    if prompt("The same password again: ") != first:
        raise operators.OperatorError("the two passwords differ")
    return first


def listing() -> list[str]:
    data = operators.read()
    if not data["operators"]:
        return ["No operators are listed: sign-in is off, and the dashboards and the hub serve this computer's user.",
                f"Add the first, an admin: {PROG} add <name> --role admin"]
    lines = [f"Sign-in is on for every dashboard and the hub. {len(data['operators'])} listed:"]
    for name in sorted(data["operators"]):
        entry = data["operators"][name]
        mine = ", this computer's (the terminal acts as them)" if name == data.get("local") else ""
        lines.append(f"  {name}: {entry['role']}{mine}, added {entry.get('added_at', 'at an unknown time')}")
    return lines


def main(action: str, name: str | None, role: str | None, local: bool,
         ask: Callable[[str], str] | None = None) -> int:
    ask = ask or ask_password
    try:
        if action == "list":
            print("\n".join(listing()))
            return 0
        if not name:
            raise operators.OperatorError(f"name an operator: {PROG} {action} <name>")
        if action == "add":
            if not role:
                raise operators.OperatorError("give a role: --role viewer, approver or admin")
            first = not operators.read()["operators"]
            operators.may_add(name, role)  # before the password is asked for
            data = operators.add(name, role, ask(name), local=local)
            print(f"Added {name} as {role}" + (", this computer's own operator" if data.get("local") == name else "") + ".")
            if first:
                print("Sign-in is on: every dashboard and the hub now ask for a name and a password. Another operator "
                      "reaches them through an SSH tunnel to the same port (docs/guides/operators.md).")
            return 0
        if action == "password":
            if name not in operators.read()["operators"]:
                raise operators.OperatorError(f"{name} isn't listed")
            operators.set_password(name, ask(name))
            print(f"{name}'s password is changed; their sessions end at their next request.")
            return 0
        if action == "local":
            operators.set_local(name)
            print(f"The terminal now acts as {name}.")
            return 0
        if action == "remove":
            data = operators.remove(name)
            print(f"Removed {name}; their sessions end at their next request."
                  + ("" if data["operators"] else " No one is listed: sign-in is off."))
            return 0
        raise operators.OperatorError(f"{action} isn't an operator action")
    except operators.OperatorError as error:
        print(f"{PROG}: {error}.", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(f"{PROG}: the list of operators ({operators.path()}) can't be read or written: {error}", file=sys.stderr)
        return 1
