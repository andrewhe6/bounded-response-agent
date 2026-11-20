"""Vendor the agent contract kit into a system's folder, or check a vendored copy (O13a, O13b).

Run it from a clone of the agent:

    python tools/vendor_kit.py <folder>          # copies contract_kit/ into <folder>/contract_kit
    python tools/vendor_kit.py --check <folder>  # checks <folder>/contract_kit against its SOURCE.json

The copy is the kit's Python modules and schemas, and `SOURCE.json`: the agent commit it came from
and each file's SHA-256, so a system's own tests can prove the copy is unchanged. The work is in
bounded_agent/vendoring.py; nothing is fetched and nothing outside the two folders is touched.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bounded_agent.vendoring import KIT, check, commit, digest, kit_files, vendor  # noqa: E402,F401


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
