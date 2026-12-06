"""Signed releases (TRUST-2, decision D77), offline.

A release's `SHA256SUMS` is signed with Person A's Ed25519 key; both installers pin its public key, verify the
signature and the wheel's digest before they install a downloaded wheel, and write what they checked beside the
installed program for `bounded-agent version`. The keys here are throwaway ones made in a scratch folder; the
installers' own check script runs in process with this environment's `cryptography`. An end-to-end run of each
installer against a signed release in a folder is in the TRUST record, not here: it installs from the index.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from bounded_agent import cli, lockfile, release_key
from product import __version__

REPO = Path(__file__).resolve().parents[2]
PASSPHRASE = b"a throwaway passphrase"


def load(name: str):
    """A dev/ script by its file: putting dev/ on sys.path would shadow modules of the same name."""
    spec = importlib.util.spec_from_file_location(f"dev_{name}", REPO / "dev" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


signing, assets = load("release_sign"), load("release_assets")
PS1 = (REPO / "install" / "install.ps1").read_text(encoding="utf-8")
SH = (REPO / "install" / "install.sh").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def key_folder(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("key")
    signing.new_key(folder, PASSPHRASE)
    return folder


@pytest.fixture
def public(key_folder) -> str:
    return signing.public_of(key_folder)


@pytest.fixture
def release(tmp_path) -> Path:
    """A release folder: a wheel-named file, the installers, the lock and `SHA256SUMS`."""
    tree = tmp_path / "tree"
    for name in assets.COPIED:
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / name, tree / name)
    wheel = tmp_path / f"bounded_response_agent-{__version__}-py3-none-any.whl"
    wheel.write_bytes(b"a wheel's bytes")
    out = tmp_path / "release"
    assets.collect(tree, wheel, out)
    return out


def check_script(monkeypatch, prefix: Path):
    """The installers' check script, as a module, with the installed program's folder at `prefix`."""
    namespace: dict = {"__name__": "check_release"}
    exec(compile(signing.CHECK_SCRIPT, "check-release.py", "exec"), namespace)
    monkeypatch.setattr(sys, "prefix", str(prefix))
    return namespace


# The key and the signature.

def test_a_new_key_is_encrypted_kept_for_this_user_and_never_overwritten(key_folder, public):
    pem = (key_folder / signing.KEY_FILE).read_bytes()
    assert b"ENCRYPTED PRIVATE KEY" in pem and release_key.fingerprint(public)
    with pytest.raises(ValueError, match="there already"):
        signing.new_key(key_folder, PASSPHRASE)
    with pytest.raises(ValueError, match="12 characters"):
        signing.new_key(key_folder.parent / "short", b"too short")


def test_a_signed_release_verifies_and_every_file_it_lists_matches(release, key_folder, public):
    target = signing.sign(release, key_folder, PASSPHRASE, pinned=public)
    assert target.name == "SHA256SUMS.sig" and len(base64.b64decode(target.read_bytes().strip())) == 64
    assert signing.verify(release, public) == []
    (release / "install.sh").write_bytes(b"echo swapped\n")
    assert signing.verify(release, public) == ["install.sh doesn't have the digest SHA256SUMS names"]


def test_signing_refuses_a_key_that_isnt_pinned_and_a_wrong_passphrase(release, key_folder, public, tmp_path):
    other = tmp_path / "other"
    other_public = signing.new_key(other, PASSPHRASE)
    with pytest.raises(ValueError, match="isn't the one the code pins"):
        signing.sign(release, other, PASSPHRASE, pinned=public)
    with pytest.raises(ValueError, match="passphrase doesn't open"):
        signing.sign(release, key_folder, b"not the passphrase", pinned=public)
    assert not (release / "SHA256SUMS.sig").exists()
    signing.sign(release, other, PASSPHRASE, pinned=other_public)
    assert signing.verify(release, public) == [f"SHA256SUMS isn't signed by {release_key.fingerprint(public)}"]


def test_the_passphrase_is_asked_at_a_terminal_only(monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    with pytest.raises(ValueError, match="terminal only"):
        signing.ask_passphrase(twice=False)


# The pins.

def test_one_key_is_pinned_in_the_code_and_both_installers():
    found = signing.pins()
    assert set(found) == {"bounded_agent/release_key.py", "install/install.ps1", "install/install.sh"}
    assert len(set(found.values())) == 1 and None not in found.values()
    key = found["install/install.sh"]
    assert key == release_key.PUBLIC_KEY and (key == "" or release_key.fingerprint(key))


def test_the_installers_release_check_is_the_one_written_here_from_the_lock():
    requirements = signing.check_requirements((REPO / lockfile.LOCK).read_text(encoding="utf-8"))
    start, end = signing.region(PS1, "    ")
    assert PS1[start:end] == signing.powershell_region(release_key.PUBLIC_KEY, requirements)
    start, end = signing.region(SH, "")
    assert SH[start:end] == signing.shell_region(release_key.PUBLIC_KEY, requirements)
    found = lockfile.entries((REPO / lockfile.LOCK).read_text(encoding="utf-8"))
    for name in signing.CHECK_PACKAGES:
        assert f"{found[name].name}=={found[name].version}" in requirements
        assert all(f"--hash=sha256:{digest}" in requirements for digest in found[name].hashes)


def test_pin_writes_the_key_and_check_finds_what_differs(tmp_path, monkeypatch, public):
    for name, source in (("CODE", "bounded_agent/release_key.py"), ("PS1", "install/install.ps1"),
                         ("SH", "install/install.sh")):
        copy = tmp_path / Path(source).name
        copy.write_bytes((REPO / source).read_bytes())
        monkeypatch.setattr(signing, name, copy)
    with pytest.raises(ValueError, match="isn't an Ed25519"):
        signing.pin("not a key")
    signing.pin(public)
    assert set(signing.pins().values()) == {public} and signing.problems() == []
    text = signing.SH.read_text(encoding="utf-8")
    signing.SH.write_text(text.replace(f'RELEASE_KEY="{public}"', 'RELEASE_KEY=""'), encoding="utf-8")
    assert any("different keys" in line for line in signing.problems())
    signing.pin(public)
    text = signing.PS1.read_text(encoding="utf-8")
    signing.PS1.write_text(re.sub(r"--hash=sha256:[0-9a-f]{64}", "--hash=sha256:" + "0" * 64, text, count=1),
                           encoding="utf-8")
    assert signing.problems() == ["install.ps1's release check isn't the one dev/release_sign.py writes: --pin"]


def test_check_says_when_no_key_is_pinned_yet(monkeypatch):
    places = ("bounded_agent/release_key.py", "install/install.ps1", "install/install.sh")
    monkeypatch.setattr(signing, "pins", lambda: dict.fromkeys(places, ""))
    assert any("no release key is pinned yet" in line for line in signing.problems())


# The installers' check script.

def test_the_installers_check_passes_a_signed_wheel_and_refuses_a_changed_one(release, key_folder, public, tmp_path,
                                                                             monkeypatch, capsys):
    signing.sign(release, key_folder, PASSPHRASE, pinned=public)
    script = check_script(monkeypatch, tmp_path)
    wheel = release / f"bounded_response_agent-{__version__}-py3-none-any.whl"
    sums, signature = release / "SHA256SUMS", release / "SHA256SUMS.sig"
    assert script["verify"](public, sums, signature, wheel) == 0
    assert f"Signature verified with {release_key.fingerprint(public)}" in capsys.readouterr().out
    wheel.write_bytes(b"another wheel's bytes")
    assert script["verify"](public, sums, signature, wheel) == 3
    assert "isn't the file the signed SHA256SUMS names" in capsys.readouterr().out


def test_the_installers_check_refuses_a_signature_by_another_key_or_none(release, key_folder, public, tmp_path,
                                                                        monkeypatch, capsys):
    signing.sign(release, key_folder, PASSPHRASE, pinned=public)
    script = check_script(monkeypatch, tmp_path)
    wheel = release / f"bounded_response_agent-{__version__}-py3-none-any.whl"
    other = signing.new_key(tmp_path / "other", PASSPHRASE)
    for key, signature in ((other, None), (public, base64.b64encode(bytes(64))), (public, b"not base64!")):
        if signature is not None:
            (release / "SHA256SUMS.sig").write_bytes(signature)
        assert script["verify"](key, release / "SHA256SUMS", release / "SHA256SUMS.sig", wheel) == 2
        assert "isn't signed by the key this installer pins" in capsys.readouterr().out


def test_what_was_checked_is_recorded_beside_the_program_and_version_prints_it(release, public, tmp_path,
                                                                              monkeypatch, capsys):
    script = check_script(monkeypatch, tmp_path)
    wheel = release / f"bounded_response_agent-{__version__}-py3-none-any.whl"
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    assert script["record"](str(wheel), "yes", public, "none") == 0
    found = json.loads((tmp_path / release_key.INSTALL_RECORD).read_text(encoding="utf-8"))
    assert found["version"] == __version__ and found["wheel_sha256"] == digest and found["checked"] is True
    assert found["key"] == script["fingerprint"](public) == release_key.fingerprint(public)
    assert release_key.summary(__version__, tmp_path) == (
        f"release check: wheel sha256 {digest}, signature verified with {release_key.fingerprint(public)}")
    assert cli.main(["version"]) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == release_key.summary(__version__, tmp_path)

    script["record"](str(wheel), "no", "none", "a wheel named on the command line")
    assert release_key.summary(__version__, tmp_path) == (
        f"release check: not checked (a wheel named on the command line); wheel sha256 {digest}")
    assert release_key.summary("9.9.9", tmp_path) == f"release check: recorded for {__version__}, not for 9.9.9"
    (tmp_path / release_key.INSTALL_RECORD).unlink()
    assert release_key.summary(__version__, tmp_path).startswith("release check: none recorded")


# The installers around it.

@pytest.mark.parametrize("text", [PS1, SH], ids=["install.ps1", "install.sh"])
def test_the_installers_check_before_they_stop_an_instance_or_install(text):
    verify = text.index("verify $ReleaseKey" if "$ReleaseKey" in text else 'verify "$RELEASE_KEY"')
    assert verify < text.index("stop --all") < text.index("uv tool install --force")
    assert text.index("pins no release key") < verify  # no key pinned: a downloaded release isn't installed
    assert "--require-hashes -r" in text[text.index(signing.END):verify]  # the check's packages, by hash
    for reason in ("a wheel named on the command line", "a wheel BRA_WHEEL named", "built from a clone"):
        assert reason in text
    assert "Not checking the wheel's signature" in text and "BRA_RELEASE" in text
    recorded = text.index("record $Wheel") if "$Wheel" in text else text.index('record "$WHEEL"')
    assert recorded > text.index("--require-hashes --reinstall --no-deps")  # once installed and checked
