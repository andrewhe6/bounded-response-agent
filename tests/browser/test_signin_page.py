"""Sign-in in a browser (TRUST-1, decision D77): with operators listed, the dashboard's address shows the sign-in page,
under the same content security policy and with nothing it refuses; a wrong password says so; the right one shows
the dashboard with who is signed in; a viewer's change is refused with why; Sign out returns to the sign-in page."""

from __future__ import annotations

from playwright.sync_api import expect

from product import operators

PASSWORDS = {"ada": "ada's long password", "cy": "cy's long password"}


def team(tmp_path, monkeypatch):
    monkeypatch.setenv("BRA_CONFIG_DIR", str(tmp_path / "conf"))
    operators.add("ada", "admin", PASSWORDS["ada"])
    operators.add("cy", "viewer", PASSWORDS["cy"])


def sign_in(page, name, password):
    page.fill("#signin-name", name)
    page.fill("#signin-password", password)
    page.click("#signin-form button")


def test_the_dashboard_asks_who_you_are_and_shows_them(dash, page, tmp_path, monkeypatch):
    team(tmp_path, monkeypatch)
    page.goto(dash.url)
    expect(page.locator("#signin-form")).to_be_visible()
    expect(page.locator("#signin-name")).to_be_focused()
    sign_in(page, "ada", "not the password at all")
    expect(page.locator("#signin-message")).to_contain_text("don't match a listed operator")
    expect(page.locator("#signin-password")).to_have_value("")
    sign_in(page, "ada", PASSWORDS["ada"])
    expect(page.locator("#operator-line")).to_have_text("Signed in as ada (admin)")
    expect(page.locator("#system-health")).not_to_have_text("Connecting…")
    page.locator("#sign-out").click()
    expect(page.locator("#signin-form")).to_be_visible()
    assert page.problems == [] or all("401" in problem for problem in page.problems), page.problems


def test_a_viewer_reads_and_a_change_is_refused_with_why(dash, page, tmp_path, monkeypatch):
    team(tmp_path, monkeypatch)
    page.goto(dash.url)
    sign_in(page, "cy", PASSWORDS["cy"])
    expect(page.locator("#operator-line")).to_have_text("Signed in as cy (viewer)")
    page.goto(dash.url + "#history")
    expect(page.locator("#view-history")).to_be_visible()
    status = page.evaluate("""async () => {
        const token = document.querySelector('meta[name="dashboard-token"]').content;
        const reply = await fetch('/api/watch', {method: 'POST', headers: {'X-Dashboard-Token': token,
            'Content-Type': 'application/json'}, body: JSON.stringify({enabled: false})});
        return [reply.status, (await reply.json()).error];
    }""")
    assert status[0] == 403 and "cy (viewer) doesn't have it" in status[1]
