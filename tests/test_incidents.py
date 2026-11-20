"""Incidents: their timeline, stages, references and outcomes (M1d)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from product import incidents
from integrations.warehouse import watch as warehouse_watch
from product.agent_store import AgentStore
from product.incidents import IncidentLog
from test_dashboard_watch import analyzed, exact, tick, watched  # noqa: F401 - the dashboard on the lab
from test_warehouse_executor import lab  # noqa: F401 - the vendored lab in process

RUN, OTHER = "a" * 24, "b" * 24


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now


def test_an_incident_opens_on_its_first_step_and_records_each_stage_once():
    log = IncidentLog(AgentStore.in_memory(), Clock())
    assert log.record("note", "nothing is open, so nothing is recorded") is None and log.current is None
    log.record("flagged", "evt-000003 upload completed", stage="detected", run_id=RUN, open_as="activity",
               title="Flagged upload", refs={"events": ["evt-000003"]})
    log.record("flagged", "evt-000004 receipt", stage="detected", refs={"events": ["evt-000004", "evt-000003"]})
    log.record("assessed", "Investigation: needs review", stage="assessed", refs={"reports": ["RPT-1"], "bogus": ["x"]})
    incident = log.current
    assert incident["kind"] == "activity" and incident["title"] == "Flagged upload" and incident["run_id"] == RUN
    assert list(incident["stages"]) == ["detected", "assessed"]
    assert incident["stages"]["detected"] < incident["stages"]["assessed"]
    assert incident["refs"]["events"] == ["evt-000003", "evt-000004"] and incident["refs"]["reports"] == ["RPT-1"]
    assert "bogus" not in incident["refs"] and incident["summary"] == "Investigation: needs review"
    log.close("monitoring", "nothing needed a response")
    assert log.current is None
    stored = log.get(incident["incident_id"])
    assert stored["status"] == "closed" and stored["outcome"] == "monitoring" and stored["closed_at"]
    assert [entry["kind"] for entry in stored["timeline"]] == ["flagged", "flagged", "assessed", "closed"]


def test_a_new_run_closes_the_open_incident_first():
    log = IncidentLog(AgentStore.in_memory(), Clock())
    log.record("flagged", "first", run_id=RUN, open_as="activity")
    first = log.current["incident_id"]
    log.record("flagged", "second", run_id=OTHER, open_as="activity")
    assert log.current["incident_id"] != first and log.current["run_id"] == OTHER
    assert log.get(first)["outcome"] == "run_changed"
    assert [item["incident_id"] for item in log.list()][1] == first  # newest first


def test_the_open_incident_survives_a_restart():
    store, clock = AgentStore.in_memory(), Clock()
    log = IncidentLog(store, clock)
    log.record("flagged", "an upload", stage="detected", run_id=RUN, open_as="activity")
    again = IncidentLog(store, clock)
    assert again.current["incident_id"] == log.current["incident_id"]
    again.record("assessed", "Investigation report", stage="assessed")
    assert [entry["kind"] for entry in again.get(again.current["incident_id"])["timeline"]] == ["flagged", "assessed"]


def test_without_a_database_incidents_stay_in_memory(monkeypatch):
    monkeypatch.setattr(incidents, "MEMORY_INCIDENTS", 2)
    log = IncidentLog(AgentStore(None), Clock())
    for index in range(3):
        log.record("flagged", f"activity {index}", run_id=RUN, open_as="activity")
        log.close("contained", "stopped")
    assert [item["summary"] for item in log.list()] == ["stopped", "stopped"] and len(log.list()) == 2
    assert log.get(log.list()[0]["incident_id"])["timeline"][0]["text"] == "activity 2"
    assert log.get("INC-UNKNOWN") is None and log.get(7) is None


def test_bounded_text_and_references():
    log = IncidentLog(AgentStore.in_memory(), Clock())
    entry = log.record("flagged", "x" * 1000, run_id=RUN, open_as="activity",
                       refs={"events": [f"evt-{i:06d}" for i in range(100)]})
    assert len(entry["text"]) == incidents.MAX_TEXT and len(entry["refs"]["events"]) == incidents.MAX_REFS
    assert len(log.current["refs"]["events"]) == incidents.MAX_REFS


def timeline(app):
    current = app.state.incidents.current
    record = app.state.incidents.get(current["incident_id"]) if current else app.state.incidents.list(1)[0]
    if current is None:
        record = app.state.incidents.get(record["incident_id"])
    return record


def test_an_attack_its_containment_and_its_undo_make_one_incident(lab, watched):
    browser, app, _, _ = watched
    proposal = analyzed(browser, app)
    incident = timeline(app)
    assert incident["status"] == "open" and list(incident["stages"]) == ["detected", "assessed", "proposed"]
    assert incident["action"] == "restrict_network_flow" and proposal["proposal_id"] in incident["refs"]["proposals"]
    assert browser.post("/api/response/review", json={**exact(proposal), "choice": "approve",
                                                      "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    tick(browser, app)
    app.state.watch.quiet_since -= warehouse_watch.UNDO_QUIET
    tick(browser, app)
    undo = browser.get("/api/rollback").json()["proposal"]
    review = {key: undo[key] for key in ("rollback_id", "action", "target")}
    assert browser.post("/api/rollback/review", json={**review, "choice": "approve"}).status_code == 202
    browser.portal.call(lambda: app.state.rollback_task)
    incident = timeline(app)
    assert incident["status"] == "closed" and incident["outcome"] == "restored"
    assert list(incident["stages"]) == ["detected", "assessed", "proposed", "approved", "executing", "verified",
                                        "undo_proposed", "restored"]
    kinds = [entry["kind"] for entry in incident["timeline"]]
    assert kinds[-4:] == ["undo_proposed", "undo_approved", "restored", "closed"]
    assert undo["rollback_id"] in incident["refs"]["proposals"]
    assert any(ref.startswith("AUD-") for ref in incident["refs"]["audits"])


def test_a_rejected_containment_that_stands_down_closes_its_incident(lab, watched):
    browser, app, _, _ = watched
    proposal = analyzed(browser, app)
    for _ in range(3):  # the agent steps down, suggests once more, then stands down
        state = browser.post("/api/response/review", json={**exact(proposal), "choice": "reject"}).json()
        proposal = state["proposal"]
        if proposal is None or state["status"] != "completed":
            break
    incident = timeline(app)
    assert incident["status"] == "closed" and incident["outcome"] == "stood_down"
    assert [entry["kind"] for entry in incident["timeline"]].count("rejected") >= 2


def test_continued_monitoring_closes_the_incident(lab, watched):
    browser, app, _, choices = watched
    choices.append("continue_monitoring")
    analyzed(browser, app)
    incident = timeline(app)
    assert incident["status"] == "closed" and incident["outcome"] == "monitoring"
    assert list(incident["stages"]) == ["detected", "assessed", "proposed"]


def test_an_echo_of_the_agents_own_control_joins_the_open_incident(lab, watched):
    browser, app, _, _ = watched
    proposal = analyzed(browser, app)
    browser.post("/api/response/review", json={**exact(proposal), "choice": "approve", "execute": True})
    browser.portal.call(lambda: app.state.executor_task)
    tick(browser, app)  # past the Executor's own probes
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "helper"})
    tick(browser, app)  # flagged
    tick(browser, app)  # settled: the agent's verified restriction stopped it
    incident = timeline(app)
    assert incident["status"] == "open" and "verified" in incident["stages"]
    assert [entry["kind"] for entry in incident["timeline"]][-1] == "echo"
