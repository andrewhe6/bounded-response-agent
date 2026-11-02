"""Operator-side scenario scripts; never registered as MCP evidence tools."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


SCENARIO_DIR = Path(__file__).with_name("scenarios")
SCENARIOS = ("normal", "unusual", "incomplete", "benign_lookalike", "denied_attempt")
SCRIPT_COMMANDS = {"whoami", "report open", "report export", "report export-all",
                   "process helper", "sync partner", "sync archive", "change record"}
MAX_STEP_DELAY = 600
MAX_TOTAL_DELAY = 1800


def load_scenario(name: str, directory: Path = SCENARIO_DIR) -> list[dict[str, Any]]:
    if name not in SCENARIOS:
        raise ValueError("Unknown synthetic scenario.")
    try:
        with (Path(directory) / f"{name}.json").open("rb") as source:
            raw = source.read(4097)
        if len(raw) > 4096:
            raise ValueError("Scenario script exceeds size limit.")
        data = json.loads(raw.decode("utf-8"))
        if type(data) is not dict or set(data) != {"schema_version", "steps"}:
            raise ValueError("Invalid scenario schema.")
        steps = data["steps"]
        if (type(data["schema_version"]) is not int or data["schema_version"] != 2
                or type(steps) is not list or not 1 <= len(steps) <= 12):
            raise ValueError("Invalid scenario steps.")
        total_delay = 0
        for step in steps:
            if type(step) is not dict or set(step) != {"command", "delay_seconds", "omit_process"}:
                raise ValueError("Invalid scenario step fields.")
            command, delay, omit_process = step["command"], step["delay_seconds"], step["omit_process"]
            if (type(command) is not str or command not in SCRIPT_COMMANDS
                    or type(delay) is not int or not 0 <= delay <= MAX_STEP_DELAY
                    or type(omit_process) is not bool
                    or (omit_process and command not in {"sync partner", "sync archive"})):
                raise ValueError("Invalid scenario step value.")
            total_delay += delay
        if total_delay > MAX_TOTAL_DELAY:
            raise ValueError("Scenario total delay exceeds limit.")
        return steps
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        raise ValueError(f"Scenario script unavailable or invalid: {error}") from error
