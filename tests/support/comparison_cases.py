"""The control states the comparison engine's tests go through."""

from __future__ import annotations
import itertools
import json
from pathlib import Path
from warehouse_reads import default_controls

REPO = Path(__file__).resolve().parents[2]
EVIDENCE = REPO / "tests" / "warehouse_evidence" / "evidence"


def recorded():
    for folder in sorted(path.parent for path in EVIDENCE.rglob("events.json")):
        events = json.loads((folder / "events.json").read_text(encoding="utf-8"))
        health = json.loads((folder / "health.json").read_text(encoding="utf-8"))
        rules = json.loads((folder / "rules.json").read_text(encoding="utf-8"))
        yield folder.relative_to(EVIDENCE).as_posix(), events, health, rules


def control_states(run):
    """Every control state worth checking: all open, each control alone, and the backup with the isolation."""
    yield default_controls(run)
    changes = [("flow", "restricted", True), ("destination", "blocked", True), ("account", "enabled", False),
               ("order_intake", "active", "backup-station-01"), ("workstation", "connected", False)]
    for size in (1, 2):
        for chosen in itertools.combinations(changes, size):
            controls = default_controls(run)
            for part, field, value in chosen:
                controls[part][field] = value
            yield controls


CASES = list(recorded())
