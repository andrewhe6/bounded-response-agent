"""M4: the operator console. Static ES modules with no build step, served from an allowlist with a
strict CSP; the token reaches the page in a meta tag; no external resource; the page never handles a
grant. Its pure functions run under Node when Node is installed. No browser runs here."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from warehouse_reviews import propose
from warehouse_reviews import review  # noqa: F401 - a fixture

REPO = Path(__file__).resolve().parents[2]
STATIC = REPO / "webapp" / "static"
MODULES = sorted(STATIC.rglob("*.js"))
NODE = shutil.which("node")
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def test_the_page_is_the_console_shell_with_a_strict_csp(review):
    browser, app, *_ = review
    page = browser.get("/")
    assert page.status_code == 200 and page.headers["content-security-policy"] == CSP
    assert page.headers["x-frame-options"] == "DENY" and page.headers["x-content-type-options"] == "nosniff"
    assert page.headers["cache-control"] == "no-store" and page.headers["referrer-policy"] == "no-referrer"
    html = page.text
    # The token arrives in its meta tag and nowhere else; no inline script, style or handler.
    assert html.count(app.state.dashboard_token) == 1
    assert f'<meta name="dashboard-token" content="{app.state.dashboard_token}">' in html
    assert re.findall(r"<script\b[^>]*>", html) == ['<script type="module" src="/static/app.js">']
    assert "<style" not in html and " style=" not in html and not re.search(r"\son[a-z]+=", html)
    for marker in ('id="system-health"', 'id="business-label"', 'id="business-rate"',
                   'id="system-controls"', 'id="glossary-mission"', 'id="incident-next"',
                   'id="mode-group"', 'data-mode="observe_only"', 'id="write-state"', 'id="explain-toggle"',
                   'id="now-line"', 'id="analyze-now"', 'id="controls"', 'id="places"', 'id="map-legend"',
                   'id="evidence-anomalies"',
                   'id="review-action"', 'id="your-turn"', 'id="your-turn-panel"', 'id="theme-toggle"',
                   'id="agent-steps"', 'data-fold="steps"',
                   'id="pipeline"', 'id="map"', 'id="map-summary"', 'id="effect-toggle"', 'id="response-body"',
                   'id="outcome-body"', 'id="restore-body"', 'id="confirm-dialog"',
                   'id="glossary-dialog"', 'class="explain"', '<nav class="sidebar" aria-label="Dashboard">'):
        assert marker in html, marker
    # DASH-10: one view for each link of the sidebar
    views = re.findall(r'<section class="view" id="view-([a-z]+)"', html)
    assert views and sorted(views) == sorted(re.findall(r'<a href="#[a-z]+" data-view="([a-z]+)"', html))
    assert browser.get("/", headers={"host": "evil.example:8000"}).status_code == 403
    assert 'id="model-calls"' not in html  # no hourly cap to show
    icon = browser.get("/favicon.ico")  # no icon: an empty answer, not a 404
    assert icon.status_code == 204 and icon.content == b"" and icon.headers["content-security-policy"] == CSP


def test_static_files_come_from_an_allowlist_with_the_same_headers(review):
    browser, *_ = review
    for path in [*MODULES, STATIC / "app.css"]:
        name = path.relative_to(STATIC).as_posix()
        reply = browser.get(f"/static/{name}")
        assert reply.status_code == 200, name
        assert reply.headers["content-type"].startswith("text/javascript" if name.endswith(".js") else "text/css")
        assert reply.headers["content-security-policy"] == CSP and reply.content == path.read_bytes()
    for bad in ("/static/package.json", "/static/index.html", "/static/../routes.py", "/static/%2e%2e/routes.py",
                "/static/missing.js", "/static/tabs/../../state.py"):
        assert browser.get(bad).status_code == 404, bad
    assert browser.get("/static/app.js", headers={"host": "evil.example:8000"}).status_code == 403


def test_the_console_loads_nothing_external_and_never_handles_a_grant():
    for path in [*MODULES, STATIC / "app.css", STATIC / "index.html"]:
        text = path.read_text(encoding="utf-8")
        name = path.relative_to(STATIC).as_posix()
        # The SVG namespace is a name, not a resource.
        assert not re.findall(r"https?://(?!www\.w3\.org/2000/svg)", text), name
        for banned in ("grant_id", "innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(",
                       "new Function", "window.confirm", "@import", "url("):
            assert banned not in text, (name, banned)
    for path in MODULES:  # every relative import names a served module
        for target in re.findall(r"from '(\.[^']+)'", path.read_text(encoding="utf-8")):
            assert (path.parent / target).resolve().is_file(), (path.name, target)


def test_the_console_uses_the_routes_it_needs_and_no_removed_one():
    script = "\n".join(path.read_text(encoding="utf-8") for path in MODULES)
    for route in ("/api/overview", "/api/response/review", "/api/response/choose", "/api/rollback/request",
                  "/api/rollback/review", "/api/analysis/start", "/api/autonomy", "/api/incidents", "/api/evidence",
                  "/api/audit", "/api/model-use", "/api/detection", "log_after="):
        assert route in script, route
    for route in ("/api/watch", "/api/history/export", "/api/system-check"):  # D71 (DASH-6a), in the page's modules
        assert any(route in path.read_text(encoding="utf-8") for path in MODULES), route
    for gone in ("/api/command", "/api/lab", "/api/state", "/api/investigation/start",
                 "demo.py attack", "8767", "console-token", "autonomy-switch", "mode: 'warehouse'"):
        assert gone not in script, gone
    # An approval names the exact proposal, action and target, after an in-page confirmation.
    turn = (STATIC / "yourturn.js").read_text(encoding="utf-8")  # DASH-4: the page's only answer buttons
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "act.approve(item.source)" in turn and "confirmDialog" in app and "execute: true" in app
    assert "proposal_id: proposal.proposal_id, action: proposal.action" in app


@pytest.mark.skipif(NODE is None, reason="node is not installed")
@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.relative_to(STATIC).as_posix())
def test_every_module_parses(path):
    result = subprocess.run([NODE, "--check", str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_pure_functions_pass_their_node_tests():
    files = [str(path) for path in sorted((REPO / "tests" / "js").glob("*.test.mjs"))]
    assert files
    result = subprocess.run([NODE, "--test", *files], capture_output=True, text=True, cwd=REPO, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


def test_executor_status_lists_the_newest_audit_entries(review):
    browser, app, reads, ref, journal = review
    for number in range(20):
        journal.append("audit", {"audit_id": f"AUD-{number:04d}", "created_at": "2026-11-13T00:00:00+00:00",
                                 "event_type": "response_proposed", "subject_id": "DEC-1", "details": "x"})
    entries = browser.get("/api/executor").json()["recent_audit"]
    assert len(entries) == 15 and entries[0]["audit_id"] == "AUD-0019"


def test_the_audit_tab_filters_by_proposal_and_by_incident(review):
    browser, app, reads, ref, journal = review
    request = propose(review, "block_one_destination")
    for number in range(3):
        journal.append("audit", {"audit_id": f"AUD-{number:04d}", "created_at": "2026-11-13T00:00:00+00:00",
                                 "event_type": "other", "subject_id": "DEC-OTHER", "details": "x"})
    everything = browser.get("/api/audit").json()["entries"]
    mine = browser.get(f"/api/audit?proposal={request['proposal_id']}").json()["entries"]
    assert len(everything) > len(mine) >= 1 and all(e["subject_id"] == request["proposal_id"] for e in mine)
    assert browser.get("/api/audit?proposal=../etc").status_code == 400
    assert browser.get("/api/audit?incident=INC-UNKNOWN").status_code == 404
    assert browser.get("/api/audit", headers={"x-dashboard-token": "wrong"}).status_code == 403


def test_model_use_reports_the_analysis_the_last_hour_and_autonomy(review):
    browser, *_ = review
    data = browser.get("/api/model-use").json()
    assert set(data) == {"today", "last_hour", "analysis", "autonomy"}
    assert set(data["last_hour"]) == {"used", "window_minutes", "cap", "entries"}
    assert data["last_hour"]["cap"] == 60  # [watch] model_calls_per_hour (D64): the tab no longer says there is none
    # FINAL-02: today's use against the system's daily budget; the analysis's one call counts
    assert {key: data["today"][key] for key in ("calls", "call_limit", "token_limit", "spent", "known")} == {
        "calls": 1, "call_limit": 100, "token_limit": 1_000_000, "spent": False, "known": True}
    assert data["analysis"]["investigation_rounds"] == 1 and data["autonomy"]["mode"] == "bounded_autonomy"
    assert data["autonomy"]["ledger"] == [] and "grant" not in json.dumps(data)


def test_proposal_json_carries_what_the_table_shows(review):
    browser, app, *_ = review
    propose(review, "block_one_destination")
    proposal = browser.get("/api/response").json()["proposal"]
    assert proposal["less_disruptive_eligible"] == ["restrict_network_flow"]
    candidates = proposal["observed_comparison"]["candidates"]
    assert [c["action"] for c in candidates] == ["continue_monitoring", "gather_evidence", "watch_closer",
        "wait_for_evidence", "escalate", "restrict_network_flow",
        "block_one_destination", "disable_account", "activate_backup", "isolate_workstation"]
    assert [c["category"] for c in candidates] == ["observe"] * 4 + ["escalate"] + ["control"] * 5  # OPT-1
    for candidate in candidates:
        assert {"target", "disruption_rank", "would_stop_observed_activity", "affected_functions",
                "mission_requirement_met", "preconditions_hold", "failed_preconditions", "executable",
                "could_stop", "mission_disruption", "stops_flows", "leaves_open", "enables"} <= set(candidate)
    assert json.dumps(proposal).count("grant") == 0
    # The map's "effect of approval" overlay: the same simulation, on the proposal's own capture.
    overview = browser.get("/api/overview").json()
    effect = overview["response"]["effect"]
    assert effect["action"] == "block_one_destination" and effect["controls_after"]["destination"]["blocked"] is True
    assert effect["controls_before"]["destination"]["blocked"] is False and effect["flows"]
    # The connector draws the map; the page only joins its topology and its state (N9).
    drawn = overview["map"]
    assert drawn["topology"]["title"] == "Warehouse map" and len(drawn["topology"]["edges"]) == 9
    assert drawn["caption"] == "If you approve: Block archive.example.test"
    assert drawn["after"]["edges"]["to-archive"]["classes"][0] == "stopped"
    assert "preview" in drawn["after"]["edges"]["to-archive"]["classes"]
    assert "stopped" not in drawn["now"]["edges"]["to-archive"]["classes"]
