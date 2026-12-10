"""The same from every place (Z2, D47): what a person can do on one system's dashboard works from the terminal,
and answering and asking from the hub, over the same routes, with the same checks and record.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from bounded_agent import cli, hub, systems, terminal
from bounded_agent.ask import Asker
from dashboard import log, tick
from product import paths
from product.runtime_store import RuntimeJournal
from signin_dashboard import analyze, ATTACKER, OTHER
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for, RECORD, waiting_disable
from webapp import deps

REPO = Path(__file__).resolve().parents[2]
YES, NO = Asker({}, interactive=False, assume_yes=True), Asker({}, interactive=False)


def audited(event_type):
    return [json.loads(entry["details"]) for entry in deps.RuntimeJournal().tail("audit", 50)
            if entry["event_type"] == event_type]


def finish(s, *names):
    for name in names or ("analysis_task", "executor_task"):
        task = getattr(s.app.state, name, None)
        if task is not None and not task.done():
            s.browser.portal.call(lambda: task)


@pytest.fixture
def say():
    said = []
    said_ = lambda line: said.append(line)  # noqa: E731
    said_.lines = said
    return said_


# ----- the terminal -----

def test_the_mode_is_shown_and_switched_with_its_source_in_the_audit(s, say):
    agent = agent_for(s)
    assert terminal.mode("signin", None, YES, say, agent=agent) == 0
    assert say.lines[0].startswith("signin: Bounded autonomy: ") and "rate_limit_logins" in say.lines[1]
    assert terminal.mode("signin", "observe", NO, say, agent=agent) == 1 and say.lines[-1] == "Left as it is."
    assert s.app.state.dashboard.autonomy_mode == "bounded_autonomy"
    assert terminal.mode("signin", "observe", YES, say, agent=agent) == 0 and say.lines[-1] == "signin is in Observe only."
    assert s.app.state.dashboard.autonomy_mode == "observe_only"
    assert terminal.mode("signin", "observe", YES, say, agent=agent) == 0 and "already in" in say.lines[-1]
    assert terminal.mode("signin", "bounded", YES, say, agent=agent) == 0
    assert [(item["to"], item["source"]) for item in audited("autonomy_mode_changed")] == [
        ("bounded_autonomy", "terminal"), ("observe_only", "terminal")]
    assert any(line.endswith("(switched from the terminal)") for line in log(s.browser, "agent"))


def test_a_mode_that_allows_more_applies_only_once_recorded(s, say, monkeypatch):
    agent = agent_for(s)
    terminal.mode("signin", "observe", YES, say, agent=agent)
    monkeypatch.setattr(RuntimeJournal, "append", lambda *_: (_ for _ in ()).throw(OSError("full")))
    assert terminal.mode("signin", "bounded", YES, say, agent=agent) == 1 and say.lines[-1].startswith("Not switched: ")
    assert s.app.state.dashboard.autonomy_mode == "observe_only"


def test_another_option_is_listed_and_chosen_then_approved(s, say):
    waiting_disable(s)
    agent = agent_for(s)
    assert terminal.choose("signin", None, None, say, agent=agent) == 0
    assert any(f"rate_limit_logins -> {ATTACKER}  (stops the activity" in line for line in say.lines)
    assert terminal.choose("signin", "lock_everything", None, say, agent=agent) == 1
    assert terminal.choose("signin", "rate_limit_logins", "203.0.113.99", say, agent=agent) == 1
    assert terminal.choose("signin", "rate_limit_logins", None, say, agent=agent) == 0
    made = s.browser.get("/api/response").json()["proposal"]
    assert made["selected_by"] == "operator" and made["action_id"] in say.lines[-1]
    assert audited("contract_operator_selected")[0]["source"] == "terminal"
    assert s.system.limits == {}  # chosen, not approved
    assert terminal.approve(made["action_id"], YES, say, found=[agent], sleep=lambda _: finish(s)) == 0
    assert s.system.limits == {ATTACKER: 3}


def test_several_targets_need_the_one_named(s, say):
    s.choice.update(action="disable_account", target="dana")
    tick(s.browser, s.app)
    s.system.failures(OTHER, 6, user="bob")
    s.system.failures(ATTACKER, 8)
    analyze(s)
    agent = agent_for(s)
    assert terminal.choose("signin", "rate_limit_logins", None, say, agent=agent) == 1
    assert say.lines[-1].startswith("Name one option and its --target: ")
    assert terminal.choose("signin", "rate_limit_logins", OTHER, say, agent=agent) == 0
    assert s.browser.get("/api/response").json()["proposal"]["target"] == OTHER


def test_nothing_to_choose_says_so(s, say):
    assert terminal.choose("signin", None, None, say, agent=agent_for(s)) == 1 and "no proposal waits" in say.lines[0]


def test_an_analysis_is_started_and_its_outcome_printed(s, say):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    s.choice.update(action="disable_account", target="dana")
    tick(s.browser, s.app)  # flagged, not yet settled
    assert terminal.analyze("signin", say, agent=agent_for(s), sleep=lambda _: finish(s)) == 0
    assert say.lines[0] == "signin: an analysis started: Investigation, then Response."
    assert any(line.startswith("Investigation: Needs review (") for line in say.lines)
    assert "Response: disable_account -> dana; the gate: approval" in say.lines
    assert any("answer: bounded-agent approve OP-" in line for line in say.lines)
    assert any("you started an analysis from the terminal" in line for line in log(s.browser, "agent"))


def test_an_analysis_that_cant_start_says_why(s, say):
    s.browser.post("/api/agent/pause", json={"paused": True})
    assert terminal.analyze("signin", say, agent=agent_for(s)) == 1
    assert say.lines == ["Not started: This instance is disabled: enable it to analyze."]


def test_only_starting_an_analysis(s, say):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    assert terminal.analyze("signin", say, agent=agent_for(s), wait=False) == 0 and len(say.lines) == 1
    finish(s)


def test_the_system_is_mapped_again_after_a_yes(s, say, monkeypatch):
    async def mapper(client, progress, budget):
        return {"status": "model_unavailable", "message": "The Mapper model request failed or timed out."}
    monkeypatch.setattr(deps, "run_live_mapper", mapper)
    tick(s.browser, s.app)
    agent = agent_for(s)
    assert terminal.map_again("signin", NO, say, agent=agent) == 1 and say.lines == ["Nothing was mapped."]
    assert terminal.map_again("signin", YES, say, agent=agent, sleep=lambda _: finish(s, "mapper_task")) == 1
    assert say.lines[-1] == "signin: model_unavailable: The Mapper model request failed or timed out."
    assert any("you asked the Mapper agent to map the system from the terminal" in line for line in log(s.browser, "agent"))


def test_the_watch_is_switched_and_audited(s, say, monkeypatch):
    agent = agent_for(s)
    assert terminal.watch("signin", None, say, agent=agent) == 0 and say.lines[-1].startswith("signin: the watch is on.")
    assert terminal.watch("signin", "off", say, agent=agent) == 0 and s.app.state.watch.enabled is False
    assert say.lines[-1].startswith("signin: the watch is off.")
    assert audited("watch_switched") == [{"on": False, "by": "operator", "source": "terminal"}]
    assert terminal.watch("signin", "on", say, agent=agent) == 0 and s.app.state.watch.enabled is True
    assert say.lines[-1] == "signin: the watch is on. Scanning goes on at the next scan."  # found live
    monkeypatch.setattr(RuntimeJournal, "append", lambda *_: (_ for _ in ()).throw(OSError("full")))
    assert terminal.watch("signin", "off", say, agent=agent) == 1  # watching less happens only once recorded
    assert s.app.state.watch.enabled is True


def test_the_rates_are_learned_again_after_a_yes(s, say):
    agent = agent_for(s)
    assert terminal.relearn("signin", NO, say, agent=agent) == 1 and say.lines == ["The learned rates stay."]
    assert terminal.relearn("signin", YES, say, agent=agent) == 0
    assert audited("detection_relearned")[0]["source"] == "terminal"


def test_what_can_be_undone_is_listed_and_asked_for_by_its_event(s, say):
    from signin_system import CONTROL_TOKEN
    agent = agent_for(s)
    assert terminal.undo("signin", say, found=[agent]) == 0 and say.lines == ["signin: nothing can be undone or repaired now."]
    tick(s.browser, s.app)
    body = {"operation_id": "OP-00000000EE01", "target": "bob", "run_id": s.system.contract.run_id, "parameters": {}}
    assert s.system.contract.handle("POST", "/controls/disable_account", {"Authorization": f"Bearer {CONTROL_TOKEN}"},
                                    json.dumps(body).encode())[0] == 200
    tick(s.browser, s.app)
    (row,) = s.browser.get("/api/rollback").json()["candidates"]
    say.lines.clear()
    assert terminal.undo("signin", say, found=[agent]) == 0
    assert say.lines == [f"signin  {row['key']}  disable_account on bob, applied outside Bounded Response",
                         f"  ask: bounded-agent undo signin {row['key']}"]
    assert terminal.undo("signin", say, found=[agent], key="sgn-999999") == 1
    assert terminal.undo("signin", say, found=[agent], key=row["key"]) == 0
    made = s.browser.get("/api/rollback").json()["proposal"]
    assert made["rollback_id"] in say.lines[-1] and made["proposed_by"] == "operator"
    assert terminal.approve(made["rollback_id"], YES, say, found=[agent], sleep=lambda _: finish(s, "rollback_task")) == 0
    assert s.system.disabled == set()
    assert terminal.undo("elsewhere", say, found=[agent]) == 1 and "No running instance is named elsewhere" in say.lines[-1]


def test_every_button_of_the_dashboard_has_a_command(s):
    """The done-when: each route the page posts to is one a terminal command posts to (or a click of its own)."""
    def posted(*files):
        text = "".join((REPO / name).read_text(encoding="utf-8") for name in files)
        return set(re.findall(r"post\('(/api/[a-z/-]+)'", text)) | set(re.findall(r'"POST", "(/api/[a-z/-]+)"', text))
    page = posted("webapp/static/app.js", "webapp/static/tabs/system.js", "webapp/static/places.js",
                  "webapp/static/policy.js", "webapp/static/yourturn.js")
    commands = posted("bounded_agent/terminal.py", "bounded_agent/terminal_requests.py", "bounded_agent/pausing.py",
                      "bounded_agent/terminal_views.py")
    assert page and page <= commands, page - commands
    # And each POST route there is has one of the two.
    routes = {route.path for route in s.app.state.dashboard.routes() if "POST" in (route.methods or ())}
    # the page approves and executes in one step, as approve does; and signing in and out is a page's own (TRUST-1):
    # the terminal acts as the computer's own operator
    assert routes - {"/api/executor/start", "/api/sign-in", "/api/sign-out"} <= commands


def test_the_command_line_offers_them(capsys):
    parsed = cli.parser().parse_args
    assert parsed(["mode", "signin", "observe", "--yes"]).mode == "observe"
    assert parsed(["choose", "signin", "disable_account", "--target", "dana"]).target == "dana"
    assert parsed(["analyze", "signin", "--no-wait"]).no_wait is True
    assert parsed(["watch", "signin", "off"]).switch == "off" and parsed(["relearn", "signin"]).system == "signin"
    assert parsed(["undo", "signin", "sgn-000001"]).key == "sgn-000001" and parsed(["undo", "OP-1"]).key is None
    with pytest.raises(SystemExit):
        parsed(["mode", "signin", "everything"])


def test_a_system_that_isnt_running_says_so(monkeypatch, capsys):
    monkeypatch.setattr(systems, "load", lambda name: RECORD)
    monkeypatch.setattr(terminal, "connect", lambda record: None)
    for command in (["mode", "signin"], ["choose", "signin"], ["analyze", "signin"], ["map", "signin"],
                    ["watch", "signin"], ["relearn", "signin"], ["undo", "signin"]):
        monkeypatch.setenv(paths.SYSTEM_ENV, "")
        assert cli.main(command) == 1
        assert "its instance isn't running here" in capsys.readouterr().out


def test_an_undo_of_what_is_neither_an_id_nor_a_name_is_refused(s, say):
    for odd in ("../x", "RBK-ABCDEF", "Not A Name"):
        assert terminal.undo(odd, say, found=[agent_for(s)]) == 1 and "can be undone now" in say.lines[-1]


# ----- the hub -----

@pytest.fixture
def page(s, tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    record = systems.Attached(system="alpha", kind="url", read_url="http://127.0.0.1:8780",
                              control_url="http://127.0.0.1:8780", port=8001)
    systems.save(record)
    agent = agent_for(s, source="hub")
    agent.record = record
    the_hub = hub.Hub(8100, connect=lambda record: agent)
    with TestClient(hub.create_app(the_hub), base_url="http://127.0.0.1:8100") as browser:
        browser.headers["X-Hub-Token"] = the_hub.token
        yield browser


def row(page):
    (found,) = page.get("/api/systems").json()["systems"]
    return found


def test_the_hub_switches_the_mode(s, page):
    assert page.post("/api/mode", json={"system": "alpha", "mode": "approval_only"}).json()["message"] == "alpha is in Approval only."
    assert row(page)["mode"] == "approval_only" and audited("autonomy_mode_changed")[0]["source"] == "hub"
    for bad in ({"system": "alpha"}, {"system": "alpha", "mode": "everything"}, {"system": "alpha", "mode": "approval_only", "x": "1"}):
        assert page.post("/api/mode", json=bad).status_code == 400


def test_the_hub_chooses_another_option_exactly_as_it_shows_it(s, page):
    waiting_disable(s)
    option = next(item for item in row(page)["options"] if item["action"] == "rate_limit_logins")
    body = {"system": "alpha", **{key: option[key] for key in ("proposal_id", "action", "target")}}
    assert page.post("/api/choose", json={**body, "proposal_id": "DEC-NOTTHEONE"}).status_code == 409
    assert page.post("/api/choose", json=body).status_code == 200
    (waiting,) = row(page)["waiting"]
    assert waiting["action"] == "rate_limit_logins" and s.system.limits == {}
    assert page.post("/api/answer", json={"system": "alpha", "id": waiting["id"], "choice": "approve"}).status_code == 200


def test_the_hub_starts_an_analysis_and_a_mapping(s, page, monkeypatch):
    async def mapper(client, progress, budget):
        return {"status": "model_unavailable", "message": "down"}
    monkeypatch.setattr(deps, "run_live_mapper", mapper)
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    tick(s.browser, s.app)
    assert page.post("/api/analyze", json={"system": "alpha"}).json() == {"system": "alpha", "message": "An analysis started."}
    finish(s)
    assert any("you started an analysis from the hub" in line for line in log(s.browser, "agent"))
    assert page.post("/api/map", json={"system": "alpha"}).status_code == 200
    finish(s, "mapper_task")
    assert row(page)["mapping"] is False and row(page)["analyzing"] is False


def test_the_hub_asks_for_an_undo(s, page):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    tick(s.browser, s.app)
    (item,) = row(page)["undo"]
    assert item["ends_at"] and item["reverses"] == "rate_limit_logins"
    body = {"system": "alpha", **{key: item[key] for key in ("key", "action", "target")}}
    assert page.post("/api/undo", json={**body, "target": "203.0.113.1"}).status_code == 409
    assert page.post("/api/undo", json=body).status_code == 200
    (waiting,) = row(page)["waiting"]
    assert waiting["where"] == "undo" and s.system.limits == {ATTACKER: 3}  # it waits for approval


def test_the_hub_shows_the_notification_channels_and_tries_them_with_the_terminals_lines(s, page):
    reply = page.post("/api/notify/status", json={"system": "alpha"})
    assert reply.status_code == 200 and "no channel is set up" in reply.json()["message"]
    reply = page.post("/api/notify/test", json={"system": "alpha"})
    assert reply.status_code == 409 and "[notify]" in reply.json()["error"]
    assert page.post("/api/notify/test", json={"system": "alpha", "channel": "all"}).status_code == 400


@pytest.mark.parametrize("path", ["/api/mode", "/api/choose", "/api/undo", "/api/analyze", "/api/map", "/api/dismiss",
                                  "/api/observe", "/api/notify/test", "/api/notify/status"])
def test_every_hub_route_needs_its_token_its_host_and_a_listed_system(s, page, path):
    body = {"system": "gamma", "mode": "approval_only", "proposal_id": "DEC-1", "action": "a", "target": "t", "key": "k", "id": "i",
            "end": "end_wait"}
    wanted = {"/api/mode": ("mode",), "/api/choose": ("proposal_id", "action", "target"), "/api/undo": ("key", "action", "target"),
              "/api/dismiss": ("id",), "/api/observe": ("end",)}.get(path, ())
    body = {key: body[key] for key in ("system", *wanted)}
    assert page.post(path, json=body, headers={"X-Hub-Token": "wrong"}).status_code == 403
    assert page.post(path, json=body, headers={"Host": "evil.example"}).status_code == 403
    assert page.post(path, json=body, headers={"Origin": "http://evil.example"}).status_code == 403
    assert page.post(path, json=body).status_code == 404  # not a listed system
    assert page.post(path, json=[]).status_code == 400 and page.post(path, content=b"{").status_code == 400


def test_an_escalation_is_listed_and_cleared_from_the_terminal_and_the_hub(s, say, page):
    """OPT-5 (D82): what changes nothing is in force shows in each place, and a person ends it from each."""
    tick(s.browser, s.app)
    s.choice.update(action="escalate", target="")
    s.system.failures(ATTACKER, 6)
    analyze(s)
    agent = agent_for(s)
    assert terminal.observe("signin", None, None, say, agent=agent) == 0 and "Escalated: " in say.lines[-1]
    (item,) = row(page)["observing"]["escalated"]
    assert page.post("/api/observe", json={"system": "alpha", "end": "everything"}).status_code == 400
    assert page.post("/api/observe", json={"system": "alpha", "end": "clear_escalation",
                                           "incident": item["incident"]}).status_code == 200
    assert row(page)["observing"]["escalated"] == []
    assert terminal.observe("signin", "clear_escalation", None, say, agent=agent) == 1  # nothing left to clear
    assert terminal.observe("signin", None, None, say, agent=agent) == 0 and "nothing is being" in say.lines[-1]
    assert cli.parser().parse_args(["observe", "signin", "--end", "end_wait"]).end == "end_wait"
