"""The offline suite on Linux (CODE-3), in a `python:3.14` container. Run it from a clone, with Docker:

    python dev/linux_suite.py
    python dev/linux_suite.py -- -k terminal      the words after -- go to pytest

It copies the tree as git sees it (the tracked files and the new ones git doesn't ignore, as they are in the working
tree, with LF line endings) into a scratch folder; builds a throwaway image FROM python:3.14 that installs the
release's lock against its hashes, then the development pins of requirements.txt within the lock's versions (the
only step that reads the network); runs the suite
there with no network, as an ordinary user (uid 1000), so a file's mode means what it means on a Linux host; and
removes the image. It prints pytest's last line and exits with its code. The release gate runs it with --linux
(D62). Never a workflow (D12).
"""

from __future__ import annotations

import argparse
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bounded_agent import lockfile  # noqa: E402

IMAGE = "python:3.14"
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)$")

# The lock against its hashes; then requirements.txt's development pins (the suite, the wheel it builds, and the
# tools the setup check expects beside them), with the lock's versions as constraints so that none moves.
DOCKERFILE = f"""FROM {IMAGE}
COPY requirements.lock development.txt constraints.txt /tmp/
RUN pip install --no-cache-dir --root-user-action=ignore --require-hashes -r /tmp/requirements.lock \\
 && pip install --no-cache-dir --root-user-action=ignore -r /tmp/development.txt -c /tmp/constraints.txt \\
 && useradd --create-home --uid 1000 tester
USER tester
WORKDIR /home/tester
"""
# In the container: a writable copy of the read-only tree, made a git work tree (the suite lists files with
# `git ls-files`), then the suite.
INSIDE = ("cp -r /src /home/tester/tree && cd /home/tester/tree && git init -q && git add -A "
          '&& python --version && exec python -m pytest -q -rs -p no:cacheprovider "$@"')

Runner = Callable[..., tuple[int, str]]


def run(args: list[str], cwd: Path = ROOT, timeout: int = 3600) -> tuple[int, str]:
    """One command: its exit code and its output, stdout then stderr."""
    try:
        done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout)
    except FileNotFoundError:
        return 127, f"{args[0]} isn't installed"
    except subprocess.TimeoutExpired:
        return 124, f"stopped after {timeout} seconds"
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def last_line(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1] if lines else "no output"


def development_pins(requirements: str, locked: set[str]) -> list[str]:
    """requirements.txt's pins that the lock doesn't hold: the development tools."""
    pins = [line.strip() for line in requirements.splitlines() if PIN.match(line.strip())]
    found = [line for line in pins if lockfile.normalized(line.split("==")[0]) not in locked]
    if not any(line.startswith("pytest==") for line in found):
        raise ValueError("requirements.txt pins no pytest")
    return found


def constraints(lock: str) -> list[str]:
    """The lock's versions without their hashes: as constraints, hashes would put pip in hash-checking mode."""
    return [f"{entry.name}=={entry.version}" + (f" ; {entry.marker}" if entry.marker else "")
            for entry in lockfile.entries(lock).values()]


def tree_files(runner: Runner) -> list[str]:
    code, output = runner(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], timeout=120)
    if code != 0:
        raise RuntimeError("git ls-files failed: " + last_line(output))
    return [name for name in output.split("\0") if name]


def copy_tree(names: list[str], target: Path) -> int:
    """Copy each file that exists, a text file with LF line endings as git stores it; how many were copied."""
    copied = 0
    for name in names:
        source = ROOT / name
        if not source.is_file():
            continue  # deleted in the working tree
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        data = source.read_bytes()
        if b"\0" not in data and b"\r\n" in data:
            try:
                data = data.decode("utf-8").replace("\r\n", "\n").encode("utf-8")
            except UnicodeDecodeError:
                pass
        destination.write_bytes(data)
        shutil.copymode(source, destination)
        copied += 1
    return copied


def main(argv: list[str] | None = None, runner: Runner = run) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("pytest_args", nargs="*", help="after --: more arguments for pytest")
    args = parser.parse_args(argv)
    code, output = runner(["docker", "version", "--format", "{{.Server.Os}}"], timeout=60)
    if code != 0 or "linux" not in output:
        print("Docker with Linux containers doesn't answer: " + last_line(output))
        return 1
    image = f"bounded-response-linux-suite:{secrets.token_hex(4)}"
    with tempfile.TemporaryDirectory(prefix="linux-suite-") as scratch:
        work = Path(scratch)
        build, tree = work / "build", work / "tree"
        build.mkdir()
        lock = (ROOT / lockfile.LOCK).read_text(encoding="utf-8")
        locked = set(lockfile.entries(lock))
        development = development_pins((ROOT / "requirements.txt").read_text(encoding="utf-8"), locked)
        for name, text in (("requirements.lock", lock), ("development.txt", "\n".join(development) + "\n"),
                           ("constraints.txt", "\n".join(constraints(lock)) + "\n"), ("Dockerfile", DOCKERFILE)):
            (build / name).write_text(text, encoding="utf-8", newline="\n")
        copied = copy_tree(tree_files(runner), tree)
        print(f"Copied {copied} files; building {image} from {IMAGE}: the lock, then {', '.join(development)} ...",
              flush=True)
        code, output = runner(["docker", "build", "--pull", "-q", "-t", image, str(build)], timeout=1800)
        if code != 0:
            print("The image didn't build:\n" + output[-3000:])
            return 1
        try:
            code, output = runner(["docker", "run", "--rm", "--network", "none", "-v", f"{tree}:/src:ro", image,
                                   "sh", "-c", INSIDE, "linux-suite", *args.pytest_args], timeout=3600)
        finally:
            runner(["docker", "image", "rm", "-f", image], timeout=300)
    lines = [line for line in output.splitlines() if line.strip()]
    version = next((line.strip() for line in lines if line.startswith("Python ")), "Python ?")
    failures = [line for line in lines if line.startswith(("FAILED", "ERROR"))]
    if failures or code != 0:
        print(output[-6000:])
    else:
        print("\n".join(line for line in lines if line.startswith("SKIPPED")))  # what Linux leaves out, and why
    print(f"On Linux ({version}, uid 1000, no network): {last_line(output)}")
    return code


if __name__ == "__main__":
    sys.exit(main())
