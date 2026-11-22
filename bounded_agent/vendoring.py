"""Vendor the agent contract kit into a system's folder, or check a vendored copy (O13a, O13b, Q3).

The copy is the kit's Python modules and schemas, and `SOURCE.json`: where it came from (Bounded Response
commit in a clone, the installed version otherwise) and each file's SHA-256, so a system's own
tests can prove the copy is unchanged. `dev/vendor_kit.py` runs it from a clone; `bounded-agent
attach` (Q3) uses it for the adapter it generates. The standard library only; nothing is fetched
and nothing outside the two folders is touched.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from product import __version__, paths

KIT = paths.ROOT / "contract_kit"
PATTERNS = ("*.py", "schemas/*.schema.json")


def kit_files(folder: Path = KIT) -> list[Path]:
    return sorted(path for pattern in PATTERNS for path in folder.glob(pattern))


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def commit() -> str:
    """The commit a clone is at; the version of an installed program."""
    if not paths.CLONE:
        return f"v{__version__}"
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=paths.ROOT, capture_output=True, text=True,
                                timeout=30)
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
