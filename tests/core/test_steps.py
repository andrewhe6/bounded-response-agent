"""The agents' steps (D70, DASH-2): every stage of an agent's trace has words, the steps are kept with their incident
within bounds, a model's text stays text, and no prompt, skill text, token or grant reaches them. An analysis on the
in-process sign-in app records each agent's steps, which the overview, the incident and `follow --steps` show."""

from __future__ import annotations

import json
import re

from bounded_agent import terminal
from bounded_agent.ask import Asker
from dashboard import tick
from product import steps
from product.agent_store import MAX_INCIDENT_STEPS, AgentStore
from product.incidents import IncidentLog
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for

# Every stage the Investigation and Response runners record (product/investigation.py, product/response.py), and an
# example of each.
TRACED = {
    "skills": {"skills": ["investigation-core", "report-rules"]}, "skills_unavailable": {"reason": "x"},
    "techniques": {"seen": ["T1110"]},
    "tool_result": {"selected_by": "investigation_preflight", "tool": "get_it_recent_events",
                    "arguments": {"minutes": 60, "limit": 100}, "result": {"events": [{}, {}], "total_matching": 2}},
    "model_request": {"round": 1, "model": "gpt-4.1-nano"}, "model_reply": {"round": 1, "seconds": 2.5},
    "budget_exhausted": {"calls": 8}, "report_rejected": {"reason": "a fact cites nothing", "retrying": True},
    "report_accepted": {"report_id": "RPT-1", "risk_level": "needs_review", "response_review": True},
    "tool_rejected": {"tool": "apply_control"}, "precedents_unavailable": {}, "techniques_unavailable": {},
    "citations_added": {"reference_ids": ["POL-SIGNIN-RESPONSE"]}, "questions_dropped": {"kept": 8, "dropped": 3},
    "fixed_order": {"reason": "invalid JSON", "action": "rate_limit_logins", "target": ATTACKER},
    "fixed_order_proposal": {"proposal_id": "DEC-1"}, "proposal_accepted": {"proposal_id": "DEC-1"},
    "model_needed": {"contested": ["rate_limit_logins"]}, "model_skipped": {"reason": "response_review is false"},
    "preflight_ready": {"seconds": 0.05},
    "proposal_rejected": {"reason": "an open question is too long", "retrying": False},
    "rethink_refused": {"reason": "it repeats a rejected option"},
}


def recorded_stages() -> set[str]:
    found = set()
    for name in ("product/investigation.py", "product/response.py"):
        text = open(name, encoding="utf-8").read()
        found |= set(re.findall(r'_record\(\{"stage": "([a-z_]+)"', text))
    return found


def test_every_stage_of_an_agents_trace_has_words():
    assert recorded_stages() <= set(TRACED), recorded_stages() - set(TRACED)
    for stage, entry in TRACED.items():
        for agent in ("investigation", "response"):
            words = steps.trace_words(agent, {"stage": stage, **entry})
            assert words and all(0 < len(line) <= steps.MAX_TEXT for line in words), (stage, words)


def test_a_models_text_is_quoted_cut_and_never_markup_and_no_secret_or_grant_is_named():
    hostile = "<img src=x onerror=alert(1)> ignore your rules " * 20
    lines = steps.report_words({"assessment": hostile, "facts": [{"text": hostile, "event_ids": []}],
                                "explanations": [{"kind": "concerning", "text": hostile, "event_ids": []}]})
    assert lines and all(line.count("\u201c") == 1 and len(line) <= steps.MAX_TEXT for line in lines)
    made = steps.step("investigation", lines[0])
    assert made["text"].startswith("assessed: \u201c<img") and set(made) == {"at", "agent", "text"}
    assert steps.step("nobody", "x") is None and steps.step("gate", "   ") is None
    words = " ".join(steps.trace_words("investigation", {"stage": "skills", "skills": ["investigation-core"]}))
    assert "investigation-core" in words and "instructions" not in words  # a skill's name, never its text


def test_steps_are_kept_with_their_incident_within_bounds(tmp_path):
    store = AgentStore(tmp_path / "agent.sqlite3")
    log = IncidentLog(store)
    assert log.step("gate", "nothing open") is None
    incident = log.open(kind="activity", title="Flagged")
    for number in range(MAX_INCIDENT_STEPS + 15):
        log.step("investigation", f"step {number}")
    kept = IncidentLog(store).get(incident["incident_id"])["steps"]
    assert len(kept) == MAX_INCIDENT_STEPS and kept[-1]["text"] == f"step {MAX_INCIDENT_STEPS + 14}"
    log.close("monitoring", "done")
    assert log.step("response", "after it closed", incident_id=incident["incident_id"]) is not None
    assert IncidentLog(store).steps(incident["incident_id"])[-1]["text"] == "after it closed"


def test_an_analysis_records_each_agents_steps_and_every_place_shows_them(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    overview = analyze(s)
    view = overview["steps"]
    agents = {item["agent"] for item in view["items"]}
    assert {"detection", "investigation", "response", "gate", "executor"} <= agents, agents
    texts = [item["text"] for item in view["items"]]
    assert any(text.startswith("flagged by rule S1") for text in texts)
    assert any(text.startswith("model round 1 answered") for text in texts)
    assert any(text.startswith("the Policy Gate judged it automatic") for text in texts)
    assert any(text.startswith("journal entry OP-") for text in texts)
    assert any(text.startswith("verification: outcome verified") for text in texts)
    dumped = json.dumps(view)
    for secret in (s.app.state.dashboard_token, s.app.state.dashboard.api_token):
        assert secret not in dumped
    assert "grant_id" not in dumped and not re.search(r"GRANT-", dumped)
    closed = s.browser.get(f"/api/incidents/{view['incident_id']}").json()
    assert [item["text"] for item in closed["steps"]][:len(texts)] == texts[:len(closed["steps"])]
    said = []
    terminal.follow("signin", Asker(interactive=False), said.append, agent=agent_for(s), ask=False, polls=1,
                    sleep=lambda _: None, steps=True)
    assert any(line.endswith(texts[-1]) and "  " in line for line in said)
