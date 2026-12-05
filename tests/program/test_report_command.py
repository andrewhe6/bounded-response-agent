"""USE-3: `bounded-agent report <system> [<incident>]` and the dashboard's download write the same report of an
incident: here the sign-in app's, whose request a person rejected from the terminal with a reason."""

from __future__ import annotations

import json

from bounded_agent import terminal, terminal_views
from bounded_agent.ask import Asker
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for, waiting_disable

YES = Asker({}, interactive=False, assume_yes=True)


def rejected_incident(s) -> str:
    action_id = waiting_disable(s)
    assert terminal.reject(action_id, YES, lambda line: None, reason="Dana is travelling.", found=[agent_for(s)]) == 0
    return s.browser.get("/api/incidents").json()["incidents"][0]["incident_id"]


def test_the_page_downloads_the_report_as_markdown_or_json(s):
    incident = rejected_incident(s)
    page = s.browser.get(f"/api/incidents/{incident}/report?format=md")
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/markdown")
    assert f'filename="signin-{incident}-report.md"' in page.headers["content-disposition"]
    text = page.text
    assert text.startswith(f"# Incident {incident}") and "## Decisions" in text
    assert "rejected by a person from the terminal" in text and "Dana is travelling." in text
    data = s.browser.get(f"/api/incidents/{incident}/report?format=json").json()
    (decided,) = [item for item in data["decisions"] if item["answer"]]
    assert decided["chosen"]["action"] == "disable_account" and decided["answer"]["source"] == "terminal"
    assert data["flagged"]["events"] and data["in_effect"] == []
    assert data["investigation"] and data["investigation"][0]["assessment"]  # USE-4's live check: it read none
    assert s.browser.get(f"/api/incidents/{incident}/report?format=pdf").status_code == 400
    assert s.browser.get("/api/incidents/INC-NOTTHERE/report").status_code == 404
    assert s.browser.get(f"/api/incidents/{incident}/report", headers={"X-Dashboard-Token": "wrong"}).status_code == 403


def test_the_command_prints_the_newest_incidents_report_or_writes_one(s, tmp_path):
    incident = rejected_incident(s)
    said: list[str] = []
    assert terminal_views.report("signin", None, said.append, agent=agent_for(s)) == 0
    assert said[0].startswith(f"# Incident {incident}")
    page = s.browser.get(f"/api/incidents/{incident}/report?format=md").text.splitlines()
    # the same lines as the page's download, but for the time each was written
    assert [line for line in said if not line.startswith("Written ")] == [line for line in page if not line.startswith("Written ")]
    out = tmp_path / "report.json"
    assert terminal_views.report("signin", incident, said.append, as_json=True, output=out, agent=agent_for(s)) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["incident"]["incident_id"] == incident
    assert terminal_views.report("signin", "INC-NOTTHERE", said.append, agent=agent_for(s)) == 1
