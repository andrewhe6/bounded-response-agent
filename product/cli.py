"""The `bra` command (plan task N8): serve the agent, check the setup, or print the version.

    bra serve [--port 8000]   the dashboard and its MCP endpoint, on loopback only
    bra check [--no-lab]      tools/check_setup.py: this computer's setup, printing no secret
    bra version               the agent's version and its private configuration folder

The configuration folder follows `BRA_CONFIG_DIR` (product/paths.py). Nothing here calls a model
or writes to a connected system; `serve` starts the same server as `python server.py`.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path
from typing import Sequence

from product import __version__, paths

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "tools" / "check_setup.py"


def serve(port: int) -> int:
    import server  # the dashboard and MCP server (server.py), loopback only

    server.main(["--port", str(port)])
    return 0


def check(no_lab: bool) -> int:
    """Run the setup checker from the clone; it isn't part of an installed package."""
    if not CHECKER.is_file():
        print("bra check runs from a clone of the agent: tools/check_setup.py isn't there.", file=sys.stderr)
        return 2
    spec = importlib.util.spec_from_file_location("check_setup", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main(["--no-lab"] if no_lab else [])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bra", description="The bounded response agent.")
    commands = parser.add_subparsers(dest="command", required=True)
    serving = commands.add_parser("serve", help="start the dashboard and its MCP endpoint on loopback")
    serving.add_argument("--port", type=int, default=8000, help="loopback HTTP port (default: 8000)")
    checking = commands.add_parser("check", help="check this computer's setup; prints no secret")
    checking.add_argument("--no-lab", action="store_true",
                          help="skip the connected system's live checks, before it is started")
    commands.add_parser("version", help="print the version and the configuration folder")
    args = parser.parse_args(argv)
    if args.command == "version":
        print(f"bounded-response-agent {__version__}")
        print(f"configuration folder: {paths.config_hint()}")
        return 0
    if args.command == "check":
        return check(args.no_lab)
    return serve(args.port)


if __name__ == "__main__":
    sys.exit(main())
