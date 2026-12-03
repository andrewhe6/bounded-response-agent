"""Stage times (SPEED-1): each incident's spans, bounded, summed and said in words; and a whole analysis on the
in-process sign-in app records every stage it reaches, which the overview, `status`, `follow` and the decision
history show."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from bounded_agent import terminal
from bounded_agent.ask import Asker
from dashboard import tick
from product import timing
from product.agent_store import AgentStore
from product.incidents import IncidentLog
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for

T0 = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def test_a_span_is_checked_and_bounded():
    assert timing.span("investigation", at(0), at(9.5), "completed") == {
        "stage": "investigation", "began": at(0).isoformat(), "ended": at(9.5).isoformat(), "seconds": 9.5,
        "note": "completed"}
    assert timing.span("request", at(3))["seconds"] == 0.0  # a point
    assert timing.span("gate", at(5), at(4))["seconds"] == 0.0  # an end before its start is cut to zero
    assert timing.span("unknown", at(0), at(1)) is None and timing.span("gate", "not a time") is None
    assert len(timing.span("correction", at(0), note="x" * 500)["note"]) == timing.MAX_NOTE
    spans = [timing.span("flagged", at(0), at(1))]
    for number in range(timing.MAX_SPANS + 10):
        timing.add(spans, timing.span("investigation_round", at(number), at(number + 1)))
    timing.add(spans, timing.span("verified", at(100), at(101)))
    assert len(spans) == timing.MAX_SPANS
    assert spans[0]["stage"] == "flagged" and spans[-1]["stage"] == "verified"  # the parts gave way first


def test_the_spans_add_up_to_each_stage_and_the_totals():
    spans = [timing.span(*item) for item in (
        ("flagged", at(-2), at(0)), ("settled", at(0), at(6)), ("investigation", at(6), at(16)),
        ("investigation_round", at(6), at(10)), ("investigation_round", at(11), at(15)),
        ("investigation_tool", at(10), at(11), "get_events"), ("response", at(16), at(24)),
        ("correction", at(20), None, "response: an open question failed its check"), ("gate", at(24), at(24.01)),
        ("automatic", at(24.01), at(24.1)), ("applied", at(24.1), at(24.4)), ("verified", at(24.4), at(25)))]
    found = timing.summary(spans)
    assert found["stages"]["investigation_round"] == 8 and found["stages"]["settled"] == 6
    assert found["to_decision"] == 24.1 and found["to_verified"] == 25
    assert timing.summary([]) == {}
    said = timing.lines(spans)
    assert said[0] == "first flagged event to its flag: 2.0 s"
    assert "Investigation agent: 10 s (2 rounds, 1 tool)" in said
    assert "a reply refused, and corrected: 1" in said
    assert said[-2:] == ["flag to a decision: 24 s", "flag to a verified control: 25 s"]
    assert [timing.words(value) for value in (0.42, 12.4, 125, -1, "x")] == ["0.4 s", "12 s", "2 min 05 s", "", ""]
    assert timing.distribution([3, 1, 2, 10]) == {"median": 2.5, "slowest": 10.0, "count": 4}


def test_an_incident_keeps_its_spans_even_once_closed(tmp_path):
    store = AgentStore(tmp_path / "agent.sqlite3")
    log = IncidentLog(store)
    assert log.time("gate", at(0), at(1)) is None  # nothing is open
    incident = log.open(kind="activity", title="Flagged")
    log.time("flagged", at(0), at(1))
    assert log.timed("flagged") and not log.timed("settled")
    log.close("monitoring", "nothing needed a response")
    assert log.time("response", at(1), at(3), incident_id=incident["incident_id"]) is not None
    assert log.time("response", at(1), at(3), incident_id="INC-UNKNOWN") is None
    again = IncidentLog(store).get(incident["incident_id"])  # from the store
    assert [item["stage"] for item in again["timing"]] == ["flagged", "response"]
    assert again["timing_summary"]["stages"] == {"flagged": 1.0, "response": 2.0}
    assert log.latest_timing()["lines"] == ["first flagged event to its flag: 1.0 s", "Response agent: 2.0 s"]


def test_an_automatic_analysis_records_each_stage_and_every_place_shows_its_times(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    incident = s.browser.get("/api/incidents").json()["incidents"][0]
    stages = [item["stage"] for item in incident["timing"]]
    for stage in ("flagged", "settled", "investigation", "investigation_round", "response", "response_round",
                  "gate", "automatic", "applied", "verified"):
        assert stage in stages, (stage, stages)
    assert stages.index("investigation") < stages.index("gate") < stages.index("verified")
    summary = incident["timing_summary"]
    assert {"to_decision", "to_verified"} <= set(summary) and summary["to_decision"] <= summary["to_verified"]
    view = s.browser.get("/api/overview").json()["timing"]
    assert view["incident_id"] == incident["incident_id"]
    assert any(line.startswith("flag to a verified control: ") for line in view["lines"])
    # The decision history keeps them, for trends (USE-6)
    record = s.app.state.store.decisions()[0]
    assert record["timing"]["to_verified"] == summary["to_verified"]
    # `status` says them in one line
    line = terminal.timing_line({"incident_id": incident["incident_id"], "lines": view["lines"]})
    assert line.startswith(f"{incident['incident_id']}: flag to a decision: ") and "flag to a verified control" in line


def test_follow_says_an_incidents_times_once_it_reaches_a_decision(s):
    tick(s.browser, s.app)
    agent, said = agent_for(s), []

    def meanwhile(_seconds):  # between two polls, an attack is flagged, analyzed and limited automatically
        s.system.failures(ATTACKER, 6)
        analyze(s)
    assert terminal.follow("signin", Asker(interactive=False), said.append, agent=agent, ask=False, polls=2,
                           sleep=meanwhile) == 0
    times = [line for line in said if line.startswith("times: ")]
    assert len(times) == 1 and "flag to a verified control" in times[0], said
    said.clear()  # a new session doesn't repeat an incident's times it finds already there
    assert terminal.follow("signin", Asker(interactive=False), said.append, agent=agent, ask=False, polls=1,
                           sleep=lambda _: None) == 0
    assert not any(line.startswith("times: ") for line in said)
