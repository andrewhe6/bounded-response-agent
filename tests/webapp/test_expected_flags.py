"""USE-5 (D76): an operator marks a flag of the sign-in app's evidence as expected, from the page or the terminal. The
mark is kept on the decision history's chain and in the audit journal, changes nothing else, and leads the Policy
view and `suggestions` to a baseline addition only a person's review pins."""

from __future__ import annotations

from bounded_agent import terminal_views
from signin_dashboard import ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from dashboard import tick
from terminal_agent import agent_for


def flagged(s) -> list[dict]:
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    tick(s.browser, s.app)
    return [row for row in s.browser.get("/api/evidence").json()["events"] if row.get("flag") == "alert"]


def test_a_flag_marked_expected_changes_nothing_and_suggests_an_exact_exception(s):
    rows = flagged(s)
    assert rows, "the failed sign-ins were flagged"
    before = s.browser.get("/api/overview").json()
    reply = s.browser.post("/api/expected", json={"event_id": rows[-1]["event_id"], "reason": "a staff load test"})
    assert reply.status_code == 200, reply.text
    data = reply.json()
    mark = data["mark"]
    assert mark["rule"] == rows[-1]["rule"] and mark["source"] == "dashboard" and mark["reason"] == "a staff load test"
    assert mark["fields"]["detail.address"] == ATTACKER
    (suggested,) = data["suggestions"]
    assert suggested["refused"] is None and suggested["left_out"] >= 1
    assert suggested["change"] == {"rule": mark["rule"], "except": [suggested["except"]]}
    after = s.browser.get("/api/overview").json()
    # nothing else changed: the same flags, no analysis started, no decision, the evidence still flags it
    assert after["analysis"]["running"] == before["analysis"]["running"]
    assert s.app.state.dashboard.store.decisions() == []
    assert any(row["event_id"] == rows[-1]["event_id"] and row["flag"] == "alert"
               for row in s.browser.get("/api/evidence").json()["events"])
    assert after["expected"]["marks"][0]["mark_id"] == mark["mark_id"]
    assert after["store"]["records"]["broken"] == []
    audits = s.browser.get("/api/audit").json()["entries"]
    assert any(entry["event_type"] == "flag_marked_expected" and entry["subject_id"] == mark["mark_id"] for entry in audits)
    again = s.browser.post("/api/expected", json={"event_id": rows[-1]["event_id"], "reason": "a staff load test"})
    assert again.status_code == 409 and "already marked" in again.json()["error"]  # a flag counts once
    assert len(s.browser.get("/api/expected").json()["marks"]) == 1


def test_only_a_flag_of_the_evidence_can_be_marked_and_a_reason_is_needed(s):
    rows = flagged(s)
    assert s.browser.post("/api/expected", json={"event_id": "evt-999999", "reason": "x"}).status_code == 409
    assert s.browser.post("/api/expected", json={"event_id": rows[-1]["event_id"], "reason": " "}).status_code == 400
    assert s.browser.post("/api/expected", json={"event_id": "../etc", "reason": "x"}).status_code == 400
    assert s.browser.post("/api/expected", json={"event_id": rows[-1]["event_id"], "reason": "x", "more": 1}).status_code == 400
    assert s.browser.post("/api/expected", json={"event_id": rows[-1]["event_id"], "reason": "x"},
                          headers={"X-Dashboard-Token": "wrong"}).status_code == 403


def test_the_terminal_marks_one_and_lists_the_suggestion(s):
    rows = flagged(s)
    said: list[str] = []
    assert terminal_views.expected("signin", rows[-1]["event_id"], "a staff load test", said.append, agent=agent_for(s)) == 0
    assert "marked expected as EXP-" in said[0]
    assert any("add the exception" in line and f"detail.address={ATTACKER}" in line for line in said)
    listed: list[str] = []
    assert terminal_views.expected("signin", None, None, listed.append, agent=agent_for(s)) == 0
    assert "from the terminal: a staff load test" in listed[0]
    shown: list[str] = []
    assert terminal_views.suggestions("signin", shown.append, agent=agent_for(s)) == 0
    assert any("add the exception" in line for line in shown)
    assert terminal_views.expected("signin", rows[-1]["event_id"], None, said.append, agent=agent_for(s)) == 1
