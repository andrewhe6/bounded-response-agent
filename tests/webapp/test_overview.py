"""The operator console's read APIs: overview, incidents and evidence (M1g)."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

import server
from dashboard import analyzed, exact, tick
from dashboard import watched  # noqa: F401 - a fixture
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture
from warehouse_lab import lab  # noqa: F401 - a fixture

ROUTES = ("/api/overview", "/api/incidents", "/api/incidents/INC-1", "/api/evidence")


@pytest.mark.parametrize("route", ROUTES)
def test_every_read_needs_the_token_and_the_loopback_host(route):
    app = server.create_app(watch_loop=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        assert browser.get(route).status_code == 403
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        assert browser.get(route, headers={"Origin": "https://foreign.example"}).status_code == 403
    other = server.create_app(watch_loop=False)  # a TestClient runs an app once
    with TestClient(other, base_url="http://evil.example:8000") as browser:
        assert browser.get(route, headers={"X-Dashboard-Token": other.state.dashboard_token}).status_code == 403


def test_the_overview_is_one_snapshot_with_new_log_lines_only(lab, watched):
    browser, app, _, _ = watched
    first = browser.get("/api/overview").json()
    assert set(first) == {"server_time", "paused", "stage", "connector", "system", "activity", "watch", "budgets", "incident", "analysis",
                          "response", "execution", "restore", "inbox", "autonomy", "detection", "operations", "map", "flowmap", "history", "store", "timing", "steps", "served_system",
                          "permanent_actions", "readiness", "expected", "notify",
                          "log", "log_next"}
    assert first["store"]["available"] is True and first["watch"]["interval_seconds"] == 2
    assert first["connector"]["id"] == "warehouse" and first["connector"]["compatible"] is True
    assert set(first["budgets"]) == {"analysis", "day"}  # the per-analysis cap and the system's day (FINAL-02)
    tick(browser, app)
    seen = first["log_next"]
    after = browser.get(f"/api/overview?log_after={seen}").json()
    assert after["log"] and all(entry["seq"] > seen for entry in after["log"])
    assert after["system"]["last_scan"]["healthy"] is True and after["incident"]["stages"].keys() == {"detected"}
    assert browser.get(f"/api/overview?log_after={after['log_next']}").json()["log"] == []
    for bad in ("-1", "x", "1.5"):
        assert browser.get(f"/api/overview?log_after={bad}").status_code == 400


def test_currency_is_checked_once_per_scan_and_approval_still_rechecks(lab, watched):
    browser, app, _, _ = watched
    proposal = analyzed(browser, app)
    dashboard = app.state.dashboard
    real, checks = dashboard.proposal_is_current, []

    async def counted():
        checks.append(1)
        return await real()
    dashboard.proposal_is_current = counted
    for _ in range(5):
        state = browser.get("/api/overview").json()["response"]
        assert state["current"] is True and state["proposal"]["proposal_id"] == proposal["proposal_id"]
    assert len(checks) == 1  # five polls, one lab read
    # The lab changes. Until the next scan the overview still reports its cached answer, but an
    # approval rechecks against a fresh read: no grant, and the request is read again for a new approval (DASH-11).
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "orders"})
    assert browser.get("/api/overview").json()["response"]["current"] is True
    response = browser.post("/api/response/review", json={**exact(proposal), "choice": "approve"})
    assert response.status_code == 202 and response.json()["renewing"] is True and len(checks) == 2
    assert app.state.grants._grants == {}  # no grant was issued


def test_a_new_scan_shows_a_proposal_the_lab_changed_under_as_stale(lab, watched):
    browser, app, _, _ = watched
    analyzed(browser, app)
    assert browser.get("/api/overview").json()["response"]["current"] is True
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "orders"})
    tick(browser, app)  # a new scan: the overview checks again
    state = browser.get("/api/overview").json()["response"]
    assert state["status"] == "stale_evidence" and state["proposal"] is None
    assert state["stale_reason"] == "evidence_changed" and state["stale_awaiting"] is True


def test_incidents_are_listed_and_read_with_their_timeline(lab, watched):
    browser, app, _, _ = watched
    proposal = analyzed(browser, app)
    listing = browser.get("/api/incidents").json()
    assert len(listing["incidents"]) == 1 and listing["open"] == listing["incidents"][0]["incident_id"]
    detail = browser.get(f"/api/incidents/{listing['open']}").json()
    assert list(detail["stages"]) == ["detected", "assessed", "proposed"]
    # Investigation called the activity routine, so bounded autonomy declined: the operator decides.
    assert [entry["kind"] for entry in detail["timeline"]][-3:] == ["assessed", "proposed", "autonomy_declined"]
    assert proposal["proposal_id"] in detail["refs"]["proposals"]
    assert browser.get("/api/incidents/INC-UNKNOWN").status_code == 404


def test_evidence_marks_the_flagged_and_the_cited_events(lab, watched):
    browser, app, _, _ = watched
    proposal = analyzed(browser, app)
    evidence = browser.get("/api/evidence").json()
    assert evidence["complete"] is True and evidence["proposal_id"] == proposal["proposal_id"]
    events = {event["event_id"]: event for event in evidence["events"]}
    assert len(events) == evidence["sequence"]
    flagged = [event for event in events.values() if event["flag"] == "alert"]
    # Three helper steps: each a process start (R1) and an upload outside the baseline (R2).
    assert len(flagged) == 6 and sorted(event["rule"] for event in flagged) == ["R1"] * 3 + ["R2"] * 3
    assert all(event["summary"] and event["event_id"] not in event["summary"] for event in flagged)  # its own column
    detail = browser.get("/api/incidents").json()["incidents"][0]
    assert detail["refs"]["rules"] == ["R1", "R2"]
    assert all("proposal" in events[eid]["cited_by"] for eid in proposal["event_ids"])
    orders = [event for event in events.values() if event["event_type"] == "order_update"]
    assert orders and all(event["flag"] is None for event in orders)
    report_cited = [event for event in events.values() if "report" in event["cited_by"]]
    assert report_cited and evidence["report_id"]


def test_the_overview_carries_business_traffic_flags_and_the_effect_of_approval(lab, watched):
    from lab_fixture import tick as ambient
    browser, app, _, _ = watched
    ROUTES_M4 = ("/api/audit", "/api/model-use")
    for route in ROUTES_M4:
        assert browser.get(route, headers={"X-Dashboard-Token": "wrong"}).status_code == 403
    tick(browser, app)  # the fixture's helper steps are flagged
    lab_view = browser.get("/api/overview").json()["system"]
    assert set(lab_view["components"]) >= {"workstation-07", "order-service", "gateway", "archive.example.test"}
    assert lab_view["traffic"]["enabled"] is True and lab_view["business_per_minute"] is None  # one sample so far
    assert {(row["host"], row["rule"]) for row in lab_view["flagged"]} >= {("workstation-07", "R1"),
                                                                           ("workstation-07", "R2")}
    app.state.watch.rate_samples[0] = (app.state.watch.rate_samples[0][0].replace(year=2000), 0)
    ambient(lab.labs, 5)  # ten more accepted orders before the next scan
    tick(browser, app)  # settled: the analysis runs and proposes the restriction
    overview = browser.get("/api/overview").json()
    assert overview["system"]["business_per_minute"] is not None and overview["system"]["flagged"] == []
    effect = overview["response"]["effect"]
    assert effect["action"] == "restrict_network_flow" and effect["controls_after"]["flow"]["restricted"] is True
    assert [item["open_after"] for item in effect["flows"]] == [False]


def test_evidence_says_which_events_the_agent_wrote_itself(lab, watched):
    browser, app, _, _ = watched
    proposal = analyzed(browser, app)
    assert browser.post("/api/response/review", json={**exact(proposal), "choice": "approve",
                                                      "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    tick(browser, app)  # the probes and the control are skipped, and remembered as such
    rows = browser.get("/api/evidence").json()["events"]
    own = [row for row in rows if row["agent_run"]]
    assert own and all(row["rule"] is None for row in own)
    assert any(row["event_type"] == "control_changed" for row in own)
    assert any(row["rule"] == "R2" for row in rows if not row["agent_run"])  # the attack itself stays flagged


# ----- Q25: the loop, shown (D41) -----


def test_the_overview_says_where_the_agent_is_in_its_loop(s):
    dashboard = s.app.state.dashboard

    def stage():
        assert s.browser.get("/api/overview").json()["stage"] == dashboard.loop_stage()
        return dashboard.loop_stage()
    tick(s.browser, s.app)
    assert stage() == "watching"
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    assert stage() == "waiting"  # a request waits for a person
    states = {"investigating": (dashboard.investigation_state, "running"),
              "acting": (dashboard.executor_state, "running")}
    for name, (state, value) in states.items():
        before = state["status"]
        state["status"] = value
        assert stage() == name
        state["status"] = before
    dashboard.investigation_state["status"], dashboard.response_state["status"] = "completed", "running"
    assert stage() == "responding"
    dashboard.response_state["status"] = "completed"
    dashboard.following = {"action": "rate_limit_logins"}
    assert stage() == "following_up"
    dashboard.following = None
    dashboard.mapping_running = lambda: True
    dashboard.response_state["operator_choice"] = "reject"
    assert stage() == "mapping"
    assert s.browser.post("/api/agent/pause", json={"paused": True}).status_code == 200
    assert stage() == "paused"


def test_every_timeline_entry_names_its_role_and_a_persons_its_source(s):
    from bounded_agent import terminal
    from bounded_agent.ask import Asker
    from product.incidents import ROLES
    from terminal_agent import agent_for

    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)  # an automatic limit: flagged, analyzed, proposed, judged, applied and verified
    incident = s.browser.get("/api/incidents").json()["incidents"][0]["incident_id"]
    timeline = s.browser.get(f"/api/incidents/{incident}").json()["timeline"]
    assert all(entry["role"] in ROLES for entry in timeline)
    roles = {entry["kind"]: entry["role"] for entry in timeline}
    assert roles["flagged"] == "detection" and roles["analysis_started"] == "investigation"
    assert roles["proposed"] == "response" and roles["verified"] == "executor"
    assert "gate" in roles.values()
    tick(s.browser, s.app)
    s.choice.update(action="disable_account", target="dana")
    s.system.failures("198.51.100.8", 6)  # another client: the repeat rule flags each one once per window
    analyze(s)
    made = s.browser.get("/api/response").json()["proposal"]
    assert terminal.reject(made["action_id"], Asker({}, interactive=False, assume_yes=True), lambda text: None,
                           found=[agent_for(s)]) == 0
    entries = [entry for item in s.browser.get("/api/incidents").json()["incidents"]
               for entry in s.browser.get(f"/api/incidents/{item['incident_id']}").json()["timeline"]
               if entry["kind"] == "rejected"]
    assert entries and entries[-1]["role"] == "person" and entries[-1]["source"] == "terminal"
