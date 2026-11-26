"""Records that show an edit (section H, H4; threat T50): hash chains over the journals and the decision history.

Each line of `audit.jsonl` and `reports.jsonl` carries the digest of the line before it (`prev`), and the journal's
head (`<kind>.head`: how many lines are chained, and the last one's digest) is sealed with a key in the private
folder (`records.key`, made once, for this user alone, as the local lock's key is: D27). The decision history keeps
an append-only chain in the store (`decision_chain`): every record saved, every later step and every record
pruned adds an entry with the digest of the record as it then is, so an edited, added or deleted record breaks it,
and its head is sealed the same way.

`verify` answers `intact`, `unsigned` (chained, with no key to check the head: a test, or a private folder that
doesn't exist), `broken` (with where, and why) or `absent`. A break in the decision history counts as an unreadable
history (D49): nothing runs automatically until a person looks and reseals it. A break in a journal is reported.
The limit, said plainly: someone who can write both the runtime folder and the private folder can rewrite a chain
and seal it again. Lines written before the chain began are counted as unchained, never as a break.

Standard library only.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from product import paths

KEY_FILE = "records.key"
GENESIS = "0" * 64


def link(prev: str, payload: bytes) -> str:
    """The digest that follows `prev` once `payload` is added."""
    return hashlib.sha256(prev.encode("ascii") + b"\n" + payload).hexdigest()


def key(*, create: bool = True, folder: Path | None = None) -> bytes | None:
    """The sealing key from the private folder; made once, only in a private folder that already exists."""
    folder = folder or paths.config_dir()
    path = folder / KEY_FILE
    try:
        text = path.read_text(encoding="utf-8").strip()
        return bytes.fromhex(text) if re.fullmatch(r"[0-9a-f]{64}", text) else None
    except FileNotFoundError:
        if not create or not folder.is_dir():
            return None
    except OSError:
        return None
    try:
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    except FileExistsError:
        return key(create=False, folder=folder)
    except OSError:
        return None
    value = secrets.token_hex(32)
    with os.fdopen(handle, "wb") as target:
        target.write(value.encode("ascii") + b"\n")
    return bytes.fromhex(value)


def seal(secret: bytes | None, label: str, head: dict[str, Any]) -> str | None:
    if secret is None:
        return None
    body = f"{label}\n{head['base']}\n{head['head']}\n{head['count']}\n{head.get('unchained', 0)}".encode("utf-8")
    return hmac.new(secret, body, hashlib.sha256).hexdigest()


def sealed(secret: bytes | None, label: str, head: dict[str, Any]) -> bool | None:
    """True or False when there is a key to check the head's seal with; None when there is none."""
    if secret is None:
        return None
    expected = seal(secret, label, head)
    return type(head.get("seal")) is str and expected is not None and hmac.compare_digest(head["seal"], expected)


@dataclass(frozen=True)
class Verdict:
    status: str          # intact, unsigned, broken or absent
    count: int = 0
    where: str = ""
    detail: str = ""

    def view(self) -> dict[str, Any]:
        return {"status": self.status, "count": self.count, "where": self.where, "detail": self.detail}

    @property
    def broken(self) -> bool:
        return self.status == "broken"


# ----- a JSONL journal -----

def head_path(path: Path) -> Path:
    return path.with_suffix(".head")


def read_head(path: Path) -> dict[str, Any] | None:
    try:
        head = json.loads(head_path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {"invalid": True}
    return head if type(head) is dict else {"invalid": True}


def write_head(path: Path, head: dict[str, Any], label: str, secret: bytes | None) -> None:
    head = {**head, "seal": seal(secret, label, head)}
    temporary = head_path(path).with_suffix(".head.tmp")
    temporary.write_text(json.dumps(head, sort_keys=True), encoding="utf-8")
    os.replace(temporary, head_path(path))


def next_line(path: Path, record: dict[str, Any], label: str, secret: bytes | None) -> bytes:
    """The record's line, carrying the digest of the line before it; the head moves on once it is written
    (`commit`). A journal with lines and no head began before the chain: those lines are counted as unchained."""
    head = read_head(path)
    if head is None or head.get("invalid"):
        unchained = 0
        if path.exists():
            with path.open("rb") as source:
                unchained = sum(1 for line in source if line.strip())
        head = {"base": GENESIS, "head": GENESIS, "count": 0, "unchained": unchained}
    line = json.dumps({**record, "prev": head["head"]}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return line


def commit(path: Path, line: bytes, label: str, secret: bytes | None) -> None:
    head = read_head(path)
    if head is None or head.get("invalid"):
        unchained = 0
        with path.open("rb") as source:
            unchained = sum(1 for each in source if each.strip()) - 1
        head = {"base": GENESIS, "head": GENESIS, "count": 0, "unchained": max(0, unchained)}
    write_head(path, {"base": head["base"], "head": link(head["head"], line), "count": head["count"] + 1,
                      "unchained": head.get("unchained", 0)}, label, secret)


def verify_journal(path: Path, label: str, secret: bytes | None) -> Verdict:
    """The journal's chain from its first chained line to its head."""
    head = read_head(path)
    if not path.exists():
        return Verdict("absent") if head is None else Verdict("broken", 0, "the whole file",
                                                               "the journal is gone but its head remains")
    if head is None:
        return Verdict("unsigned", 0, "", "no line of this journal is chained yet")
    if head.get("invalid") or not {"base", "head", "count"} <= set(head):
        return Verdict("broken", 0, "its head", "the head is unreadable")
    if sealed(secret, label, head) is False:
        return Verdict("broken", head["count"], "its head", "the head's seal doesn't match")
    with path.open("rb") as source:
        lines = [line.rstrip(b"\r\n") for line in source if line.strip()]
    unchained = head.get("unchained", 0)
    current = head["base"]
    for number, line in enumerate(lines[unchained:], unchained + 1):
        try:
            prev = json.loads(line).get("prev")
        except (ValueError, UnicodeError, AttributeError):
            return Verdict("broken", number - 1 - unchained, f"line {number}", "the line is unreadable")
        if prev != current:
            return Verdict("broken", number - 1 - unchained, f"at line {number}" if number == unchained + 1
                           else f"between lines {number - 1} and {number}",
                           "a line doesn't follow the one before it: one of them was edited, added or removed")
        current = link(current, line)
    count = len(lines) - unchained
    if count != head["count"] or current != head["head"]:
        return Verdict("broken", count, f"after line {len(lines)}",
                       f"the head names {head['count']} chained lines and this journal holds {count}: lines were "
                       "removed or edited at its end")
    return Verdict("intact" if secret is not None else "unsigned", count, "",
                   f"{unchained} older lines carry no chain" if unchained else "")


def strip(record: dict[str, Any]) -> dict[str, Any]:
    """A journal record as its readers know it: without its link."""
    return {name: value for name, value in record.items() if name != "prev"}


# ----- the decision history's chain, in the store -----

def record_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def entry_payload(decision_id: str, kind: str, digest: str) -> bytes:
    return f"{decision_id}\n{kind}\n{digest}".encode("utf-8")


def verify_entries(entries: list[tuple[int, str, str, str, str, str]], records: dict[str, str],
                   head: dict[str, Any] | None, label: str, secret: bytes | None) -> Verdict:
    """`entries`: (seq, decision_id, kind, record digest, prev, digest), oldest first; `records`: each kept
    decision's record text. Each entry follows the one before; each kept record is the one its last entry names;
    a record no entry names, or one whose last entry pruned it, is a break."""
    if head is None:
        return Verdict("unsigned" if not records else "broken", 0, "", "" if not records else
                       "the history has records and no chain")
    if not {"base", "head", "count"} <= set(head):
        return Verdict("broken", 0, "its head", "the head is unreadable")
    if sealed(secret, label, head) is False:
        return Verdict("broken", head["count"], "its head", "the head's seal doesn't match")
    current, last = head["base"], {}
    for seq, decision_id, kind, digest, prev, stored in entries:
        if prev != current or link(current, entry_payload(decision_id, kind, digest)) != stored:
            return Verdict("broken", seq, f"entry {seq}", "an entry doesn't follow the one before it")
        current = stored
        last[decision_id] = (kind, digest)
    if len(entries) != head["count"] or current != head["head"]:
        return Verdict("broken", len(entries), "its end", "entries were removed or edited at its end")
    for decision_id, text in records.items():
        kind, digest = last.get(decision_id, ("missing", ""))
        if kind == "missing":
            return Verdict("broken", len(entries), decision_id, "a decision no entry names was added")
        if kind == "pruned":
            return Verdict("broken", len(entries), decision_id, "a pruned decision is back")
        if record_digest(text) != digest:
            return Verdict("broken", len(entries), decision_id, "a decision was edited")
    for decision_id, (kind, _digest) in last.items():
        if kind != "pruned" and decision_id not in records:
            return Verdict("broken", len(entries), decision_id, "a decision was removed")
    return Verdict("intact" if secret is not None else "unsigned", len(entries))
