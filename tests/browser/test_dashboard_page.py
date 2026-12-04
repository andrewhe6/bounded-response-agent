"""The dashboard in a browser (DASH-1): it loads with no error and nothing its content security policy refuses,
and a request that waits is approved from the page, through its confirmation. Its sidebar (DASH-10) moves between
views, one at a time, each named in the address."""

from __future__ import annotations

from playwright.sync_api import expect

from signin_dashboard import ATTACKER


def test_the_page_loads_with_no_error(dash, page):
    page.goto(dash.url)
    expect(page.locator("#pipeline li")).to_have_count(8)  # the incident's steps, drawn by the page's modules
    expect(page.locator("#system-health")).not_to_have_text("Connecting…")
    expect(page.locator('.side-nav a[data-view="now"]')).to_have_attribute("aria-current", "page")
    expect(page.locator("#pipeline")).to_be_hidden()  # no open incident: no empty stages
    assert page.problems == []


VIEWS = {"incidents": "Incidents", "history": "Decision history", "evidence": "Evidence", "activity": "Activity log",
         "audit": "Audit", "controls": "Controls", "policy": "Policy", "map": "Map", "model": "Model use",
         "connection": "Connection", "now": "Now"}


def test_the_sidebar_shows_one_view_at_a_time_and_the_address_names_it(dash, page):
    """DASH-10: each link of the sidebar shows its view alone and marks it; the address names it, so Back returns to
    the view before and a view can be linked; the Now link counts what waits for you."""
    page.goto(dash.url)
    for view, title in VIEWS.items():
        page.locator(f'.side-nav a[data-view="{view}"]').click()
        expect(page.locator(f"#view-{view}")).to_be_visible()
        expect(page.locator(f"#view-{view}-title")).to_have_text(title)
        expect(page.locator(".view:not([hidden])")).to_have_count(1)
        expect(page.locator(f'.side-nav a[data-view="{view}"]')).to_have_attribute("aria-current", "page")
        assert page.url.endswith(f"#{view}")
    page.go_back()
    expect(page.locator("#view-connection")).to_be_visible()
    page.goto(dash.url + "#policy")
    expect(page.locator("#view-policy")).to_be_visible()
    expect(page.locator("#mode-notes")).to_contain_text("Observe only")
    page.goto(dash.url + "#now")
    dash.tick()
    dash.choice.update(action="disable_account", target="dana")
    dash.system.failures(ATTACKER, 6)
    dash.tick()
    dash.tick()
    expect(page.locator("#nav-waiting")).to_have_text("1 waiting", timeout=15000)
    card = page.locator("#your-turn li.turn")
    expect(card).to_contain_text("Business cost")  # what it stops and costs, on the card itself
    card.get_by_text("Details: why, what it costs, every option").click()
    expect(card).to_contain_text("All options")  # its comparison, in its Details
    expect(page.locator("#response-body")).to_contain_text("it waits for you under Your turn")
    assert page.problems == []


def test_a_waiting_request_is_approved_from_the_page(dash, page):
    page.goto(dash.url)
    dash.tick()
    dash.choice.update(action="disable_account", target="dana")
    dash.system.failures(ATTACKER, 6)
    dash.tick()  # flagged
    dash.tick()  # settled: analyzed, and the disable waits for a person
    approve = page.get_by_role("button", name="Approve", exact=False).first
    approve.wait_for()
    approve.click()
    page.get_by_role("dialog").get_by_role("button", name="Approve").click()
    expect(page.locator("#outcome-body")).to_contain_text("verified", ignore_case=True, timeout=15000)
    assert dash.system.disabled == {"dana"}
    assert page.problems == []


def test_the_agents_steps_show_as_they_happen_and_a_models_text_stays_text(dash, page):
    """DASH-2 (D70): the steps panel lists each agent's steps; a model's words that look like markup are text."""
    page.goto(dash.url)
    dash.tick()
    dash.choice.update(assessment='<img src="x" id="injected"> Repeated failures from one client.')
    dash.system.failures(ATTACKER, 6)
    dash.tick()
    dash.tick()
    steps = page.locator("#agent-steps")
    expect(steps).to_contain_text("flagged by rule S1")
    expect(steps).to_contain_text("journal entry OP-")
    expect(steps).to_contain_text('<img src="x" id="injected">')  # shown, as text
    assert page.locator("#injected").count() == 0 and steps.locator("img").count() == 0
    assert page.problems == []


def test_no_button_decides_while_the_response_agent_works(dash, page, monkeypatch):
    """DASH-3 (D69): a request of the incident the Response agent is deciding can't be answered; DASH-11: it isn't
    offered at all until it can be, and one line says it will show."""
    import asyncio
    import threading

    from webapp import deps

    page.goto(dash.url)
    dash.tick()
    dash.choice.update(action="disable_account", target="dana")
    dash.system.failures(ATTACKER, 6)
    dash.tick()
    dash.tick()  # the disable waits for a person
    gate, original = threading.Event(), deps.run_live_response

    async def slow(*args):
        while not gate.is_set():
            await asyncio.sleep(0.05)
        return await original(*args)
    monkeypatch.setattr(deps, "run_live_response", slow)
    dash.choice.update(action="rate_limit_logins", target=ATTACKER)
    dash.system.failures(ATTACKER, 65, user="erin")  # the same incident goes on, and is decided again
    for _ in range(2):
        dash.run(dash.app.state.watch.tick())
    inbox = page.locator("#your-turn")
    expect(inbox).to_contain_text("once the Response agent is done deciding its incident", timeout=15000)
    for name in ("Approve", "Reject"):
        expect(inbox.get_by_role("button", name=name)).to_have_count(0)
    expect(page.locator("#nav-waiting")).to_be_hidden()  # nothing to answer yet
    gate.set()
    expect(inbox.get_by_role("button", name="Approve")).to_be_enabled(timeout=15000)
    assert page.problems == []


def test_the_terminals_commands_have_their_places_on_the_page(dash, page):
    """D71 (DASH-6): the watch's switch and the system check under System, Controls, the four commands that stay in the
    terminal shown as text with why (never as a button), and the history's download."""
    page.goto(dash.url)
    page.get_by_role("link", name="Controls").click()
    places = page.locator("#places")
    for command in ("bounded-agent setup", "bounded-agent serve signin", "bounded-agent history signin --reseal",
                    "bounded-agent demo attack"):
        expect(places).to_contain_text(command)
    assert places.get_by_role("button", name="demo attack").count() == 0
    page.get_by_role("button", name="Switch the watch off").click()
    expect(page.locator("#notices")).to_contain_text("The watch is off")
    assert dash.app.state.watch.enabled is False
    page.get_by_role("button", name="Check the system").click()
    expect(page.locator("#system-check-result")).to_contain_text("[OK]", timeout=15000)
    page.get_by_role("link", name="Decision history").click()
    with page.expect_download() as saved:
        page.get_by_role("button", name="Download the decisions (JSONL)").click()
    assert saved.value.suggested_filename == "signin-decisions.jsonl"
    assert page.problems == []
