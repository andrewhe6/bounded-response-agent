"""The release gate (decision D62): every local check a release needs, in order, stopping at the first that fails.
Run it from a clone:

    python dev/release_check.py                             the suite and its coverage, ruff, the types, the lock, its
                                                            bill of materials, the release key, its audit and the
                                                            wheel
    python dev/release_check.py --labs ../bounded-response-docker
                                                            and each lab's own tests, and verify.py in process and --local
    python dev/release_check.py --labs ../bounded-response-docker --docker
                                                            and each lab's verify.py in Docker
    python dev/release_check.py --linux                     and the suite on Linux, in a container (CODE-3)
    python dev/release_check.py --browser                   and the browser checks, which must run (DASH-1)

Each step prints one line with what it counted; together they are the numbers a release record names. The audit and
the wheel's install read the package index (uv's cache first). The wheel is built from a copy of the tree, as
tests/program/test_install.py builds it, and installed as the installers install it (the lock as constraints, then
every locked package again against its hash) into a scratch tool folder, with private and runtime folders of its own.

In Docker, each lab runs as a Compose project of its own (`<app>-release-check`, on the lab's loopback ports), is
checked, and is taken down with its volumes and the images it built. A lab project that is already running stops the
gate before anything starts: stop it first. The environment reaches each lab, so a port another program holds can be
moved the lab's own way (`LAB_CONSOLE_PORT=8768` for the warehouse's console). Without the identities attach
provisions, a lab's control checks say they were skipped, and the gate counts them. With --linux, the suite runs
again in a throwaway python:3.14 container (dev/linux_suite.py), whose image build reads the package index. With
--browser, tests/browser/ runs on its own and fails when Playwright or its Chromium is missing, where the suite skips
it. Never a workflow (D12).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bounded_agent import lockfile  # noqa: E402
from product import __version__  # noqa: E402

# The wheel's sources, as tests/program/test_install.py copies them.
PACKAGES = ("product", "integrations", "webapp", "contract_kit", "bounded_agent")
DATA = ("manifests", "reference", "skills", "templates", "deploy", "config")
TOP_FILES = ("pyproject.toml", "README.md", "LICENSE", "server.py")
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc")


@dataclass(frozen=True)
class Lab:
    app: str
    service: str  # where verify.py runs, in Docker
    profiles: tuple[str, ...] = ()


# Each lab app's folder and the service its README runs verify.py in; the warehouse with its adapter's reads.
LABS = (Lab("warehouse", "orders", ("agent-contract",)), Lab("portal", "portal-api"), Lab("signin", "signin"),
        Lab("authlog", "bastion"), Lab("range", "range"))


@dataclass(frozen=True)
class Result:
    ok: bool
    summary: str
    output: str = ""


Runner = Callable[..., tuple[int, str]]


def run(args: list[str], cwd: Path = ROOT, env: dict[str, str] | None = None, timeout: int = 1800) -> tuple[int, str]:
    """One command: its exit code and its output, stdout then stderr."""
    try:
        done = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout)
    except FileNotFoundError:
        return 127, f"{args[0]} isn't installed"
    except subprocess.TimeoutExpired:
        return 124, f"stopped after {timeout} seconds"
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def last_line(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1] if lines else "no output"


def suite_result(code: int, output: str) -> Result:
    """pytest's last line: every test passed, and none was deselected."""
    tail = last_line(output)
    passed = re.search(r"(\d+) passed", tail)
    bad = re.search(r"\b(failed|errors?|deselected)\b", tail)
    if code != 0 or not passed or bad:
        return Result(False, tail, output)
    skipped = re.search(r"(\d+) skipped", tail)
    return Result(True, f"{passed[1]} passed" + (f", {skipped[1]} skipped" if skipped else ""), output)


def lab_counts(output: str) -> tuple[int, int]:
    """A lab check's passed and skipped lines: `PASS:` and `[OK]`, `SKIP:` and `[SKIP]`, as the labs print them."""
    lines = [line.strip() for line in output.splitlines()]
    return (sum(line.startswith(("PASS", "[OK]")) for line in lines),
            sum(line.startswith(("SKIP", "[SKIP]")) for line in lines))


def lab_result(code: int, output: str) -> Result:
    passed, skipped = lab_counts(output)
    if code != 0 or not passed:
        return Result(False, last_line(output), output)
    return Result(True, f"{passed} passed" + (f", {skipped} skipped" if skipped else ""), output)


def check_suite(runner: Runner) -> Result:
    """The offline suite, under coverage.py (CODE-2): the next step reports what it ran."""
    return suite_result(*runner([sys.executable, "-m", "coverage", "run",
                                 "-m", "pytest", "-q", "-p", "no:cacheprovider"]))


def check_coverage(runner: Runner) -> Result:
    """The suite's branch coverage by area, and every branch of the trusted code that decides run or explained."""
    code, output = runner([sys.executable, str(ROOT / "dev" / "branch_coverage.py"), "--report"], timeout=600)
    return Result(code == 0, last_line(output), output)


def check_ruff(runner: Runner) -> Result:
    code, output = runner([sys.executable, "-m", "ruff", "check", "."])
    return Result(code == 0, "clean" if code == 0 else last_line(output), output)


def check_types(runner: Runner) -> Result:
    """The type checker (CODE-1), as pyproject.toml configures it: strict for the trusted code that decides."""
    code, output = runner([sys.executable, "-m", "mypy"])
    return Result(code == 0, last_line(output), output)


def check_lock(runner: Runner) -> Result:
    code, output = runner([sys.executable, str(ROOT / "dev" / "lock.py"), "--check"])
    return Result(code == 0, last_line(output), output)


def check_sbom(runner: Runner) -> Result:
    """The bill of materials (TRUST-3) reads from the lock: every package, with what needs it."""
    code, output = runner([sys.executable, str(ROOT / "dev" / "sbom.py"), "--check"])
    return Result(code == 0, last_line(output), output)


def check_release_key(runner: Runner) -> Result:
    """The release key (TRUST-2): one key pinned in the code and both installers, with the release check as written."""
    code, output = runner([sys.executable, str(ROOT / "dev" / "release_sign.py"), "--check"])
    return Result(code == 0, last_line(output), output)


def check_audit(runner: Runner) -> Result:
    code, output = runner([sys.executable, str(ROOT / "dev" / "lock.py"), "--audit"])
    found = [line.strip() for line in output.splitlines() if "vulnerabilit" in line.lower()]
    return Result(code == 0, found[-1] if found else last_line(output), output)


def install_commands(uv: str, wheel: Path, lock: Path, tool_python: Path) -> list[list[str]]:
    """What both installers run: the lock as constraints, then every locked package again against its hash."""
    return [[uv, "tool", "install", "--force", "--python", "3.14", "--constraints", str(lock), str(wheel)],
            [uv, "pip", "install", "--quiet", "--python", str(tool_python), "--require-hashes", "--reinstall",
             "--no-deps", "-r", str(lock)]]


def check_wheel(runner: Runner, work: Path) -> Result:
    source, out = work / "source", work / "out"
    source.mkdir(parents=True)
    for name in TOP_FILES:
        shutil.copy2(ROOT / name, source / name)
    for name in PACKAGES + DATA:
        shutil.copytree(ROOT / name, source / name, ignore=SKIP)
    code, output = runner([sys.executable, "-c", "import sys; from setuptools import build_meta; "
                           "print(build_meta.build_wheel(sys.argv[1]))", str(out)], cwd=source, timeout=600)
    if code != 0:
        return Result(False, "the wheel didn't build: " + last_line(output), output)
    wheel = out / last_line(output)
    lock = work / "requirements.lock"
    try:
        lock.write_bytes(zipfile.ZipFile(wheel).read(lockfile.LOCK))
    except (OSError, KeyError, zipfile.BadZipFile):
        return Result(False, f"{wheel.name} carries no {lockfile.LOCK}", output)
    uv = shutil.which("uv")
    if uv is None:
        return Result(False, "uv isn't installed: https://docs.astral.sh/uv/")
    tools, bin_dir = work / "tools", work / "bin"
    env = {**os.environ, "UV_TOOL_DIR": str(tools), "UV_TOOL_BIN_DIR": str(bin_dir),
           "BRA_CONFIG_DIR": str(work / "conf"), "BRA_RUNTIME_DIR": str(work / "runtime")}
    windows = os.name == "nt"
    tool_python = tools / "bounded-response-agent" / ("Scripts/python.exe" if windows else "bin/python")
    for command in install_commands(uv, wheel, lock, tool_python):
        code, output = runner(command, env=env, timeout=900)
        if code != 0:
            return Result(False, "the install failed: " + last_line(output), output)
    code, output = runner([str(bin_dir / ("bounded-agent.exe" if windows else "bounded-agent")), "version"], env=env)
    digest = lockfile.digest(lock)
    named = f"bounded-response-agent {__version__}" in output and f"sha256 {digest}" in output
    if code != 0 or not named:
        return Result(False, "the installed command doesn't name this version and lock: " + last_line(output), output)
    return Result(True, f"{wheel.name} installed in a scratch tool folder; it names {__version__} and lock sha256 "
                        f"{digest[:12]}", output)


def check_lab_tests(runner: Runner, labs: Path) -> Result:
    code, output = runner([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"], cwd=labs)
    ran = re.search(r"Ran (\d+) tests?", output)
    ok = code == 0 and ran is not None and re.search(r"^OK", output, re.M) is not None
    return Result(ok, f"{ran[1]} passed" if ok else last_line(output), output)


def check_verify(runner: Runner, labs: Path, lab: Lab, mode: str) -> Result:
    return lab_result(*runner([sys.executable, "-B", "verify.py", mode], cwd=labs / lab.app, timeout=1800))


def running_projects(runner: Runner) -> tuple[set[str] | None, str]:
    """The Compose projects that are running, or None when Docker doesn't answer."""
    code, output = runner(["docker", "compose", "ls", "--format", "json"], timeout=60)
    if code != 0:
        return None, last_line(output)
    try:
        listed = json.loads(output.strip() or "[]")
    except json.JSONDecodeError:
        return None, "docker compose ls answered something else than JSON"
    return {item.get("Name", "") for item in listed if str(item.get("Status", "")).startswith("running")}, ""


def compose(lab: Lab) -> list[str]:
    return ["docker", "compose", "-p", f"{lab.app}-release-check",
            *[part for profile in lab.profiles for part in ("--profile", profile)]]


def check_docker_free(runner: Runner) -> Result:
    projects, why = running_projects(runner)
    if projects is None:
        return Result(False, f"Docker doesn't answer: {why}")
    busy = sorted(projects & {name for lab in LABS for name in (f"{lab.app}-demo", f"{lab.app}-release-check")})
    if busy:
        return Result(False, f"stop these first, they hold the labs' ports: {', '.join(busy)}")
    return Result(True, "no lab project is running")


def check_docker(runner: Runner, labs: Path, lab: Lab) -> Result:
    folder, base = labs / lab.app, compose(lab)
    try:
        code, output = runner(base + ["up", "-d", "--build", "--wait", "--wait-timeout", "180"], cwd=folder,
                              timeout=900)
        if code != 0:
            return Result(False, "it didn't start: " + last_line(output), output)
        return lab_result(*runner(base + ["exec", "-T", lab.service, "python", "verify.py"], cwd=folder,
                                  timeout=1800))
    finally:
        runner(base + ["down", "--volumes", "--rmi", "local"], cwd=folder, timeout=600)


def check_browser(runner: Runner) -> Result:
    """DASH-1: the dashboard and the hub in Chromium; a skip here is a failure, since --browser asked for them."""
    code, output = runner([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(ROOT / "tests" / "browser")],
                          timeout=1800)
    result = suite_result(code, output)
    if result.ok and "skipped" in result.summary:
        return Result(False, f"{result.summary}: install Playwright and python -m playwright install chromium", output)
    return result


def check_linux(runner: Runner) -> Result:
    """The offline suite on Linux (CODE-3): its last line, as pytest printed it there."""
    return suite_result(*runner([sys.executable, str(ROOT / "dev" / "linux_suite.py")], timeout=3600))


def plan(args: argparse.Namespace, runner: Runner, work: Path) -> list[tuple[str, Callable[[], Result]]]:
    """The steps, in the order they run."""
    steps: list[tuple[str, Callable[[], Result]]] = [
        ("offline suite", lambda: check_suite(runner)),
        ("coverage", lambda: check_coverage(runner)),
        ("ruff", lambda: check_ruff(runner)),
        ("types", lambda: check_types(runner)),
        ("lock", lambda: check_lock(runner)),
        ("bill of materials", lambda: check_sbom(runner)),
        ("release key", lambda: check_release_key(runner)),
        ("audit", lambda: check_audit(runner)),
        ("wheel", lambda: check_wheel(runner, work)),
    ]
    if args.browser:
        steps.append(("browser checks", lambda: check_browser(runner)))
    if args.linux:
        steps.append(("suite on Linux", lambda: check_linux(runner)))
    if args.labs:
        labs = args.labs.resolve()
        steps.append(("lab: its own tests", lambda: check_lab_tests(runner, labs)))
        for lab in LABS:
            for mode in ("--in-process", "--local"):
                steps.append((f"{lab.app} {mode}", lambda lab=lab, mode=mode: check_verify(runner, labs, lab, mode)))
        if args.docker:
            steps.append(("Docker", lambda: check_docker_free(runner)))
            for lab in LABS:
                steps.append((f"{lab.app} in Docker", lambda lab=lab: check_docker(runner, labs, lab)))
    return steps


def describe(runner: Runner) -> str:
    _, commit = runner(["git", "rev-parse", "--short", "HEAD"], timeout=60)
    _, changes = runner(["git", "status", "--porcelain"], timeout=60)
    changed = len([line for line in changes.splitlines() if line.strip()])
    return (f"bounded-response-agent {__version__} at {last_line(commit)}, "
            + ("a clean tree" if not changed else f"{changed} files changed and not committed"))


def main(argv: list[str] | None = None, runner: Runner = run) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--labs", type=Path, metavar="FOLDER",
                        help="a bounded-response-docker clone: its tests and each lab's verify.py too")
    parser.add_argument("--docker", action="store_true", help="also each lab's verify.py in Docker (needs --labs)")
    parser.add_argument("--linux", action="store_true", help="also the offline suite on Linux, in a container")
    parser.add_argument("--browser", action="store_true", help="also the browser checks, which must run (DASH-1)")
    args = parser.parse_args(argv)
    if args.docker and not args.labs:
        parser.error("--docker needs --labs")
    if args.labs and not (args.labs / "tests").is_dir():
        parser.error(f"{args.labs} isn't a bounded-response-docker clone")
    print(f"Release check of {describe(runner)}.")
    with tempfile.TemporaryDirectory(prefix="release-check-") as scratch:
        for name, step in plan(args, runner, Path(scratch)):
            started = time.monotonic()
            result = step()
            seconds = round(time.monotonic() - started)
            print(f"[{' OK ' if result.ok else 'FAIL'}] {name}: {result.summary} ({seconds} s)", flush=True)
            if not result.ok:
                tail = result.output.strip().splitlines()[-30:]
                if tail:
                    print("\n".join("    " + line for line in tail))
                print("Release check failed: fix this, then run it again.")
                return 1
    print("Release check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
