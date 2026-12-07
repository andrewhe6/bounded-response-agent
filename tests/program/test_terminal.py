"""Answering Bounded Response from the terminal (Q20, decision D39), against the in-process sign-in app's instance.

The terminal reaches a running instance with the per-run local API token Bounded Response wrote in its runtime
folder, naming itself; it sends what the dashboard's buttons send, so the gate and the review run
again before any grant, and the answer's source is recorded on the request and in the audit. A
request is listed, approved (its real outcome printed), rejected with a reason, and refused when its
evidence is stale; the token file is the user's alone; a forged source is refused; `follow` prints
the loop and asks when a request waits. Investigation and Response get fake model replies.
"""

from __future__ import annotations

import os
import time


from bounded_agent import agents, pausing, systems, terminal
from bounded_agent.ask import Asker
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from dashboard import tick
from webapp.routes import API_TOKEN_FILE, remove_api_token, write_api_token
from terminal_agent import agent_for, RECORD, waiting_disable

YES = Asker({}, interactive=False, assume_yes=True)


def request_record(s, action_id: str) -> dict:
    return next(item for item in s.app.state.store.requests() if item["action_id"] == action_id)


def test_a_waiting_request_is_listed_then_approved_and_its_outcome_printed(s):
    action_id = waiting_disable(s)
    said = []
    assert terminal.requests(None, said.append, found=[agent_for(s)]) == 0
    text = "\n".join(said)
    assert f"signin  {action_id}  disable_account -> dana  (no values)" in text
    assert "always needs your approval" in text and "sgn-" in text and f"bounded-agent approve {action_id}" in text
    said = []
    assert terminal.approve(action_id, YES, said.append, found=[agent_for(s)], sleep=lambda seconds: time.sleep(0.05)) == 0
    assert any(line.startswith("Applied and verified") for line in said), said
    assert s.system.disabled == {"dana"}
    assert request_record(s, action_id)["source"] == "terminal"
    said = []
    assert terminal.requests(None, said.append, found=[agent_for(s)]) == 0 and said == ["Nothing waits for you."]


def test_a_rejection_carries_its_reason_and_nothing_changes(s):
    action_id = waiting_disable(s)
    said = []
    reason = "Dana is travelling;\x07 ask her first."
    assert terminal.reject(action_id, YES, said.append, reason=reason, found=[agent_for(s)]) == 0
    assert "Rejected: nothing changes." in said and s.system.disabled == set()
    record = request_record(s, action_id)
    assert record["state"] == "rejected" and record["source"] == "terminal"
    assert record["reason"] == "Dana is travelling; ask her first."  # control characters removed
    timeline = s.browser.get(f"/api/incidents/{s.app.state.incidents.current['incident_id']}").json()
    assert any("from the terminal" in entry.get("text", "") and "ask her first" in entry.get("text", "")
               for entry in timeline["timeline"]), timeline["timeline"]


def test_a_request_whose_evidence_is_stale_is_refused(s):
    action_id = waiting_disable(s)
    s.system.contract.new_run()  # the system was reset under the waiting request
    said = []
    assert terminal.approve(action_id, YES, said.append, found=[agent_for(s)]) == 1
    assert any(line.startswith(("Refused:", "Nothing waits")) for line in said), said
    assert s.system.disabled == set()


def test_a_rejections_reason_stays_with_the_rejection(s):
    """Found live (revision 12): a request rejected with a reason, then suggested once more by the
    fixed order and approved, still showed the rejection's reason once applied."""
    store = s.app.state.store
    request = {"action_id": "OP-00000000000F", "connector": "contract/signin", "operation": "disable_account",
               "target": "dana"}
    assert store.save_request({**request, "source": "terminal", "reason": "Not dana."}, "rejected")
    assert store.save_request({**request, "source": "terminal"}, "approved")
    saved = next(item for item in store.requests() if item["action_id"] == "OP-00000000000F")
    assert saved["state"] == "approved" and "reason" not in saved and saved["source"] == "terminal"


def test_the_token_file_is_the_users_alone_and_a_forged_source_is_refused(s, tmp_path, monkeypatch):
    path = write_api_token(tmp_path / "runtime", "per-run-token-0123456789abcdef")
    assert path.name == API_TOKEN_FILE and path.read_text(encoding="utf-8") == "per-run-token-0123456789abcdef\n"
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
    monkeypatch.setattr(agents, "runtime", lambda system: tmp_path / "runtime")
    assert terminal.token_of(RECORD) == "per-run-token-0123456789abcdef"
    remove_api_token(tmp_path / "runtime")
    assert not path.exists() and terminal.token_of(RECORD) is None
    api, page = s.app.state.api_token, s.app.state.dashboard_token

    def status(token, source=None):
        headers = {"X-Dashboard-Token": token, **({"X-Bounded-Source": source} if source else {})}
        return s.browser.get("/api/inbox", headers=headers).status_code
    assert status(api, "terminal") == 200 and status(api, "hub") == 200 and status(page) == 200
    assert status(page, "dashboard") == 200
    assert status(api, "admin") == 403      # a forged source
    assert status(api) == 403               # the local API token always names its source
    assert status(page, "terminal") == 403  # the page's token speaks only for the page
    assert status("not-the-token", "terminal") == 403


def test_requests_says_why_nothing_is_listed(s, monkeypatch):
    """Found in section X: with its only instance disabled, `requests` also said that none was running."""
    monkeypatch.setattr(systems, "attached", lambda: [RECORD])
    monkeypatch.setattr(pausing, "paused", lambda record: True)
    monkeypatch.setattr(terminal, "connect", lambda record: agent_for(s))
    said = []
    assert terminal.requests(None, said.append) == 0
    assert said == ["signin: disabled, so nothing waits (bounded-agent enable signin)."]
    said.clear()
    assert terminal.approve("OP-0000000000A1", YES, said.append) == 1
    assert said == ["signin: disabled, so nothing waits (bounded-agent enable signin)."]
    monkeypatch.setattr(pausing, "paused", lambda record: False)
    said.clear()
    assert terminal.requests(None, said.append) == 0 and said == ["Nothing waits for you."]
    monkeypatch.setattr(terminal, "connect", lambda record: None)
    said.clear()
    assert terminal.requests(None, said.append) == 0
    assert said == ["signin: its instance isn't running here (bounded-agent start signin)."]
    monkeypatch.setattr(systems, "attached", lambda: [])
    said.clear()
    assert terminal.requests(None, said.append) == 0 and said == ["No system is attached yet: bounded-agent attach."]


def test_follow_prints_the_loop_and_answers_what_waits(s):
    tick(s.browser, s.app)
    said, replies = [], iter(["a"])
    asker = Asker(interactive=True, read=lambda question: next(replies), write=said.append)
    agent = agent_for(s)
    assert terminal.follow("signin", asker, said.append, agent=agent, polls=1, sleep=lambda seconds: None) == 0
    s.choice.update(action="disable_account", target="dana")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    assert terminal.follow("signin", asker, said.append, agent=agent, polls=1,
                           sleep=lambda seconds: time.sleep(0.05)) == 0
    text = "\n".join(said)
    assert "Following signin's instance" in text and "proposal: disable_account -> dana; the gate: approval" in text
    assert "A request waits for you:" in text and "approve, reject or leave it [a/r/L]" in text
    assert "Applied and verified" in text and s.system.disabled == {"dana"}
    # --no-ask only prints.
    said.clear()
    assert terminal.follow("signin", Asker(interactive=False), said.append, agent=agent, ask=False, polls=1,
                           sleep=lambda seconds: None) == 0
    assert not any("approve, reject or leave it" in line for line in said)


class Answers:
    """An instance that answers each request in turn, and lists the answers it took while a step ran (DASH-11)."""
    system = "signin"

    def __init__(self, answers, answering=()):
        self.answers, self.calls, self.answering = list(answers), 0, list(answering)

    def call(self, method, path, body=None):
        self.calls += 1
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def get(self, path):
        if path == "/api/inbox":
            return {"answering": [{"id": item, "choice": "approve"} for item in self.answering[:1]]}
        if path == "/api/executor":
            return {"status": "verified", "message": "the control took effect"}
        return {}


ROW = {"where": "inbox", "id": "OP-00000000F100", "proposal": {}}
QUEUED = (202, {"queued": True, "id": ROW["id"], "choice": "approve",
                "message": "Approved: disable_account -> dana runs as soon as the current step ends."})


def test_an_answer_given_while_a_step_runs_is_sent_once_and_its_outcome_follows():
    """DASH-11: never `busy`, never sent again: taken at once, it runs as soon as the step ends, then its outcome."""
    agent, said, slept = Answers([QUEUED], answering=[ROW["id"], ROW["id"]]), [], []

    def sleep(seconds):
        slept.append(seconds)
        if agent.answering:
            agent.answering.pop(0)
    assert terminal.answer(agent, ROW, "approve", said.append, sleep=sleep) == 0
    assert agent.calls == 1 and said[0] == QUEUED[1]["message"]
    assert said[-1].startswith("Applied and verified") and not any("busy" in line for line in said)


def test_an_approval_the_system_moved_on_from_says_it_comes_back():
    renewing = (202, {"renewing": True, "id": ROW["id"], "message": "Your approval couldn't be confirmed against the "
                      "system as it is now, so Bounded Response reads it again."})
    agent, said = Answers([renewing]), []
    assert terminal.answer(agent, ROW, "approve", said.append, sleep=lambda seconds: None) == 0
    assert agent.calls == 1 and said == [renewing[1]["message"]]


def test_a_refusal_is_answered_at_once():
    agent, said = Answers([(409, {"error": "No waiting request has that ID: it was answered, replaced or expired."})]), []
    assert terminal.answer(agent, ROW, "approve", said.append, sleep=lambda seconds: None) == 1
    assert agent.calls == 1 and "replaced" in said[0]




class Lasting(Answers):
    """An instance with one waiting request whose change can't be undone (D74), recording what is sent."""

    def __init__(self):
        super().__init__([(200, {"status": "approved"})])
        self.sent = []

    def call(self, method, path, body=None):
        self.sent.append((path, body))
        return super().call(method, path, body)

    def get(self, path):
        if path == "/api/inbox":
            return {"waiting": [{"action_id": "OP-00000000F200", "action": "purge_sessions", "target": "dana",
                                 "no_undo": "The remembered sign-ins are destroyed."}]}
        return super().get(path)


def test_a_change_with_no_undo_is_approved_only_with_no_undo():
    """OPT-7 (D74): --yes alone leaves it waiting; --no-undo sends the acknowledgement."""
    agent, said = Lasting(), []
    asker = Asker({}, interactive=False, assume_yes=True)
    assert terminal.approve("OP-00000000F200", asker, said.append, found=[agent], sleep=lambda s: None) == 1
    assert agent.sent == [] and any("NO UNDO" in line for line in said) and "--no-undo" in said[-1]
    assert terminal.approve("OP-00000000F200", asker, said.append, found=[agent], sleep=lambda s: None,
                            no_undo=True) == 0
    assert agent.sent == [("/api/inbox/review", {"action_id": "OP-00000000F200", "choice": "approve",
                                                 "acknowledged": True})]


def test_the_server_asks_for_the_acknowledgement_wherever_a_change_with_no_undo_is_approved(s):
    """OPT-7 (D74): the card, the inbox and the terminal; here disable_account stands in for a change with no undo."""
    from dataclasses import replace
    registry = s.env.connector.catalog.REGISTRY
    registry["disable_account"] = replace(registry["disable_account"], permanent="It can't be taken back.")
    action_id = waiting_disable(s)
    said = []
    assert terminal.approve(action_id, YES, said.append, found=[agent_for(s)], sleep=lambda seconds: None) == 1
    assert s.system.disabled == set() and any("NO UNDO: It can't be taken back." in line for line in said)
    response = s.browser.get("/api/response").json()
    inbox = s.browser.get("/api/inbox").json()
    waiting = [item for item in inbox.get("waiting") or [] if item["action_id"] == action_id]
    if waiting:
        assert waiting[0]["no_undo"] == "It can't be taken back."
        reply = s.browser.post("/api/inbox/review", json={"action_id": action_id, "choice": "approve"})
    else:
        assert response["no_undo"] == "It can't be taken back."
        proposal = response["proposal"]
        reply = s.browser.post("/api/response/review", json={**{key: proposal[key] for key in (
            "proposal_id", "action", "target")}, "choice": "approve", "execute": True})
    assert reply.status_code == 409 and reply.json().get("acknowledge") is True and s.system.disabled == set()
    assert terminal.approve(action_id, YES, said.append, found=[agent_for(s)], sleep=lambda seconds: time.sleep(0.05),
                            no_undo=True) == 0
    assert s.system.disabled == {"dana"}
