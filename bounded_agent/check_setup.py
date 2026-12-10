"""Check this computer's setup for Bounded Response, without printing any secret.

Plan task P2.1a; `bounded-agent check` runs it, and so does `dev/check_setup.py` in a clone:

    bounded-agent check            # everything, once the system is up
    bounded-agent check --before-start   # before the system is started (--no-lab, the older name, works too)

Each check prints OK, WARN or FAIL, and every failure says how to fix it. The exit code is 1 if
any check failed. It reads the two private files in the private folder (`BRA_CONFIG_DIR`,
else ~/.bounded-response-conf), checks that the folder is outside every repository and that the API
key file holds a key without printing it, and says which connector the settings name, whether this
build can run it and whether its settings table is valid. The connector's own checks follow (O1c;
for the warehouse: its lab folder, Docker, the lab's read-only routes and its ports). It never
calls a model, never writes to the connected system, never opens its console and never changes a
file.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from contextlib import closing
import subprocess
import sys
import tempfile
from importlib import metadata
from pathlib import Path
from typing import Any

# The standard library only, so these load before the requirements are installed.
from product import localhost, paths
from product.integration import Check as Result

ROOT = paths.ROOT
DISTRIBUTION = "bounded-response-agent"
PYTHON = (3, 14)
DASHBOARD_PORT = 8000
CONFIG_HINT = paths.config_hint()


def run(command: list[str], timeout: float = 60) -> subprocess.CompletedProcess:
    """One fixed local command, with its output captured (never a shell)."""
    return localhost.run(command, timeout=timeout, capture=True)


def check_python() -> Result:
    version = sys.version_info
    text = f"Python {version.major}.{version.minor}.{version.micro}"
    if version[:2] == PYTHON:
        return Result("OK", "Python", text)
    fix = ("Install Bounded Response with its installer, which brings Python 3.14 (docs/guides/install.md); in a clone, "
           "py -3.14 -m venv .venv")
    if version[:2] > PYTHON:
        return Result("WARN", "Python", f"{text}; this project is tested on 3.14", f"If anything below fails: {fix}")
    return Result("FAIL", "Python", f"{text}; this project needs 3.14", fix)


PIN = re.compile(r"\s*([A-Za-z0-9_.-]+)\s*==\s*([A-Za-z0-9_.+-]+)\s*")


def pinned_requirements() -> dict[str, str]:
    """The pinned packages: a clone's requirements.txt, else the installed program's own pins."""
    if paths.CLONE:
        lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    else:
        lines = [line for line in metadata.requires(DISTRIBUTION) or [] if ";" not in line]
    pins = {}
    for line in lines:
        match = PIN.fullmatch(line.split("#")[0])
        if match:
            pins[match[1]] = match[2]
    return pins


def check_requirements() -> Result:
    fix = (r"Install them: .venv\Scripts\python.exe -m pip install -r requirements.txt" if paths.CLONE
           else "Reinstall Bounded Response: run its installer again (docs/guides/install.md)")
    try:
        pins = pinned_requirements()
    except (OSError, metadata.PackageNotFoundError):
        return Result("FAIL", "Requirements", "Bounded Response's pins are unreadable",
                      "Run this from a clone of Bounded Response, or reinstall it (docs/guides/install.md).")
    wrong = []
    for name, version in pins.items():
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            wrong.append(f"{name} is missing")
            continue
        if installed != version:
            wrong.append(f"{name} {installed} instead of {version}")
    if wrong:
        return Result("FAIL", "Requirements", "; ".join(wrong), fix)
    # H3a: every runtime dependency at the version the release's lock names.
    from bounded_agent import lockfile
    unlocked = [f"{name} {installed or 'missing'} instead of {locked}" for name, locked, installed in lockfile.differences()]
    if unlocked:
        return Result("WARN", "Requirements", f"not the release's lock: {'; '.join(unlocked[:4])}"
                      + (f" and {len(unlocked) - 4} more" if len(unlocked) > 4 else ""),
                      r"Install it: uv pip install --python .venv\Scripts\python.exe --require-hashes -r "
                      r"config\requirements.lock" if paths.CLONE else fix)
    import importlib.util
    if importlib.util.find_spec("pip") is None:  # a uv or pipx tool environment has no pip of its own
        return Result("OK", "Requirements", f"{len(pins)} pinned packages installed")
    try:
        checked = run([sys.executable, "-m", "pip", "check"])
    except (OSError, subprocess.SubprocessError):
        return Result("WARN", "Requirements", f"{len(pins)} pins installed; pip check could not run")
    if checked.returncode != 0:
        first = (checked.stdout or checked.stderr).strip().splitlines()[:1]
        return Result("FAIL", "Requirements", f"pip check: {first[0] if first else 'failed'}", fix)
    return Result("OK", "Requirements", f"{len(pins)} pinned packages installed; pip check passes")


def check_model_settings() -> list[Result]:
    """overrides.toml, strictly validated, and the key file it names, never printed."""
    try:
        from product import investigation
        if not investigation.CONFIG_PATH.exists():
            return [Result("WARN", "Model settings", "no model is set up: Bounded Response watches, detects and flags, but "
                                                      "analyzes nothing", "To add one: bounded-agent setup")]
        settings = investigation.load_settings(investigation.CONFIG_PATH)
    except ImportError:
        return [Result("FAIL", "Model settings", "Bounded Response's modules can't be imported",
                       "Install the requirements first (see above).")]
    except ValueError as error:
        return [Result("FAIL", "Model settings", f"overrides.toml: {error}",
                       "Run bounded-agent setup, or fix the file: config/overrides.example.toml shows every key.")]
    from bounded_agent.firstrun import NO_KEY, on_this_computer

    local = on_this_computer(settings.base_url)  # FINAL-01: a local server, which may need no key
    results = [Result("OK", "Model settings", f"overrides.toml is valid; model {settings.model}"
                      f"{' on a local server on this computer' if local else ''}, "
                      f"up to {settings.max_api_rounds} model calls per agent in an analysis")]
    fix = (f"Put the gateway key on the first line of {settings.api_key_file.name} in {CONFIG_HINT}, with nothing else "
           "in the file.")
    try:
        key = investigation.load_api_key(settings.api_key_file)
    except ValueError as error:
        results.append(Result("FAIL", "API key", f"{settings.api_key_file.name}: {error}", fix))
        return results
    if key != NO_KEY:
        results.append(Result("OK", "API key", f"{settings.api_key_file.name} holds one key (not shown)"))
    elif local:
        results.append(Result("OK", "API key", f"{settings.api_key_file.name} holds no key, as the local server "
                                               "needs none"))
    else:
        results.append(Result("FAIL", "API key", f"{settings.api_key_file.name} holds a local server's placeholder, "
                                                 "but the model's base URL isn't on this computer", fix))
    return results


def check_config_dir() -> Result:
    """The private folder: present, and outside every git repository (no secret in a
    clone). Only the folder is looked at here; its files are read by the checks below."""
    try:
        from product import integration_settings
        folder = Path(integration_settings.INTEGRATIONS_PATH).parent
    except ImportError:
        folder = paths.config_dir()
    fix = (f"Run bounded-agent setup: it creates {CONFIG_HINT} outside every repository; or point "
           "BRA_CONFIG_DIR at such a folder.")
    if not folder.is_dir():
        return Result("FAIL", "Config folder", f"{CONFIG_HINT} doesn't exist", fix)
    try:
        resolved = folder.resolve()
    except OSError:
        return Result("FAIL", "Config folder", f"{CONFIG_HINT} can't be resolved", fix)
    if any((parent / ".git").exists() for parent in (resolved, *resolved.parents)):
        return Result("FAIL", "Config folder", f"{CONFIG_HINT} is inside a git repository",
                      "Keep private settings outside every repository: move the folder, then set BRA_CONFIG_DIR "
                      "to it if it isn't ~/.bounded-response-conf.")
    return Result("OK", "Config folder", f"{CONFIG_HINT}, outside every repository")


def connector_setup() -> tuple[Result, Any]:
    """Which connector integrations.toml names (its one connector table), whether this build can
    run it (known, and built for this connector interface), and whether its table is valid. Also
    returns the connector's setup hooks, whose own checks follow."""
    fix = (f"Edit {CONFIG_HINT}/integrations.toml: it holds one connector table, such as the one in "
           "config/integrations.example.toml, and at most one [watch] and one [detection] table.")
    try:
        from product import integration_settings, registry
        found = integration_settings.connector_table()
        name = found.name or registry.DEFAULT
        hooks = registry.setup(name)
    except ImportError:
        return Result("FAIL", "Connector", "Bounded Response's modules can't be imported",
                      "Install the requirements first (see above)."), None
    except registry.ConnectorProblem as error:
        return Result("FAIL", "Connector", str(error), "See the message: name a connector this build knows, "
                      "or install one built for its interface."), None
    except ValueError as error:
        return Result("FAIL", "Connector", f"integrations.toml: {error}", fix), None
    try:
        cls = registry.connector_class(name)
        # A connector names its title on the class, or (the contract connector) from its manifest.
        title = getattr(cls, "title", None)
        described = (f"{name} ({title}), " if type(title) is str else f"{name}, ") + f"connector interface {cls.interface}"
    except ImportError:
        described = f"{name} (its code needs the requirements: install them first)"
    except ValueError as error:
        return Result("FAIL", "Connector", str(error), "See the message: name a connector this build knows, "
                      "or install one built for its interface."), hooks
    if found.name is None:
        return Result("OK", "Connector", f"{described}; no integrations.toml, so its defaults"), hooks
    if hooks is None:
        return Result("WARN", "Connector", f"{described}; it offers no setup checks, so [{name}] isn't checked here",
                      "Its own documentation says what its settings table holds."), hooks
    try:
        hooks.settings(found.table, found.base)
    except ValueError as error:
        return Result("FAIL", "Connector", f"{described}; integrations.toml: {error}", fix), hooks
    return Result("OK", "Connector", f"{described}; [{name}] is valid"), hooks


def check_watch_settings() -> Result:
    """The optional [watch] table of integrations.toml: the watch's scan interval and limits."""
    try:
        from product import integration_settings
        watch = integration_settings.load_watch_settings()
    except ImportError:
        return Result("FAIL", "Watch settings", "Bounded Response's modules can't be imported",
                      "Install the requirements first (see above).")
    except ValueError as error:
        return Result("FAIL", "Watch settings", f"integrations.toml: {error}",
                      f"Fix or remove the [watch] table in {CONFIG_HINT}/integrations.toml; "
                      "config/integrations.example.toml shows the keys and their ranges.")
    detail = (f"scan every {watch.scan_seconds} s; undo proposed after {watch.undo_quiet_seconds} quiet s; "
              + ("analyzes with no dashboard open (analyze_headless)" if watch.analyze_headless
                 else "analyses wait for an open dashboard")
              # FIX-7 (D64) and FINAL-02 (D85): the model budgets the instance keeps
              + f"; model calls: {watch.model_calls_per_hour} an hour for the watch, and {watch.model_calls_per_day:,} "
                f"calls and {watch.model_tokens_per_day:,} tokens a UTC day for every agent")
    if watch.retired:
        return Result("WARN", "Watch settings", detail + f"; [watch] {', '.join(watch.retired)} is no longer used",
                      f"Remove it from {CONFIG_HINT}/integrations.toml; it is ignored.")
    return Result("OK", "Watch settings", detail)


def check_records(folder: Path | None = None) -> Result:
    """H4 (T50): the journals and the decision history in the runtime folder, against their chains; read only."""
    from product import agent_store, chain
    from product.runtime_store import RuntimeJournal

    folder = Path(folder or agent_store.DEFAULT_PATH.parent)
    secret = chain.key(create=False)
    verdicts = {name: RuntimeJournal(folder).verify(name) for name in ("audit", "reports")}
    verdicts["decision history"] = agent_store.history_verdict(folder / "agent.sqlite3", secret)
    broken = [f"{name}: {verdict.detail}" + (f" ({verdict.where})" if verdict.where else "")
              for name, verdict in verdicts.items() if verdict.broken]
    if broken:
        return Result("FAIL", "Records", "edited outside Bounded Response: " + "; ".join(broken),
                      "Look at what changed. A broken decision history keeps every action waiting for a person: once "
                      "you have looked, bounded-agent history <system> --reseal begins a new chain.")
    kept = [f"{name} {verdict.count}" for name, verdict in verdicts.items() if verdict.status != "absent"]
    unsigned = [name for name, verdict in verdicts.items() if verdict.status == "unsigned"]
    detail = ("chained: " + ", ".join(kept)) if kept else "nothing recorded yet"
    if unsigned and secret is None:
        return Result("WARN", "Records", f"{detail}; no key to check their seals",
                      "The key (records.key) is made in the private folder at the next write; run bounded-agent setup "
                      "if the folder is missing.")
    return Result("OK", "Records", detail + ("; " + "; ".join(v.detail for v in verdicts.values() if v.detail)
                                             if any(v.detail for v in verdicts.values()) else ""))


def check_store(path: Path | None = None, connector: str | None = None) -> Result:
    """Bounded Response's SQLite store (M1c) in its runtime folder (O2a): the folder takes files, and an
    existing database opens read only at a schema this build knows and belongs to this connector's
    instance (O2b). Nothing is created or changed."""
    from product import agent_store

    path = Path(path or agent_store.DEFAULT_PATH)
    folder = path.parent
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            pass
    except OSError:
        return Result("WARN", "Store", f"{folder.name}/ isn't writable: the instance runs without persistence "
                      "and observes only, since no write can be recorded before it is sent",
                      f"Make {folder} writable.")
    if not path.exists():
        return Result("OK", "Store", f"{folder.name}/{path.name} will be created at the first start")
    try:
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=2)) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            row = db.execute("SELECT value FROM settings WHERE key = 'connector'").fetchone() if version else None
    except sqlite3.Error as error:
        return Result("WARN", "Store", f"{path.name} doesn't open ({type(error).__name__})",
                      f"Stop the dashboard and move {path.name} aside; a new one is created at the next start.")
    if version > agent_store.SCHEMA_VERSION:
        found = agent_store.inspect(path) or {}
        return Result("FAIL", "Store", f"{path.name} is from a newer version (schema {version})",
                      agent_store.newer_words(found.get("version"), version))
    try:
        owner = json.loads(row[0]) if row else None
    except ValueError:
        owner = None
    if connector and type(owner) is str and owner != connector:
        return Result("FAIL", "Store", f"{folder.name}/{path.name} belongs to the {owner} connector's instance",
                      f"Give the {connector} instance its own runtime folder: set BRA_RUNTIME_DIR, or run "
                      "bounded-agent serve --runtime-dir <folder>.")
    return Result("OK", "Store", f"{folder.name}/{path.name}, schema {version}")


def check_dashboard_port() -> Result:
    system = paths.system()
    if system:  # an attached system's instance has a port of its own (Q2e)
        from bounded_agent import agents, systems
        record = systems.load(system)
        if record is None:
            return Result("FAIL", "Dashboard port", f"{system} isn't attached", "Attach it: bounded-agent attach")
        state = agents.status(record)
        if state.running:
            return Result("OK", f"Port {state.port}", f"{system}'s instance runs there")
        if record.port and localhost.listening(record.port):
            return Result("WARN", f"Port {record.port}", "in use by something else",
                          f"bounded-agent start {system} picks another free port")
        return Result("OK", "Dashboard port", f"{record.port or 'a free port'} for {system}'s instance")
    if localhost.listening(DASHBOARD_PORT):
        return Result("WARN", f"Port {DASHBOARD_PORT}", "in use: is the dashboard already running?",
                      "If it isn't, start the dashboard on another port: bounded-agent serve --port 8001")
    return Result("OK", f"Port {DASHBOARD_PORT}", "free for the dashboard")


def base_checks() -> list[Result]:
    """What every instance on this computer needs, before any system is attached (Q1c's first run)."""
    return [check_python(), check_requirements(), check_config_dir(), *check_model_settings()]


def checks(*, lab: bool = True) -> list[Result]:
    connector, hooks = connector_setup()
    # What the runtime folder is bound to: the connector, and the system a connector of many names.
    owner = hooks.served() if hasattr(hooks, "served") else getattr(hooks, "id", None)
    results = [*base_checks(), connector, check_watch_settings(), check_store(connector=owner), check_records(),
               check_dashboard_port()]
    if hooks is not None:
        results += [Result(*check) for check in hooks.checks(live=lab)]
    return results + why_checks(lab=lab)


def why_checks(*, lab: bool) -> list[Result]:
    """USE-2: for an attached system, what keeps its instance from watching, analyzing or acting, with each fix."""
    try:
        from bounded_agent import terminal, why
    except ImportError:
        return []
    record = why.system_record()
    if record is None:
        return []
    return [Result(*item) for item in why.check_results(record, terminal.connect(record), live=lab)]


def report(results: list[Result], *, quiet: bool = False) -> int:
    """Print each result and its fix (`quiet`: only those that warn or fail, and how many passed, as
    setup does, EASE-1); 1 if any check failed."""
    shown = [result for result in results if not quiet or result.status != "OK"]
    for result in shown:
        print(f"[{result.status:^4}] {result.name}: {result.detail}")
        if result.fix and result.status != "OK":
            print(f"       Fix: {result.fix}")
    if len(shown) < len(results):
        print(f"{len(results) - len(shown)} check(s) passed.")
    failed = sum(result.status == "FAIL" for result in results)
    print("Setup OK." if not failed else f"{failed} check(s) failed; fix them and run this again.")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check this computer's setup; prints no secret.")
    parser.add_argument("--before-start", "--no-lab", dest="no_lab", action="store_true",
                        help="skip the system's live checks, before it is started (--no-lab is the older name)")
    args = parser.parse_args(argv)
    return report(checks(lab=not args.no_lab))


if __name__ == "__main__":
    sys.exit(main())
