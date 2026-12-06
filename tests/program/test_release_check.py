"""The release gate (SHIP-3, decision D62): every local check a release needs, in order, stopping at the first that
fails, with what each counted. A fake runner stands in for every command, so nothing here builds, installs, reads
the network or starts Docker."""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
# dev/release_check.py by its file: putting dev/ on sys.path would shadow tests/support's modules of the same name.
_spec = importlib.util.spec_from_file_location("dev_release_check", REPO / "dev" / "release_check.py")
gate = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = gate  # its dataclasses look their module up by name
_spec.loader.exec_module(gate)


class Fake:
    """Answers each command by the first rule whose words it holds; records every call."""

    def __init__(self, rules: list[tuple[tuple[str, ...], int, str]]):
        self.rules, self.calls = rules, []

    def __call__(self, args, cwd=None, env=None, timeout=None):
        self.calls.append(list(args))
        text = " ".join(str(part) for part in args)
        for words, code, output in self.rules:
            if all(word in text for word in words):
                return code, output
        return 0, ""

    def ran(self, *words: str) -> bool:
        return any(all(word in " ".join(map(str, call)) for word in words) for call in self.calls)


GOOD = [(("pytest",), 0, "....\n2417 passed in 150.00s\n"),
        (("branch_coverage.py", "--report"), 0, "Every deciding line and branch is covered or explained (230 of 230 "
                                                "branches run); in all, lines 90% and branches 80%.\n"),
        (("ruff",), 0, "All checks passed!\n"),
        (("mypy",), 0, "Success: no issues found in 130 source files\n"),
        (("lock.py", "--check"), 0, "config/requirements.lock is current: sha256 abc.\n"),
        (("sbom.py", "--check"), 0, "Bill of materials: 33 packages from config/requirements.lock, each with what "
                                    "needs it.\n"),
        (("release_sign.py", "--check"), 0, "The release key ed25519:0123456789abcdef is pinned in the code and both "
                                            "installers, with the release check written here.\n"),
        (("lock.py", "--audit"), 0, "No known vulnerabilities found\n"),
        (("rev-parse",), 0, "abc1234\n")]


@pytest.fixture
def no_wheel(monkeypatch):
    monkeypatch.setattr(gate, "check_wheel", lambda runner, work: gate.Result(True, "built and installed"))


def test_the_suite_must_pass_with_nothing_deselected():
    assert gate.suite_result(0, "...\n2417 passed in 150.00s\n") == gate.Result(True, "2417 passed",
                                                                              "...\n2417 passed in 150.00s\n")
    assert gate.suite_result(0, "2410 passed, 7 skipped in 1s").summary == "2410 passed, 7 skipped"
    for tail in ("1 failed, 2416 passed in 150s", "2400 passed, 17 deselected in 140s", "2416 passed, 1 error in 1s"):
        assert not gate.suite_result(0, tail).ok, tail
    assert not gate.suite_result(1, "2417 passed").ok
    assert not gate.suite_result(0, "no tests ran").ok


def test_a_labs_lines_are_counted_as_each_lab_prints_them():
    output = "PASS: seven routes\n[OK] the console\n  [OK] indented\n[SKIP] control checks: no identities\nSKIP: x\n"
    assert gate.lab_counts(output) == (3, 2)
    assert gate.lab_result(0, output) == gate.Result(True, "3 passed, 2 skipped", output)
    assert not gate.lab_result(1, output).ok  # a non-zero exit fails, whatever it printed
    assert not gate.lab_result(0, "nothing checked").ok  # and so does a run that passed nothing


def test_the_steps_run_in_order_and_each_prints_its_count(no_wheel, capsys):
    fake = Fake(GOOD)
    assert gate.main([], runner=fake) == 0
    printed = capsys.readouterr().out
    assert "bounded-response-agent" in printed and "abc1234" in printed
    lines = [line for line in printed.splitlines() if line.startswith("[")]
    assert [line.split("]")[1].split(":")[0].strip() for line in lines] == [
        "offline suite", "coverage", "ruff", "types", "lock", "bill of materials", "release key", "audit", "wheel"]
    assert "2417 passed" in lines[0] and "230 of 230 branches run" in lines[1]
    assert "no issues found in 130 source files" in lines[3] and "33 packages" in lines[5]
    assert "ed25519:0123456789abcdef" in lines[6] and "No known vulnerabilities found" in lines[7]
    assert fake.ran("coverage", "run", "-m", "pytest")  # the suite runs once, under coverage.py
    assert printed.rstrip().endswith("Release check passed.")


def test_the_first_failure_stops_the_rest(no_wheel, capsys):
    fake = Fake([(("ruff",), 1, "E501 line too long\nFound 1 error.\n"), *GOOD])
    assert gate.main([], runner=fake) == 1
    printed = capsys.readouterr().out
    assert "[FAIL] ruff: Found 1 error." in printed and "E501 line too long" in printed
    assert not fake.ran("mypy") and not fake.ran("lock.py")
    assert "Release check failed" in printed


def test_a_missed_deciding_branch_fails_the_gate(no_wheel, capsys):
    fake = Fake([(("branch_coverage.py",), 1, "  product/gate.py: 140 of 141 lines: branches missed: 146->-122\n"
                                              "A deciding line or branch is missed: cover it with a test, or leave it "
                                              "out with its reason beside it.\n"), *GOOD])
    assert gate.main([], runner=fake) == 1
    printed = capsys.readouterr().out
    assert "[FAIL] coverage: A deciding line or branch is missed" in printed and "146->-122" in printed
    assert not fake.ran("ruff")


def test_a_type_error_fails_the_gate(no_wheel, capsys):
    fake = Fake([(("mypy",), 1, 'product/gate.py:9: error: Incompatible return value type  [return-value]\n'
                                "Found 1 error in 1 file (checked 130 source files)\n"), *GOOD])
    assert gate.main([], runner=fake) == 1
    printed = capsys.readouterr().out
    assert "[FAIL] types: Found 1 error in 1 file (checked 130 source files)" in printed
    assert "gate.py:9" in printed and not fake.ran("lock.py")


def test_docker_needs_the_labs_and_the_labs_must_be_a_clone(tmp_path):
    with pytest.raises(SystemExit):
        gate.main(["--docker"], runner=Fake(GOOD))
    with pytest.raises(SystemExit):
        gate.main(["--labs", str(tmp_path)], runner=Fake(GOOD))


def labs_folder(tmp_path: Path) -> Path:
    (tmp_path / "tests").mkdir()
    return tmp_path


def test_with_the_labs_each_runs_its_tests_and_both_local_modes(no_wheel, tmp_path, capsys):
    fake = Fake([(("unittest",), 0, "Ran 4 tests in 0.1s\n\nOK\n"), (("verify.py",), 0, "PASS: a\n[OK] b\n"), *GOOD])
    assert gate.main(["--labs", str(labs_folder(tmp_path))], runner=fake) == 0
    for lab in gate.LABS:
        assert fake.ran("verify.py", "--in-process") and fake.ran("verify.py", "--local")
    assert not fake.ran("docker")
    printed = capsys.readouterr().out
    assert "lab: its own tests: 4 passed" in printed and "range --local: 2 passed" in printed


def test_docker_refuses_a_lab_project_that_is_running_and_starts_nothing(no_wheel, tmp_path, capsys):
    listed = json.dumps([{"Name": "range-demo", "Status": "running(1)"}, {"Name": "elsewhere", "Status": "running(2)"}])
    fake = Fake([(("compose", "ls"), 0, listed), (("unittest",), 0, "Ran 4 tests\nOK\n"),
                 (("verify.py",), 0, "[OK] b\n"), *GOOD])
    assert gate.main(["--labs", str(labs_folder(tmp_path)), "--docker"], runner=fake) == 1
    assert "stop these first, they hold the labs' ports: range-demo" in capsys.readouterr().out
    assert not any("up" in call for call in fake.calls)


def test_docker_runs_each_lab_as_its_own_project_and_always_takes_it_down(no_wheel, tmp_path, capsys):
    fake = Fake([(("compose", "ls"), 0, "[]"), (("unittest",), 0, "Ran 4 tests\nOK\n"),
                 (("portal-release-check", "exec"), 1, "FAILED: the quarantine\n"),
                 (("verify.py",), 0, "[OK] b\n"), *GOOD])
    assert gate.main(["--labs", str(labs_folder(tmp_path)), "--docker"], runner=fake) == 1
    ups = [call for call in fake.calls if "up" in call and "docker" in call]
    downs = [call for call in fake.calls if "down" in call]
    assert [call[3] for call in ups] == ["warehouse-release-check", "portal-release-check"]  # then it stopped
    assert ups[0][4:6] == ["--profile", "agent-contract"]  # the warehouse with its adapter's reads
    assert [call[3] for call in downs] == ["warehouse-release-check", "portal-release-check"]  # the failed one too
    assert all(call[-4:] == ["down", "--volumes", "--rmi", "local"] for call in downs)
    assert "[FAIL] portal in Docker: FAILED: the quarantine" in capsys.readouterr().out


def test_the_wheel_is_installed_as_the_installers_install_it():
    first, second = gate.install_commands("uv", Path("w.whl"), Path("r.lock"), Path("py"))
    assert first == ["uv", "tool", "install", "--force", "--python", "3.14", "--constraints", "r.lock", "w.whl"]
    assert second[:2] == ["uv", "pip"] and "--require-hashes" in second and second[-2:] == ["-r", "r.lock"]
    for name in ("install.ps1", "install.sh"):
        text = (REPO / "install" / name).read_text(encoding="utf-8")
        assert "uv tool install --force --python 3.14 --constraints" in text
        assert "--require-hashes --reinstall --no-deps -r" in text


def test_its_sources_are_the_ones_the_install_test_copies():
    tree = ast.parse((REPO / "tests" / "program" / "test_install.py").read_text(encoding="utf-8"))
    copied = {node.targets[0].id: ast.literal_eval(node.value) for node in tree.body
              if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
              and node.targets[0].id in ("PACKAGES", "DATA", "TOP_FILES")}
    assert copied == {"PACKAGES": list(gate.PACKAGES), "DATA": list(gate.DATA), "TOP_FILES": list(gate.TOP_FILES)}


def test_with_linux_the_suite_runs_again_in_a_container(no_wheel, capsys):
    fake = Fake([(("linux_suite.py",), 0, "Copied 685 files ...\nOn Linux (Python 3.14.10, uid 1000, no network): "
                                          "2600 passed, 21 skipped in 99.00s\n"), *GOOD])
    assert gate.main(["--linux"], runner=fake) == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("[")]
    assert lines[-1].startswith("[ OK ] suite on Linux: 2600 passed, 21 skipped")
    assert gate.main([], runner=Fake(GOOD)) == 0 and "Linux" not in capsys.readouterr().out


def test_a_failure_on_linux_fails_the_gate(no_wheel, capsys):
    fake = Fake([(("linux_suite.py",), 1, "FAILED tests/x.py::test_y\nOn Linux (Python 3.14.10, uid 1000, no network): "
                                          "1 failed, 2599 passed in 99.00s\n"), *GOOD])
    assert gate.main(["--linux"], runner=fake) == 1
    assert "[FAIL] suite on Linux" in capsys.readouterr().out


def test_with_browser_the_browser_checks_must_run(no_wheel, capsys):
    """DASH-1: --browser runs tests/browser/ on its own, and a skip there (no Playwright, no Chromium) fails it."""
    assert gate.main(["--browser"], runner=Fake([(("browser",), 0, "3 passed in 5.00s"), *GOOD])) == 0
    assert "[ OK ] browser checks: 3 passed" in capsys.readouterr().out
    assert gate.main(["--browser"], runner=Fake([(("browser",), 0, "3 skipped in 0.10s"), *GOOD])) == 1
    assert "[FAIL] browser checks" in capsys.readouterr().out
