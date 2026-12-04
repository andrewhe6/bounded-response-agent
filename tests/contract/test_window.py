"""The window as a setting (Z5b) and event IDs past a million (Z5e), on the in-process sign-in app (D48)."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from bounded_agent import hub, terminal
from dashboard import log, tick
from product import autonomy
from product.integration_settings import load_watch_settings, WatchSettings
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for, RECORD

REPO = Path(__file__).resolve().parents[2]


def settings(tmp_path, line: str) -> WatchSettings:
    path = tmp_path / "integrations.toml"
    path.write_text(f"[contract]\nsystem = \"signin\"\n\n[watch]\n{line}\n", encoding="utf-8")
    return load_watch_settings(path)


def test_the_window_is_five_to_sixty_minutes_and_sixty_by_default(tmp_path):
    assert WatchSettings().window_minutes == 60 and settings(tmp_path, "scan_seconds = 2").window_minutes == 60
    assert settings(tmp_path, "window_minutes = 15").window_minutes == 15
    for bad in ("4", "61", "15.5", "true", "\"15\""):
        with pytest.raises(ValueError, match="window_minutes must be a whole number from 5 to 60"):
            settings(tmp_path, f"window_minutes = {bad}")


@pytest.fixture
def short(s):
    s.app.state.watch.settings = replace(s.app.state.watch.settings, window_minutes=15)
    return s


def test_an_automatic_analysis_compares_the_set_window_and_may_act_on_it(short):
    s = short
    tick(s.browser, s.app)
    s.system.contract.retained_events = 30  # its log holds less than an hour of it, and all of the last 15 minutes
    s.system.now -= timedelta(minutes=20)
    for _ in range(25):
        s.system.sign_in("alice", "alice-pass", "198.51.100.20")
    s.system.now += timedelta(minutes=20)
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    overview = analyze(s)
    made = overview["response"]["proposal"]
    assert round(autonomy.compared_minutes(made)) == 15 and made["observed_comparison"]["history"] == "whole_window"
    assert s.system.limits == {ATTACKER: 3}, overview["response"]["autonomy"]
    assert overview["watch"]["window_minutes"] == 15


def test_an_analysis_shorter_than_the_window_never_acts_by_itself(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    tick(s.browser, s.app)
    assert s.browser.post("/api/analysis/start", json={"minutes": 14, "mode": "contract"}).status_code == 202
    s.browser.portal.call(lambda: s.app.state.analysis_task)
    response = s.browser.get("/api/response").json()
    assert response["autonomy"]["reason"] == "the analysis compared less than the 60 minutes set as the window"
    assert response["operator_choice"] is None and s.system.limits == {}
    assert any("it waits for your approval" in line for line in log(s.browser, "wait"))  # DASH-12: a YOUR TURN line


def test_the_shorter_window_shows_in_status_and_on_the_hub(short, monkeypatch, capsys):
    row = hub.describe(RECORD, agent_for(short))
    assert row["window"] == 15
    from bounded_agent import systems
    monkeypatch.setattr(systems, "attached", lambda: [RECORD])
    terminal.status(connect=lambda record: agent_for(short))
    assert "compares 15 minutes" in capsys.readouterr().out


def test_flags_wait_for_an_unreachable_model_no_longer_than_the_window(short):
    watch = short.app.state.watch
    tick(short.browser, short.app)
    watch._flag("sgn-000009")
    watch.tries, watch.pending[0]["at"] = 1, (watch.clock() - timedelta(minutes=16)).isoformat()
    tick(short.browser, short.app)
    assert watch.pending == [] and "left the evidence window" in watch.gave_up["why"]


@pytest.mark.parametrize("proposal,minutes", [
    ({"window_start": "2026-11-24T10:00:00+00:00", "window_end": "2026-11-24T10:45:00+00:00"}, 45),
    ({"window_start": "2026-11-24T10:00:00+00:00"}, 0), ({}, 0), ({"window_start": 1, "window_end": 2}, 0)])
def test_how_much_a_proposal_compared(proposal, minutes):
    assert autonomy.compared_minutes(proposal) == minutes


# ----- event IDs (Z5e) -----

@pytest.mark.parametrize("name,prefix", [("portal", "prt"), ("warehouse", "evt"), ("signin", "sgn")])
def test_a_shipped_manifest_takes_the_contracts_event_ids(name, prefix):
    pattern = json.loads((REPO / "manifests" / name / "manifest.json").read_text(encoding="utf-8"))["event_id_pattern"]
    for good in ("000001", "999999", "1000000", "999999999999"):
        assert re.match(pattern, f"{prefix}-{good}")
    for bad in ("00001", "1000000000000", "00000a"):
        assert not re.match(pattern, f"{prefix}-{bad}")
