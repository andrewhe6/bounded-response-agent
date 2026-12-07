"""The dashboard in a browser (DASH-1): it loads with no error and nothing its content security policy refuses,
and a request that waits is approved from the page, through its confirmation. Its sidebar (DASH-10) moves between
views, one at a time, each named in the address."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from signin_dashboard import ATTACKER


def test_the_page_loads_with_no_error(dash, page):
    page.goto(dash.url)
    expect(page.locator("#pipeline li")).to_have_count(8)  # the incident's steps, drawn by the page's modules
    expect(page.locator("#system-health")).not_to_have_text("Connecting…")
    expect(page.locator('.side-nav a[data-view="now"]')).to_have_attribute("aria-current", "page")
    expect(page.locator("#pipeline")).to_be_hidden()  # no open incident: no empty stages
    assert page.problems == []


VIEWS = {"history": "History", "evidence": "Evidence", "audit": "Audit", "controls": "Controls", "policy": "Policy",
         "map": "Flows and business functions", "model": "Model use", "connection": "Connection", "now": "System panel"}


def test_the_sidebar_shows_one_view_at_a_time_and_the_address_names_it(dash, page):
    """DASH-10: each link of the sidebar shows its view alone and marks it; the address names it, so Back returns to
    the view before and a view can be linked; the System panel's link counts what waits for you."""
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
    expect(page.locator("#response-body")).to_contain_text("it waits for you under Needs your decision")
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
    dash.choice.update(action="rate_limit_logins", target="198.51.100.66")
    dash.system.failures("198.51.100.66", 65, user="erin")  # another client in the same incident: decided again
    for _ in range(2):
        dash.run(dash.app.state.watch.tick())
    inbox = page.locator("#your-turn")
    expect(inbox).to_contain_text("once the Response agent is done deciding its incident", timeout=15000)
    for name in ("Approve", "Reject"):
        expect(inbox.get_by_role("button", name=name)).to_have_count(0)
    expect(page.locator("#nav-waiting")).to_be_hidden()  # nothing to answer yet
    gate.set()
    expect(inbox.get_by_role("button", name="Approve").first).to_be_enabled(timeout=15000)
    assert page.problems == []


def test_the_terminals_commands_have_their_places_on_the_page(dash, page):
    """D71 (DASH-6): the watch's switch and the system check under Settings, Controls, the four commands that stay in the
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
    page.get_by_role("link", name="History", exact=True).click()
    with page.expect_download() as saved:
        page.get_by_role("button", name="Download the decisions (JSONL)").click()
    assert saved.value.suggested_filename == "signin-decisions.jsonl"
    assert page.problems == []


def test_the_console_names_each_incident_folds_the_scans_and_opens_an_incident(dash, page):
    """DASH-12: the System panel's terminal folds a stretch of quiet scans into one line that counts its time, a flag's line
    names its incident, the bar on every view says what waits and for which incident, the waiting incident's card
    opens its drawer, and History lists it with its decision once it closes."""
    page.goto(dash.url)
    for _ in range(3):
        dash.tick()
    live = page.locator("#log li.fold.live")
    expect(live).to_have_count(1)
    expect(live).to_contain_text("running for")
    expect(live).to_contain_text("3 checks")
    dash.choice.update(action="disable_account", target="dana")
    dash.system.failures(ATTACKER, 6)
    dash.tick()
    dash.tick()
    incident = dash.app.state.incidents.current_id()
    expect(page.locator("#log li.k-alert button.inc").first).to_have_text(incident)
    bar = page.locator("#attention")
    expect(bar).to_be_visible(timeout=15000)
    expect(bar).to_contain_text(incident)
    page.locator('.side-nav a[data-view="evidence"]').click()
    expect(bar).to_be_visible()  # on every view
    bar.click()
    expect(page.locator("#view-now")).to_be_visible()
    page.locator("#your-turn li.turn button.inc").click()
    drawer = page.locator("#incident-drawer")
    expect(drawer).to_be_visible()
    expect(page.locator("#drawer-title")).to_have_text(incident)
    expect(page.locator("#drawer-live")).to_be_visible()
    expect(page.locator("#agent-steps")).to_contain_text("flagged by rule S1")
    page.keyboard.press("Escape")
    expect(drawer).to_be_hidden()
    page.locator("#your-turn button[data-answer=reject]").click()
    page.get_by_role("dialog").get_by_role("button", name="Reject").click()
    page.locator('.side-nav a[data-view="history"]').click()
    row = page.locator("#history-list li.inc-row", has_text=incident)
    expect(row).to_have_count(1, timeout=15000)
    row.locator("button").click()
    expect(drawer).to_be_visible()
    expect(page.locator("#drawer-title")).to_have_text(incident)
    assert page.problems == []


def test_a_change_with_no_undo_asks_for_one_more_tick(dash, page):
    """DASH-12: the confirmation of a change with no undo can't be confirmed until its box is ticked."""
    page.goto(dash.url)
    expect(page.locator("#system-health")).not_to_have_text("Connecting…")
    page.evaluate("""() => { import('/static/dialog.js').then(({ confirmDialog }) => {
      window.answered = null;
      confirmDialog({ title: 'Approve?', body: [], confirm: 'Approve', acknowledge: "I understand this change can't be undone." })
        .then((ok) => { window.answered = ok; });
    }); }""")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    approve = dialog.get_by_role("button", name="Approve")
    expect(approve).to_be_disabled()
    dialog.get_by_label("I understand this change can't be undone.").check()
    expect(approve).to_be_enabled()
    approve.click()
    page.wait_for_function("() => window.answered === true")
    assert page.problems == []


def settle(dash):
    """Waits for the analysis the last tick started, so the card on the page is the one that stays."""
    import asyncio
    task = dash.app.state.analysis_task
    if task is not None and not task.done():
        dash.run(asyncio.wait({task}))


@pytest.fixture
def shipped(tmp_path, monkeypatch):
    """The sign-in app's dashboard over the manifest this build ships, which offers every action of sign-in 1.3."""
    from pathlib import Path

    import signin_dashboard
    from served import served_signin
    from webapp import mcp_tools
    monkeypatch.setattr(signin_dashboard, "MANIFESTS", Path(__file__).resolve().parents[2] / "manifests")
    monkeypatch.setattr(mcp_tools, "_servers", {})  # the MCP server is built once per system: here, over this manifest
    with served_signin(tmp_path, monkeypatch) as served:
        yield served


def test_a_purge_waits_for_its_reversible_step_and_asks_for_one_more_tick_on_its_card(shipped, page):
    """OPT-7 (D74) on the page: once `end_sessions` holds on an account, a purge of its remembered sign-ins waits
    marked *Permanent · no undo*, and its approval can't be confirmed until its box is ticked."""
    dash = shipped
    page.goto(dash.url)
    dash.tick()
    dash.choice.update(action="end_sessions", target="dana")
    dash.system.failures(ATTACKER, 6)
    dash.tick()
    dash.tick()
    settle(dash)
    cards = page.locator("#your-turn li.turn")
    first = cards.filter(has_text="dana")
    expect(first).to_have_count(1, timeout=15000)
    first.get_by_role("button", name="Approve").click()
    page.get_by_role("dialog").get_by_role("button", name="Approve").click()
    expect(page.locator("#outcome-body")).to_contain_text("verified", ignore_case=True, timeout=15000)
    dash.choice.update(action="purge_sessions", target="dana")
    dash.system.failures("203.0.113.9", 6)
    dash.tick()
    dash.tick()
    settle(dash)
    card = cards.filter(has_text="Permanent")
    expect(card).to_have_count(1, timeout=15000)
    expect(card).to_contain_text("Permanent · no undo")
    card.get_by_role("button", name="Approve").click()
    dialog = page.get_by_role("dialog")
    approve = dialog.get_by_role("button", name="Approve")
    expect(approve).to_be_disabled()
    dialog.get_by_role("checkbox").check()
    expect(approve).to_be_enabled()
    approve.click()
    expect(cards).to_have_count(0, timeout=15000)
    for _ in range(40):
        if dash.system.purged == {"dana"}:
            break
        dash.run(__import__("asyncio").sleep(0.1))
    assert dash.system.purged == {"dana"}
    assert page.problems == []


def test_an_escalation_is_shown_on_every_view_until_a_person_clears_it(dash, page):
    """OPT-5c (D82) on the page: the Response agent's pick to escalate sends nothing; the bar names the incident and
    the reason, and its Clear button ends it."""
    page.goto(dash.url)
    dash.tick()
    dash.choice.update(action="escalate", target="")
    dash.system.failures(ATTACKER, 6)
    dash.tick()
    dash.tick()
    incident = dash.app.state.incidents.current_id()
    notice = page.locator("#observing")
    expect(notice).to_contain_text("Escalated to you", timeout=15000)
    expect(notice).to_contain_text(incident)
    page.locator('.side-nav a[data-view="evidence"]').click()
    expect(notice).to_be_visible()
    notice.get_by_role("button", name="Clear").click()
    expect(notice).not_to_contain_text("Escalated to you", timeout=15000)
    assert dash.system.blocked == set() and dash.system.limits == {}
    assert page.problems == []


def test_two_attacks_at_once_each_get_an_incident_and_are_answered_from_the_page(dash, page, monkeypatch):
    """DASH-12, several attacks at once: while the first client's analysis runs, a second client's burst gets an
    analysis beside it in an incident of its own (SPEED-4). Both requests wait under Needs your decision, each naming
    its incident, the bar counts both, and each is answered from the page: one approved, one rejected with a reason."""
    import asyncio
    import threading

    from product import incidents
    from webapp import deps

    gate, original = threading.Event(), deps.run_live_investigation

    async def held(*args):  # the first analysis waits on its model until the second has started beside it
        while incidents.ACTIVE.get() is None and not gate.is_set():
            await asyncio.sleep(0.02)
        return await original(*args)
    monkeypatch.setattr(deps, "run_live_investigation", held)
    page.goto(dash.url)
    watch = dash.app.state.watch
    dash.run(watch.tick())
    dash.choice.update(action="block_client", target=ATTACKER)
    dash.system.failures(ATTACKER, 6)
    dash.run(watch.tick())  # flagged
    dash.run(watch.tick())  # settled: the first analysis starts, and waits
    first = dash.app.state.analysis_task
    assert first is not None and not first.done()
    dash.choice.update(action="disable_account", target="carol")
    dash.system.failures("203.0.113.9", 6, user="carol")
    dash.run(watch.tick())
    dash.run(watch.tick())  # another client: separate activity, analyzed beside the first
    slots = list(dash.app.state.dashboard.side_slots.values())
    assert len(slots) == 1
    dash.run(asyncio.wait({slots[0].task}))
    side = slots[0].analysis_incident
    dash.choice.update(action="block_client", target=ATTACKER)
    gate.set()
    dash.run(asyncio.wait({first}))
    main = dash.app.state.incidents.current_id()
    assert side and main and side != main

    cards = page.locator("#your-turn li.turn")
    expect(cards).to_have_count(2, timeout=15000)
    expect(page.locator("#attention")).to_contain_text("2 requests wait for you")
    expect(page.locator("#nav-waiting")).to_have_text("2 waiting")
    for incident in (main, side):
        expect(cards.filter(has=page.locator("button.inc", has_text=incident))).to_have_count(1)
    expect(page.locator("#log button.inc", has_text=side).first).to_be_visible()

    cards.filter(has_text="carol").get_by_role("button", name="Approve").click()
    page.get_by_role("dialog").get_by_role("button", name="Approve").click()
    expect(cards).to_have_count(1, timeout=15000)
    cards.first.get_by_role("button", name="Reject").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Why?").fill("Watch this client a little longer first.")
    dialog.get_by_role("button", name="Reject").click()
    expect(cards).to_have_count(0, timeout=15000)
    expect(page.locator("#attention")).to_be_hidden()
    for _ in range(40):
        if dash.system.disabled == {"carol"}:
            break
        dash.run(asyncio.sleep(0.1))
    assert dash.system.disabled == {"carol"} and dash.system.blocked == set()
    page.locator('.side-nav a[data-view="history"]').click()
    for incident in (main, side):
        expect(page.locator("#history-list li.inc-row", has_text=incident)).to_have_count(1, timeout=15000)
    assert page.problems == []


def test_the_sidebar_folds_to_a_rail_and_stays_folded(dash, page):
    """DASH-12: the sidebar's button folds it to a rail (the button, the health dot and what waits) and opens it again;
    the choice is remembered across a reload."""
    page.goto(dash.url)
    toggle = page.locator("#side-toggle")
    expect(toggle).to_have_attribute("aria-expanded", "true")
    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(page.locator("#side-body")).to_be_hidden()
    expect(page.locator("#rail-dot")).to_be_visible()
    page.reload()
    expect(page.locator("#side-toggle")).to_have_attribute("aria-expanded", "false")
    page.locator("#side-toggle").click()
    expect(page.locator(".side-nav a[data-view=\"history\"]")).to_be_visible()
    assert page.problems == []


def test_a_long_path_label_stays_clear_of_the_map_nodes(dash, page):
    """FIX-18: the warehouse's restricted flow is labelled across a gap narrower than its words; the label is cut at
    words and stacked above its path, so no line of it overlaps a node."""
    page.goto(dash.url)
    expect(page.locator("#system-health")).not_to_have_text("Connecting…")
    overlaps = page.evaluate("""async () => {
      const { renderMap } = await import('/static/map.js');
      const node = (label, x, y) => ({ label, x, y, external: false });
      const topology = { title: 'Warehouse map', view_box: '0 0 960 400', node_size: [152, 66], legend: [],
        nodes: { ws: node('Workstation 07', 280, 165), gw: node('Gateway', 540, 165), os: node('Order service', 280, 20) },
        edges: [{ id: 'uploads', from: 'ws', to: 'gw', label: 'uploads', sides: 'rl' },
                { id: 'lane-a', from: 'ws', to: 'os', label: 'lane A', sides: 'tb' }] };
      const now = { nodes: {}, summary: '', edges: { uploads: { classes: ['limited'],
        label: "helper's archive flow restricted" } } };
      document.getElementById('map-panel').hidden = false;  // the sign-in app draws no map of its own
      renderMap({ map: { topology, now, after: null } }, false);
      const boxes = [...document.querySelectorAll('#map .node rect')].map((rect) => rect.getBoundingClientRect());
      if (!boxes.every((box) => box.width > 0)) return ['not measured: the map is hidden'];
      const hit = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
      return [...document.querySelectorAll('#map .edge text')].flatMap((text) =>
        boxes.filter((box) => hit(text.getBoundingClientRect(), box)).map(() => text.textContent));
    }""")
    assert overlaps == []
    assert page.locator("#map .edge.limited tspan").count() == 3
    assert page.problems == []
