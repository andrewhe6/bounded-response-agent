"""What the model sees (section H, H2a): each agent's input against docs/reference/model-inputs.md.

The range runs in process; the Mapper, Investigation and Response agents run with scripted replies, and every
request they make is kept. Each input's fields are the ones the page lists for that agent (a field it marks as
*when* or *on* may be absent), and no token of the system's, the dashboard's or a grant appears in any request.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

import mapper_run
import range_dashboard
from dashboard import tick
from fakes import FakeModel
from contract_dashboard import approve
from mapper_run import fake_mapper
from range_dashboard import r  # noqa: F401 - a fixture
from range_system import CONTROL_TOKEN, READ_TOKEN
from signin_dashboard import analyze
from webapp import deps

PAGE = (Path(__file__).resolve().parents[2] / "docs" / "reference" / "model-inputs.md").read_text(encoding="utf-8")
TASKS = {"Investigation agent": "Assess", "Response agent": "Independently review", "Mapper agent": "Name what"}


def documented(agent: str) -> tuple[set[str], set[str]]:
    """The fields the page lists for one agent, and those it marks as present only sometimes."""
    section = PAGE.split(f"## The {agent}\n", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| `([a-z_]+)` \| (.*) \|$", section, re.M)
    return {name for name, _ in rows}, {name for name, text in rows if text.startswith(("*When", "*On"))}


def sent(r, monkeypatch) -> list:
    made = []

    class Recording(FakeModel):
        def __init__(self, *responses) -> None:
            super().__init__(*responses)
            made.append(self)
    monkeypatch.setattr(range_dashboard, "FakeModel", Recording)
    monkeypatch.setattr(mapper_run, "FakeModel", Recording)
    monkeypatch.setattr(deps, "run_live_mapper", fake_mapper([]))
    tick(r.browser, r.app)
    r.system.routine_work(40)
    tick(r.browser, r.app)
    assert r.browser.post("/api/map/start", json={"map": True}).status_code == 202
    task = r.app.state.mapper_task
    if not task.done():
        r.browser.portal.call(lambda: task)
    r.system.launch("T1567")
    r.choice.update(action="block_destination", target="paste.example.test")
    analyze(r)
    return made  # each model the agents made, with its requests, now and later


def test_each_agent_sends_the_fields_the_page_lists(r, monkeypatch):
    requests = [request for model in sent(r, monkeypatch) for request in model.requests]
    inputs = [json.loads(request["input"]) for request in requests if isinstance(request["input"], str)]
    for agent, start in TASKS.items():
        found = [item for item in inputs if item.get("task", "").startswith(start)]
        assert found, f"no {agent} request"
        allowed, sometimes = documented(agent)
        assert set(found[0]) <= allowed, f"{agent} sends fields the page doesn't list: {set(found[0]) - allowed}"
        assert allowed - sometimes <= set(found[0]), f"the page lists fields {agent} doesn't send: " \
                                                     f"{allowed - sometimes - set(found[0])}"


def test_no_token_or_grant_is_ever_sent(r, monkeypatch):
    issued = []
    original = r.app.state.grants.issue

    async def issue(*args, **kwargs):  # every grant ID trusted code makes, to look for it after
        grant = await original(*args, **kwargs)
        issued.append(grant)
        return grant
    monkeypatch.setattr(r.app.state.grants, "issue", issue)
    made = sent(r, monkeypatch)
    execution = approve(r)  # a test's approval: a grant is issued and used, and the follow-up reads after it
    assert execution["status"] == "verified" and issued
    for item in r.app.state.dashboard.follow_ups:  # the settle period passes: the follow-up is due now
        item["due_at"] = datetime.now(timezone.utc).isoformat()
    analyze(r)  # the follow-up after the control: one more Investigation request
    requests = [request for model in made for request in model.requests]
    assert len(requests) >= 4  # the mapping, the analysis, and the follow-up after the control
    text = json.dumps(requests, default=str)
    for secret in (READ_TOKEN, CONTROL_TOKEN, r.app.state.dashboard_token, *[item for item in issued if item]):
        assert str(secret) not in text


def test_what_doesnt_change_between_calls_comes_first(r, monkeypatch):
    """SPEED-3b: each request puts the reviewed records first, in a fixed order, and the run's evidence last, so the
    provider's prompt cache can serve the prefix; model-inputs.md says so."""
    requests = [request for model in sent(r, monkeypatch) for request in model.requests]
    inputs = [json.loads(request["input"]) for request in requests if isinstance(request["input"], str)]
    investigation = next(item for item in inputs if item.get("task", "").startswith(TASKS["Investigation agent"]))
    response = next(item for item in inputs if item.get("task", "").startswith(TASKS["Response agent"]))
    assert list(investigation)[:3] == ["reference_catalog", "reference_records", "vetted_techniques"]
    assert list(investigation)[-1] in {"events", "follow_up"} and list(investigation).index("events") > 5
    assert list(response)[:4] == ["policy", "baseline", "reference_records", "exact_targets"]
    assert list(response)[-1] == "events"
    assert "prompt cache" in PAGE


def test_the_first_request_carries_the_evidence_so_no_tool_round_is_needed(r, monkeypatch):
    """SPEED-3a: the Investigation agent's first request holds the window's events (the flagged ones among them),
    every reviewed record and the environment, and offers no tool, so the usual analysis is one round."""
    models = sent(r, monkeypatch)
    first = next(model.requests[0] for model in models if model.requests and isinstance(model.requests[0]["input"], str)
                 and json.loads(model.requests[0]["input"]).get("task", "").startswith(TASKS["Investigation agent"]))
    shown = json.loads(first["input"])
    assert "tools" not in first and shown["events"]["events"] and shown["reference_records"] and shown["environment"]
    launched = {event["event_id"] for event in shown["events"]["events"] if event["event_type"] != "control_changed"}
    assert launched and len(next(model for model in models if model.requests[0] is first).requests) == 1
