"""A restarted server resumes the same run: it analyzes nothing again and keeps what it did (M1e)."""

from __future__ import annotations



from product import watch as watch_core
from dashboard import exact, tick
from warehouse_lab import lab  # noqa: F401 - a fixture
from restartable_app import restartable  # noqa: F401 - a fixture


def logged(browser):
    return [entry["text"] for entry in browser.get("/api/watch").json()["log"]]


def test_a_restart_after_a_verified_control_analyzes_nothing_again_and_can_still_undo_it(lab, restartable):
    start, calls, store = restartable
    browser, app = start()
    tick(browser, app)  # the fixture's helper steps are flagged
    tick(browser, app)  # and analyzed
    proposal = browser.get("/api/response").json()["proposal"]
    assert browser.post("/api/response/review", json={**exact(proposal), "choice": "approve",
                                                      "execute": True}).status_code == 200
    browser.portal.call(lambda: app.state.executor_task)
    tick(browser, app)  # past the Execution agent's own probes
    assert calls == ["investigation", "response"] and store.load_controls()[0]["restrict_network_flow"]
    incident = app.state.incidents.current["incident_id"]

    browser, app = start()  # the restart
    for _ in range(3):
        tick(browser, app)
    assert calls == ["investigation", "response"]  # nothing analyzed again
    assert any("back on lab run" in text and "not analyzed again" in text for text in logged(browser))
    assert app.state.watch.ledger.used(app.state.watch.clock()) == 2  # the model-call ledger carried over
    assert app.state.incidents.current["incident_id"] == incident  # the same incident continues
    dashboard = app.state.dashboard
    assert list(dashboard.agent_controls) == ["restrict_network_flow"]
    assert [record["action"] for record in dashboard.executions] == ["restrict_network_flow"]
    assert browser.get("/api/watch").json()["last_scan"]["outside"] == []  # still recognized as Bounded Response's own

    app.state.watch.quiet_since -= watch_core.UNDO_QUIET
    tick(browser, app)
    undo = browser.get("/api/rollback").json()["proposal"]
    assert undo["proposed_by"] == "agent" and undo["action"] == "allow_network_flow"
    review = {key: undo[key] for key in ("rollback_id", "action", "target")}
    assert browser.post("/api/rollback/review", json={**review, "choice": "approve"}).status_code == 202
    browser.portal.call(lambda: app.state.rollback_task)
    assert browser.get("/api/rollback").json()["status"] == "restored"
    assert store.load_controls() == ({}, [])
    assert app.state.incidents.get(incident)["outcome"] == "restored"

    browser, app = start()  # a third start: the undo was offered once, and nothing else is pending
    tick(browser, app)
    app.state.watch.quiet_since -= watch_core.UNDO_QUIET
    tick(browser, app)
    assert browser.get("/api/rollback").json()["status"] in {"idle", "available"} and calls == ["investigation", "response"]


def test_flags_waiting_at_a_restart_are_still_analyzed(lab, restartable):
    start, calls, store = restartable
    browser, app = start()
    tick(browser, app)  # flagged, settling: not analyzed yet
    assert calls == [] and len(store.load_cursor()["pending"]) == 6
    browser, app = start()
    tick(browser, app)
    assert calls == ["investigation", "response"]
    assert any("6 flagged event(s) still wait" in text for text in logged(browser))


def test_a_new_run_after_a_restart_starts_fresh(lab, restartable):
    start, calls, store = restartable
    browser, app = start()
    tick(browser, app)
    tick(browser, app)
    assert calls == ["investigation", "response"]
    lab.run = lab.orders.operator("/operator/reset", {"run_id": lab.run})["run_id"]
    browser, app = start()
    tick(browser, app)
    assert not any("back on lab run" in text for text in logged(browser))
    assert store.load_cursor()["run_id"] == lab.run and store.load_cursor()["pending"] == []
