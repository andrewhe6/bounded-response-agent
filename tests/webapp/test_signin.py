"""Sign-in and roles on a dashboard (TRUST-1, decision D77), over the sign-in test system.

With no operators listed, nothing changes. Once someone is listed, the page is the sign-in page until its viewer
signs in, every API route needs who it acts for, and a change needs its role: a viewer reads, an approver answers,
an admin changes the mode and the settings. The terminal acts as the computer's own operator, the hub as the one it
names; an answer records who gave it. A list that can't be read lets nobody in.
"""

from __future__ import annotations

import pytest

from product import operators
from signin_dashboard import s  # noqa: F401 - a fixture
from test_inbox import propose_a_disable
from webapp import routes

PASSWORDS = {"ada": "ada's long password", "bo": "bo's long password", "cy": "cy's long password"}


@pytest.fixture
def team(s, tmp_path, monkeypatch):
    """The dashboard of `s`, with three operators listed and no one signed in."""
    monkeypatch.setenv("BRA_CONFIG_DIR", str(tmp_path / "conf"))
    for name, role in (("ada", "admin"), ("bo", "approver"), ("cy", "viewer")):
        operators.add(name, role, PASSWORDS[name])
    return s


def sign_in(s, name):
    reply = s.browser.post("/api/sign-in", json={"name": name, "password": PASSWORDS[name]})
    assert reply.status_code == 200, reply.text
    return reply


def as_terminal(s, **headers):
    return {"X-Dashboard-Token": s.app.state.api_token, "X-Bounded-Source": "terminal", **headers}


def test_every_change_names_its_role_and_reads_need_a_viewer(s):
    posted = {route.path for route in s.app.state.dashboard.routes() if "POST" in (route.methods or ())}
    assert posted - routes.OPEN == set(routes.ROLES)  # a new POST route needs its row
    assert set(routes.ROLES.values()) <= {"approver", "admin"}
    assert routes.role_for("/api/overview", {"GET", "HEAD"}) == "viewer"
    assert routes.role_for("/api/not-listed", {"POST"}) == "admin"  # a change nobody named needs the most


def test_with_no_one_listed_the_page_and_its_routes_are_as_they_were(s):
    page = s.browser.get("/")
    assert page.status_code == 200 and 'name="operator" content=""' in page.text and "signin.js" not in page.text
    assert s.browser.get("/api/me").json() == {"signin": False, "operator": None, "role": None}
    assert s.browser.post("/api/watch", json={"enabled": False}).status_code == 200
    assert s.browser.post("/api/sign-in", json={"name": "ada", "password": "x" * 12}).status_code == 409


def test_once_someone_is_listed_the_page_asks_who_you_are(team):
    s = team
    page = s.browser.get("/")
    assert page.status_code == 200 and "signin.js" in page.text and "app.js" not in page.text
    assert s.app.state.dashboard_token in page.text and page.headers["content-security-policy"] == routes.CSP
    for path in ("/api/overview", "/api/inbox"):
        reply = s.browser.get(path)
        assert reply.status_code == 401 and reply.json()["signin"] is True
    assert s.browser.post("/api/watch", json={"enabled": False}).status_code == 401
    assert s.browser.get("/static/signin.js").status_code == 200


def test_a_wrong_password_signs_no_one_in_and_the_right_one_sets_a_strict_cookie(team):
    s = team
    wrong = s.browser.post("/api/sign-in", json={"name": "bo", "password": "not bo's password"})
    assert wrong.status_code == 401 and "set-cookie" not in wrong.headers
    assert s.browser.post("/api/sign-in", json={"name": "bo"}).status_code == 400
    reply = sign_in(s, "bo")
    cookie = reply.headers["set-cookie"]
    assert cookie.startswith("bra_session_8000=") and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert reply.json() == {"operator": "bo", "role": "approver"}
    page = s.browser.get("/")
    assert "app.js" in page.text and 'name="operator" content="bo (approver)"' in page.text
    assert s.browser.get("/api/overview").status_code == 200
    assert s.browser.get("/api/me").json() == {"signin": True, "operator": "bo", "role": "approver"}


def test_sign_in_needs_the_pages_token(team):
    s = team
    reply = s.browser.post("/api/sign-in", json={"name": "bo", "password": PASSWORDS["bo"]},
                           headers={"X-Dashboard-Token": "wrong"})
    assert reply.status_code == 403 and "set-cookie" not in reply.headers


def test_a_viewer_reads_and_is_refused_every_change(team):
    s = team
    sign_in(s, "cy")
    assert s.browser.get("/api/overview").status_code == 200
    for path, body in (("/api/inbox/dismiss", {"action_id": "all"}), ("/api/watch", {"enabled": False}),
                       ("/api/autonomy", {"mode": "observe_only"}), ("/api/analysis/start", {"minutes": 60})):
        reply = s.browser.post(path, json=body)
        assert reply.status_code == 403 and "cy (viewer) doesn't have it" in reply.json()["error"], path
    assert s.app.state.store.get_setting("autonomy_mode") != "observe_only"


def test_an_approver_answers_and_an_admin_changes_the_mode(team):
    s = team
    sign_in(s, "bo")
    assert s.browser.post("/api/inbox/dismiss", json={"action_id": "all"}).status_code == 200
    refused = s.browser.post("/api/autonomy", json={"mode": "approval_only"})
    assert refused.status_code == 403 and "the admin role" in refused.json()["error"]
    s.browser.post("/api/sign-out", json={})
    sign_in(s, "ada")
    assert s.browser.post("/api/autonomy", json={"mode": "approval_only"}).status_code == 200
    from webapp import deps
    switched = [item for item in deps.RuntimeJournal().tail("audit", 20) if item.get("operator") == "ada (admin)"]
    assert switched, "the mode change names who made it"


def test_an_answer_records_who_gave_it(team):
    s = team
    sign_in(s, "bo")
    made = propose_a_disable(s)  # the watch's own work names no one
    reply = s.browser.post("/api/response/review", json={**{key: made[key] for key in ("proposal_id", "action", "target")},
                                                         "choice": "reject"})
    assert reply.status_code == 200, reply.text
    incident = s.browser.get(f"/api/incidents/{s.app.state.incidents.current['incident_id']}").json()
    people = [entry for entry in incident["timeline"] if entry.get("role") == "person"]
    assert people and people[-1]["operator"] == "bo (approver)" and people[-1]["source"] == "dashboard"
    assert not [entry for entry in incident["timeline"] if entry.get("role") != "person" and "operator" in entry]
    record = next(item for item in s.app.state.store.decisions() if item.get("answer"))
    assert record["answer"]["operator"] == "bo (approver)" and record["answer"]["choice"] == "rejected"
    report = s.browser.get(f"/api/incidents/{incident['incident_id']}/report?format=md").text
    assert "by bo (approver) from the dashboard" in report  # USE-3's report names them too


def test_signing_out_and_a_new_password_end_the_session(team):
    s = team
    sign_in(s, "bo")
    s.browser.post("/api/sign-out", json={})
    assert s.browser.get("/api/overview").status_code == 401
    sign_in(s, "bo")
    operators.set_password("bo", "bo's new long password")
    assert s.browser.get("/api/overview").status_code == 401
    assert "signin.js" in s.browser.get("/").text


def test_the_terminal_acts_as_the_computers_own_operator(team):
    s = team
    s.browser.cookies.clear()
    assert s.browser.post("/api/watch", json={"enabled": False}, headers=as_terminal(s)).status_code == 200  # ada
    operators.set_local("cy")
    reply = s.browser.post("/api/watch", json={"enabled": True}, headers=as_terminal(s))
    assert reply.status_code == 403 and "cy (viewer)" in reply.json()["error"]
    assert s.browser.get("/api/overview", headers=as_terminal(s)).status_code == 200


def test_the_hub_acts_as_the_operator_it_names_whose_role_is_checked_here(team):
    s = team
    s.browser.cookies.clear()
    hub = {"X-Dashboard-Token": s.app.state.api_token, "X-Bounded-Source": "hub"}
    unnamed = s.browser.post("/api/inbox/dismiss", json={"action_id": "all"}, headers=hub)
    assert unnamed.status_code == 401 and unnamed.json()["signin"] is False
    assert s.browser.post("/api/inbox/dismiss", json={"action_id": "all"},
                          headers={**hub, "X-Bounded-Operator": "bo"}).status_code == 200
    assert s.browser.post("/api/inbox/dismiss", json={"action_id": "all"},
                          headers={**hub, "X-Bounded-Operator": "cy"}).status_code == 403
    assert s.browser.post("/api/inbox/dismiss", json={"action_id": "all"},
                          headers={**hub, "X-Bounded-Operator": "nobody"}).status_code == 401
    page_token_as_hub = {"X-Dashboard-Token": s.app.state.dashboard_token, "X-Bounded-Source": "hub",
                         "X-Bounded-Operator": "ada"}
    assert s.browser.post("/api/watch", json={"enabled": False}, headers=page_token_as_hub).status_code == 403


def test_a_list_that_cant_be_read_lets_nobody_in(team):
    s = team
    sign_in(s, "ada")
    operators.path().write_text("{damaged", encoding="utf-8")
    assert s.browser.get("/").status_code == 503
    reply = s.browser.get("/api/overview")
    assert reply.status_code == 503 and "can't be read" in reply.json()["error"]
    assert s.browser.post("/api/watch", json={"enabled": False}, headers=as_terminal(s)).status_code == 503


def test_another_ports_session_isnt_this_ones(team):
    s = team
    token, _, _ = operators.Sessions(operators.Roster()).sign_in("ada", PASSWORDS["ada"])
    s.browser.cookies.set("bra_session_8001", token)
    assert s.browser.get("/api/overview").status_code == 401
    s.browser.cookies.set("bra_session_8000", token)  # a session another process made isn't one here either
    assert s.browser.get("/api/overview").status_code == 401
