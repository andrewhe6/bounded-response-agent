"""The lab's demo sign-in app in Bounded Response (Q14): vendored unchanged, attached by data alone.

The vendored `signin.py` matches its SOURCE.json; no Python under `integrations/` knows it; the
reviewed manifest this repository ships (`manifests/signin/`) is pinned and matches what the app
offers; and the system check passes over the app in process.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from integrations.contract.manifest import load
from integrations.contract.scan import compatible
from contract_client import client_for
from integrations.contract.conformance import verify
from notes_system import READ_TOKEN as NOTES_READ_TOKEN
from signin_system import VENDORED, SignInSystem

REPO = Path(__file__).resolve().parents[2]


def test_the_vendored_app_matches_its_source():
    source = json.loads((VENDORED / "SOURCE.json").read_text(encoding="utf-8"))
    assert source["path"] == "signin/" and source["tag"] == "signin-v1.1.0" and len(source["commit"]) == 40
    for name, digest in source["sha256_lf"].items():
        assert hashlib.sha256((VENDORED / name).read_bytes()).hexdigest() == digest, name


def test_no_python_in_integrations_knows_the_sign_in_app():
    for path in (REPO / "integrations").rglob("*.py"):
        text = path.read_text(encoding="utf-8").lower()
        assert "signin" not in text and "sign-in app" not in text, path


def test_the_shipped_manifest_is_pinned_and_matches_the_app(tmp_path):
    manifest = load("signin")
    assert manifest.pinned and manifest.data["title"] == "Demo sign-in app"
    system = SignInSystem()
    capabilities = system.contract.handle("GET", "/capabilities", {"Authorization": "Bearer signin-read-token-0123456789"})[1]
    assert compatible(manifest, capabilities)
    system = SignInSystem(read_token=NOTES_READ_TOKEN)  # the read token the helper writes
    system.sign_in("dana", "wrong", "198.51.100.7")
    settings, client = client_for(tmp_path, system.contract.handle)
    checks = {check.name: check for check in verify(settings, client, manifest)}
    failed = {name: check.detail for name, check in checks.items() if check.status == "FAIL"}
    assert not failed, failed
    assert checks["Manifest"].status == "OK" and checks["Standard events"].status == "OK"
