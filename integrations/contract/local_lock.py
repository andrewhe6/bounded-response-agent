"""The local lock: a person's review pins an attached system's manifest on this computer (Q4b, D27).

    <private folder>/lock.json   {"lock_version": 1, "kind": "local", "systems": {<system>: entry}}
    <private folder>/lock.key    a random key, made once; never printed, never committed

An entry records the SHA-256 digests of the system's manifest, reference and (if one was reviewed)
map, who reviewed them and when, and every part the review confirmed; `bounded-agent review`
(bounded_agent/review.py) writes it, signed with HMAC-SHA256 under the key. This module only reads
and checks it. Bounded Response pins a local manifest only when its entry has exactly that shape, every
part confirmed, a signature that verifies, and digests equal to the files' bytes now. An entry
edited by hand or copied from another computer doesn't verify (T24): that system observes only.
Whoever holds this folder holds the key too, so the signature stops edits made outside the review,
not the folder's own owner. The manifests this build ships keep their committed lock,
`manifests/lock.json` (D20). Standard library only.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

LOCK, KEY = "lock.json", "lock.key"
VERSION = 1
PARTS = ("wording", "detection", "comparison", "reference", "policy")
ENTRY_KEYS = {"manifest", "reference", "map", "options", "reviewer", "reviewed_at", "parts", "signature",
              "scripted"}
DIGEST = re.compile(r"^[0-9a-f]{64}$")
SYSTEM = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
MAX_BYTES = 256 * 1024


def key(folder: Path) -> bytes | None:
    """The local lock's key, or None when it is missing or malformed. Only the review makes one."""
    try:
        text = (Path(folder) / KEY).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return bytes.fromhex(text) if re.fullmatch(r"[0-9a-f]{64}", text) else None


def _payload(system: str, entry: dict[str, Any]) -> bytes:
    body = {name: value for name, value in entry.items() if name != "signature"}
    return json.dumps({"system": system, **body}, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign(secret: bytes, system: str, entry: dict[str, Any]) -> str:
    return hmac.new(secret, _payload(system, entry), hashlib.sha256).hexdigest()


def raw(folder: Path) -> dict[str, Any]:
    """The lock's entries as written, unchecked; {} when there is no valid lock file."""
    try:
        data = (Path(folder) / LOCK).read_bytes()
    except OSError:
        return {}
    if len(data) > MAX_BYTES:
        return {}
    try:
        parsed = json.loads(data.decode("utf-8"))
    except (UnicodeError, ValueError):
        return {}
    if type(parsed) is not dict or parsed.get("lock_version") != VERSION or parsed.get("kind") != "local" \
            or type(parsed.get("systems")) is not dict:
        return {}
    return parsed["systems"]


def _shape(entry: Any) -> bool:
    if type(entry) is not dict or set(entry) - ENTRY_KEYS or not {"manifest", "reference", "reviewer", "reviewed_at",
                                                                   "parts", "signature"} <= set(entry):
        return False
    if not all(type(entry.get(name)) is str and DIGEST.fullmatch(entry[name]) for name in
               ("manifest", "reference", *(name for name in ("map", "options") if name in entry))):
        return False
    if type(entry["reviewer"]) is not str or not 0 < len(entry["reviewer"]) <= 80:
        return False
    try:
        datetime.fromisoformat(str(entry["reviewed_at"]))
    except ValueError:
        return False
    return (entry["parts"] == list(PARTS) and type(entry["signature"]) is str
            and entry.get("scripted", True) is True)


def entries(folder: Path) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """The entries that verify, and why each of the others doesn't."""
    secret = key(folder)
    good, bad = {}, {}
    for system, entry in raw(folder).items():
        if not SYSTEM.fullmatch(str(system)):
            continue
        if not _shape(entry):
            bad[system] = "its entry in the local lock isn't one a review writes"
        elif secret is None:
            bad[system] = "the local lock's key is missing, so its entry can't be checked"
        elif not hmac.compare_digest(entry["signature"].encode("utf-8", "surrogatepass"), sign(secret, system, entry).encode()):
            bad[system] = "its entry in the local lock doesn't verify: it was changed outside the review, or copied"
        else:
            good[system] = entry
    return good, bad


def serialize(systems: dict[str, Any]) -> str:
    return json.dumps({"lock_version": VERSION, "kind": "local", "systems": dict(sorted(systems.items()))},
                      indent=2) + "\n"
