"""USE-6: the sign-in app in process. A flag, a model call, a rejected request and a mark each add to the day's counts as
they happen; the dashboard's route, the terminal and the hub show the same numbers; and RUN-1's pruning of the records
leaves the counts in place."""

from __future__ import annotations

from bounded_agent import hub, terminal, terminal_views
from bounded_agent.ask import Asker
from product.integration_settings import StorageSettings
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import RECORD, agent_for, waiting_disable

YES = Asker({}, interactive=False, assume_yes=True)


def test_what_happens_is_counted_and_shown_alike_in_every_place(s):
    action_id = waiting_disable(s)
    assert terminal.reject(action_id, YES, lambda line: None, reason="travelling", found=[agent_for(s)]) == 0
    data = s.browser.get("/api/trends?days=7").json()
    assert data["available"] and len(data["days"]) == 7
    totals = data["totals"]
    assert sum(totals["flags"].values()) >= 1
    assert totals["ended"]["rejected"] == 1 and totals["times"]["to_answer"] is not None
    assert totals["model"]["calls"] >= 1 and totals["model"]["tokens"] > 0
    said: list[str] = []
    assert terminal_views.trends("signin", 7, said.append, agent=agent_for(s)) == 0
    assert any(line.startswith("requests: ") and "rejected 1" in line for line in said)
    row = hub.describe(RECORD, agent_for(s, source="hub"))
    assert row["trends"]["totals"] == totals
    assert s.browser.get("/api/trends?days=0").status_code == 400
    assert s.browser.get("/api/trends?days=abc").status_code == 400
    assert terminal_views.trends("signin", 91, said.append, agent=agent_for(s)) == 1


def test_pruning_old_records_leaves_their_days_counts(s):
    action_id = waiting_disable(s)
    assert terminal.reject(action_id, YES, lambda line: None, found=[agent_for(s)]) == 0
    before = s.browser.get("/api/trends").json()["totals"]
    store = s.app.state.dashboard.store
    store.limits = StorageSettings(incidents_kept=0, incident_days=0, requests_kept=0, request_days=0)
    assert store.prune()["requests"] >= 1  # the rejected request's record is gone
    assert s.browser.get("/api/trends").json()["totals"] == before
