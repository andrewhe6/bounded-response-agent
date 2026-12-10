"""Stage times (SPEED-1), from a clone: how long each stage of the loop takes, on the vendored labs in process.

    .venv\\Scripts\\python.exe dev\\timing.py                         every scenario, scripted models, 3 runs each
    .venv\\Scripts\\python.exe dev\\timing.py --runs 5 --delay 2.5    each scripted model round takes 2.5 s
    .venv\\Scripts\\python.exe dev\\timing.py --scenarios MX-02,SGN-01 --live --cap 12   live model calls

Each scenario starts its lab fresh (the warehouse, the sign-in app or the range, vendored under tests/), attaches
an instance to it through a real dashboard, and lets the watch's own loop run, as a server does (`--ticks`: a scan
every `[watch] scan_seconds` from here instead, as SPEED-1's baseline did), with the dashboard open. On a system that
serves agent contract 1.4.0 the loop waits for the next event between scans (SPEED-2). `--contain-first` lets each
flag's rule contain first (D73), as a reviewed policy that named it would. The scripted models answer after `--delay` seconds a round, with what the
instructions ask for; `--live` calls the model of the private settings instead, never more than `--cap` calls in
all (Person A's go-ahead first, and the record in the pull request's description). A run ends at the decision: a
verified automatic action, or a request that waits for a person, which is never answered here. Each stage's
median and slowest come from the incidents' own stage times (product/timing.py), as the dashboard shows them; the
time from the activity to its flag is measured here, from the moment the scenario started it, since an in-process
lab's events carry the lab's own clock. Nothing on this computer or in Docker is reached.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT, ROOT / "tests" / "support"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

# The scenarios: a scorecard row each, the first decided by the policy, the second waiting for a person.
SCENARIOS = ("MX-02", "MX-05", "SGN-01", "SGN-02", "RNG-01", "RNG-02")
TIMEOUT_SECONDS = 150
LIVE_RUN_CALLS = 4  # an automatic analysis's two rounds a stage (AUTO_ROUNDS): what a live run must have left


class Calls:
    """The live calls of every analysis, within the cap: each analysis's budget is cut to what is left."""

    def __init__(self, cap: int | None) -> None:
        self.cap, self.budgets = cap, []

    @property
    def used(self) -> int:
        return sum(budget.calls for budget in self.budgets)

    def left(self) -> int | None:
        return None if self.cap is None else self.cap - self.used

    def budget(self, **options: Any) -> Any:
        """An analysis's budget, within what is left of the cap; the server's own options (the day's counts and the
        system's budget for the day) pass through."""
        from product.model_calls import RUN_CALLS, RunBudget
        left = self.left()
        made = RunBudget(RUN_CALLS if left is None else max(0, min(left, RUN_CALLS)), **options)
        self.budgets.append(made)
        return made


def slowed(delay: float) -> None:
    """The scripted models answer after `delay` seconds a round, as a model would."""
    from fakes import FakeModel
    original = FakeModel.create

    async def create(self: Any, **request: Any) -> Any:
        await asyncio.sleep(delay)
        return await original(self, **request)
    FakeModel.create = create  # type: ignore[method-assign]


class EveryRule(list):
    """--contain-first: a policy that names every reviewed rule for contain first (D73), for the measurement only."""

    def __contains__(self, rule: object) -> bool:
        return type(rule) is str


def run_scenario(row: Any, *, live: bool, calls: Calls, say: Any, ticks: bool = False,
                 contain_first: bool = False) -> dict[str, Any] | None:
    """One scenario on its fresh lab: the incident's stage times, or None when it reached no decision."""
    import scorecard as cards
    from starlette.testclient import TestClient

    from product import autonomy, investigation, response
    from product.watch_state import SCAN_SECONDS
    from webapp import create_app, deps

    with cards.system(row.system) as place:
        if live:
            place.patch.setattr(deps, "load_settings", investigation.load_settings)
            place.patch.setattr(deps, "run_live_investigation", investigation.run_live_investigation)
            place.patch.setattr(deps, "run_live_response", response.run_live_response)
            place.patch.setattr(investigation, "RunBudget", calls.budget)
        else:
            place.patch.setattr(deps, "run_live_investigation", cards.fake_investigation(row.risk))
            place.patch.setattr(deps, "run_live_response", cards.fake_response(place.connector))
        if contain_first:
            place.patch.setattr(autonomy, "contain_rules", lambda policy: EveryRule())
        app = create_app(watch_loop=not ticks, connector=place.connector)
        app.state.watch.reader = place.connector.reader()
        with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
            browser.headers["X-Dashboard-Token"] = app.state.dashboard_token

            def scan() -> None:
                browser.get("/api/watch")  # the dashboard is open
                if ticks:
                    browser.portal.call(app.state.watch.tick)

            def latest() -> dict[str, Any] | None:
                found = browser.get("/api/incidents").json().get("incidents") or []
                return found[0] if found else None

            scan()  # the run's first scan: the counters' starting point
            if not ticks:
                time.sleep(SCAN_SECONDS + 0.5)  # the loop's own first scans
            triggered = datetime.now(timezone.utc)
            for step in row.steps:
                cards.trigger(place, step)
            began = time.monotonic()
            incident = None
            while time.monotonic() - began < TIMEOUT_SECONDS:
                scan()
                incident = latest()
                stages = ((incident or {}).get("timing_summary") or {}).get("stages") or {}
                if "request" in stages or "verified" in stages or (incident or {}).get("status") == "closed":
                    break
                time.sleep(SCAN_SECONDS if ticks else 0.25)
            for name in ("analysis_task", "executor_task"):
                task = getattr(app.state, name, None)
                if task is not None and not task.done():
                    browser.portal.call(lambda: task)
            incident = latest()
    if not incident or not incident.get("timing"):
        say(f"{row.id}: no decision within {TIMEOUT_SECONDS} s")
        return None
    summary = dict(incident["timing_summary"])
    flag = next((item for item in incident["timing"] if item["stage"] == "flagged"), None)
    if flag is not None:  # an in-process lab's events carry its own clock: the activity's start is ours
        summary["to_flag"] = round(max(0.0, (datetime.fromisoformat(flag["ended"]) - triggered).total_seconds()), 3)
    return {"row": row.id, "system": row.system, "incident_id": incident["incident_id"],
            "outcome": incident.get("outcome"), "timing": incident["timing"], "summary": summary}


def table(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each stage's median and slowest, by scenario, and the totals."""
    from product import timing
    rows = []
    for row_id in dict.fromkeys(item["row"] for item in results):
        mine = [item for item in results if item["row"] == row_id]
        stages: dict[str, list[float]] = {}
        for item in mine:
            for stage, seconds in item["summary"].get("stages", {}).items():
                stages.setdefault(stage, []).append(seconds)
            for total in ("to_flag", "to_decision", "to_verified"):
                if total in item["summary"]:
                    stages.setdefault(total, []).append(item["summary"][total])
        for stage in ["to_flag", *timing.STAGES, "to_decision", "to_verified"]:
            if stage in stages:
                rows.append({"row": row_id, "stage": stage, **timing.distribution(stages[stage])})
    return rows


def markdown(rows: list[dict[str, Any]], heading: str) -> str:
    from product import timing
    labels = {**timing.STAGES, "to_flag": "activity to its flag", "to_decision": "flag to a decision",
              "to_verified": "flag to a verified control"}
    lines = [heading, "", "| Scenario | Stage | Median | Slowest | Runs |", "| --- | --- | --- | --- | --- |"]
    lines += [f"| {item['row']} | {labels[item['stage']]} | {item['median']:.2f} s | {item['slowest']:.2f} s | "
              f"{item['count']} |" for item in rows]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    top = argparse.ArgumentParser(description="Measure each stage of the loop on the vendored labs, in process.")
    top.add_argument("--scenarios", default=",".join(SCENARIOS), help="scorecard rows, separated by commas")
    top.add_argument("--runs", type=int, default=3, help="runs of each scenario (default 3)")
    top.add_argument("--delay", type=float, default=2.0, help="seconds each scripted model round takes (default 2)")
    top.add_argument("--live", action="store_true", help="call the model of the private settings")
    top.add_argument("--cap", type=int, default=None, help="the most model calls in all (needed with --live)")
    top.add_argument("--out", type=Path, help="a folder for timing.json and timing.md")
    top.add_argument("--ticks", action="store_true", help="scan every scan_seconds from here, as the baseline did")
    top.add_argument("--contain-first", action="store_true", help="let each flag's rule contain first (D73)")
    args = top.parse_args(argv)
    if args.live and (args.cap is None or args.cap < LIVE_RUN_CALLS):
        top.error(f"--live needs --cap, the most model calls it may make (at least {LIVE_RUN_CALLS})")
    import scorecard as cards
    known = {row.id: row for row in cards.rows()}
    names = [name for name in args.scenarios.split(",") if name]
    if not set(names) <= set(known) or any(known[name].system not in {"warehouse", "signin", "range"} for name in names):
        top.error(f"unknown scenario; choose from {', '.join(SCENARIOS)} or another warehouse, sign-in or range row")
    logging.disable(logging.WARNING)  # the in-process server's request lines
    if not args.live:
        slowed(args.delay)
    calls = Calls(args.cap if args.live else None)
    results = []
    for _ in range(max(1, args.runs)):
        for name in names:
            left = calls.left()
            if left is not None and left < LIVE_RUN_CALLS:
                print(f"{name}: not run, {calls.used} of {args.cap} model calls used")
                continue
            found = run_scenario(known[name], live=args.live, calls=calls, say=print, ticks=args.ticks,
                                 contain_first=args.contain_first)
            if found is not None:
                results.append(found)
                print(f"{name} {found['incident_id']}: " + "; ".join(
                    f"{key} {value:.1f} s" for key, value in found["summary"].items() if key != "stages"))
    rows = table(results)
    how = (f"live, {calls.used} model calls" if args.live else f"scripted models, {args.delay:g} s a round") + (
        ", scans from here" if args.ticks else ", the watch's own loop") + (", contain first" if args.contain_first else "")
    text = markdown(rows, f"Stage times ({how}; {len(results)} runs)")
    print(text)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "timing.json").write_text(json.dumps({"how": how, "results": results, "rows": rows}, indent=2) + "\n",
                                              encoding="utf-8")
        (args.out / "timing.md").write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
