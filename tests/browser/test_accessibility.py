"""States, keys and accessibility (DASH-5): axe-core's rules (vendored under tests/browser/axe/, MPL-2.0) find no
violation on the dashboard or the hub with a request waiting; the page doesn't shift on its poll; a new request is
announced; and the keys approve, reject and move to the next request, each through its confirmation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from playwright.sync_api import expect

from signin_dashboard import ATTACKER

AXE = Path(__file__).with_name("axe")


def axe_source() -> str:
    """The vendored axe-core, checked against its SOURCE.json before it runs."""
    record = json.loads((AXE / "SOURCE.json").read_text(encoding="utf-8"))
    for name, digest in record["sha256_lf"].items():
        assert hashlib.sha256((AXE / name).read_bytes()).hexdigest() == digest, name
    return (AXE / "axe.min.js").read_text(encoding="utf-8")


@pytest.fixture
def audited(chromium):
    """A page for axe: its context bypasses the content security policy, only so axe's script can run (the other
    checks keep the policy and fail on anything it refuses)."""
    context = chromium.new_context(viewport={"width": 1280, "height": 900}, bypass_csp=True)
    yield context.new_page()
    context.close()


def violations(page) -> list[dict]:
    page.add_script_tag(content=axe_source())
    found = page.evaluate("async () => (await axe.run(document, {resultTypes: ['violations']})).violations")
    return [{"id": item["id"], "impact": item["impact"], "nodes": [node["target"] for node in item["nodes"]][:3]}
            for item in found]


def waiting_disable(dash):
    dash.tick()
    dash.choice.update(action="disable_account", target="dana")
    dash.system.failures(ATTACKER, 6)
    dash.tick()
    dash.tick()


def test_the_dashboard_has_no_accessibility_violation(dash, audited):
    audited.goto(dash.url)
    waiting_disable(dash)
    expect(audited.locator("#your-turn")).to_contain_text("Disable one account")
    audited.locator("#your-turn li.turn").get_by_text("Details: why, what it costs, every option").click()
    # DASH-10: every view, in both themes
    for view in ("now", "history", "evidence", "audit", "controls", "policy", "map", "model", "connection"):
        audited.locator(f'.side-nav a[data-view="{view}"]').click()
        expect(audited.locator(f"#view-{view}")).to_be_visible()
        for scheme in ("light", "dark"):
            audited.emulate_media(color_scheme=scheme)
            found = violations(audited)
            assert found == [], (view, scheme, json.dumps(found, indent=1))
    # DASH-12: the incident drawer, open over the page
    audited.locator('.side-nav a[data-view="now"]').click()
    audited.locator("#your-turn li.turn button.inc").click()
    expect(audited.locator("#incident-drawer")).to_be_visible()
    for scheme in ("light", "dark"):
        audited.emulate_media(color_scheme=scheme)
        found = violations(audited)
        assert found == [], ("drawer", scheme, json.dumps(found, indent=1))


def test_the_keys_answer_through_the_confirmation_and_a_notice_fades_away(dash, page):
    """DASH-5's keys and notices; DASH-12: a notice is a toast that fades after about five seconds, waits while the
    pointer is on it, and goes at once with its Dismiss button."""
    page.goto(dash.url)
    page.wait_for_timeout(1200)  # the page's first look: nothing is new yet
    waiting_disable(dash)
    expect(page.locator("#announcer")).to_contain_text("New, waiting for you: Disable one account")
    page.locator("body").press("n")
    page.keyboard.press("a")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()  # the key asks first, as the button does
    dialog.get_by_role("button", name="Approve").click()
    notice = page.locator("#notices")
    approved = notice.locator(".toast", has_text="Approved: Disable one account on dana")
    expect(approved).to_have_count(1)
    expect(notice).to_contain_text("Applied and verified", timeout=15000)
    expect(approved).to_have_count(0, timeout=8000)  # faded on its own
    verified = notice.locator(".toast", has_text="Applied and verified")
    if verified.count():
        verified.hover()  # it waits while the pointer is on it
        page.wait_for_timeout(5500)
        expect(verified).to_have_count(1)
        verified.get_by_role("button", name="Dismiss: Applied and verified: Disable one account on dana.").click()
        expect(verified).to_have_count(0)
    assert dash.system.disabled == {"dana"} and page.problems == []


def test_the_page_does_not_shift_on_its_poll(dash, audited):
    """No layout shift while the page polls every second and nothing changes."""
    audited.goto(dash.url)
    waiting_disable(dash)
    expect(audited.locator("#your-turn")).to_contain_text("Disable one account")
    audited.wait_for_timeout(1500)
    shift = audited.evaluate("""() => new Promise((done) => {
        let total = 0;
        new PerformanceObserver((list) => { for (const entry of list.getEntries()) if (!entry.hadRecentInput) total += entry.value; })
          .observe({ type: 'layout-shift', buffered: false });
        setTimeout(() => done(total), 4000);
    })""")
    assert shift < 0.01, shift


def test_a_tab_that_cant_load_says_so_in_its_pane(dash, page):
    page.route("**/api/model-use", lambda route: route.fulfill(status=503, body="{}", content_type="application/json"))
    page.goto(dash.url)
    page.get_by_role("link", name="Model use").click()
    expect(page.locator("#view-model")).to_contain_text("This view couldn't load")


def test_the_hub_has_no_accessibility_violation(chromium, tmp_path, monkeypatch):
    from bounded_agent import hub, systems, terminal
    from product import paths
    from served import free_port, serving
    from test_hub_page import stand_in

    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    record = systems.Attached(system="beta", kind="url", read_url="http://127.0.0.1:8790",
                              control_url="http://127.0.0.1:8790", port=8002)
    systems.save(record)
    agent = terminal.Agent(record, stand_in, "beta-api-token-0123456789", "hub")
    port = free_port()
    with serving(hub.create_app(hub.Hub(port, connect=lambda found: agent)), port):
        context = chromium.new_context(bypass_csp=True)
        page = context.new_page()
        page.goto(f"http://127.0.0.1:{port}/")
        expect(page.get_by_text("disable_account", exact=False).first).to_be_visible()
        found = violations(page)
        context.close()
    assert found == [], json.dumps(found, indent=1)
