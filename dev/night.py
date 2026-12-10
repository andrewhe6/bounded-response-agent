"""A night unattended, recorded (FINAL-09): the attack range in process with its ordinary work and a random launch every
hour, behind the real dashboard app, its watch and a store on disk, with scripted Investigation and Response agents and
no page open. No Docker, no model call, no private folder.

    python dev/night.py                          # 4 hours, a launch an hour, a sample every 10 minutes
    python dev/night.py --hours 12 --launch 3600 --sample 600 --seed 7
    python dev/night.py --summary build/night/<folder>     # the hourly table of a night that ran
    python dev/night.py stop                     # end the night that runs now, with its last sample

Each night writes `build/night/<UTC time>/` (ignored by git): `samples.jsonl`, `launches.json`, its runtime folder
(the store and the journals) and, at the end, `summary.md`, the table a pull request's record of the night copies.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NIGHTS = ROOT / "build" / "night"
MAX_HOURS = 12


def summary(folder: Path) -> str:
    """The night's samples, one row an hour (and the last), and how each measure moved from the first to the last."""
    lines = [json.loads(line) for line in (folder / "samples.jsonl").read_text(encoding="utf-8").splitlines() if line]
    if not lines:
        return "No samples.\n"
    hourly, mark = [], -1.0
    for line in lines:
        if line["hours"] >= mark + 1 or line is lines[0]:
            hourly.append(line)
            mark = int(line["hours"])
    if hourly[-1] is not lines[-1]:
        hourly.append(lines[-1])
    rows = ["| Hours | Memory (MB) | CPU (s) | Threads | Handles | Store (KB) | WAL (KB) | Journals (KB) | Range events | "
            "Launches | Ticks | Longest gap (s) | Late ticks | Analyses (started, settled) | Longest stage (s) | "
            "Incidents (open) | Waiting | Expired | Model calls today |",
            "| " + " | ".join(["---"] * 19) + " |"]
    for line in hourly:
        meter, budget = line["meter"], (line.get("health") or {}).get("budget") or {}
        rows.append("| " + " | ".join(str(value) for value in (
            f"{line['hours']:.2f}", line.get("rss_mb"), line.get("cpu_seconds"), line.get("threads"), line.get("handles"),
            line["store_bytes"] // 1024, line.get("wal_bytes", 0) // 1024, line["journal_bytes"] // 1024, line.get("range_events"), line["launches"],
            meter["ticks"], meter["longest_gap_seconds"], meter["late_ticks"],
            f"{meter['investigations'][0]}, {meter['investigations'][1]}", meter["longest_stage_seconds"],
            f"{line['incidents']} ({line['incidents_open']})", line.get("waiting"), line.get("expired"),
            budget.get("calls", "?"))) + " |")
    problems = sorted({item["kind"] for line in lines for item in (line.get("health") or {}).get("problems") or []})
    errors = [line["health"]["error"] for line in lines if "error" in (line.get("health") or {})]
    first, last = lines[0], lines[-1]
    said = [f"{len(lines)} samples over {last['hours']:.2f} hours.",
            f"Memory {first.get('rss_mb')} to {last.get('rss_mb')} MB; store {first['store_bytes'] // 1024} to "
            f"{last['store_bytes'] // 1024} KB, its WAL {first.get('wal_bytes', 0) // 1024} to "
            f"{last.get('wal_bytes', 0) // 1024} KB; journals {first['journal_bytes'] // 1024} to {last['journal_bytes'] // 1024} KB.",
            f"Health problems seen: {', '.join(problems) or 'none'}; health reads that failed: {len(errors)}."]
    if any("on_battery" in line for line in lines):
        said.append(f"On the battery in {sum(1 for line in lines if line.get('on_battery'))} of {len(lines)} samples; "
                    f"charge {first.get('battery_percent')} to {last.get('battery_percent')} %.")
    return "\n".join(rows) + "\n\n" + "\n".join(said) + "\n"


def main(argv: list[str]) -> int:
    if argv[:1] == ["stop"]:
        running = sorted(NIGHTS.glob("*/samples.jsonl"))
        if not running:
            print("No night has run in this clone.")
            return 1
        (running[-1].parent / "stop").write_text("stop\n", encoding="utf-8")
        print(f"Asked the night in {running[-1].parent} to stop.")
        return 0
    parser = argparse.ArgumentParser(description="A night unattended, recorded (FINAL-09).")
    parser.add_argument("--hours", type=float, default=4.0, help=f"how long, at most {MAX_HOURS}")
    parser.add_argument("--launch", type=float, default=3600.0, help="seconds between two random launches")
    parser.add_argument("--sample", type=float, default=600.0, help="seconds between two samples")
    parser.add_argument("--seed", type=int, default=0, help="the launches' seed (0: a new one)")
    parser.add_argument("--port", type=int, default=8795, help="the dashboard's loopback port")
    parser.add_argument("--summary", type=Path, help="print the table of a night that ran, and stop")
    args = parser.parse_args(argv)
    if args.summary:
        print(summary(args.summary), end="")
        return 0
    if not 0 < args.hours <= MAX_HOURS or args.launch < 60 or args.sample < 30:
        parser.error(f"--hours is above 0 and at most {MAX_HOURS}; --launch at least 60 and --sample at least 30")
    folder = NIGHTS / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(parents=True)
    env = {**os.environ, "NIGHT_HOURS": str(args.hours), "NIGHT_LAUNCH": str(args.launch),
           "NIGHT_SAMPLE": str(args.sample), "NIGHT_SEED": str(args.seed), "NIGHT_PORT": str(args.port),
           "NIGHT_FOLDER": str(folder)}
    code = subprocess.call([sys.executable, "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider",
                            "tests/support/night_session.py"], cwd=ROOT, env=env)
    if (folder / "samples.jsonl").exists():
        (folder / "summary.md").write_text(summary(folder), encoding="utf-8")
        print(f"The night's table: {folder / 'summary.md'}")
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
