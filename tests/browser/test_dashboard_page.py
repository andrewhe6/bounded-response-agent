"""The dashboard in a browser (DASH-1): it loads with no error and nothing its content security policy refuses,
and a request that waits is approved from the page, through its confirmation."""

from __future__ import annotations

from playwright.sync_api import expect

from signin_dashboard import ATTACKER


def test_the_page_loads_with_no_error(dash, page):
    page.goto(dash.url)
    expect(page.locator("#pipeline li")).to_have_count(8)  # the incident's steps, drawn by the page's modules
    expect(page.locator("#system-health")).not_to_have_text("Connecting…")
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
    """DASH-3 (D69): a request of the incident the Response agent is deciding shows greyed out, with why."""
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
    expect(inbox).to_contain_text("is still deciding this incident", timeout=15000)
    for name in ("Approve", "Reject"):
        expect(inbox.get_by_role("button", name=name)).to_be_disabled()
    gate.set()
    expect(inbox.get_by_role("button", name="Approve")).to_be_enabled(timeout=15000)
    assert page.problems == []


def test_the_terminals_commands_have_their_places_on_the_page(dash, page):
    """D71 (DASH-6): the watch's switch and the system check on the System tab, the four commands that stay in the
    terminal shown as text with why (never as a button), and the history's download."""
    page.goto(dash.url)
    page.locator("#tabs-panel > summary").click()
    page.get_by_role("tab", name="System").click()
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
    page.get_by_role("tab", name="History").click()
    with page.expect_download() as saved:
        page.get_by_role("button", name="Download the decisions (JSONL)").click()
    assert saved.value.suggested_filename == "signin-decisions.jsonl"
    assert page.problems == []
