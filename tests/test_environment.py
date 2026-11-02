"""Synthetic command behavior and evidence limits."""

from __future__ import annotations

import pytest

from environment import ITEnvironment


def test_normal_run_updates_state_and_generates_observable_events() -> None:
    environment = ITEnvironment()
    result = environment.run("scenario normal")
    assert result["status"] == "ok"
    assert "> report export" in result["lines"]
    assert environment.snapshot()["state"]["last_transfer"] == "reports.partner.test"
    assert [event["event_type"] for event in environment.events] == [
        "session", "report_access", "report_export", "network_connection"]
    assert environment.events[-1]["detail"]["destination_ip"] == "192.0.2.10"


def test_unusual_and_incomplete_runs_leave_decision_open() -> None:
    environment = ITEnvironment()
    environment.run("scenario unusual")
    assert environment.events[2]["detail"]["report_count"] == 24
    assert environment.events[-1]["detail"]["destination"] == "archive.example.test"
    assert "recommendation" not in str(environment.context())
    assert "scenario unusual" not in str(environment.events)

    environment.run("scenario incomplete")
    assert len(environment.events) == 4
    assert environment.events[-1]["detail"]["process"] is None
    assert environment.context()["other_destination"]["classification"] == "not established"
    window = environment.recent_events(5, 50)
    assert window["total_matching"] == 1
    assert window["outside_window_count"] == 3
    assert any("outside" in item for item in window["limitations"])


def test_preconditions_invalid_input_bounded_window_and_reset() -> None:
    environment = ITEnvironment()
    denied = environment.run("report export")
    assert "No report is open" in denied["lines"][0]
    assert environment.events[-1]["outcome"] == "denied"
    for invalid in ("whoami && exit", "sync arbitrary", "", "a" * 65):
        with pytest.raises(ValueError, match="synthetic command"):
            environment.run(invalid)
    assert environment.recent_events(5, 50)["returned"] == 1
    with pytest.raises(ValueError):
        environment.recent_events(0, 50)
    environment.run("scenario normal")
    assert environment.recent_events(1, 50)["returned"] == 2
    environment.run("reset")
    assert environment.snapshot()["event_count"] == 0


def test_retention_reports_omitted_events() -> None:
    environment = ITEnvironment()
    for _ in range(101):
        environment.run("whoami")
    assert environment.snapshot()["event_count"] == 100
    assert environment.snapshot()["dropped_events"] == 1
    assert environment.events[0]["event_id"] == "it-0002"
    assert "omitted" in environment.recent_events(60, 100)["limitations"][0]


def test_stepwise_playback_matches_full_scenario_and_keeps_labels_private() -> None:
    stepwise = ITEnvironment()
    first_run = stepwise.run_id
    stepwise.run("scenario start unusual")
    assert stepwise.run_id != first_run
    assert stepwise.snapshot()["scenario_progress"]["completed_steps"] == 0
    assert stepwise.recent_events()["returned"] == 0
    for expected in range(1, 6):
        stepwise.run("scenario next")
        assert stepwise.snapshot()["scenario_progress"]["completed_steps"] == expected
        assert stepwise.snapshot()["event_count"] == expected
    assert stepwise.snapshot()["scenario_progress"]["active"] is False
    with pytest.raises(ValueError, match="remaining step"):
        stepwise.run("scenario next")

    full = ITEnvironment()
    full.run("scenario unusual")
    def comparable(events):
        return [{key: value for key, value in event.items() if key != "run_id"} for event in events]
    assert comparable(stepwise.events) == comparable(full.events)
    evidence = str(stepwise.context()) + str(stepwise.recent_events())
    assert "scenario unusual" not in evidence
    assert "scenario_progress" not in evidence
    assert all(event["run_id"] == stepwise.run_id for event in stepwise.events)


def test_benign_lookalike_and_denied_attempt_have_distinct_evidence() -> None:
    environment = ITEnvironment()
    environment.run("scenario benign_lookalike")
    record = next(event for event in environment.events if event["event_type"] == "change_record")
    assert record["detail"]["status"] == "approved"
    assert record["detail"]["destination"] == environment.events[-1]["detail"]["destination"]
    assert environment.events[-1]["outcome"] == "observed"

    environment.run("scenario denied_attempt")
    connections = [event for event in environment.events if event["event_type"] == "network_connection"]
    assert connections[0]["outcome"] == "denied"
    assert connections[0]["detail"]["reason"] == "no prepared reports"
    assert connections[1]["outcome"] == "observed"
    assert connections[1]["detail"]["destination"] == "reports.partner.test"
    assert environment.state["last_transfer"] == "reports.partner.test"


def test_reset_and_manual_command_cancel_pending_steps() -> None:
    environment = ITEnvironment()
    with pytest.raises(ValueError, match="remaining step"):
        environment.run("scenario next")
    environment.run("scenario start normal")
    environment.run("scenario next")
    environment.run("status")
    assert environment.snapshot()["scenario_progress"] is None
    with pytest.raises(ValueError, match="remaining step"):
        environment.run("scenario next")
    prior_run = environment.run_id
    environment.run("reset")
    assert environment.run_id != prior_run
    assert environment.snapshot()["event_count"] == 0


@pytest.mark.parametrize("name", ["normal", "unusual", "incomplete", "benign_lookalike", "denied_attempt"])
def test_every_scenario_has_identical_full_and_stepwise_event_streams(name: str) -> None:
    full = ITEnvironment()
    full.run(f"scenario {name}")
    stepwise = ITEnvironment()
    stepwise.run(f"scenario start {name}")
    while stepwise.snapshot()["scenario_progress"]["active"]:
        stepwise.run("scenario next")
    assert full.events == stepwise.events
    assert full.state == stepwise.state
    assert full.clock == stepwise.clock
    assert [event["timestamp"] for event in full.events] == sorted(
        event["timestamp"] for event in full.events)


def test_event_window_limit_reports_truncation() -> None:
    environment = ITEnvironment()
    environment.run("scenario unusual")
    result = environment.recent_events(5, 2)
    assert result["total_matching"] == 5
    assert result["returned"] == 2
    assert result["events"][0]["event_id"] == "it-0004"
    assert any("truncated" in item for item in result["limitations"])


def test_invalid_scenario_does_not_reset_existing_evidence(monkeypatch) -> None:
    environment = ITEnvironment()
    environment.run("whoami")
    before = environment.snapshot()

    def invalid_script(_name: str):
        raise ValueError("Scenario script unavailable or invalid.")

    monkeypatch.setattr("environment.load_scenario", invalid_script)
    with pytest.raises(ValueError, match="Scenario script"):
        environment.run("scenario unusual")
    assert environment.snapshot() == before
