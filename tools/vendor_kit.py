"""Vendor the agent contract kit into a system's folder, or check a vendored copy (O13a, O13b).

Run it from a clone of the agent:

    python tools/vendor_kit.py <folder>          # copies contract_kit/ into <folder>/contract_kit
    python tools/vendor_kit.py --check <folder>  # checks <folder>/contract_kit against its SOURCE.json

The copy is the kit's Python modules and schemas, and `SOURCE.json`: the agent commit it came from
and each file's SHA-256, so a system's own tests can prove the copy is unchanged. The standard
library only; nothing is fetched and nothing outside the two folders is touched.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "contract_kit"
PATTERNS = ("*.py", "schemas/*.schema.json")


def kit_files(folder: Path = KIT) -> list[Path]:
    return sorted(path for pattern in PATTERNS for path in folder.glob(pattern))


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def commit() -> str:
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def vendor(target: Path) -> Path:
    """Copy the kit into `target/contract_kit` and write its SOURCE.json."""
    destination = target / "contract_kit"
    if destination.exists():
        shutil.rmtree(destination)
    files = {}
    for path in kit_files():
        relative = path.relative_to(KIT).as_posix()
        (destination / relative).parent.mkdir(parents=True, exist_ok=True)
        # LF bytes whatever this checkout's line endings, so the hashes hold in every repository.
        (destination / relative).write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
        files[relative] = digest(destination / relative)
    source = {"source": "bounded-response-agent", "path": "contract_kit", "commit": commit(), "files": files}
    (destination / "SOURCE.json").write_text(json.dumps(source, indent=2) + "\n", encoding="utf-8", newline="\n")
    return destination


def check(target: Path) -> list[str]:
    """What differs between `target/contract_kit` and its SOURCE.json; empty when it is intact."""
    folder = target / "contract_kit"
    try:
        source = json.loads((folder / "SOURCE.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ["SOURCE.json is missing or unreadable"]
    problems = []
    present = {path.relative_to(folder).as_posix() for path in kit_files(folder)}
    for relative, expected in source.get("files", {}).items():
        path = folder / relative
        if not path.is_file():
            problems.append(f"{relative} is missing")
        elif digest(path) != expected:
            problems.append(f"{relative} changed")
    problems += [f"{relative} isn't in SOURCE.json" for relative in sorted(present - set(source.get("files", {})))]
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="check a vendored copy instead of writing one")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    if args.check:
        problems = check(args.folder)
        print("contract_kit is intact." if not problems else "\n".join(problems))
        return 1 if problems else 0
    print(f"Vendored contract_kit into {vendor(args.folder)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
