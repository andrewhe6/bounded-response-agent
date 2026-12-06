"""A release's files (TRUST-3, D77), made from one commit, ready for Person A to upload. Run it from a clone:

    python dev/release_assets.py v5.1.0 --sign  the files for the commit that tag (or any ref) names, signed
    python dev/release_assets.py HEAD --out F   from the commit checked out, into the folder F, unsigned

From the commit's own files (`git archive`, never the working tree) it builds the wheel as the release gate does,
and writes beside it both installers, the dependency lock, the bill of materials (`dev/sbom.py`, with the wheel's
digest) and `SHA256SUMS`, the digest of each file; with `--sign`, `SHA256SUMS.sig` too, Person A's signature of it
(`dev/release_sign.py`, TRUST-2), which asks for the key's passphrase. The installers refuse a release without it.
The folder (by default `build/release/v<version>/`, which git
ignores) must be empty or new. It uploads nothing: it prints the `gh release create` command, which stays Person
A's step, as tagging does. The release gate (`dev/release_check.py`) runs first, on the same commit.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bounded_agent import lockfile  # noqa: E402



def load(name: str):
    """A dev/ script by its file: dev/ on sys.path would shadow packages of the same name (dev/coverage.py)."""
    spec = importlib.util.spec_from_file_location(f"dev_{name}", ROOT / "dev" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sbom, signing = load("sbom"), load("release_sign")

COPIED = ("install/install.ps1", "install/install.sh", lockfile.LOCK)
SUMS = "SHA256SUMS"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_sums(out: Path, files: list[Path]) -> Path:
    """`SHA256SUMS` in the form `sha256sum --check` reads: the digest, two spaces, the file's name; sorted."""
    target = out / SUMS
    target.write_bytes("".join(f"{digest(path)}  {path.name}\n" for path in sorted(files, key=lambda p: p.name))
                      .encode("ascii"))
    return target


def version_of(wheel: Path) -> str:
    """The version a wheel's name carries: `bounded_response_agent-<version>-py3-none-any.whl`."""
    parts = wheel.name.split("-")
    if len(parts) < 3 or parts[0] != "bounded_response_agent" or wheel.suffix != ".whl":
        raise ValueError(f"{wheel.name} isn't Bounded Response's wheel")
    return parts[1]


def collect(tree: Path, wheel: Path, out: Path) -> list[Path]:
    """Every file of the release, written into `out` from the commit's tree and its wheel; `SHA256SUMS` last."""
    version = version_of(wheel)
    out.mkdir(parents=True, exist_ok=True)
    files = [Path(shutil.copy2(wheel, out / wheel.name))]
    for name in COPIED:
        files.append(Path(shutil.copy2(tree / name, out / Path(name).name)))
    document = sbom.bom((tree / lockfile.LOCK).read_text(encoding="utf-8"), version, digest(wheel))
    bill = out / f"{sbom.NAME}-{version}.cdx.json"
    bill.write_bytes(sbom.render(document))
    files.append(bill)
    return files + [write_sums(out, files)]


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(args, cwd=cwd, capture_output=True, timeout=900)


def export(ref: str, into: Path) -> str:
    """The commit's files, as `git archive` gives them, unpacked into `into`; returns the commit's full ID."""
    commit = run(["git", "rev-parse", "--verify", f"{ref}^{{commit}}"], ROOT)
    if commit.returncode != 0:
        raise ValueError(f"{ref} names no commit")
    archive = run(["git", "archive", "--format=tar", commit.stdout.decode().strip()], ROOT)
    if archive.returncode != 0:
        raise ValueError(archive.stderr.decode(errors="replace").strip() or "git archive failed")
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(into, filter="data")
    return commit.stdout.decode().strip()


def build_wheel(tree: Path, out: Path) -> Path:
    built = run([sys.executable, "-c", "import sys; from setuptools import build_meta; "
                 "print(build_meta.build_wheel(sys.argv[1]))", str(out)], tree)
    if built.returncode != 0:
        raise ValueError("the wheel didn't build: " + built.stderr.decode(errors="replace").strip()[-500:])
    return out / built.stdout.decode().strip().splitlines()[-1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("ref", nargs="?", default="HEAD", help="the tag or commit to release (default HEAD)")
    parser.add_argument("--out", type=Path, help="an empty or new folder (default build/release/v<version>/)")
    parser.add_argument("--sign", action="store_true", help="sign SHA256SUMS with the release key (asks its passphrase)")
    parser.add_argument("--key", type=Path, metavar="FOLDER", help="the key's folder (default: the private folder's)")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="bra-release-") as scratch:
        tree, built = Path(scratch) / "tree", Path(scratch) / "wheel"
        tree.mkdir()
        try:
            commit = export(args.ref, tree)
            wheel = build_wheel(tree, built)
            version = version_of(wheel)
        except (ValueError, OSError, subprocess.TimeoutExpired) as error:
            print(f"No release files: {error}.")
            return 1
        out = args.out or ROOT / "build" / "release" / f"v{version}"
        if out.exists() and any(out.iterdir()):
            print(f"{out} isn't empty: name another folder with --out, or empty it first.")
            return 1
        files = collect(tree, wheel, out)
    if args.sign:
        try:
            files.append(signing.sign(out, args.key or signing.key_folder(), signing.ask_passphrase(twice=False)))
        except ValueError as error:
            print(f"The files are in {out}, unsigned: {error}. Sign them with dev/release_sign.py --sign {out}.")
            return 1
    print(f"The release files for {version}, from commit {commit[:12]} ({args.ref}), in {out}:")
    for path in files:
        print(f"  {digest(path)}  {path.name}")
    if not args.sign:
        print("Unsigned: the installers refuse a release without SHA256SUMS.sig (dev/release_sign.py --sign).")
    print("Upload them (Person A's step, after the tag):")
    print(f"  gh release create v{version} --verify-tag --title v{version} "
          + " ".join(f'"{path}"' for path in files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
