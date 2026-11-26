"""The release's dependency lock (section H, H3): write it, check it, audit it. Run it from a clone:

    python dev/lock.py             # writes config/requirements.lock with uv (it reads the package index)
    python dev/lock.py --check     # offline: the lock's pins, hashes and this environment agree
    python dev/lock.py --audit     # pip-audit checks the lock against the public advisory database

`--check` says what is wrong and exits 1: a direct pin of pyproject.toml missing or another version, an entry
without a hash, or an installed package that isn't the locked version. `--audit` runs pip-audit (dev-only,
pinned in requirements.txt) on the lock's exact versions with their hashes, sending the package names and
versions only; a known vulnerability with a fix holds the release until the lock moves.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bounded_agent import lockfile  # noqa: E402

LOCK = ROOT / lockfile.LOCK
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)$")


def direct_pins() -> dict[str, str]:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    return {lockfile.normalized(match[1]): match[2] for item in project["dependencies"]
            for match in [PIN.match(item)] if match}


def problems(lock: Path = LOCK) -> list[str]:
    if not lock.is_file():
        return [f"{lockfile.LOCK} is missing: python dev/lock.py"]
    found = lockfile.entries(lock.read_text(encoding="utf-8"))
    wrong = []
    for name, version in direct_pins().items():
        if name not in found or found[name].version != version:
            wrong.append(f"pyproject.toml pins {name}=={version}, the lock has "
                         f"{found[name].version if name in found else 'nothing'}")
    wrong += [f"{item.name} has no hash" for item in found.values() if not item.hashes]
    wrong += [f"{name} is installed at {installed or 'nothing'}, the lock says {locked}"
              for name, locked, installed in lockfile.differences(lock)]
    return wrong


def write() -> int:
    uv = shutil.which("uv")
    if uv is None:
        print("uv isn't installed: https://docs.astral.sh/uv/")
        return 1
    done = subprocess.run([uv, "pip", "compile", "pyproject.toml", "--universal", "--generate-hashes",
                           "--python-version", "3.14", "--no-header", "--quiet", "--output-file", lockfile.LOCK],
                          cwd=ROOT)
    if done.returncode != 0:
        return done.returncode
    print(f"Wrote {lockfile.LOCK}: {len(lockfile.entries(LOCK.read_text(encoding='utf-8')))} packages, "
          f"sha256 {lockfile.digest(LOCK)}.")
    return 0


def audit() -> int:
    done = subprocess.run([sys.executable, "-m", "pip_audit", "--requirement", str(LOCK), "--require-hashes",
                           "--disable-pip", "--progress-spinner", "off"], cwd=ROOT)
    return done.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="check the lock offline")
    action.add_argument("--audit", action="store_true", help="check the lock against known vulnerabilities")
    args = parser.parse_args(argv)
    if args.audit:
        return audit()
    if args.check:
        wrong = problems()
        for line in wrong:
            print(line)
        if not wrong:
            print(f"{lockfile.LOCK} is current: sha256 {lockfile.digest(LOCK)}.")
        return 1 if wrong else 0
    return write()


if __name__ == "__main__":
    sys.exit(main())
