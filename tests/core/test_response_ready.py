"""The Response agent's input, ready early (SPEED-3c): while the Investigation agent runs, the server works out
Response's view of the same capture and its preflight (the reads, the comparison, the flow review, the precedents and
the Policy Gate's outcome for each option), so the Response agent's request goes as soon as the report is accepted.
Only the same capture and window are taken; otherwise Response reads it itself, as before."""

from __future__ import annotations

import json

from dashboard import tick
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture


def test_the_response_input_is_ready_when_the_report_is_accepted(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    trace = s.app.state.dashboard.response_state["trace"]
    stages = [entry["stage"] for entry in trace]
    assert "preflight_ready" in stages
    assert stages.count("tool_result") >= 5  # its reads, kept in the run's trace as they were made
    incident = s.browser.get("/api/incidents").json()["incidents"][0]
    assert "response_ready" in incident["timing_summary"]["stages"]
    proposal = s.browser.get("/api/response").json()["proposal"]
    assert proposal["action"] == "rate_limit_logins"


def test_the_gate_outcome_for_each_option_reaches_the_response_agent(s, monkeypatch):
    from fakes import FakeModel
    import signin_dashboard
    made = []

    class Recording(FakeModel):
        def __init__(self, *responses):
            super().__init__(*responses)
            made.append(self)
    monkeypatch.setattr(signin_dashboard, "FakeModel", Recording)
    s.choice.update(action="disable_account", target="dana")
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    shown = [json.loads(request["input"]) for model in made for request in model.requests
             if isinstance(request["input"], str) and json.loads(request["input"]).get("task", "").startswith("Independently")]
    assert shown, "no Response request"
    outcomes = shown[0]["gate_outcomes"]
    assert outcomes["rate_limit_logins"]["outcome"] == "automatic"
    assert outcomes["disable_account"]["outcome"] == "approval"


def test_a_capture_that_changed_since_is_read_again(s, monkeypatch):
    dashboard = s.app.state.dashboard
    original = dashboard.prepare_response

    async def stale(evidence, minutes):
        ready = await original(evidence, minutes)
        if ready is not None:
            ready["bundle"]["digest"] = "not-this-capture"
            ready["evidence"] = type("Other", (), {"digest": lambda self: "x", "run_id": "other"})()
        return ready
    monkeypatch.setattr(dashboard, "prepare_response", stale)
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    stages = [entry["stage"] for entry in dashboard.response_state["trace"]]
    assert "preflight_ready" not in stages and s.browser.get("/api/response").json()["proposal"]["action"] == "rate_limit_logins"
