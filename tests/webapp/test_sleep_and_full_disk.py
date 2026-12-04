"""A computer that misbehaves (RUN-5), on the in-process sign-in app's dashboard with scripted agents: a full disk
under an analysis, and a computer that sleeps while the Response agent decides.
"""

from __future__ import annotations

import errno
from datetime import datetime, timedelta, timezone

from dashboard import log, tick
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from webapp import deps
from webapp import state as state_module


def flag(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    return analyze(s)


def test_a_full_disk_under_an_analysis_proposes_and_sends_nothing(s, monkeypatch):
    journal = deps.RuntimeJournal()  # the scripted fixture hands out one journal

    def full(kind, record):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(journal, "append", full)
    overview = flag(s)
    assert overview["response"]["proposal"] is None and s.system.limits == {}  # nothing offered, nothing sent
    stopped = s.app.state.dashboard.investigation_state
    assert stopped["status"] == "unavailable" and "could not complete or save its report" in stopped["message"]
    assert any("could not complete or save its report" in line for line in log(s.browser))


def test_a_computer_that_sleeps_while_the_response_agent_decides_gives_the_request_its_time_back(s, monkeypatch):
    dashboard = s.app.state.dashboard
    expires = datetime.now(timezone.utc) + timedelta(minutes=15)
    dashboard.response_state["proposal"] = {"proposal_id": "DEC-SLEPT", "incident_id": "INC-SLEPT",
                                            "expires_at": expires.isoformat()}
    clock = {"wall": datetime.now(timezone.utc), "mono": 1000.0}
    monkeypatch.setattr(state_module, "wall_now", lambda: clock["wall"])
    monkeypatch.setattr(state_module, "monotonic", lambda: clock["mono"])
    with dashboard.deciding_incident("INC-SLEPT", "a re-think"):
        clock["wall"] += timedelta(minutes=71)  # asleep: the wall clock moves, the monotonic one may not
    given = datetime.fromisoformat(dashboard.response_state["proposal"]["expires_at"])
    assert given == expires + timedelta(minutes=71)  # it doesn't expire the moment the computer wakes
