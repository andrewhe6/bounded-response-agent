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
