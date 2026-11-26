"""The release's dependency lock (section H, H3a; threat T52), offline.

`config/requirements.lock` pins every runtime dependency with its hashes. This environment is installed from it,
the wheel carries it, `bounded-agent version` names its digest, `check` says when what is installed differs, the
instance's container image installs it with `--require-hashes`, and both installers take it from the wheel, install
with it as constraints and then reinstall each locked package checked against its hash (uv's tool install reads a
constraints file's versions but not its hashes: found while building H3a). Writing the lock and its audit
(`dev/lock.py`, `--audit`) read the package index, so they run before a release, never in this suite.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from bounded_agent import check_setup, cli, lockfile

REPO = Path(__file__).resolve().parents[2]
# dev/lock.py by its file: putting dev/ on sys.path would shadow tests/support's modules of the same name.
_spec = importlib.util.spec_from_file_location("dev_lock", REPO / "dev" / "lock.py")
dev_lock = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dev_lock)


def text() -> str:
    return (REPO / lockfile.LOCK).read_text(encoding="utf-8")


def test_every_locked_package_has_a_hash_and_the_direct_pins_are_pyprojects():
    found = lockfile.entries(text())
    assert len(found) >= 20 and all(item.hashes for item in found.values())
    assert all(re.fullmatch(r"[0-9a-f]{64}", digest) for item in found.values() for digest in item.hashes)
    assert {name: found[name].version for name in dev_lock.direct_pins()} == dev_lock.direct_pins()
    assert dev_lock.direct_pins() == {"mcp": "2.2.0", "openai": "3.19.2", "starlette": "1.7.0", "uvicorn": "0.54.0"}


def test_this_environment_is_installed_from_the_lock():
    assert dev_lock.problems() == []


def test_a_lock_entry_and_its_marker_are_read_as_written():
    sample = ("cffi==2.1.1 ; platform_python_implementation != 'PyPy' \\\n"
              "    --hash=sha256:" + "a" * 64 + " \\\n    --hash=sha256:" + "b" * 64 + "\n    # via cryptography\n"
              "pywin32==312 ; sys_platform == 'win32' \\\n    --hash=sha256:" + "c" * 64 + "\nh11==0.16.0 \\\n"
              "    --hash=sha256:" + "d" * 64 + "\n")
    found = lockfile.entries(sample)
    assert {name: (item.version, len(item.hashes)) for name, item in found.items()} == {
        "cffi": ("2.1.1", 2), "pywin32": ("312", 1), "h11": ("0.16.0", 1)}
    linux = {"sys_platform": "linux", "platform_python_implementation": "CPython", "implementation_name": "cpython",
             "os_name": "posix"}
    assert lockfile.applies(found["cffi"].marker, linux) and not lockfile.applies(found["pywin32"].marker, linux)
    assert lockfile.applies(found["pywin32"].marker, {**linux, "sys_platform": "win32"})
    assert lockfile.applies("implementation_name != 'PyPy' and platform_python_implementation != 'PyPy'", linux)
    assert lockfile.applies("python_full_version >= '3.14'", linux)  # a marker it can't read counts as applying


def test_version_names_the_locks_digest(capsys):
    assert cli.main(["version"]) == 0
    line = capsys.readouterr().out.strip().splitlines()[-1]
    assert line == f"dependency lock: {len(lockfile.entries(text()))} packages, sha256 {lockfile.digest()}"


def test_check_warns_when_what_is_installed_isnt_the_lock(monkeypatch):
    monkeypatch.setattr(lockfile, "differences", lambda lock=None: [("pydantic", "2.14.4", "2.13.5")])
    result = check_setup.check_requirements()
    assert result.status == "WARN" and "pydantic 2.13.5 instead of 2.14.4" in result.detail
    assert "--require-hashes" in result.fix


@pytest.mark.parametrize("name", ["install.ps1", "install.sh"])
def test_the_installers_take_the_lock_from_the_wheel_and_check_every_hash(name):
    script = (REPO / "install" / name).read_text(encoding="utf-8")
    extract, constrained = script.index("config/requirements.lock"), script.index("uv tool install --force --python 3.14 --constraints")
    checked = script.index("--require-hashes --reinstall --no-deps -r")
    assert extract < constrained < checked
    assert script.index("uv tool uninstall bounded-response-agent", checked) > checked  # a mismatch installs nothing
    assert "uv tool install --force --python 3.14 $Wheel" not in script and 'python 3.14 "$WHEEL"' not in script


def test_the_container_image_installs_the_lock_with_its_hashes():
    dockerfile = (REPO / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    assert "pip install --no-cache-dir --require-hashes -r requirements.txt" in dockerfile
    container = (REPO / "bounded_agent" / "container.py").read_text(encoding="utf-8")
    assert "shutil.copy2(lockfile.path(), context / \"requirements.txt\")" in container


def test_a_clone_installs_its_dependencies_at_the_locks_versions():
    requirements = (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert "-c config/requirements.lock" in requirements and "pip-audit==2.10.1" in requirements
