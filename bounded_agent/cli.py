"""The `bounded-agent` command (plan tasks N8, O2a, Q1, decision D26).

    bounded-agent setup [--config-dir DIR]
                              the private configuration folder, the model settings and key, then the checker
    bounded-agent check [--no-lab] [--config-dir DIR] [--runtime-dir DIR]
                              this computer's setup, printing no secret
    bounded-agent serve [--port 8000] [--config-dir DIR] [--runtime-dir DIR]
                              the dashboard and its MCP endpoint, on loopback only
    bounded-agent verify-system [--read-url URL] [--read-token-file F] [--system NAME]
                              a running system against the agent contract, read-only
    bounded-agent draft --read-url URL [--read-token-file F]
                              draft a manifest for a running system; never pinned
    bounded-agent version     the agent's version, its configuration folder and its runtime folder

The configuration folder follows `BRA_CONFIG_DIR` and the runtime folder `BRA_RUNTIME_DIR`
(product/paths.py); `--config-dir` and `--runtime-dir` set them for this run, so an agent for each
system is one pair of folders and one port (decision D22). Nothing here calls a model or writes to
a connected system; `serve` starts the same server as `python server.py`. The command was `bra`
until v4.0.0.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence

from product import __version__, paths

PROG = "bounded-agent"


def serve(port: int) -> int:
    import server  # the dashboard and MCP server (server.py), loopback only

    server.main(["--port", str(port)])
    return 0


def folders(args: argparse.Namespace) -> None:
    """Point this run at the folders the options name, before any module reads them."""
    for option, variable in (("config_dir", paths.ENV), ("runtime_dir", paths.RUNTIME_ENV)):
        value = getattr(args, option, None)
        if value is not None:
            os.environ[variable] = str(Path(value).expanduser().resolve())


def folder_options(command: argparse.ArgumentParser, *, runtime: bool = True) -> None:
    command.add_argument("--config-dir", metavar="DIR",
                         help="the private configuration folder (default: BRA_CONFIG_DIR, else ~/.bounded-response-conf)")
    if runtime:
        command.add_argument("--runtime-dir", metavar="DIR",
                             help="the agent's store and journals (default: BRA_RUNTIME_DIR, else runtime/)")


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog=PROG, description="The bounded response agent: install it, attach it to a "
                                                         "system, and run one agent per system.")
    commands = top.add_subparsers(dest="command", required=True, metavar="COMMAND")
    setting_up = commands.add_parser("setup", help="create the private configuration folder and check this computer")
    setting_up.add_argument("--base-url", help="the model gateway's base URL (asked when missing)")
    setting_up.add_argument("--model", help="the model name (asked when missing)")
    setting_up.add_argument("--key-file", type=Path,
                            help="copy the model key from this file instead of asking for it (never printed)")
    folder_options(setting_up, runtime=False)
    checking = commands.add_parser("check", help="check this computer's setup; prints no secret")
    checking.add_argument("--no-lab", action="store_true",
                          help="skip the connected system's live checks, before it is started")
    folder_options(checking)
    serving = commands.add_parser("serve", help="start the dashboard and its MCP endpoint on loopback")
    serving.add_argument("--port", type=int, default=8000, help="loopback HTTP port (default: 8000)")
    folder_options(serving)
    verifying = commands.add_parser("verify-system", help="check a running system against the agent contract")
    verifying.add_argument("--read-url")
    verifying.add_argument("--read-token-file")
    verifying.add_argument("--system")
    folder_options(verifying, runtime=False)
    drafting = commands.add_parser("draft", help="draft a manifest for a running system (never pinned)")
    drafting.add_argument("--read-url", required=True)
    drafting.add_argument("--read-token-file")
    folder_options(drafting, runtime=False)
    commands.add_parser("version", help="print the version, the configuration folder and the runtime folder")
    return top


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "version":
        print(f"bounded-response-agent {__version__}")
        print(f"configuration folder: {paths.config_hint()}")
        print(f"runtime folder: {paths.runtime_hint()}")
        return 0
    folders(args)
    if args.command == "setup":
        from bounded_agent import firstrun
        return firstrun.main(base_url=args.base_url, model=args.model, key_file=args.key_file)
    if args.command == "check":
        from bounded_agent import check_setup
        return check_setup.main(["--no-lab"] if args.no_lab else [])
    if args.command == "verify-system":
        from bounded_agent import verify_system
        return verify_system.main([*(["--read-url", args.read_url] if args.read_url else []),
                                   *(["--read-token-file", args.read_token_file] if args.read_token_file else []),
                                   *(["--system", args.system] if args.system else [])])
    if args.command == "draft":
        from bounded_agent import draft
        return draft.main(["--read-url", args.read_url,
                           *(["--read-token-file", args.read_token_file] if args.read_token_file else [])])
    return serve(args.port)


if __name__ == "__main__":
    sys.exit(main())
