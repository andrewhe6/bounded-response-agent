"""The offline suite on Linux (CODE-3): a copy of the tree, a throwaway python:3.14 image that installs the lock with
its hashes, the suite run with no network as an ordinary user, and the image removed whatever happened. A fake
runner stands in for git and Docker, so nothing here builds or starts a container."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("dev_linux_suite", REPO / "dev" / "linux_suite.py")
linux = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = linux
_spec.loader.exec_module(linux)


class Fake:
    def __init__(self, files: list[str], run_code: int = 0, run_output: str = "Python 3.14.7\n2600 passed in 99s\n"):
        self.files, self.run_code, self.run_output, self.calls = files, run_code, run_output, []

    def __call__(self, args, cwd=None, timeout=None):
        self.calls.append(list(args))
        if args[:2] == ["docker", "version"]:
            return 0, "linux\n"
        if args[:2] == ["git", "ls-files"]:
            return 0, "\0".join(self.files) + "\0"
        if args[:2] == ["docker", "run"]:
            return self.run_code, self.run_output
        return 0, ""

    def call(self, *words: str) -> list[str]:
        return next(call for call in self.calls if all(word in call for word in words))


def test_the_image_installs_the_lock_with_its_hashes_and_runs_as_an_ordinary_user():
    assert linux.DOCKERFILE.startswith("FROM python:3.14\n")
    assert "--require-hashes -r /tmp/requirements.lock" in linux.DOCKERFILE
    assert "-r /tmp/development.txt -c /tmp/constraints.txt" in linux.DOCKERFILE
    assert "useradd --create-home --uid 1000 tester" in linux.DOCKERFILE and "\nUSER tester\n" in linux.DOCKERFILE


def test_the_development_pins_go_in_within_the_locks_versions():
    lock = (REPO / "config" / "requirements.lock").read_text(encoding="utf-8")
    locked = set(linux.lockfile.entries(lock))
    development = linux.development_pins((REPO / "requirements.txt").read_text(encoding="utf-8"), locked)
    assert {"pytest==9.1.1", "setuptools==84.2.1", "mypy==2.4.1", "coverage==7.18.0"} <= set(development)
    assert not any(pin.startswith(("mcp==", "openai==", "starlette==", "uvicorn==")) for pin in development)
    with pytest.raises(ValueError, match="pytest"):
        linux.development_pins("setuptools==1.0\n", set())
    constraints = linux.constraints(lock)
    assert len(constraints) == len(locked) and not any("--hash" in line for line in constraints)
    assert any(line.startswith("pywin32==") and "sys_platform" in line for line in constraints)


def test_the_copy_is_what_git_sees_with_lf_endings(tmp_path, monkeypatch):
    source = tmp_path / "clone"
    (source / "pkg").mkdir(parents=True)
    (source / "pkg" / "a.py").write_bytes(b"x = 1\r\ny = 2\r\n")
    (source / "pkg" / "b.bin").write_bytes(b"\0\r\n")
    monkeypatch.setattr(linux, "ROOT", source)
    copied = linux.copy_tree(["pkg/a.py", "pkg/b.bin", "pkg/gone.py"], tmp_path / "tree")
    assert copied == 2
    assert (tmp_path / "tree" / "pkg" / "a.py").read_bytes() == b"x = 1\ny = 2\n"
    assert (tmp_path / "tree" / "pkg" / "b.bin").read_bytes() == b"\0\r\n"


def test_the_suite_runs_without_network_and_the_image_is_removed(monkeypatch, capsys):
    monkeypatch.setattr(linux, "copy_tree", lambda names, target: len(names))
    fake = Fake(["a.py", "b.py"])
    assert linux.main(["--", "-k", "terminal"], runner=fake) == 0
    build = fake.call("docker", "build")
    image = build[build.index("-t") + 1]
    run = fake.call("docker", "run")
    assert run[run.index("--network") + 1] == "none" and image in run and run[-2:] == ["-k", "terminal"]
    assert any(item.endswith(":/src:ro") for item in run)
    assert fake.call("docker", "image", "rm")[-1] == image
    assert "On Linux (Python 3.14.7, uid 1000, no network): 2600 passed in 99s" in capsys.readouterr().out


def test_a_failure_is_shown_and_the_image_is_still_removed(monkeypatch, capsys):
    monkeypatch.setattr(linux, "copy_tree", lambda names, target: len(names))
    fake = Fake(["a.py"], run_code=1, run_output="Python 3.14.7\nFAILED tests/x.py::test_y - mode\n1 failed in 9s\n")
    assert linux.main([], runner=fake) == 1
    assert fake.call("docker", "image", "rm")
    printed = capsys.readouterr().out
    assert "FAILED tests/x.py::test_y" in printed and printed.rstrip().endswith("1 failed in 9s")


def test_without_docker_nothing_starts(capsys):
    calls = []

    def fake(args, cwd=None, timeout=None):
        calls.append(args)
        return 1, "Cannot connect to the Docker daemon\n"
    assert linux.main([], runner=fake) == 1 and len(calls) == 1
    assert "Docker with Linux containers doesn't answer" in capsys.readouterr().out
