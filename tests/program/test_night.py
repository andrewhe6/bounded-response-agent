"""A night, recorded (FINAL-09): `dev/night.py`'s hourly table from a night's samples, its limits, and its stop. The
night itself runs only when the script names `tests/support/night_session.py`; the suite never runs one."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
# dev/night.py by its file: putting dev/ on sys.path would shadow tests/support's modules of the same name.
_spec = importlib.util.spec_from_file_location("dev_night", REPO / "dev" / "night.py")
night = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = night
_spec.loader.exec_module(night)


def sample(hours: float, *, rss: float, store: int, ticks: int, health: dict | None = None, **more) -> dict:
    return {"hours": hours, "rss_mb": rss, "cpu_seconds": 1.0, "threads": 9, "handles": 400,
            "store_bytes": store, "wal_bytes": 4096, "journal_bytes": 2048, "range_events": 100, "launches": int(hours),
            "incidents": 1, "incidents_open": 1, "waiting": 0, "expired": 1,
            "meter": {"ticks": ticks, "longest_gap_seconds": 1.1, "late_ticks": 0, "investigations": [1, 1],
                      "longest_stage_seconds": 0.6},
            "health": health if health is not None else {"budget": {"calls": 3}, "problems": []}, **more}


def write(folder: Path, lines: list[dict]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "samples.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return folder


def test_the_table_has_one_row_an_hour_and_the_last(tmp_path):
    lines = [sample(hours / 6, rss=100 + hours, store=1024 * (10 + hours), ticks=hours * 600) for hours in range(0, 14)]
    table = night.summary(write(tmp_path / "n", lines))
    rows = [row for row in table.splitlines() if row.startswith("| ") and not row.startswith(("| Hours", "| ---"))]
    assert [row.split(" | ")[0] for row in rows] == ["| 0.00", "| 1.00", "| 2.00", "| 2.17"]
    assert "14 samples over 2.17 hours." in table
    assert "Memory 100 to 113 MB; store 10 to 23 KB" in table
    assert "Health problems seen: none; health reads that failed: 0." in table
    assert "battery" not in table


def test_the_table_names_health_problems_failed_reads_and_the_battery(tmp_path):
    lines = [sample(0.0, rss=100, store=1024, ticks=0, on_battery=False, battery_percent=90),
             sample(0.5, rss=101, store=2048, ticks=10, health={"error": "URLError: refused"}, on_battery=True,
                    battery_percent=80),
             sample(1.0, rss=102, store=3072, ticks=20, health={"problems": [{"kind": "watch_stalled"}]},
                    on_battery=True, battery_percent=70)]
    table = night.summary(write(tmp_path / "n", lines))
    assert "Health problems seen: watch_stalled; health reads that failed: 1." in table
    assert "On the battery in 2 of 3 samples; charge 90 to 70 %." in table
    assert night.summary(write(tmp_path / "empty", [])) == "No samples.\n"


@pytest.mark.parametrize("argv", [["--hours", "13"], ["--hours", "0"], ["--launch", "30"], ["--sample", "10"]])
def test_a_night_past_its_limits_is_refused(argv, monkeypatch, tmp_path):
    monkeypatch.setattr(night, "NIGHTS", tmp_path)
    with pytest.raises(SystemExit) as stopped:
        night.main(argv)
    assert stopped.value.code == 2
    assert list(tmp_path.iterdir()) == []


def test_stop_asks_the_latest_night_to_end(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(night, "NIGHTS", tmp_path)
    assert night.main(["stop"]) == 1
    write(tmp_path / "20261207T010000Z", [])
    write(tmp_path / "20261207T020000Z", [])
    assert night.main(["stop"]) == 0
    assert (tmp_path / "20261207T020000Z" / "stop").exists()
    assert not (tmp_path / "20261207T010000Z" / "stop").exists()
    assert "Asked the night" in capsys.readouterr().out
