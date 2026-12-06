"""Branch coverage of the offline suite (CODE-2): a report by area, and the trusted code that decides held to
every line and branch, or the reason beside one left out. A fake runner stands in for coverage.py and the suite."""

from __future__ import annotations

import importlib.util
import json
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
# dev/branch_coverage.py by its file: putting dev/ on sys.path would shadow tests/support's modules of the same name.
_spec = importlib.util.spec_from_file_location("dev_branch_coverage", REPO / "dev" / "branch_coverage.py")
cover = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = cover
_spec.loader.exec_module(cover)


def summary(statements: int, lines: int, branches: int, taken: int) -> dict[str, int]:
    return {"num_statements": statements, "covered_lines": lines, "num_branches": branches, "covered_branches": taken}


def measured(missed: dict[str, dict[str, list]] | None = None) -> dict:
    files = {path.replace("/", "\\"): {"summary": summary(10, 10, 4, 4), "missing_lines": [], "missing_branches": [],
                                       "excluded_lines": []} for path in cover.DECIDING}
    files["webapp\\inbox.py"] = {"summary": summary(100, 80, 40, 20)}
    files["integrations\\contract\\client.py"] = {"summary": summary(50, 50, 10, 5)}
    for path, fields in (missed or {}).items():
        files[path.replace("/", "\\")].update(fields)
    return {"files": files, "totals": summary(200, 180, 70, 45)}


def test_it_holds_the_modules_the_type_checker_holds_strictly() -> None:
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    strict = next(section for section in project["tool"]["mypy"]["overrides"] if "product.gate" in section["module"])
    assert {name.replace(".", "/") + ".py" for name in strict["module"]} == set(cover.DECIDING)


def test_each_area_is_counted_and_has_no_percentage_to_meet() -> None:
    totals = cover.by_area(measured()["files"])
    assert totals["webapp"] == {"statements": 100, "lines": 80, "branches": 40, "taken": 20}
    assert totals["integrations/contract"]["taken"] == 5 and totals["product"]["statements"] == 10 * len(cover.DECIDING)
    lines, ok = cover.report(measured())
    assert ok and any(line.strip().startswith("webapp") and "50% of" in line for line in lines)


def test_a_missed_deciding_branch_or_line_fails_and_is_named() -> None:
    lines, ok = cover.report(measured({"product/gate.py": {"missing_branches": [[140, 141], [146, -122]]}}))
    assert not ok and any("product/gate.py" in line and "140->141, 146->-122" in line for line in lines)
    lines, ok = cover.report(measured({"product/chain.py": {"missing_lines": [77]}}))
    assert not ok and any("product/chain.py" in line and "lines missed: 77" in line for line in lines)


def test_a_deciding_module_must_be_measured() -> None:
    data = measured()
    del data["files"]["product\\grants.py"]
    lines, ok = cover.report(data)
    assert not ok and "  product/grants.py: not measured" in lines


def test_left_out_needs_its_reason_beside_it(tmp_path) -> None:
    assert cover.unexplained("x = 1  # pragma: no cover - the platform's other branch, on Linux\n") == []
    assert cover.unexplained("if a:  # pragma: no branch: a loop that always ends by return\n") == []
    assert cover.unexplained("x = 1  # pragma: no cover\ny = 2  # pragma: no branch -\n") == [1, 2]
    for path in cover.DECIDING:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "product/gate.py").write_text("x = 1\ny = 2  # pragma: no cover\n", encoding="utf-8")
    lines, ok = cover.report(measured({"product/gate.py": {"excluded_lines": [2]}}), tmp_path)
    assert not ok and any("left out without a reason: lines 2" in line for line in lines)


def test_the_real_modules_leave_nothing_out_without_a_reason() -> None:
    for path in cover.DECIDING:
        assert cover.unexplained((REPO / path).read_text(encoding="utf-8")) == [], path


def test_it_runs_the_suite_under_coverage_then_reports(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(cover, "REPORT", tmp_path / "coverage.json")
    calls = []

    def fake(args, timeout=1800):
        calls.append(args[3:])
        if "json" in args:
            (tmp_path / "coverage.json").write_text(json.dumps(measured()), encoding="utf-8")
        return 0, "....\n2600 passed in 200.00s\n"
    assert cover.main([], runner=fake) == 0
    assert calls[0] == ["run", "-m", "pytest", "-q", "-p", "no:cacheprovider"] and calls[1][0] == "json"
    printed = capsys.readouterr().out
    assert "under coverage.py: 2600 passed" in printed and "Every deciding line and branch" in printed
    calls.clear()
    assert cover.main(["--report"], runner=fake) == 0 and [call[0] for call in calls] == ["json"]


def test_a_failing_suite_fails_before_any_report(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(cover, "REPORT", tmp_path / "coverage.json")
    calls = []

    def fake(args, timeout=1800):
        calls.append(args)
        return 1, "F...\n1 failed, 2599 passed in 200.00s\n"
    assert cover.main([], runner=fake) == 1 and len(calls) == 1
    assert "1 failed, 2599 passed" in capsys.readouterr().out


def test_coverage_is_a_pinned_development_tool() -> None:
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert "coverage==7.18.0" in requirements and "coverage==7.18.0" in project["project"]["optional-dependencies"]["test"]
    assert not any(item.startswith("coverage") for item in project["project"]["dependencies"])
    run = project["tool"]["coverage"]["run"]
    assert run["branch"] is True and run["data_file"].startswith("build/")  # build/ stays out of git
