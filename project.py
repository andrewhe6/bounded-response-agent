"""Small, dependency-free launcher for setup, demos, tests, and optional live runs."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Sequence
from uuid import uuid4
from bounded_response.configuration import DEFAULT_CONFIG_PATH


PROJECT_ROOT = Path(__file__).resolve().parent


def _venv_python() -> Path:
    directory = "Scripts" if os.name == "nt" else "bin"
    executable = "python.exe" if os.name == "nt" else "python"
    return PROJECT_ROOT / ".venv" / directory / executable


def _run(arguments: Sequence[str]) -> int:
    """Use argument lists and a consistent working directory; never use a shell."""

    return subprocess.run(list(arguments), cwd=PROJECT_ROOT, check=False).returncode


def _setup() -> int:
    if sys.version_info < (3, 12):
        raise ValueError("Python 3.12 or newer is required. Select that interpreter before running setup.")
    python = _venv_python()
    if not python.is_file():
        if (PROJECT_ROOT / ".venv").exists():
            raise ValueError("The existing .venv is incomplete. Repair it before setup; it will not be overwritten.")
        status = _run([sys.executable, "-m", "venv", str(PROJECT_ROOT / ".venv")])
        if status:
            return status
    status = _run([
        str(python), "-c",
        "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)",
    ])
    if status:
        raise ValueError("The project environment needs Python 3.12 or newer.")
    status = _run([
        str(python), "-m", "pip", "install", "--disable-pip-version-check",
        "-r", str(PROJECT_ROOT / "requirements.txt"),
    ])
    if not status:
        print("Setup complete. Next: project.py demo all, or project.py test.")
    return status


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments:
        arguments = ["demo", "all"]
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="Create/reuse .venv and install the pinned requirements")
    commands.add_parser("cases", help="List available scripted cases and their prompts")
    check = commands.add_parser("check", help="Check live settings without loading a key or making an API call")
    check.add_argument("--config", type=Path, help="Existing private override file; otherwise use the home-folder default")
    demo = commands.add_parser("demo", help="Run a scripted case, or all cases, without an API key")
    demo.add_argument("case", nargs="?", default="mission-aware", help="Case name from 'cases', or all")
    demo.add_argument("--http", action="store_true", help="Use the separately running HTTP MCP server")
    demo.add_argument("--mcp-url", help="HTTP endpoint override; requires --http")
    tests = commands.add_parser("test", help="Run pytest with a unique project-local temporary directory")
    tests.add_argument("pytest_args", nargs=argparse.REMAINDER, help="Optional test path; use -- before pytest flags")
    serve = commands.add_parser("serve", help="Open the local dashboard and serve MCP; stop with Ctrl+C")
    serve.add_argument("--stdio", action="store_true", help="Use stdio instead of HTTP for an external MCP client")
    serve.add_argument("--no-browser", action="store_true", help="Keep the dashboard available without opening a tab")
    serve.add_argument("--headless", action="store_true", help="Serve HTTP MCP without the dashboard")
    live = commands.add_parser("live", help="Run the configured LLM; still requires interactive YES confirmation")
    live.add_argument("prompt", nargs="?", help="Custom investigation request; use --scenario for a planning request")
    live.add_argument("--scenario", help="Scenario identifier; the default live run uses cooling-egress")
    live.add_argument("--config", type=Path, help="Private TOML override; defaults to ~/.bounded-response-conf/overrides.toml if present")
    live.add_argument("--http", action="store_true", help="Use a separately running HTTP server instead of in-process MCP")
    live.add_argument("--mcp-url", help="HTTP endpoint override; requires --http")
    args = parser.parse_args(arguments)
    if getattr(args, "mcp_url", None) and not args.http:
        parser.error("--mcp-url requires --http")
    if args.command == "serve" and args.stdio and (args.no_browser or args.headless):
        parser.error("--no-browser and --headless are HTTP options; stdio is already headless")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        if args.command == "setup":
            return _setup()
        python = _venv_python()
        if not python.is_file():
            raise ValueError("Run 'py project.py setup' first (or 'python3 project.py setup' on macOS/Linux).")
        if args.command == "check":
            config = args.config or (DEFAULT_CONFIG_PATH if DEFAULT_CONFIG_PATH.is_file() else None)
            command = [str(python), "-m", "bounded_response.configuration"]
            if config is not None:
                command.extend(["--config", str(config.expanduser().resolve())])
            return _run(command)
        if args.command == "test":
            extra = args.pytest_args
            if extra[:1] == ["--"]:
                extra = extra[1:]
            temporary = PROJECT_ROOT / ".venv" / f"pytest-{uuid4().hex}"
            return _run([str(python), "-m", "pytest", "-q", "--basetemp", str(temporary), *extra])
        if args.command == "serve":
            command = [str(python), "-m", "mcp_server.server", "--transport"]
            if args.stdio:
                return _run([*command, "stdio"])
            options = (["--no-browser"] if args.no_browser else []) + (["--headless"] if args.headless else [])
            return _run([*command, "streamable-http", "--host", "127.0.0.1", "--port", "8000", "--path", "/mcp", *options])
        command = [str(python), "-m", "bounded_response.agent"]
        if args.command == "cases":
            return _run([*command, "--list-scenarios"])
        if args.command == "demo":
            command.extend(["--offline-scenario", args.case])
        else:
            config = args.config
            if config is None and DEFAULT_CONFIG_PATH.is_file():
                config = DEFAULT_CONFIG_PATH
            if config is not None:
                config = config.expanduser().resolve()
                if not config.is_file():
                    raise ValueError("The private configuration file was not found. Check --config; the launcher does not create credentials.")
                command.extend(["--config", str(config)])
            scenario_id = args.scenario or ("cooling-egress" if args.prompt is None else None)
            if scenario_id:
                command.extend(["--scenario", scenario_id])
            command.append(args.prompt or (
                f"Compare responses for synthetic scenario {scenario_id} and explain the least disruptive effective permitted choice and required approval."
            ))
        if args.http:
            endpoint = args.mcp_url
            if args.command == "demo" and endpoint is None:
                endpoint = "http://127.0.0.1:8000/mcp"
            if endpoint:
                command.extend(["--mcp-url", endpoint])
        else:
            command.append("--in-process")
        return _run(command)
    except (OSError, ValueError) as error:
        print(f"Project command failed: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
