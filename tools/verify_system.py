"""Check a running system against the agent contract, read-only (O12a). `bra verify-system` runs it.

    .venv\\Scripts\\python.exe tools\\verify_system.py                  # the system the [contract] settings name
    .venv\\Scripts\\python.exe tools\\verify_system.py --read-url http://127.0.0.1:8775 [--read-token-file F]

Every read route against its schema, the deployment and run binding, paging, the listener, the
read identity, and no token, secret or scenario word in any answer; with the system's pinned
manifest, its capabilities too. Only GETs are sent; no token is printed. Exit status 1 if a check
failed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a running system against the agent contract; read-only.")
    parser.add_argument("--read-url", help="the system's read URL (default: the [contract] settings)")
    parser.add_argument("--read-token-file", type=Path, help="its read token file, if reads need one")
    parser.add_argument("--system", help="the manifest to compare with (default: the [contract] settings')")
    args = parser.parse_args(argv)
    from integrations.contract import settings as contract_settings
    from integrations.contract.conformance import verify
    from integrations.contract.manifest import load

    try:
        if args.read_url:
            url = contract_settings.url(args.read_url, "read_url")
            settings = contract_settings.ContractSettings(args.system or "unknown", url, url, args.read_token_file, None)
        else:
            settings = contract_settings.load_contract_settings()
    except ValueError as error:
        print(f"[FAIL] Settings: {error}")
        return 1
    try:
        manifest = load(args.system or settings.system) if (args.system or not args.read_url) else None
    except ValueError:
        manifest = None
    results = verify(settings, manifest=manifest)
    for result in results:
        print(f"[{result.status:^4}] {result.name}: {result.detail}")
        if result.fix and result.status != "OK":
            print(f"       Fix: {result.fix}")
    failed = sum(result.status == "FAIL" for result in results)
    print("The system serves the agent contract." if not failed else f"{failed} check(s) failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
