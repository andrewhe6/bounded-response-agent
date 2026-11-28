"""The skills' digests (D66), from a clone: check them, or write them after a reviewed edit.

    .venv\\Scripts\\python.exe dev\\skills.py            check: every file against skills/index.json, the index
                                                        against its pin in product/skills.py, and every skill loads
    .venv\\Scripts\\python.exe dev\\skills.py --write    after you read the diff: write each file's SHA-256 into the
                                                        index and pin the index's in product/skills.py

Standard library and Bounded Response's own loader only; nothing is read from the network.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from product import skills  # noqa: E402

INDEX = ROOT / "skills" / "index.json"
MODULE = ROOT / "product" / "skills.py"
PIN = re.compile(r'^INDEX_SHA256 = "([0-9a-f]{64})"$', re.M)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    top = argparse.ArgumentParser(description="Check the skills' digests, or write them after a reviewed edit.")
    top.add_argument("--write", action="store_true", help="write each file's SHA-256 and pin the index's")
    args = top.parse_args(argv)
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    if args.write:
        for entry in index["skills"]:
            entry["sha256"] = digest(INDEX.parent / entry["file"])
        INDEX.write_bytes((json.dumps(index, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        module = MODULE.read_text(encoding="utf-8")
        MODULE.write_bytes(PIN.sub(f'INDEX_SHA256 = "{digest(INDEX)}"', module, count=1).encode("utf-8"))
        # A new pin has the old one's length: written within the same second, the module's cached bytecode would
        # still look current to the next process and hold the old pin.
        Path(importlib.util.cache_from_source(str(MODULE))).unlink(missing_ok=True)
        print(f"Wrote {len(index['skills'])} digests; pinned INDEX_SHA256 = \"{digest(INDEX)}\".")
    stale = [entry["name"] for entry in index["skills"] if digest(INDEX.parent / entry["file"]) != entry["sha256"]]
    pinned = PIN.search(MODULE.read_text(encoding="utf-8"))
    if stale:
        print(f"Changed since their digests were written: {', '.join(stale)}. Read the diff, then --write.")
        return 1
    if pinned is None or pinned.group(1) != digest(INDEX):
        print("skills/index.json isn't the one product/skills.py pins. Read the diff, then --write.")
        return 1
    try:
        loaded = skills.load(INDEX.parent, digest(INDEX))
    except skills.SkillError as error:
        print(f"The skills don't load: {error}")
        return 1
    print(f"Skills OK: {len(loaded.skills)}, index {digest(INDEX)[:12]}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
