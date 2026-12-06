"""Signed releases (TRUST-2, D77): Person A's Ed25519 key, its pin, and a release's signature. Run it from a clone:

    python dev/release_sign.py --new-key        make the key, once: asks for a passphrase, prints the public key
    python dev/release_sign.py --pin            pin the public key, and the installers' release check, in the code
    python dev/release_sign.py --check          offline: one key pinned in all three places, the check as written here
    python dev/release_sign.py --sign FOLDER    sign a release's SHA256SUMS (dev/release_assets.py --sign does it too)
    python dev/release_sign.py --verify FOLDER  check a release's signature and every file it lists

The key lives in the private folder (`release/signing-key.pem`, encrypted with the passphrase, readable by this user
alone) beside its public half (`signing-key.pub`), never in a repository; `--key` names another. It never prints the
key or the passphrase. `--pin` writes the public key into `bounded_agent/release_key.py` and both installers, and
writes each installer's release check: the script it runs and the packages it runs with (`cryptography` and what it
needs, at the lock's versions with every hash), so `--check` and the suite hold the installers to this file and to
the lock. A release signs `SHA256SUMS` alone: it names the digest of every other file. A new key needs new
installers: every installer released before it pins the old one.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import getpass
import hashlib
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bounded_agent import lockfile, release_key  # noqa: E402
from product import paths  # noqa: E402

SUMS, SIGNATURE = "SHA256SUMS", "SHA256SUMS.sig"
KEY_FILE, PUBLIC_FILE = "signing-key.pem", "signing-key.pub"
CHECK_PACKAGES = ("cryptography", "cffi", "pycparser")  # what the installers' check installs, and all it needs
CODE = ROOT / "bounded_agent" / "release_key.py"
PS1, SH = ROOT / "install" / "install.ps1", ROOT / "install" / "install.sh"
BEGIN = "# The release check (TRUST-2, D77): written by dev/release_sign.py --pin; edit it there."
END = "# (The release check ends here.)"

# The script both installers write and run: `verify` with the check's own packages, `record` with the installed
# program's Python, whose folder the record goes in (bounded_agent/release_key.py reads it).
CHECK_SCRIPT = '''\
# Bounded Response's release check (TRUST-2, D77), written by its installer and run once.
import base64
import binascii
import hashlib
import json
import sys
import time
from pathlib import Path


def fingerprint(key):
    return "ed25519:" + hashlib.sha256(base64.b64decode(key, validate=True)).hexdigest()[:16]


def verify(key, sums, signature, wheel):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    data = Path(sums).read_bytes()
    try:
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(key, validate=True))
        public.verify(base64.b64decode(Path(signature).read_bytes().strip(), validate=True), data)
    except (InvalidSignature, ValueError, binascii.Error):
        print("The release's SHA256SUMS isn't signed by the key this installer pins.")
        return 2
    listed = {}
    for line in data.decode("ascii", "replace").splitlines():
        digest, _, name = line.partition("  ")
        listed[name.strip()] = digest.strip()
    name = Path(wheel).name
    actual = hashlib.sha256(Path(wheel).read_bytes()).hexdigest()
    if listed.get(name) != actual:
        print(f"{name} isn't the file the signed SHA256SUMS names: its sha256 is {actual}.")
        return 3
    print(f"Signature verified with {fingerprint(key)}; {name} has the digest it names.")
    return 0


def record(wheel, checked, key, why):
    name = Path(wheel).name
    parts = name.split("-")
    verified = checked == "yes"
    found = {"version": parts[1] if len(parts) > 2 else None, "wheel": name,
             "wheel_sha256": hashlib.sha256(Path(wheel).read_bytes()).hexdigest(), "checked": verified,
             "key": fingerprint(key) if verified else None, "why": None if verified else why,
             "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    target = Path(sys.prefix) / "bounded-response-install.json"
    target.write_text(json.dumps(found, indent=2) + "\\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    action, rest = sys.argv[1], sys.argv[2:6]
    sys.exit(verify(*rest) if action == "verify" else record(*rest))
'''


def key_folder() -> Path:
    return paths.config_dir() / "release"


def check_requirements(lock_text: str) -> str:
    """The check's packages as a requirements file uv installs with `--require-hashes`: the lock's own entries."""
    found = lockfile.entries(lock_text)
    lines = []
    for name in CHECK_PACKAGES:
        item = found.get(name)
        if item is None:
            raise ValueError(f"the lock has no {name}, which the installers' release check needs")
        head = f"{item.name}=={item.version}" + (f" ; {item.marker}" if item.marker else "")
        hashes = [f"    --hash=sha256:{digest}" for digest in item.hashes]
        lines.append(" \\\n".join([head, *hashes]))
    return "\n".join(lines) + "\n"


def powershell_region(key: str, requirements: str) -> str:
    return (f"    {BEGIN}\n    $ReleaseKey = \"{key}\"\n    $CheckRequirements = @'\n{requirements}'@\n"
            f"    $CheckScript = @'\n{CHECK_SCRIPT}'@\n    {END}\n")


def shell_region(key: str, requirements: str) -> str:
    return (f"{BEGIN}\nRELEASE_KEY=\"{key}\"\ncheck_requirements() {{\ncat <<'REQUIREMENTS'\n{requirements}"
            f"REQUIREMENTS\n}}\ncheck_script() {{\ncat <<'SCRIPT'\n{CHECK_SCRIPT}SCRIPT\n}}\n{END}\n")


def region(text: str, indent: str) -> tuple[int, int]:
    """Where an installer's release check starts and ends (the end line included)."""
    start = text.index(indent + BEGIN)
    end = text.index(indent + END, start) + len(indent + END) + 1
    return start, end


def pinned_key(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text, re.M)
    return match[1] if match else None


def pins() -> dict[str, str | None]:
    """The public key each of the three places pins."""
    return {"bounded_agent/release_key.py": pinned_key(CODE.read_text(encoding="utf-8"), r'^PUBLIC_KEY = "([^"]*)"$'),
            "install/install.ps1": pinned_key(PS1.read_text(encoding="utf-8"), r'^    \$ReleaseKey = "([^"]*)"$'),
            "install/install.sh": pinned_key(SH.read_text(encoding="utf-8"), r'^RELEASE_KEY="([^"]*)"$')}


def problems() -> list[str]:
    """What `--check` finds wrong: no key, keys that differ, or a release check that isn't the one written here."""
    wrong = []
    found = pins()
    keys = set(found.values())
    if len(keys) != 1:
        wrong.append("the three places pin different keys: " + ", ".join(f"{where} {fingerprint_or(key)}"
                                                                         for where, key in found.items()))
    elif keys == {""}:
        wrong.append("no release key is pinned yet: python dev/release_sign.py --new-key, then --pin")
    elif release_key.fingerprint(keys.pop() or "") is None:
        wrong.append("the pinned release key isn't an Ed25519 public key")
    requirements = check_requirements((ROOT / lockfile.LOCK).read_text(encoding="utf-8"))
    key = found["install/install.ps1"] or ""
    ps1, sh = PS1.read_text(encoding="utf-8"), SH.read_text(encoding="utf-8")
    start, end = region(ps1, "    ")
    if ps1[start:end] != powershell_region(key, requirements):
        wrong.append("install.ps1's release check isn't the one dev/release_sign.py writes: --pin")
    start, end = region(sh, "")
    if sh[start:end] != shell_region(found["install/install.sh"] or "", requirements):
        wrong.append("install.sh's release check isn't the one dev/release_sign.py writes: --pin")
    return wrong


def fingerprint_or(key: str | None) -> str:
    return release_key.fingerprint(key or "") or "(none)"


def pin(key: str) -> None:
    """Write `key` into the code and both installers, with the installers' release check from the lock."""
    if release_key.fingerprint(key) is None:
        raise ValueError("that isn't an Ed25519 public key (32 bytes, base64)")
    write_check(key)


def write_check(key: str) -> None:
    requirements = check_requirements((ROOT / lockfile.LOCK).read_text(encoding="utf-8"))
    code = CODE.read_text(encoding="utf-8")
    code = re.sub(r'^PUBLIC_KEY = "[^"]*"$', f'PUBLIC_KEY = "{key}"', code, count=1, flags=re.M)
    for path, indent, write in ((PS1, "    ", powershell_region), (SH, "", shell_region)):
        text = path.read_text(encoding="utf-8")
        start, end = region(text, indent)
        path.write_bytes((text[:start] + write(key, requirements) + text[end:]).encode("utf-8"))
    CODE.write_bytes(code.encode("utf-8"))


def write_private(path: Path, data: bytes) -> None:
    """A new file for this user alone (0600 where modes exist); never over one that exists."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(handle, "wb") as target:
        target.write(data)


def new_key(folder: Path, passphrase: bytes) -> str:
    """Make the key in `folder`, encrypted with `passphrase`; returns the public key (base64). Never overwrites."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    if (folder / KEY_FILE).exists() or (folder / PUBLIC_FILE).exists():
        raise ValueError(f"{folder / KEY_FILE} is there already: a new key needs new installers, so move it first")
    if len(passphrase) < 12:
        raise ValueError("the passphrase needs at least 12 characters")
    private = Ed25519PrivateKey.generate()
    pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.BestAvailableEncryption(passphrase))
    public = base64.b64encode(private.public_key().public_bytes(serialization.Encoding.Raw,
                                                                 serialization.PublicFormat.Raw)).decode("ascii")
    write_private(folder / KEY_FILE, pem)
    write_private(folder / PUBLIC_FILE, (public + "\n").encode("ascii"))
    return public


def public_of(folder: Path) -> str:
    try:
        return (folder / PUBLIC_FILE).read_text(encoding="ascii").strip()
    except OSError:
        raise ValueError(f"there is no {folder / PUBLIC_FILE}: python dev/release_sign.py --new-key") from None


def sign(release: Path, folder: Path, passphrase: bytes, pinned: str | None = None) -> Path:
    """Sign `release/SHA256SUMS` with the key in `folder`, which must be the pinned one; checks it back."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    pinned = release_key.PUBLIC_KEY if pinned is None else pinned
    sums = release / SUMS
    if not sums.is_file():
        raise ValueError(f"there is no {sums}: python dev/release_assets.py first")
    try:
        private = serialization.load_pem_private_key((folder / KEY_FILE).read_bytes(), password=passphrase)
    except OSError:
        raise ValueError(f"there is no {folder / KEY_FILE}") from None
    except (ValueError, TypeError):
        raise ValueError("the passphrase doesn't open the key") from None
    if not isinstance(private, Ed25519PrivateKey):
        raise ValueError("the key isn't an Ed25519 key")
    public = base64.b64encode(private.public_key().public_bytes(serialization.Encoding.Raw,
                                                                 serialization.PublicFormat.Raw)).decode("ascii")
    if public != pinned:
        raise ValueError(f"the key ({release_key.fingerprint(public)}) isn't the one the code pins "
                         f"({fingerprint_or(pinned)}): the installers would refuse this release")
    target = release / SIGNATURE
    target.write_bytes(base64.b64encode(private.sign(sums.read_bytes())) + b"\n")
    wrong = verify(release, pinned)
    if wrong:
        target.unlink()
        raise ValueError("; ".join(wrong))
    return target


def verify(release: Path, key: str | None = None) -> list[str]:
    """What is wrong with a release folder: its signature by `key` (the pinned one), and each listed file's digest."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    key = release_key.PUBLIC_KEY if key is None else key
    if release_key.fingerprint(key) is None:
        return ["no release key is pinned"]
    try:
        data, signature = (release / SUMS).read_bytes(), (release / SIGNATURE).read_bytes()
    except OSError as error:
        return [f"{Path(error.filename or '').name or 'a file'} is missing"]
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(base64.b64decode(signature.strip(),
                                                                                          validate=True), data)
    except (InvalidSignature, ValueError, binascii.Error):
        return [f"{SUMS} isn't signed by {release_key.fingerprint(key)}"]
    wrong = []
    for line in data.decode("ascii", "replace").splitlines():
        digest, _, name = line.partition("  ")
        path = release / name
        if not path.is_file():
            wrong.append(f"{name} is listed but missing")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            wrong.append(f"{name} doesn't have the digest {SUMS} names")
    return wrong


def ask_passphrase(twice: bool) -> bytes:
    if not sys.stdin.isatty():
        raise ValueError("the passphrase is asked for at a terminal only")
    first = getpass.getpass("Passphrase for the release key: ")
    if twice and getpass.getpass("The same passphrase again: ") != first:
        raise ValueError("the two passphrases differ")
    return first.encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--new-key", action="store_true", help="make the release key, once")
    action.add_argument("--pin", action="store_true", help="pin its public key and the installers' release check")
    action.add_argument("--check", action="store_true", help="check the pins offline")
    action.add_argument("--sign", type=Path, metavar="FOLDER", help="sign the release files in FOLDER")
    action.add_argument("--verify", type=Path, metavar="FOLDER", help="check the release files in FOLDER")
    parser.add_argument("--key", type=Path, metavar="FOLDER", help="the key's folder (default: the private folder's)")
    args = parser.parse_args(argv)
    folder = args.key or key_folder()
    try:
        if args.check:
            wrong = problems()
            for line in wrong:
                print(line)
            if not wrong:
                print(f"The release key {release_key.fingerprint()} is pinned in the code and both installers, "
                      "with the release check written here.")
            return 1 if wrong else 0
        if args.new_key:
            public = new_key(folder, ask_passphrase(twice=True))
            print(f"Made the release key {release_key.fingerprint(public)} in {folder}.")
            print(f"Its public key: {public}")
            print("Keep a copy of the folder and the passphrase somewhere safe: without them, no installer released "
                  "so far accepts a new release. Next: python dev/release_sign.py --pin")
            return 0
        if args.pin:
            public = public_of(folder)
            pin(public)
            print(f"Pinned {release_key.fingerprint(public)} in bounded_agent/release_key.py, install/install.ps1 and "
                  "install/install.sh, with the installers' release check.")
            return 0
        if args.sign:
            target = sign(args.sign, folder, ask_passphrase(twice=False))
            print(f"Signed {args.sign / SUMS} with {release_key.fingerprint()}: {target}")
            return 0
        wrong = verify(args.verify)
        for line in wrong:
            print(line)
        if not wrong:
            print(f"{args.verify / SUMS} is signed by {release_key.fingerprint()}, and every file it lists matches.")
        return 1 if wrong else 0
    except ValueError as error:
        print(f"Stopped: {error}.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
