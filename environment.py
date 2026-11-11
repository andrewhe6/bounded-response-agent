"""Interactive, session-only IT simulation. Input is never sent to a shell."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from threading import RLock
from typing import Any

from reference_store import ReferenceStore
from scenario_store import load_scenario


START_TIME = datetime(2026, 1, 15, 14, 0, tzinfo=timezone.utc)
MAX_EVENTS = 100
COMMANDS = (
    "help", "whoami", "status", "report open", "report export",
    "report export-all", "process helper", "sync partner", "sync archive", "change record",
    "scenario normal", "scenario unusual", "scenario incomplete",
    "scenario benign_lookalike", "scenario denied_attempt",
    "scenario start normal", "scenario start unusual", "scenario start incomplete",
    "scenario start benign_lookalike", "scenario start denied_attempt",
    "scenario next", "reset",
)


class ITEnvironment:
    """One fictional workstation, service, and replay clock shared by browser and MCP."""

    def __init__(self, references: ReferenceStore | None = None) -> None:
        self._lock = RLock()
        self.references = references or ReferenceStore()
        self._run_counter = 0
        self.reset()

    def reset(self) -> dict[str, Any]:
        with self._lock:
            self._run_counter += 1
            self.run_id = f"run-{self._run_counter:04d}"
            self.clock = START_TIME
            self.next_event_id = 1
            self.dropped_events = 0
            self.events: list[dict[str, Any]] = []
            self._scenario_name: str | None = None
            self._scenario_steps: list[dict[str, Any]] = []
            self._scenario_index = 0
            self.output = ["Synthetic reporting workstation ready. Type help for commands."]
            self.state = {"account_enabled": True, "workstation_connected": True,
                          "reporting_app_available": True, "report_open": False,
                          "prepared_reports": 0, "last_transfer": None,
                          "blocked_destinations": []}
            return self.snapshot()

    def context(self) -> dict[str, Any]:
        with self._lock:
            reference = self.references.context()
            base = {"status": reference["status"], "synthetic": True,
                    "replay_time": self.clock.isoformat(), "run_id": self.run_id,
                    "other_destination": {"name": "archive.example.test", "address": "198.51.100.25",
                                          "classification": "not established"},
                    "state": deepcopy(self.state),
                    "limitations": ["This is synthetic replay data, not live telemetry.",
                                    "An unfamiliar process or destination alone does not establish malicious intent."]}
            if reference["status"] != "ok":
                base["limitations"].extend(reference["limitations"])
                return base
            base.update({key: value for key, value in reference.items()
                         if key not in {"status", "limitations"}})
            base["limitations"].extend(reference["limitations"])
            return base

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            progress = None if self._scenario_name is None else {
                "name": self._scenario_name, "completed_steps": self._scenario_index,
                "total_steps": len(self._scenario_steps),
                "active": self._scenario_index < len(self._scenario_steps)}
            return {"replay_time": self.clock.isoformat(), "run_id": self.run_id,
                    "scenario_progress": progress, "state": deepcopy(self.state),
                    "event_count": len(self.events), "dropped_events": self.dropped_events,
                    "output": list(self.output[-30:]), "recent_events": deepcopy(self.events[-12:]),
                    "commands": list(COMMANDS)}

    def recent_events(self, minutes: int = 5, limit: int = 50) -> dict[str, Any]:
        if type(minutes) is not int or not 1 <= minutes <= 60 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("minutes must be 1-60 and limit must be 1-100")
        with self._lock:
            cutoff = self.clock - timedelta(minutes=minutes)
            matched = [event for event in self.events if datetime.fromisoformat(event["timestamp"]) >= cutoff]
            outside_window = len(self.events) - len(matched)
            limitations = []
            if self.dropped_events:
                limitations.append("Older events were omitted by the session retention limit.")
            if outside_window:
                limitations.append("Earlier retained events fall outside the requested replay window.")
            if not matched:
                limitations.append("No events were observed in the requested replay window.")
            if len(matched) > limit:
                limitations.append("Matching events were truncated by the requested limit.")
            return {"status": "ok", "synthetic": True, "replay_time": self.clock.isoformat(),
                    "run_id": self.run_id, "window_minutes": minutes,
                    "window_start": cutoff.isoformat(), "window_end": self.clock.isoformat(),
                    "outside_window_count": outside_window, "total_matching": len(matched),
                    "returned": len(matched[-limit:]), "events": deepcopy(matched[-limit:]),
                    "limitations": limitations}

    def apply_control(self, action: str, target: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """Change only the named synthetic control; the caller enforces authority."""
        with self._lock:
            before = deepcopy(self.state)
            if action == "continue_monitoring" and target == "":
                pass
            elif action == "block_one_destination" and target == "archive.example.test":
                if target in self.state["blocked_destinations"]:
                    raise ValueError("Destination is already blocked.")
                self.state["blocked_destinations"].append(target)
            elif action == "isolate_workstation" and target == "workstation-07":
                if not self.state["workstation_connected"]:
                    raise ValueError("Workstation is already isolated.")
                self.state["workstation_connected"] = False
                self.state["reporting_app_available"] = False
            else:
                raise ValueError("Action or target is outside synthetic controls.")
            return before, deepcopy(self.state)

    def rollback_control(self, before: dict[str, Any], after: dict[str, Any]) -> bool:
        """Restore this action's state only if nothing changed after execution."""
        with self._lock:
            if self.state != after:
                return False
            self.state = deepcopy(before)
            return True

    def run(self, command: str) -> dict[str, Any]:
        if not isinstance(command, str) or len(command) > 64 or command not in COMMANDS:
            raise ValueError("Choose a displayed synthetic command. Operating-system commands are not accepted.")
        with self._lock:
            if command == "reset":
                self.reset()
                return {"status": "ok", "command": command, "lines": ["Synthetic workstation reset."],
                        "environment": self.snapshot()}
            lines: list[str] = []
            if command.startswith("scenario start "):
                script = command.split(" ", 2)[2]
                steps = load_scenario(script)
                self.reset()
                self._scenario_name = script
                self._scenario_steps = steps
                lines = [f"Stepwise scenario ready: {len(steps)} steps. Run scenario next to advance."]
            elif command == "scenario next":
                if self._scenario_name is None or self._scenario_index >= len(self._scenario_steps):
                    raise ValueError("No stepwise scenario has a remaining step.")
                step = self._scenario_steps[self._scenario_index]
                lines = self._run_step(step)
                self._scenario_index += 1
                if self._scenario_index == len(self._scenario_steps):
                    lines.append("Scenario complete.")
            elif command.startswith("scenario "):
                # Each scripted run starts from the same state; the scenario label never enters MCP evidence.
                script = command.split(" ", 1)[1]
                steps = load_scenario(script)
                self.reset()
                for step in steps:
                    lines.extend(self._run_step(step))
            else:
                self._scenario_name = None
                self._scenario_steps = []
                self._scenario_index = 0
                lines = self._perform(command)
            self.output.extend([f"> {command}", *lines] if not command.startswith("scenario ") else lines)
            self.output = self.output[-30:]
            return {"status": "ok", "command": command, "lines": lines,
                    "environment": self.snapshot()}

    def _run_step(self, step: dict[str, Any]) -> list[str]:
        self.clock += timedelta(seconds=step["delay_seconds"])
        return [f"> {step['command']}", *self._perform(step["command"], omit_process=step["omit_process"])]

    def _event(self, command: str, event_type: str, detail: dict[str, Any], outcome: str = "observed") -> None:
        self.clock += timedelta(seconds=45)
        self.events.append({"event_id": f"it-{self.next_event_id:04d}", "run_id": self.run_id,
                            "timestamp": self.clock.isoformat(), "user_id": "alex",
                            "workstation_id": "workstation-07", "event_type": event_type,
                            "command": command, "detail": detail, "outcome": outcome})
        self.next_event_id += 1
        if len(self.events) > MAX_EVENTS:
            self.dropped_events += 1
        self.events = self.events[-MAX_EVENTS:]

    def _perform(self, command: str, *, omit_process: bool = False) -> list[str]:
        if command == "help":
            return ["Available: " + ", ".join(COMMANDS)]
        if command == "status":
            return [f"Reporting app: {'available' if self.state['reporting_app_available'] else 'unavailable'}; "
                    f"workstation: {'connected' if self.state['workstation_connected'] else 'isolated'}; "
                    f"blocked destinations: {', '.join(self.state['blocked_destinations']) or 'none'}; "
                    f"prepared reports: {self.state['prepared_reports']}; "
                    f"last transfer: {self.state['last_transfer'] or 'none'}."]
        if not self.state["workstation_connected"]:
            self._event(command, "control_denial", {"reason": "workstation isolated"}, "denied")
            return ["Workstation is isolated in the simulation."]
        if command == "whoami":
            self._event(command, "session", {"account": "alex", "result": "signed in"})
            return ["alex on workstation-07"]
        if command == "report open":
            self.state["report_open"] = True
            self._event(command, "report_access", {"report": "daily-customer-report", "operation": "open"})
            return ["Opened daily-customer-report."]
        if command in {"report export", "report export-all"}:
            if not self.state["report_open"]:
                self._event(command, "report_export", {"reason": "no report open"}, "denied")
                return ["No report is open. Run report open first."]
            count = 1 if command == "report export" else 24
            self.state["prepared_reports"] = count
            self._event(command, "report_export", {"report_count": count})
            return [f"Prepared {count} report{'s' if count != 1 else ''} for transfer."]
        if command == "process helper":
            self._event(command, "process_start", {"process": "report-helper", "approved_status": "unknown"})
            return ["report-helper started."]
        if command == "change record":
            self._event(command, "change_record", {
                "change_id": "CHG-204", "status": "approved", "purpose": "one-time reporting backlog transfer",
                "destination": "archive.example.test", "report_count": 24,
                "process": "report-helper", "scope": "workstation-07"})
            return ["CHG-204 records an approved one-time reporting backlog transfer."]
        if command in {"sync partner", "sync archive"}:
            if not self.state["prepared_reports"]:
                self._event(command, "network_connection", {"reason": "no prepared reports"}, "denied")
                return ["No prepared reports. Export a report first."]
            partner = command == "sync partner"
            destination = "reports.partner.test" if partner else "archive.example.test"
            if destination in self.state["blocked_destinations"]:
                self._event(command, "network_connection", {"destination": destination,
                    "reason": "destination blocked by synthetic control"}, "denied")
                return [f"Transfer to {destination} blocked in the simulation."]
            self.state["last_transfer"] = destination
            self.state["prepared_reports"] = 0
            self._event(command, "network_connection", {
                "destination": destination, "destination_ip": "192.0.2.10" if partner else "198.51.100.25",
                "connection": "completed", "process": None if omit_process else "report-client" if partner else "report-helper"})
            return [f"Transfer to {destination} completed in the simulation."]
        raise AssertionError("Unknown registered command")
