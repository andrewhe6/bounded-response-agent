"""Questions for the person at the terminal, or answers from a file for scripts and tests (Q1c, Q2).

Every question has a key. An answer the command was given (an `--answers` JSON file, or an option)
is used as it is, after the same check a typed answer gets; a question nobody answered is asked at
the terminal, or, with no terminal, refused with the key to pass. A secret is never read from the
answers themselves: only from a file an answer names (`<key>_file`), or typed without echo.

`--yes` (Q18b) asks nothing: every question takes its default, a confirmation the command offers
`--yes` for is taken (`assume_yes`), and a question with no safe default stops, naming its key.
"""

from __future__ import annotations

import getpass
import json
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

MAX_ANSWERS_BYTES = 64 * 1024


class NeedsAnswer(ValueError):
    """No terminal to ask at, and no answer given for this key."""


def at_terminal() -> bool:
    """Whether a person can answer at this terminal. On Windows the null device also says it is a
    terminal (found live, Q7), so there the console itself is asked."""
    stream = sys.stdin
    try:
        if stream is None or not stream.isatty():
            return False
        if sys.platform != "win32":
            return True
        import ctypes
        import msvcrt

        mode = ctypes.c_uint32()
        return bool(ctypes.windll.kernel32.GetConsoleMode(msvcrt.get_osfhandle(stream.fileno()), ctypes.byref(mode)))
    except (AttributeError, OSError, ValueError):
        return False


def load_answers(path: Path | None) -> dict[str, Any]:
    """An `--answers` file: one JSON object of question keys."""
    if path is None:
        return {}
    try:
        raw = Path(path).read_bytes()
    except OSError as error:
        raise ValueError(f"The answers file is unavailable ({type(error).__name__}).") from None
    if len(raw) > MAX_ANSWERS_BYTES:
        raise ValueError("The answers file exceeds its size limit.")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError):
        raise ValueError("The answers file isn't JSON.") from None
    if type(data) is not dict:
        raise ValueError("The answers file holds one JSON object.")
    return data


class Asker:
    def __init__(self, answers: dict[str, Any] | None = None, *, interactive: bool | None = None,
                 read: Callable[[str], str] = input, secret: Callable[[str], str] = getpass.getpass,
                 write: Callable[[str], None] = print, assume_yes: bool = False) -> None:
        self.answers = dict(answers or {})
        self.assume_yes = assume_yes
        self.interactive = False if assume_yes else at_terminal() if interactive is None else interactive
        self._read, self._secret, self.say = read, secret, write

    def has(self, key: str) -> bool:
        return key in self.answers

    def _ask(self, prompt: str, key: str, question: str) -> str:
        """One line from the terminal; a closed input (no terminal after all) refuses with the key."""
        try:
            return self._read(prompt)
        except EOFError:
            self.interactive = False
            raise self._refuse(key, question) from None

    def _refuse(self, key: str, question: str) -> NeedsAnswer:
        return NeedsAnswer(f"{question}: no terminal to ask at; give \"{key}\" in --answers.")

    def text(self, key: str, question: str, *, default: str | None = None,
             check: Callable[[str], str] | None = None) -> str:
        """A short answer; `check` returns the value to keep or raises ValueError with what's wrong."""
        check = check or (lambda value: value)
        if key in self.answers:
            return check(str(self.answers[key]).strip())
        if not self.interactive:
            if default is not None:
                return check(default)
            raise self._refuse(key, question)
        while True:
            try:
                reply = self._ask(f"{question}{f' [{default}]' if default else ''}: ", key, question).strip()
            except NeedsAnswer:
                if default is not None:
                    return check(default)
                raise
            reply = reply or (default or "")
            try:
                return check(reply)
            except ValueError as error:
                self.say(f"  {error}")

    def yes(self, key: str, question: str, *, default: bool = False) -> bool:
        if key in self.answers:
            value = self.answers[key]
            if type(value) is not bool:
                raise ValueError(f"\"{key}\" in --answers is true or false.")
            return value
        if not self.interactive:
            return default
        while True:
            try:
                reply = self._ask(f"{question} [{'Y/n' if default else 'y/N'}]: ", key, question).strip().lower()
            except NeedsAnswer:
                return default
            if not reply:
                return default
            if reply in {"y", "yes", "n", "no"}:
                return reply.startswith("y")
            self.say("  Answer y or n.")

    def choose(self, key: str, question: str, options: Sequence[tuple[str, str]], *,
               default: str | None = None) -> str:
        """One of `options` (value, what it means), by its number or its value."""
        values = [value for value, _ in options]
        if key in self.answers:
            value = str(self.answers[key])
            if value not in values:
                raise ValueError(f"\"{key}\" in --answers is one of: {', '.join(values)}.")
            return value
        if not self.interactive:
            if default is not None:
                return default
            raise self._refuse(key, question)
        self.say(question)
        for number, (value, meaning) in enumerate(options, 1):
            self.say(f"  {number}. {value}" + (f": {meaning}" if meaning else ""))
        while True:
            try:
                reply = self._ask(f"Choose 1-{len(options)}{f' [{default}]' if default else ''}: ", key,
                                  question).strip()
            except NeedsAnswer:
                if default is not None:
                    return default
                raise
            if not reply and default is not None:
                return default
            if reply.isdigit() and 1 <= int(reply) <= len(options):
                return values[int(reply) - 1]
            if reply in values:
                return reply
            self.say(f"  Type a number from 1 to {len(options)}.")

    def secret(self, key: str, question: str, *, check: Callable[[str], str]) -> str:
        """A secret: from the file `<key>_file` names, or typed without echo. Never printed."""
        named = self.answers.get(f"{key}_file")
        if named is not None:
            try:
                raw = Path(str(named)).expanduser().read_bytes()[:4097]
            except OSError as error:
                raise ValueError(f"The file \"{key}_file\" names is unavailable ({type(error).__name__}).") from None
            try:
                return check(raw.decode("utf-8-sig").strip())
            except UnicodeError:
                raise ValueError(f"The file \"{key}_file\" names isn't text.") from None
        if not self.interactive:
            raise NeedsAnswer(f"{question}: no terminal to ask at; give \"{key}_file\" in --answers.")
        while True:
            try:
                return check(self._secret(f"{question}: ").strip())
            except EOFError:
                self.interactive = False
                raise NeedsAnswer(f"{question}: no terminal to ask at; give \"{key}_file\" in --answers.") from None
            except ValueError as error:
                self.say(f"  {error}")
