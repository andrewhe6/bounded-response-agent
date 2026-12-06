"""Branch coverage of the offline suite (CODE-2), by area. Run it from a clone:

    python dev/branch_coverage.py             runs the suite under coverage.py, then reports
    python dev/branch_coverage.py --report    reports the last run again, without running the suite
    python dev/branch_coverage.py --html      and writes the HTML report to build/coverage/html/

The report gives each area's lines and branches covered, then the trusted code that decides: the Policy Gate, the
grants, the automatic checks, the operations journal, the chains and a system's standing (D78). Each of their lines
and branches is covered, or left out with `# pragma: no cover` (or `no branch`) and the reason beside it. It exits 1
when the suite fails, or when one of theirs is missed or left out without a reason; the rest has no percentage to
meet. The data and the reports stay in build/coverage/, which git ignores. The release gate runs the suite under
coverage.py and then `--report` (D62). Never a workflow (D12).

coverage.py runs as `python -m coverage` and is never imported here: in this folder, dev/coverage.py (the
techniques' coverage page) would stand in for it.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "build" / "coverage"
REPORT = FOLDER / "coverage.json"
HTML = FOLDER / "html"

# The trusted code that decides: every line and branch covered, or the reason it isn't beside it.
DECIDING = ("product/gate.py", "product/grants.py", "product/autonomy.py", "product/operations.py", "product/chain.py",
            "product/consent.py")
# The areas the report names, first match wins.
AREAS = (("product/", "product"), ("webapp/", "webapp"), ("bounded_agent/", "bounded_agent"),
         ("integrations/contract/", "integrations/contract"), ("integrations/warehouse/", "integrations/warehouse"),
         ("integrations/", "integrations"), ("contract_kit/", "contract_kit"), ("templates/", "templates"),
         ("server.py", "server.py"))
PRAGMA = re.compile(r"#\s*pragma:\s*no\s+(?:cover|branch)\b(.*)$")

Runner = Callable[..., tuple[int, str]]


def run(args: list[str], timeout: int = 1800) -> tuple[int, str]:
    """One command in the clone: its exit code and its output, stdout then stderr."""
    try:
        done = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, f"stopped after {timeout} seconds"
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def area(path: str) -> str:
    return next((name for prefix, name in AREAS if path.startswith(prefix)), "other")


def percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "none"


def by_area(files: dict[str, Any]) -> dict[str, dict[str, int]]:
    """Each area's statements and branches, and how many of each the suite ran."""
    totals: dict[str, dict[str, int]] = {}
    for path, item in files.items():
        summary = item["summary"]
        total = totals.setdefault(area(path.replace("\\", "/")), dict.fromkeys(
            ("statements", "lines", "branches", "taken"), 0))
        total["statements"] += summary["num_statements"]
        total["lines"] += summary["covered_lines"]
        total["branches"] += summary.get("num_branches", 0)
        total["taken"] += summary.get("covered_branches", 0)
    return totals


def unexplained(source: str) -> list[int]:
    """The lines of a deciding module that leave themselves out of coverage without a reason beside them."""
    found = []
    for number, line in enumerate(source.splitlines(), 1):
        match = PRAGMA.search(line)
        if match and len(re.sub(r"^[\s:;,–—-]+", "", match[1]).split()) < 2:
            found.append(number)
    return found


def deciding(files: dict[str, Any], root: Path = ROOT) -> tuple[list[str], bool]:
    """One line for each deciding module, and whether every one of their lines and branches is accounted for."""
    by_path = {path.replace("\\", "/"): item for path, item in files.items()}
    lines: list[str] = []
    ok = True
    for path in DECIDING:
        item = by_path.get(path)
        if item is None:
            lines.append(f"  {path}: not measured")
            ok = False
            continue
        summary = item["summary"]
        missed_lines = item.get("missing_lines") or []
        missed_branches = item.get("missing_branches") or []
        excluded = item.get("excluded_lines") or []
        bare = unexplained((root / path).read_text(encoding="utf-8"))
        state = []
        if missed_lines:
            state.append("lines missed: " + ", ".join(map(str, missed_lines[:12])))
        if missed_branches:
            state.append("branches missed: " + ", ".join(f"{start}->{end}" for start, end in missed_branches[:12]))
        if bare:
            state.append("left out without a reason: lines " + ", ".join(map(str, bare)))
        ok = ok and not state
        counted = (f"{summary['covered_lines']} of {summary['num_statements']} lines, "
                   f"{summary.get('covered_branches', 0)} of {summary.get('num_branches', 0)} branches")
        marked = f", {len(excluded)} left out with a reason" if excluded and not bare else ""
        lines.append(f"  {path}: {counted}{marked}" + (": " + "; ".join(state) if state else ""))
    return lines, ok


def report(data: dict[str, Any], root: Path = ROOT) -> tuple[list[str], bool]:
    files = data["files"]
    out = ["Branch coverage of the offline suite, by area (no percentage to meet):"]
    for name, total in sorted(by_area(files).items()):
        if not total["statements"]:
            continue  # a package's empty __init__.py
        out.append(f"  {name:<24} lines {percent(total['lines'], total['statements']):>4} of {total['statements']:>5}"
                   f"   branches {percent(total['taken'], total['branches']):>4} of {total['branches']:>5}")
    totals = data["totals"]
    out.append(f"  {'in all':<24} lines {percent(totals['covered_lines'], totals['num_statements']):>4} of "
               f"{totals['num_statements']:>5}   branches "
               f"{percent(totals.get('covered_branches', 0), totals.get('num_branches', 0)):>4} of "
               f"{totals.get('num_branches', 0):>5}")
    out.append("The trusted code that decides: every line and branch covered, or left out with its reason:")
    lines, ok = deciding(files, root)
    out.extend(lines)
    measured = [item["summary"] for path, item in files.items() if path.replace("\\", "/") in DECIDING]
    taken, branches = (sum(item.get(key, 0) for item in measured) for key in ("covered_branches", "num_branches"))
    whole = (f"in all, lines {percent(totals['covered_lines'], totals['num_statements'])} and branches "
             f"{percent(totals.get('covered_branches', 0), totals.get('num_branches', 0))}")
    out.append(f"Every deciding line and branch is covered or explained ({taken} of {branches} branches run); {whole}."
               if ok else "A deciding line or branch is missed: cover it with a test, or leave it out with its reason "
                          "beside it.")
    return out, ok


def main(argv: list[str] | None = None, runner: Runner = run) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--report", action="store_true", help="report the last run without running the suite")
    parser.add_argument("--html", action="store_true", help="also write the HTML report to build/coverage/html/")
    args = parser.parse_args(argv)
    python = [sys.executable, "-m", "coverage"]
    if not args.report:
        code, output = runner([*python, "run", "-m", "pytest", "-q", "-p", "no:cacheprovider"])
        tail = [line for line in output.splitlines() if line.strip()][-1:] or ["no output"]
        print(f"The offline suite under coverage.py: {tail[0].strip()}")
        if code != 0:
            print(output[-4000:])
            return 1
    code, output = runner([*python, "json", "-q", "-o", str(REPORT)], timeout=600)
    if code != 0:
        print("No coverage data to report: run it without --report first.\n" + output.strip())
        return 1
    if args.html:
        runner([*python, "html", "-q", "-d", str(HTML)], timeout=600)
        print(f"HTML report: {HTML / 'index.html'}")
    lines, ok = report(json.loads(REPORT.read_text(encoding="utf-8")))
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
