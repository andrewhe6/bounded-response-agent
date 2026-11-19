"""The `bra` command (plan tasks N8, O2a): serve the agent, check the setup, or print the version.

    bra serve [--port 8000] [--config-dir DIR] [--runtime-dir DIR]
                              the dashboard and its MCP endpoint, on loopback only
    bra check [--no-lab] [--config-dir DIR] [--runtime-dir DIR]
                              tools/check_setup.py: this computer's setup, printing no secret
    bra verify-system [--read-url URL] [--read-token-file F] [--system NAME]
                              tools/verify_system.py: a running system against the agent contract, read-only
    bra connect --read-url URL [--read-token-file F]
                              tools/connect_system.py: draft a manifest for a running system; never pinned
    bra version               the agent's version, its configuration folder and its runtime folder

The configuration folder follows `BRA_CONFIG_DIR` and the runtime folder `BRA_RUNTIME_DIR`
(product/paths.py); `--config-dir` and `--runtime-dir` set them for this run, so an agent for each
system is one pair of folders and one port (decision D22). Nothing here calls a model or writes to
a connected system; `serve` starts the same server as `python server.py`.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
from pathlib import Path
from typing import Sequence

from product import __version__, paths

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "tools" / "check_setup.py"
VERIFIER = ROOT / "tools" / "verify_system.py"
DRAFTER = ROOT / "tools" / "connect_system.py"


def serve(port: int) -> int:
    import server  # the dashboard and MCP server (server.py), loopback only

    server.main(["--port", str(port)])
    return 0


def tool(path: Path, argv: list[str]) -> int:
    """Run one of the clone's tools; they aren't part of an installed package."""
    if not path.is_file():
        print(f"bra {path.stem.replace('_', ' ')} runs from a clone of the agent: tools/{path.name} isn't there.",
              file=sys.stderr)
        return 2
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main(argv)


def check(no_lab: bool) -> int:
    """Run the setup checker from the clone."""
    return tool(CHECKER, ["--no-lab"] if no_lab else [])


def folders(args: argparse.Namespace) -> None:
    """Point this run at the folders the options name, before any module reads them."""
    for option, variable in (("config_dir", paths.ENV), ("runtime_dir", paths.RUNTIME_ENV)):
        value = getattr(args, option, None)
        if value is not None:
            os.environ[variable] = str(Path(value).expanduser().resolve())


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bra", description="The bounded response agent.")
    commands = parser.add_subparsers(dest="command", required=True)
    serving = commands.add_parser("serve", help="start the dashboard and its MCP endpoint on loopback")
    serving.add_argument("--port", type=int, default=8000, help="loopback HTTP port (default: 8000)")
    checking = commands.add_parser("check", help="check this computer's setup; prints no secret")
    checking.add_argument("--no-lab", action="store_true",
                          help="skip the connected system's live checks, before it is started")
    for command in (serving, checking):
        command.add_argument("--config-dir", metavar="DIR",
                             help="the private configuration folder (default: BRA_CONFIG_DIR, else "
                                  "~/.bounded-response-conf)")
        command.add_argument("--runtime-dir", metavar="DIR",
                             help="the agent's store and journals (default: BRA_RUNTIME_DIR, else runtime/)")
    verifying = commands.add_parser("verify-system", help="check a running system against the agent contract")
    verifying.add_argument("--read-url")
    verifying.add_argument("--read-token-file")
    verifying.add_argument("--system")
    verifying.add_argument("--config-dir", metavar="DIR")
    connecting = commands.add_parser("connect", help="draft a manifest for a running system (never pinned)")
    connecting.add_argument("--read-url", required=True)
    connecting.add_argument("--read-token-file")
    connecting.add_argument("--config-dir", metavar="DIR")
    commands.add_parser("version", help="print the version, the configuration folder and the runtime folder")
    args = parser.parse_args(argv)
    if args.command == "version":
        print(f"bounded-response-agent {__version__}")
        print(f"configuration folder: {paths.config_hint()}")
        print(f"runtime folder: {paths.runtime_hint()}")
        return 0
    folders(args)
    if args.command == "check":
        return check(args.no_lab)
    if args.command == "verify-system":
        return tool(VERIFIER, [*(["--read-url", args.read_url] if args.read_url else []),
                               *(["--read-token-file", args.read_token_file] if args.read_token_file else []),
                               *(["--system", args.system] if args.system else [])])
    if args.command == "connect":
        return tool(DRAFTER, ["--read-url", args.read_url,
                              *(["--read-token-file", args.read_token_file] if args.read_token_file else [])])
    return serve(args.port)


if __name__ == "__main__":
    sys.exit(main())
