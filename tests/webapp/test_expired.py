"""A request that expired unseen (Z1d, D46): listed on the dashboard, in the terminal and on the hub until
a person dismisses it, at most a day, and across a restart.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from bounded_agent import hub, terminal
from dashboard import log, tick
from product.runtime_store import RuntimeJournal
from signin_dashboard import analyze
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for, RECORD, waiting_disable

PAST = "2000-01-01T00:00:00+00:00"


def lapse(s) -> str:
    """A request waits on the card, and its time runs out."""
    action_id = waiting_disable(s)
    s.app.state.dashboard.response_state["proposal"]["expires_at"] = PAST
    s.browser.get("/api/response")
    return action_id


def listed(s):
    return s.browser.get("/api/inbox").json()["expired"]


def test_an_expired_request_is_listed_until_it_is_dismissed(s):
    action_id = lapse(s)
    (item,) = listed(s)
    assert (item["action_id"], item["action"], item["target"]) == (action_id, "disable_account", "dana")
    assert item["reason"] == "it waited past its proposal's lifetime"
    said = []
    terminal.requests(None, said.append, found=[agent_for(s)])
    assert said[0] == "Nothing waits for you." and said[1].startswith(f"signin  {action_id}  disable_account -> dana  expired")
    assert f"bounded-agent requests --dismiss {action_id}" in said[2] and "bounded-agent analyze signin" in said[2]
    assert hub.describe(RECORD, agent_for(s))["expired"][0]["action_id"] == action_id
    assert terminal.requests(None, said.append, found=[agent_for(s)], dismiss=action_id) == 0
    assert said[-1] == "signin: dismissed; 0 expired request(s) still listed."
    assert listed(s) == [] and s.app.state.store.requests(("expired",))[0]["action_id"] == action_id  # its record stays
    from webapp import deps
    entry = next(e for e in deps.RuntimeJournal().tail("audit", 20) if e["event_type"] == "expired_dismissed")
    assert entry["subject_id"] == action_id and json.loads(entry["details"]) == {"source": "terminal"}


def test_all_can_be_dismissed_at_once_and_an_unknown_one_is_refused(s):
    lapse(s)
    assert s.browser.post("/api/inbox/dismiss", json={"action_id": "OP-NOTTHERE0000"}).status_code == 409
    for bad in ({}, {"action_id": 1}, {"action_id": "all", "more": 1}, ["all"]):
        assert s.browser.post("/api/inbox/dismiss", json=bad).status_code == 400
    reply = s.browser.post("/api/inbox/dismiss", json={"action_id": "all"})
    assert reply.status_code == 200 and reply.json()["expired"] == []
    said = []
    assert terminal.requests(None, said.append, found=[agent_for(s)], dismiss="OP-NOTTHERE0000") == 1
    assert said == ["No expired request has the ID OP-NOTTHERE0000."]


def test_an_unrecorded_dismissal_leaves_it_listed(s, monkeypatch):
    lapse(s)
    monkeypatch.setattr(RuntimeJournal, "append", lambda *_: (_ for _ in ()).throw(OSError("full")))
    assert s.browser.post("/api/inbox/dismiss", json={"action_id": "all"}).status_code == 503 and len(listed(s)) == 1


def test_it_leaves_the_list_after_a_day(s):
    action_id = lapse(s)
    record = s.app.state.store.requests(("expired",))[0]
    s.app.state.store.save_request({**record, "ended_at": (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()},
                                   "expired")
    assert record["action_id"] == action_id and listed(s) == []


def test_a_restart_lists_what_was_waiting(s):
    action_id = waiting_disable(s)
    s.app.state.dashboard.expire_after_restart()  # what a starting instance does first
    (item,) = listed(s)
    assert item["action_id"] == action_id and item["reason"] == "the instance restarted; a waiting request doesn't outlive it"


def test_disabling_and_a_failed_approval_arent_unseen(s):
    waiting_disable(s)
    s.browser.post("/api/agent/pause", json={"paused": True})
    assert listed(s) == []  # a person disabled it, so they know


def test_an_approval_that_no_longer_applies_isnt_unseen(s):
    made = waiting_disable(s)
    s.choice.clear()
    s.choice.update(target="198.51.100.66")
    s.system.failures("198.51.100.66", 65, user="erin")  # new activity (the same account's or client's would join it)
    analyze(s)  # the request moves to the inbox
    entry = s.app.state.dashboard.inbox[0]
    s.system.contract.new_run()  # and nothing it rests on holds any more
    reply = s.browser.post("/api/inbox/review", json={"action_id": made, "choice": "approve"})
    # DASH-11: not an error: it is read again, to come back under its ID for a new approval
    assert reply.status_code == 202 and reply.json()["renewing"] is True, reply.text
    assert entry["proposal"]["action_id"] == made and listed(s) == []
    assert [item["id"] for item in s.browser.get("/api/inbox").json()["renewing"]] == [made]


def test_an_undo_nobody_answered_expires_and_can_be_asked_for_again(s):
    action_id = waiting_disable(s)
    made = s.browser.get("/api/response").json()["proposal"]
    s.browser.post("/api/response/review", json={**{k: made[k] for k in ("proposal_id", "action", "target")},
                                                  "choice": "approve", "execute": True})
    s.browser.portal.call(lambda: s.app.state.executor_task)
    tick(s.browser, s.app)
    said = []
    assert terminal.undo(action_id, said.append, found=[agent_for(s)]) == 0
    undo = s.browser.get("/api/rollback").json()["proposal"]
    s.app.state.dashboard.rollback_state["proposal"]["expires_at"] = PAST
    state = s.browser.get("/api/rollback").json()
    assert state["status"] == "available" and state["proposal"] is None and "expired unanswered" in state["message"]
    assert [(item["action_id"], item["action"]) for item in listed(s)] == [(undo["rollback_id"], "enable_account")]
    assert any("expired without an answer" in line for line in log(s.browser, "info"))
    assert terminal.undo(action_id, said.append, found=[agent_for(s)]) == 0  # asked for again
    assert s.browser.get("/api/rollback").json()["proposal"]["rollback_id"] != undo["rollback_id"]
    assert s.system.disabled == {"dana"}


@pytest.mark.parametrize("token", ["", "wrong"])
def test_dismissing_needs_the_token(s, token):
    lapse(s)
    assert s.browser.post("/api/inbox/dismiss", json={"action_id": "all"},
                          headers={"X-Dashboard-Token": token}).status_code == 403
    assert len(listed(s)) == 1
