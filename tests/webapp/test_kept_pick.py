"""The model's pick, kept (FINAL-05): a Response reply refused only because it listed more than eight open questions
lost the model's pick to trusted code's own (found live in FIX's and OPT's runs). Its first eight are kept and the rest
dropped, and the trace, the agents' steps and the decision's record say so; any other defect still refuses it, and the
Policy Gate judges the kept pick as it would any other. Scripted models on the in-process sign-in app."""

from __future__ import annotations

from dataclasses import replace

from fakes import FakeModel, final, proposal, settings
from product import investigation, steps
from product.response import ResponseRunner
from product.response_shape import MAX_QUESTIONS
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture
from webapp import deps

QUESTIONS = [{"question": f"Is the client behind question {number} a person?", "settled_by": "What it does next."}
             for number in range(1, 12)]


def respond_with(traces, **changes):
    async def respond(client, report, digest, progress):
        cited = [event["event_id"] for event in client.evidence.data["events"][-6:]]
        body = proposal(action="disable_account", target="dana", event_ids=cited,
                        reference_ids=["BASE-SIGNIN", "POL-SIGNIN-RESPONSE"], open_questions=QUESTIONS)
        body.update(parameters=[], duration_seconds=None, other_options=[
            {"action": other, "would_stop": "synthetic", "why_not": "synthetic"}
            for other in client.profile.actions if other != "disable_account"])
        body.update(changes)
        result = await ResponseRunner(FakeModel(*[final(body)] * 4), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(report=report, evidence_digest=digest)
        traces.append(result["trace"])
        return result
    return respond


def test_a_reply_with_too_many_open_questions_keeps_the_models_pick_and_says_what_was_dropped(s, monkeypatch):
    traces: list = []
    monkeypatch.setattr(deps, "run_live_response", respond_with(traces))
    s.system.failures(ATTACKER, 6, user="dana")
    made = analyze(s)["response"]["proposal"]
    assert made["action"] == "disable_account" and made["target"] == "dana"  # the model's pick, not trusted code's
    assert made.get("selected_by") != "application" and "fixed_order" not in made
    assert made["open_questions"] == QUESTIONS[:MAX_QUESTIONS] and made["questions_dropped"] == 3
    assert made["gate"]["outcome"] == "approval"  # the Policy Gate judges it as any other: a person decides
    dropped = [entry for entry in traces[0] if entry.get("stage") == "questions_dropped"]
    assert dropped == [{"stage": "questions_dropped", "kept": 8, "dropped": 3}]
    assert steps.trace_words("response", dropped[0]) == [
        "its reply listed 11 open questions: the first 8 were kept and 3 dropped, and its pick stands"]
    incident = s.browser.get(f"/api/incidents/{made['incident_id']}").json()
    assert any("3 dropped" in step["text"] for step in incident.get("steps") or [])
    assert s.app.state.store.decision(made["proposal_id"])["questions_dropped"] == 3


def test_a_reply_with_too_many_questions_and_another_defect_is_still_refused(s, monkeypatch):
    traces: list = []
    monkeypatch.setattr(deps, "run_live_response", respond_with(traces, mission_impact=""))
    s.system.failures(ATTACKER, 6, user="dana")
    made = analyze(s)["response"]["proposal"]
    assert made.get("selected_by") == "application" and made.get("fixed_order")  # trusted code's own pick (D46)
    assert not any(entry.get("stage") == "questions_dropped" for entry in traces[0])
    assert s.app.state.store.decision(made["proposal_id"])["questions_dropped"] == 0
