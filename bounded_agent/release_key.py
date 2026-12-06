"""The release key (TRUST-2, decision D77): Person A's Ed25519 public key, and what the installer checked.

A release carries `SHA256SUMS`, the digest of each of its files, and `SHA256SUMS.sig`, its signature by Person A's
key, which `dev/release_sign.py` makes and keeps in the private folder. Both installers pin the same public key as
`PUBLIC_KEY` below (`dev/release_sign.py --pin` writes all three, and `--check` holds them to one value). Before
they install a wheel downloaded from a release, the installers verify the signature and the wheel's digest, and
afterwards they write what they checked beside the installed program (`INSTALL_RECORD` in its environment's
folder), which `bounded-agent version` prints. Standard library only: the installed program never verifies a
signature itself.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import sys
from pathlib import Path

# Pinned by `dev/release_sign.py --pin`; empty until Person A makes the key.
PUBLIC_KEY = "ORFM9nB4fT73woKIxtLVls46UgvwDT+itk45GRgNKyc="
INSTALL_RECORD = "bounded-response-install.json"


def fingerprint(key: str = PUBLIC_KEY) -> str | None:
    """`ed25519:` and the first 16 hex digits of the raw key's SHA-256, or None for no key or one that isn't 32 bytes."""
    try:
        raw = base64.b64decode(key, validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(raw) != 32:
        return None
    return "ed25519:" + hashlib.sha256(raw).hexdigest()[:16]


def record(prefix: Path | None = None) -> dict | None:
    """What the installer wrote beside this program, or None when it wrote nothing (a clone, an older installer)."""
    path = (prefix or Path(sys.prefix)) / INSTALL_RECORD
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def summary(version: str, prefix: Path | None = None) -> str:
    """One line for `bounded-agent version`: what was checked before this program was installed."""
    found = record(prefix)
    if found is None:
        return "release check: none recorded (installed from a clone, or by an installer that checks nothing)"
    if found.get("version") != version:
        return f"release check: recorded for {found.get('version')!s:.20}, not for {version}"
    digest = str(found.get("wheel_sha256", ""))[:64]
    if found.get("checked") is True:
        return f"release check: wheel sha256 {digest}, signature verified with {str(found.get('key', ''))[:40]}"
    return f"release check: not checked ({str(found.get('why', 'no reason recorded'))[:120]}); wheel sha256 {digest}"
