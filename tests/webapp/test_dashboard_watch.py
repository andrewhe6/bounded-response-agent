"""The automatic watch through the dashboard server, on the vendored lab, with fake models."""

import json
from dataclasses import replace

from starlette.testclient import TestClient

import server
from fakes import settings
from product import investigation
from product import watch as watch_core
from product.investigation import InvestigationRunner
from warehouse_reads import model_for
from webapp import deps
from warehouse_lab import lab  # noqa: F401 - a fixture
from integrations.warehouse.executor import WarehouseExecutor
from integrations.warehouse import deps as warehouse_deps
from dashboard import analyzed, exact, log, quiet, restore, tick
from dashboard import watched  # noqa: F401 - a fixture


def test_watch_endpoints_need_the_token_and_validate():
    app = server.create_app(watch_loop=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        assert browser.get("/api/watch").status_code == 403
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        view = browser.get("/api/watch").json()
        assert view["enabled"] is True and view["interval_seconds"] == 2 and view["model_calls"]["used"] == 0
        assert app.state.watch_task is None  # the loop is off in tests
        for body in ({"enabled": "yes"}, {"enabled": True, "x": 1}, {}):
            assert browser.post("/api/watch", json=body).status_code == 400
        off = browser.post("/api/watch", json={"enabled": False}).json()
        assert off["enabled"] is False and off["status"] == "off"
        assert browser.post("/api/watch", json={"enabled": True}).json()["enabled"] is True


def test_flagged_activity_runs_one_capped_analysis_and_waits_for_approval(lab, watched):
    browser, app, caps, _ = watched
    tick(browser, app)  # the fixture's three helper steps are new: flagged, then settling
    assert app.state.watch.status == "settling" and len(log(browser, "alert")) == 6
    # The evidence panel's facts (P2.5a) come from the same model-free scan.
    scan = browser.get("/api/watch").json()["last_scan"]
    assert scan["complete"] is True and scan["healthy"] is True and scan["sequence"] > 0
    assert scan["controls"]["flow"] == {"id": "workstation-07/warehouse-helper>archive.example.test",
                                        "restricted": False} and "run_id" not in scan["controls"]
    tick(browser, app)  # quiet: the automatic analysis starts and finishes
    assert caps == [("investigation", 2, 60), ("response", 2, None)]  # one attempt each, 2 rounds at most
    response = browser.get("/api/response").json()
    assert response["status"] == "completed" and response["proposal"]["action"] == "restrict_network_flow"
    tick(browser, app)
    assert "awaiting your approval" in log(browser, "alert")[-1]
    view = browser.get("/api/watch").json()
    assert view["model_calls"]["used"] == 2  # one model call each for Investigation and Response
    # Nothing was approved or executed: that stays the operator's.
    assert lab.transport.sent == [] and browser.get("/api/executor").json()["status"] == "idle"
    tick(browser, app)
    assert len(caps) == 2  # no new activity, no new analysis


def test_routine_activity_that_never_stops_still_lets_flagged_activity_settle(lab, watched):
    """Found live (Q7): a system's health checks or traffic write events every few seconds. Flagged
    activity has settled once no new flag came for `[watch] settle_seconds` (SPEED-2), quiet or not."""
    from datetime import datetime, timedelta, timezone

    browser, app, caps, _ = watched
    watch, start = app.state.watch, datetime.now(timezone.utc)
    now = [start]
    watch.clock = lambda: now[0]
    tick(browser, app)  # the fixture's helper steps: flagged
    for seconds in (1, 2, 3):
        now[0] = start + timedelta(seconds=seconds)
        lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "orders"})  # routine: nothing flagged
        tick(browser, app)
        if seconds < watch.settings.settle_seconds:
            assert watch.status == "settling" and caps == [], seconds  # new events: still settling
    assert caps == [("investigation", 2, 60), ("response", 2, None)]  # then one analysis, as on a quiet system
    assert browser.get("/api/response").json()["proposal"]["action"] == "restrict_network_flow"


def test_after_an_approved_execution_the_probes_are_not_alerts(lab, watched):
    browser, app, caps, _ = watched
    tick(browser, app)
    tick(browser, app)
    proposal = browser.get("/api/response").json()["proposal"]
    exact = {k: proposal[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/executor").json()["status"] == "verified"
    alerts = len(log(browser, "alert"))
    tick(browser, app)  # the helper and reconcile probes ran in between
    assert len(log(browser, "alert")) == alerts and len(caps) == 2
    # Approved before the watch's next scan: the analysis's outcome was still logged as it ended.
    assert any("awaiting your approval · " in text and text.endswith(", 2 model calls")
               for text in log(browser, "alert"))
    assert not any("stopped" in text for text in log(browser, "agent"))
    assert any(text.startswith("executor: verified") for text in log(browser, "agent"))
    # FIX-15: the warehouse's executor names its own control and probe events, so only they are left out
    assert any("Bounded Response's own" in text and "control and probe event(s) are left out" in text
               for text in log(browser, "info"))
    # The operator's next attack is flagged, but Bounded Response's own verified restriction stopped it:
    # the process start and the denied upload need no model call.
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "helper"})
    tick(browser, app)
    assert len(log(browser, "alert")) == alerts + 2
    tick(browser, app)
    assert len(caps) == 2 and app.state.watch.pending == []
    assert "stopped by Bounded Response's own verified restrict_network_flow" in log(browser, "agent")[-1]
    # Undoing the restriction from the lab CLI is a control changed outside Bounded Response: analyzed.
    lab.orders.operator("/control", {"run_id": lab.run, "action": "allow_network_flow",
                                     "target": proposal["target"]})
    tick(browser, app)
    tick(browser, app)
    assert len(caps) == 4


def test_an_outcome_outlives_an_analysis_started_right_after_it(lab, watched):
    browser, app, caps, _ = watched
    tick(browser, app)
    tick(browser, app)
    lab.orders.operator("/operator/fault", {"run_id": lab.run, "operation": "arm_after_action"})
    proposal = browser.get("/api/response").json()["proposal"]
    exact = {k: proposal[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/executor").json()["status"] == "rolled_back"
    # The operator analyzes again before the watch's next scan; the analysis clears the Outcome panel ...
    assert browser.post("/api/analysis/start", json={"minutes": 60, "mode": "warehouse"}).status_code == 202
    browser.portal.call(lambda: app.state.analysis_task)
    assert browser.get("/api/executor").json()["result"] is None
    tick(browser, app)
    tick(browser, app)
    # ... but not the log, and the mission failure the Execution agent reported starts no analysis of its own.
    agent = log(browser, "agent")
    assert any(text.startswith("executor: rolled_back") for text in agent)
    assert any("as the Execution agent reported" in text for text in agent)
    assert len(caps) == 4 and "lab /health reports the mission unhealthy" not in log(browser, "alert")


def test_a_disabled_account_echo_needs_no_model_call(lab, watched):
    browser, app, caps, choices = watched
    choices.append("disable_account")
    tick(browser, app)
    tick(browser, app)
    proposal = browser.get("/api/response").json()["proposal"]
    assert proposal["action"] == "disable_account"
    exact = {k: proposal[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/executor").json()["status"] == "verified"
    tick(browser, app)  # past the Execution agent's own probe events
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "helper"})  # refused: account disabled
    tick(browser, app)
    tick(browser, app)
    assert len(caps) == 2 and "verified disable_account" in log(browser, "agent")[-1]
    # After an approved rollback the account is enabled again, so the next attempt is analyzed.
    proposed = browser.post("/api/rollback/request", json={k: browser.get("/api/rollback").json()["source"][k] for k in ("key", "action", "target")}).json()["proposal"]
    review = {k: proposed[k] for k in ("rollback_id", "action", "target")}
    assert browser.post("/api/rollback/review", json={**review, "choice": "approve"}).status_code == 202
    browser.portal.call(lambda: app.state.rollback_task)
    assert browser.get("/api/rollback").json()["status"] == "restored"
    tick(browser, app)
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "helper"})
    tick(browser, app)
    tick(browser, app)
    assert len(caps) == 4


def test_rollback_stays_requestable_after_a_later_automatic_analysis(lab, watched):
    browser, app, caps, _ = watched
    tick(browser, app)
    tick(browser, app)
    proposal = browser.get("/api/response").json()["proposal"]
    exact = {k: proposal[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    source = browser.get("/api/rollback").json()["source"]
    assert source["proposal_id"] == exact["proposal_id"] and source["origin"] == "agent"
    assert source["reverses"] == exact["action"] and source["action"] == "allow_network_flow"
    tick(browser, app)  # the scan that moves past the Execution agent's own probe events
    # The restriction doesn't cover the drop site: the helper's upload there is flagged, not an echo.
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "drop"})
    tick(browser, app)
    tick(browser, app)  # its automatic analysis clears the Execution agent's result ...
    assert len(caps) == 4 and browser.get("/api/executor").json()["result"] is None
    state = browser.get("/api/rollback").json()  # ... but not what a rollback would reverse
    assert state["available"] is True and state["source"] == source
    proposed = browser.post("/api/rollback/request", json={k: source[k] for k in ("key", "action", "target")})
    assert proposed.status_code == 200 and proposed.json()["status"] == "proposed"


def test_an_undo_waiting_when_a_new_control_runs_is_withdrawn_and_says_so(lab, watched):
    """Found in the demo's rehearsal: an undo offered, then new activity approved and applied; the undo was
    cleared without a word, and the incident still asked for an answer to it. Since FIX-16 an undo stays offered
    while a control on another target runs, and is withdrawn once that control needs it or hides it, as here."""
    browser, app, caps, choices = watched
    choices.extend(["restrict_network_flow", "disable_account"])
    tick(browser, app)
    tick(browser, app)
    proposal = browser.get("/api/response").json()["proposal"]
    exact = {k: proposal[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    tick(browser, app)  # past the Execution agent's own probe events
    source = browser.get("/api/rollback").json()["source"]
    undo = browser.post("/api/rollback/request", json={k: source[k] for k in ("key", "action", "target")}).json()
    assert undo["status"] == "proposed"
    undo = undo["proposal"]
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "drop"})  # not covered by the restriction
    tick(browser, app)
    tick(browser, app)
    second = browser.get("/api/response").json()["proposal"]
    assert second["action"] == "disable_account" and len(caps) == 4
    assert browser.get("/api/rollback").json()["status"] == "proposed"  # still waiting while nothing new runs
    exact = {k: second[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    state = browser.get("/api/rollback").json()
    assert state["status"] != "proposed" and state["proposal"] is None
    why = "disable_account -> svc-warehouse-helper ran, and needs it or hides it"  # FIX-16: checked once it ran
    assert any(f"the proposed {undo['action']} was withdrawn unanswered: {why}" in text for text in log(browser, "info"))
    incident = app.state.incidents.get(app.state.incidents.current["incident_id"])
    withdrawn = [entry for entry in incident["timeline"] if entry["kind"] == "undo_withdrawn"]
    assert len(withdrawn) == 1 and undo["rollback_id"] in withdrawn[0]["text"] and why in withdrawn[0]["text"]
    assert undo["rollback_id"] in withdrawn[0]["refs"]["proposals"]
    expired = [item for item in app.state.store.requests(("expired",), limit=20) if item["action_id"] == undo["rollback_id"]]
    assert len(expired) == 1 and expired[0]["reason"] == f"withdrawn unanswered: {why}"
    assert expired[0]["operation"] == undo["action"] and expired[0]["target"] == undo["target"]


def test_an_undos_probe_is_not_the_activity_going_on(lab, watched, monkeypatch):
    """Found in the demo's rehearsal: the warehouse's undo checks the helper's path open by running its upload
    once; the undo's follow-up read that upload as the activity continuing, and the restriction was applied again
    automatically, a minute after the person approved its undo."""
    browser, app, caps, choices = watched
    dashboard = app.state.dashboard
    tick(browser, app)
    tick(browser, app)
    proposal = browser.get("/api/response").json()["proposal"]
    exact = {k: proposal[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    tick(browser, app)  # past the Execution agent's own probe events
    dashboard.follow_ups.clear()  # the control's own follow-up isn't what this test is about
    source = browser.get("/api/rollback").json()["source"]
    undo = browser.post("/api/rollback/request", json={k: source[k] for k in ("key", "action", "target")}).json()
    review = {k: undo["proposal"][k] for k in ("rollback_id", "action", "target")}
    assert browser.post("/api/rollback/review", json={**review, "choice": "approve"}).status_code == 202
    browser.portal.call(lambda: app.state.rollback_task)
    assert browser.get("/api/rollback").json()["status"] == "restored"
    tick(browser, app)  # the scan after the undo leaves its probe out
    probe = [event["event_id"] for event in lab.transport.reader("/events?limit=100&after=0")["events"]
             if event["event_id"] in app.state.watch.skipped and event["detail"].get("process") == "warehouse-helper"]
    probe = probe[-2:]  # the undo's probe runs the helper's upload once (the restriction's probe came before)
    assert len(probe) == 2
    seen, usual = [], deps.run_live_investigation

    async def misread(client, run_id, minutes, progress):  # what the live model said of the probe
        follow = investigation.FOLLOW_UP.get()
        if follow is None:
            return await usual(client, run_id, minutes, progress)
        seen.append(follow)
        claim = {"finding": "continuing", "units": [follow["target"]], "evidence_ids": probe,
                 "summary": "A helper upload completed after the allow change, so the activity goes on."}
        model = model_for(follow_up=claim)
        return await InvestigationRunner(model, client, investigation.capped(replace(settings(), max_api_rounds=8)),
                                         progress).run(run_id=run_id, minutes=minutes)
    monkeypatch.setattr(deps, "run_live_investigation", misread)
    (entry,) = dashboard.follow_ups
    assert entry["kind"] == "undo"
    # The system's clock a little ahead of the instance's, as a container's can be: its probe's events then read
    # as later than the undo. Only their being Bounded Response's own leaves them out.
    events = lab.transport.reader("/events?limit=100&after=0")["events"]
    entry["applied_at"] = [event for event in events if event["event_type"] == "control_changed"][-1]["timestamp"]
    entry["due_at"] = app.state.watch.clock().isoformat()
    tick(browser, app)  # the follow-up starts, and runs to its end
    task = getattr(app.state, "analysis_task", None)
    if task is not None and not task.done():
        browser.portal.call(lambda: task)
    (context,) = seen
    assert set(probe) <= set(context["made_by_bounded_response"])  # the model is told they are its own
    assert any("the follow-up's finding 'continuing' was refused" in line for line in log(browser, "agent")), (
        dashboard.last_follow_up, log(browser, "agent")[-6:], app.state.investigation_state.get("status"),
        app.state.investigation_state.get("message"))
    assert dashboard.last_follow_up["kind"] == "undo" and dashboard.last_follow_up["finding"] == "contained"
    assert [name for name, *_ in caps].count("response") == 1  # nothing proposed again
    tick(browser, app)
    assert browser.get("/api/watch").json()["last_scan"]["controls"]["flow"]["restricted"] is False
    # Nor does the decision history say the activity came back, when the next analysis's capture holds the probe.
    # FIX-15: the helper's flow was answered (its follow-up found it contained) and only the undo's own probe came
    # after the control, so restricting it again has no support; the stager's upload is answered by blocking it.
    choices.append("block_one_destination")
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "stager"})
    tick(browser, app)
    tick(browser, app)
    assert [name for name, *_ in caps].count("response") == 2
    restriction = app.state.store.decision(proposal["proposal_id"])
    assert restriction["undo"]["status"] == "restored" and restriction["came_back"] is None
    (latest,) = app.state.store.decisions(limit=1)
    assert latest["decision_id"] != restriction["decision_id"]
    # Its capture holds the restriction's and the undo's own control events: neither is "a control changed outside".
    assert not any(flag["rule"] == "R5" for flag in latest["flags"]), latest["flags"]


def test_its_own_control_events_are_no_activity_to_the_next_analysis(lab, watched):
    """FIX-15: found in the demo's rehearsals, the proposal cards' "consistent with" techniques and the analyses' own
    inputs counted Bounded Response's own control events as R5 (T1685), a control changed outside it, and its probes
    as activity. The capture now carries the events the executor named as its own: the techniques and the comparison
    leave them out, and the model's listing names them."""
    browser, app, caps, choices = watched
    dashboard = app.state.dashboard
    tick(browser, app)
    tick(browser, app)
    proposal = browser.get("/api/response").json()["proposal"]
    assert browser.post("/api/response/review", json={**exact(proposal), "choice": "approve",
                                                      "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    tick(browser, app)  # past the Execution agent's own events: only they are left out
    events = lab.transport.reader("/events?limit=100&after=0")["events"]
    control = [event["event_id"] for event in events if event["event_type"] == "control_changed"][-1]
    assert control in app.state.watch.named_own
    choices.append("block_one_destination")
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "stager"})
    tick(browser, app)
    tick(browser, app)
    assert [name for name, *_ in caps].count("investigation") == 2
    evidence = dashboard.analysis_evidence
    assert control in evidence.carried["own"]
    report = browser.get("/api/investigation").json()["report"]
    assert "T1685" not in report["techniques_seen"]  # R5 matches the control's event, which is its own
    listing = browser.portal.call(evidence.call_tool, "get_it_recent_events",
                                  {"minutes": evidence.minutes, "limit": 100}).structured_content
    assert control in listing["made_by_bounded_response"]
    assert any("made_by_bounded_response" in line for line in listing["limitations"])
    assert set(listing["made_by_bounded_response"]) <= set(evidence.carried["own"])


def test_a_failed_capture_keeps_the_flags_and_retries(lab, watched, monkeypatch):
    browser, app, caps, _ = watched
    real = warehouse_deps.WarehouseEvidence
    captures = []

    class FailingCapture:
        async def capture(self, minutes, **options):
            captures.append(minutes)
            raise ValueError("Warehouse evidence changed while capturing; rerun Investigation.")
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", FailingCapture)
    watch = app.state.watch
    tick(browser, app)  # flagged
    tick(browser, app)  # settled: the capture fails, so nothing starts
    assert captures == [60] and caps == [] and watch.status == "blocked" and watch.pending
    assert sum("could not be captured" in text for text in log(browser, "warn")) == 1
    assert not any("changed while capturing" in text for text in log(browser))  # a fixed message only
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", real)
    tick(browser, app)  # within the pause: no new attempt
    assert caps == [] and watch.status == "blocked"
    watch.retry_at = watch.clock()  # the 30 seconds have passed
    tick(browser, app)
    assert caps == [("investigation", 2, 60), ("response", 2, None)] and watch.pending == []


def test_without_a_dashboard_the_watch_scans_but_waits_to_analyze(lab, watched):
    browser, app, caps, _ = watched
    watch = app.state.watch
    watch.last_seen = None
    browser.portal.call(watch.tick)  # the fixture's helper steps are flagged all the same (N8)
    assert watch.status == "settling" and len(watch.pending) == 6 and caps == []
    browser.portal.call(watch.tick)  # settled, but no dashboard is open and analyze_headless is off
    assert watch.status == "headless" and caps == [] and len(watch.pending) == 6
    assert watch.message.startswith("6 flagged event(s) wait for an analysis: open the dashboard")
    assert watch.view()["activity"]["text"] == "6 flagged event(s) wait for a dashboard before an analysis"
    assert sum("no dashboard is open" in text for text in log(browser, "info")) == 1
    browser.portal.call(watch.tick)
    assert sum("no dashboard is open" in text for text in log(browser, "info")) == 1  # said once
    watch.settings = replace(watch.settings, analyze_headless=True)
    watch.last_seen = None
    browser.portal.call(watch.tick)
    task = app.state.analysis_task
    browser.portal.call(lambda: task)
    assert [stage for stage, *_ in caps] == ["investigation", "response"] and watch.pending == []


def test_the_watch_resets_on_a_new_run(lab, watched):
    browser, app, caps, _ = watched
    watch = app.state.watch
    tick(browser, app)
    lab.run = lab.orders.reset()["run_id"]  # a new scenario from the lab CLI
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "orders"})
    tick(browser, app)
    assert any(text.startswith("watching lab run") for text in log(browser, "info"))
    assert watch.pending == [] and watch.status == "watching"


def reject(browser, proposal):
    reply = browser.post("/api/response/review", json={**exact(proposal), "choice": "reject"})
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_a_rejection_steps_down_then_suggests_again_then_stands_down(lab, watched):
    browser, app, caps, choices = watched
    choices.append("block_one_destination")
    first = analyzed(browser, app)
    assert first["action"] == "block_one_destination" and first["less_disruptive_eligible"] == ["restrict_network_flow"]
    # Rejected: the next less disruptive response that would still stop the activity, with no model call.
    state = reject(browser, first)
    second = state["proposal"]
    assert state["status"] == "completed" and state["operator_choice"] is None
    assert second["action"] == "restrict_network_flow" and second["after_rejection"] == "less_disruptive"
    assert second["selected_by"] == "application" and second["rejected_actions"] == ["block_one_destination"]
    assert second["replaces_proposal_id"] == first["proposal_id"] and second["approval_required"] is True
    assert second["expires_at"] == first["expires_at"] and second["evidence_digest"] == first["evidence_digest"]
    assert second["observed_comparison"] == first["observed_comparison"] and "block_one_destination" in second["reason"]
    assert "less disruptive restrict_network_flow" in log(browser, "agent")[-1]
    # Nothing below it would stop the activity: the same proposal once more.
    state = reject(browser, second)
    third = state["proposal"]
    assert third["action"] == "restrict_network_flow" and third["after_rejection"] == "resuggested"
    assert third["proposal_id"] != second["proposal_id"] and third["reason"] == second["reason"]
    assert third["rejected_actions"] == ["block_one_destination", "restrict_network_flow"]
    assert "once more" in third["agent_note"] and "once more" in log(browser, "agent")[-1]
    assert browser.get("/api/watch").json()["activity"]["text"] == (
        "Your turn: approve or reject the proposal to restrict the helper's archive flow")
    # Rejected again: Bounded Response stops proposing, and nothing ran.
    state = reject(browser, third)
    assert state["status"] == "reviewed" and state["operator_choice"] == "reject"
    assert "stops proposing" in state["message"] and "stops proposing" in log(browser, "agent")[-1]
    assert lab.transport.sent == [] and len(caps) == 2  # no control, and no model call beyond the analysis
    events = [entry["event_type"] for entry in lab.journal.tail("audit", 15)]
    assert events.count("warehouse_response_rejected") == 3 and events.count("warehouse_followup_proposed") == 2
    for _ in range(3):
        tick(browser, app)
    assert len(caps) == 2  # monitoring continues; no new activity, no new analysis


def test_a_follow_up_proposal_is_approved_and_executed_like_any_other(lab, watched):
    browser, app, caps, choices = watched
    choices.append("block_one_destination")
    answer = reject(browser, analyzed(browser, app))["proposal"]
    assert answer["after_rejection"] == "less_disruptive"
    again = reject(browser, answer)["proposal"]
    approved = browser.post("/api/response/review", json={**exact(again), "choice": "approve", "execute": True})
    assert approved.status_code == 200, approved.text
    browser.portal.call(lambda: app.state.executor_task)
    result = browser.get("/api/executor").json()
    assert result["status"] == "verified" and result["result"]["action"] == "restrict_network_flow"
    assert any(text == "operator approved restrict_network_flow; the Execution agent started" for text in log(browser, "agent"))


def test_the_operators_own_choice_is_not_suggested_back(lab, watched):
    browser, app, caps, _ = watched
    proposal = analyzed(browser, app)  # the model proposes the least disruptive: restrict_network_flow
    candidate = next(item for item in proposal["observed_comparison"]["candidates"]
                     if item["action"] == "disable_account")
    chosen = browser.post("/api/response/choose", json={"proposal_id": proposal["proposal_id"],
                          "action": "disable_account", "target": candidate["target"]}).json()["proposal"]
    assert chosen["selected_by"] == "operator" and "after_rejection" not in chosen
    # Rejecting the operator's own pick steps down to the less disruptive ones, most disruptive first ...
    block = reject(browser, chosen)["proposal"]
    assert block["action"] == "block_one_destination" and block["after_rejection"] == "less_disruptive"
    restrict = reject(browser, block)["proposal"]
    assert restrict["action"] == "restrict_network_flow" and restrict["after_rejection"] == "less_disruptive"
    assert restrict["rejected_actions"] == ["disable_account", "block_one_destination"]
    # ... and picking an action again after rejecting it never loops: its rejection is final.
    again = browser.post("/api/response/choose", json={"proposal_id": restrict["proposal_id"],
                         "action": "block_one_destination", "target": block["target"]}).json()["proposal"]
    assert again["selected_by"] == "operator" and again["rejected_actions"] == ["disable_account",
                                                                               "block_one_destination"]
    state = reject(browser, again)
    assert state["proposal"]["action"] == "restrict_network_flow"  # still unrejected, and less disruptive
    state = reject(browser, state["proposal"])
    assert state["proposal"]["after_rejection"] == "resuggested"
    assert reject(browser, state["proposal"])["operator_choice"] == "reject"
    assert lab.transport.sent == [] and len(caps) == 2


def test_the_agent_proposes_the_undo_after_a_quiet_period_and_the_lab_returns_to_normal(lab, watched, monkeypatch):
    browser, app, caps, _ = watched
    proposal = analyzed(browser, app)
    assert browser.post("/api/response/review", json={**exact(proposal), "choice": "approve",
                                                      "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/watch").json()["last_scan"]["applied"] == []  # scanned before the control
    tick(browser, app)  # past the Execution agent's own probes
    assert browser.get("/api/watch").json()["last_scan"]["applied"] == ["restrict_network_flow"]
    tick(browser, app)
    assert browser.get("/api/rollback").json()["status"] == "available"  # not quiet for long enough yet
    app.state.watch.quiet_since -= watch_core.UNDO_QUIET
    tick(browser, app)
    undo = browser.get("/api/rollback").json()
    assert undo["status"] == "proposed" and undo["proposal"]["proposed_by"] == "agent"
    assert undo["proposal"]["action"] == "allow_network_flow" and undo["proposal"]["reverses"] == "restrict_network_flow"
    assert "proposes its undo" in log(browser, "agent")[-1]
    assert browser.get("/api/watch").json()["activity"]["text"] == (
        "Your turn: approve or reject the proposal to lift the flow restriction")
    writes = len(lab.transport.sent)  # proposing changed nothing
    tick(browser, app)
    assert len(lab.transport.sent) == writes
    review = {key: undo["proposal"][key] for key in ("rollback_id", "action", "target")}
    assert browser.post("/api/rollback/review", json={**review, "choice": "approve"}).status_code == 202
    browser.portal.call(lambda: app.state.rollback_task)
    assert browser.get("/api/rollback").json()["status"] == "restored"
    tick(browser, app)
    scan = browser.get("/api/watch").json()["last_scan"]
    assert scan["healthy"] is True and scan["applied"] == [] and scan["controls"]["flow"]["restricted"] is False
    audit = lab.journal.tail("audit", 15)
    proposed = next(entry for entry in audit if entry["event_type"] == "warehouse_rollback_proposed")
    assert '"proposed_by":"agent"' in proposed["details"]
    assert len(caps) == 2  # the undo needed no model call


def test_a_rejected_undo_keeps_the_control_and_stays_requestable(lab, watched):
    browser, app, caps, _ = watched
    proposal = analyzed(browser, app)
    browser.post("/api/response/review", json={**exact(proposal), "choice": "approve", "execute": True})
    browser.portal.call(lambda: app.state.executor_task)
    tick(browser, app)
    app.state.watch.quiet_since -= watch_core.UNDO_QUIET
    tick(browser, app)
    undo = browser.get("/api/rollback").json()["proposal"]
    review = {key: undo[key] for key in ("rollback_id", "action", "target")}
    assert browser.post("/api/rollback/review", json={**review, "choice": "reject"}).json()["status"] == "rejected"
    assert log(browser, "agent")[-1] == "operator rejected the undo; restrict_network_flow stays in effect"
    app.state.watch.quiet_since -= watch_core.UNDO_QUIET
    for _ in range(3):
        tick(browser, app)
    state = browser.get("/api/rollback").json()
    assert state["status"] == "rejected" and state["available"] is True  # not proposed again by Bounded Response
    assert browser.get("/api/watch").json()["last_scan"]["applied"] == ["restrict_network_flow"]
    requested = browser.post("/api/rollback/request",
                             json={k: state["source"][k] for k in ("key", "action", "target")}).json()
    assert requested["status"] == "proposed" and requested["proposal"]["proposed_by"] == "operator"


def test_a_proposal_the_lab_changed_under_is_analyzed_again(lab, watched):
    browser, app, caps, _ = watched
    analyzed(browser, app)
    lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "orders"})  # routine: nothing flagged
    stale = browser.get("/api/response").json()
    assert stale["status"] == "stale_evidence" and stale["stale_reason"] == "evidence_changed"
    tick(browser, app)  # the watch sees the lapsed proposal and the new routine events
    tick(browser, app)  # settled: one more analysis, on the current evidence
    assert len(caps) == 4 and any("analyzes the run again" in text for text in log(browser, "warn"))
    assert browser.get("/api/response").json()["proposal"]["action"] == "restrict_network_flow"


def test_analyze_now_covers_the_flags_and_logs_its_outcome(lab, watched):
    browser, app, caps, _ = watched
    watch = app.state.watch
    tick(browser, app)  # flagged, still settling: the watch hasn't started an analysis
    assert watch.status == "settling" and watch.pending and caps == []
    assert browser.post("/api/analysis/start", json={"minutes": 60, "mode": "warehouse"}).status_code == 202
    assert watch.pending == []
    assert log(browser, "agent")[-1] == "you started an analysis: Investigation, then Response; it covers the 6 flagged event(s)"
    browser.portal.call(lambda: app.state.analysis_task)
    assert "awaiting your approval" in log(browser, "alert")[-1]
    assert watch.view()["model_calls"]["used"] == 2  # recorded, like an automatic analysis's
    tick(browser, app)
    assert len(caps) == 2 and not any(text.startswith("manual analysis") for text in log(browser, "agent"))
    assert watch.view()["activity"]["kind"] == "wait"


def test_a_stack_of_controls_is_undone_newest_first_and_the_lab_returns_to_normal(lab, watched):
    browser, app, caps, choices = watched
    choices.append("activate_backup")
    proposal = analyzed(browser, app)
    assert browser.post("/api/response/review", json={**exact(proposal), "choice": "approve",
                                                      "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    # The backup was verified; now the operator also isolates the workstation.
    assert browser.post("/api/analysis/start", json={"minutes": 60, "mode": "warehouse"}).status_code == 202
    browser.portal.call(lambda: app.state.analysis_task)
    proposal = browser.get("/api/response").json()["proposal"]
    candidate = next(item for item in proposal["observed_comparison"]["candidates"]
                     if item["action"] == "isolate_workstation")
    chosen = browser.post("/api/response/choose", json={"proposal_id": proposal["proposal_id"],
                          "action": "isolate_workstation", "target": candidate["target"]}).json()["proposal"]
    assert browser.post("/api/response/review", json={**exact(chosen), "choice": "approve",
                                                      "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/executor").json()["status"] == "verified"
    tick(browser, app)  # past the probes
    assert browser.get("/api/watch").json()["last_scan"]["applied"] == ["activate_backup", "isolate_workstation"]
    # Newest first: the isolation, then the backup; each proposed by Bounded Response after a quiet period.
    for reverses, reversal in (("isolate_workstation", "reconnect_workstation"), ("activate_backup", "restore_primary")):
        quiet(app)
        tick(browser, app)
        pending = browser.get("/api/rollback").json()["proposal"]
        assert (pending["action"], pending["reverses"], pending["origin"]) == (reversal, reverses, "agent")
        assert restore(browser, app)["status"] == "restored"
        tick(browser, app)  # past the undo's probes
    scan = browser.get("/api/watch").json()["last_scan"]
    assert scan["healthy"] is True and scan["applied"] == [] and scan["outside"] == []
    assert browser.get("/api/rollback").json()["available"] is False


def test_a_control_applied_outside_the_agent_can_be_lifted_after_approval(lab, watched):
    browser, app, caps, _ = watched
    tick(browser, app)
    lab.orders.operator("/control", {"run_id": lab.run, "action": "block_one_destination",
                                     "target": "archive.example.test"})
    tick(browser, app)
    scan = browser.get("/api/watch").json()["last_scan"]
    assert scan["outside"] == ["block_one_destination"] and scan["outside_events"]["block_one_destination"]
    source = browser.get("/api/rollback").json()["source"]
    assert (source["kind"], source["origin"], source["action"]) == ("rollback", "outside", "unblock_one_destination")
    requested = browser.post("/api/rollback/request", json={k: source[k] for k in ("key", "action", "target")})
    assert requested.status_code == 200 and requested.json()["proposal"]["source_proposal_id"] is None
    assert restore(browser, app)["status"] == "restored"
    assert lab.labs["gateway"].blocked is False
    details = [json.loads(e["details"]) for e in lab.journal.tail("audit", 15)
               if e["event_type"] == "warehouse_rollback_approved"]
    assert details and details[0]["origin"] == "outside" and details[0]["reverses"] == "block_one_destination"


def test_a_failed_order_service_is_repaired_after_approval(lab, watched):
    browser, app, caps, _ = watched
    lab.orders.operator("/operator/fault", {"run_id": lab.run, "operation": "arm_after_action"})
    proposal = analyzed(browser, app)
    assert browser.post("/api/response/review", json={**exact(proposal), "choice": "approve",
                                                      "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    assert browser.get("/api/executor").json()["status"] == "rolled_back"  # control undone, mission not
    tick(browser, app)
    # The repair is proposed at once, with no model call; nothing is analyzed while the lab is down.
    pending = browser.get("/api/rollback").json()["proposal"]
    assert (pending["kind"], pending["action"], pending["target"]) == ("repair", "restart_order_service",
                                                                       "order-service")
    assert pending["rollback_id"].startswith("RPR-") and pending["proposed_by"] == "agent"
    assert "proposes restarting it" in log(browser, "agent")[-1]
    assert browser.get("/api/watch").json()["activity"]["text"] == (
        "Your turn: approve or reject the proposal to restart the order service")
    # Rejecting keeps it down; the operator can request it again.
    assert restore(browser, app, "reject")["status"] == "rejected"
    tick(browser, app)
    source = browser.get("/api/rollback").json()["source"]
    assert source["kind"] == "repair"
    browser.post("/api/rollback/request", json={k: source[k] for k in ("key", "action", "target")})
    result = restore(browser, app)
    assert result["status"] == "restored" and result["result"]["path_restored"] is True
    assert result["result"]["mission_requirements_met"] is True
    tick(browser, app)
    scan = browser.get("/api/watch").json()["last_scan"]
    assert scan["healthy"] is True and scan["service_down_event"] is None
    assert len(caps) == 2  # the repair took no model call
    assert any(text.startswith("repair: restored: Order service restarted") for text in log(browser, "agent"))
    assert not any(text.startswith("rollback: restored: Order service") for text in log(browser, "agent"))
    events = [e["event_type"] for e in lab.journal.tail("audit", 30)]
    assert {"warehouse_repair_proposed", "warehouse_repair_rejected", "warehouse_rollback_approved"} <= set(events)
    # DASH-12: the repair has no undo, so its incident is marked as having made a permanent change
    repaired = next(item for item in browser.get("/api/incidents").json()["incidents"] if item["outcome"] == "restored")
    assert "restart_order_service" in repaired["changes"] and repaired["permanent"] is True


def test_a_repair_grant_runs_nothing_else(lab, watched):
    browser, app, caps, _ = watched
    grants = app.state.grants
    refs = warehouse_deps.WarehouseEvidence().references
    repair = {"rollback_id": "RPR-ABC", "mode": "warehouse", "kind": "repair", "action": "restart_order_service",
              "target": "order-service", "run_id": lab.run, "origin": "agent",
              "expires_at": "2099-01-01T00:00:00+00:00"}
    assert grants.issue_repair({**repair, "action": "allow_network_flow"}, refs) is None
    assert grants.issue_repair({**repair, "rollback_id": "RBK-ABC"}, refs) is None
    grant = grants.issue_repair(repair, refs)
    assert grant and not browser.portal.call(grants.consume_rollback, grant, {**repair, "kind": "rollback"})
    grant = grants.issue_repair(repair, refs)
    outcome = browser.portal.call(WarehouseExecutor(grants, lab.transport, lab.journal).repair, grant, repair)
    assert outcome["status"] == "denied" and outcome["reason"] == "denied_not_failed"  # it's running
    assert lab.transport.sent == []


def test_the_watch_follows_the_private_watch_limits(monkeypatch, tmp_path):
    from product import integration_settings
    private = tmp_path / "integrations.toml"
    private.write_text('[warehouse]\ncontract = "2"\n[watch]\nscan_seconds = 2\nundo_quiet_seconds = 45\n',
                       encoding="utf-8")
    monkeypatch.setattr(integration_settings, "INTEGRATIONS_PATH", private)
    app = server.create_app(watch_loop=False)
    watch = app.state.watch
    assert (watch.scan_seconds, watch.undo_quiet.total_seconds()) == (2, 45)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        view = browser.get("/api/watch").json()
        assert view["interval_seconds"] == 2 and view["undo_quiet_seconds"] == 45
