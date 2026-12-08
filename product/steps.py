"""The agents' steps (decision D70, task DASH-2): what trusted code records of each agent's work, in words.

Each step is {"at", "agent", "text"}: one of the loop's roles, and one plain sentence of at most MAX_TEXT
characters. The words come from what trusted code already records (the Investigation and Response agents' traces,
the Policy Gate's outcome, the automatic checks, the operations journal and the verification), so showing them asks
for no model call and no token, and no agent is asked to write reasoning of its own. A model's own text among them (a
fact, an explanation, a rationale) is untrusted data: a page shows it as text, never as markup. No prompt, skill text,
secret, token, grant or scenario label is ever put in a step: only names, counts, outcomes and the model's accepted
words.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

AGENTS = ("detection", "investigation", "response", "gate", "executor")
MAX_TEXT = 240
MAX_ARGS = 3
MAX_QUOTED = 160


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def step(agent: str, text: str, at: str | None = None) -> dict[str, Any] | None:
    """One bounded step, or None for an unknown agent or no words."""
    words = " ".join(str(text).split())[:MAX_TEXT]
    if agent not in AGENTS or not words:
        return None
    return {"at": at or now_utc(), "agent": agent, "text": words}


def quoted(value: Any) -> str:
    """A model's own words, cut short and marked as theirs; never markup (the page writes text nodes)."""
    words = " ".join(str(value or "").split())
    return f"“{words[:MAX_QUOTED]}{'…' if len(words) > MAX_QUOTED else ''}”"


def _arguments(arguments: Any) -> str:
    if type(arguments) is not dict or not arguments:
        return ""
    shown = [f"{key} {str(value)[:40]}" for key, value in list(arguments.items())[:MAX_ARGS]]
    return f" ({', '.join(shown)})"


def _count(result: Any) -> str:
    if type(result) is not dict:
        return ""
    if type(result.get("events")) is list:
        total = result.get("total_matching")
        return f": {len(result['events'])} event(s)" + (f" of {total}" if type(total) is int else "")
    if result.get("status") not in (None, "ok"):
        return f": {str(result['status'])[:40]}"
    return ""


def trace_words(agent: str, entry: dict[str, Any]) -> list[str]:
    """The words for one entry of an agent's trace (product/investigation.py, product/response.py); [] for an entry
    with nothing a person needs (its full trace stays in the agent's own state)."""
    stage, report = entry.get("stage"), agent == "investigation"
    who = "the model" if entry.get("selected_by") == "model" else "trusted code"
    if stage == "skills":
        return [f"given the skills {', '.join(str(name) for name in (entry.get('skills') or [])[:8]) or 'none'}"]
    if stage == "skills_unavailable":
        return ["its skills couldn't be read, so no model is called"]
    if stage == "techniques":
        seen = ", ".join(str(item) for item in (entry.get("seen") or [])[:6])
        return [f"the reviewed rules tagged it as consistent with {seen}" if seen else
                "no reviewed rule tagged a technique"]
    if stage == "tool_result":
        return [f"{who} read {entry.get('tool')}{_arguments(entry.get('arguments'))}{_count(entry.get('result'))}"]
    if stage == "model_request":
        return [f"model round {entry.get('round')} asked ({entry.get('model') or 'the model'})"]
    if stage == "model_reply":
        seconds = entry.get("seconds")
        return [f"model round {entry.get('round')} answered" + (f" in {seconds:.1f} s"
                                                                 if isinstance(seconds, (int, float)) else "")]
    if stage == "budget_exhausted":  # FINAL-02: the system's budget for the day, or the analysis's own
        return ["today's model budget was spent" if entry.get("budget") == "day"
                else "the analysis's model budget was spent"]
    if stage in ("report_rejected", "proposal_rejected"):
        what = "its report" if report else "its reply"
        words = f"{what} was refused: {str(entry.get('reason') or 'it broke a check')[:140]}"
        return [words + ("; a correction was asked for" if entry.get("retrying") else "")]
    if stage == "report_accepted":
        review = "it needs the Response agent's review" if entry.get("response_review") else "no Response review needed"
        return [f"its report was accepted: risk {entry.get('risk_level')}; {review}"]
    if stage == "tool_rejected":
        return [f"it asked for a tool it wasn't offered ({entry.get('tool')}); refused"]
    if stage in ("precedents_unavailable", "techniques_unavailable"):
        return [f"the {'decision history' if stage.startswith('precedents') else 'vetted techniques'} couldn't be read"]
    if stage == "questions_dropped":  # FINAL-05
        return [f"its reply listed {int(entry.get('kept') or 0) + int(entry.get('dropped') or 0)} open questions: the "
                f"first {entry.get('kept')} were kept and {entry.get('dropped')} dropped, and its pick stands"]
    if stage == "citations_added":
        return [f"trusted code cited {', '.join(str(item) for item in (entry.get('reference_ids') or [])[:4])} for it"]
    if stage == "fixed_order":
        return [f"its reply couldn't be used ({str(entry.get('reason') or '')[:120]}): trusted code's own pick is "
                f"{entry.get('action')} -> {entry.get('target') or 'none'}"]
    if stage in ("proposal_accepted", "fixed_order_proposal"):
        return [f"its proposal {entry.get('proposal_id')} was accepted" if stage == "proposal_accepted" else
                f"trusted code's proposal {entry.get('proposal_id')} is ready"]
    if stage == "model_needed":
        return ["trusted code's checks disagree with a routine report, so the model reviews it"]
    if stage == "preflight_ready":
        seconds = entry.get("seconds")
        return ["its evidence, comparison, precedents and the gate's outcome for each option were ready, worked out "
                "while the Investigation agent ran" + (f" ({seconds:.2f} s)" if isinstance(seconds, (int, float)) else "")]
    if stage == "model_skipped":
        return ["no model call: the report needs no Response review"]
    if stage == "rethink_refused":
        return [f"the re-thought pick was refused: {str(entry.get('reason') or '')[:140]}"]
    return []


def report_words(report: dict[str, Any]) -> list[str]:
    """What the Investigation agent's accepted report says, its own words quoted: its assessment, up to three facts
    and its explanations. Never anything trusted code didn't accept."""
    out = [f"assessed: {quoted(report.get('assessment'))}"] if report.get("assessment") else []
    for fact in (report.get("facts") or [])[:3]:
        text = fact.get("statement") or fact.get("text") if type(fact) is dict else fact
        if text:
            out.append(f"fact: {quoted(text)}")
    for item in (report.get("explanations") or [])[:2]:
        if type(item) is dict and (item.get("explanation") or item.get("text")):
            kind = item.get("kind") or item.get("type") or "an explanation"
            out.append(f"{kind}: {quoted(item.get('explanation') or item.get('text'))}")
    return out


def proposal_words(proposal: dict[str, Any]) -> list[str]:
    """The Response agent's proposal: the option, and its rationale in its own words."""
    out = [f"proposes {proposal.get('action')} -> {proposal.get('target') or 'none'}"]
    given = proposal.get("rationale")
    rationale: dict[str, Any] = given if type(given) is dict else {}
    if rationale.get("why_this_option"):
        out.append(f"why: {quoted(rationale['why_this_option'])}")
    if rationale.get("leaves_open"):
        out.append(f"leaves open: {quoted(rationale['leaves_open'])}")
    return out
