"""C6b: the dashboard shows the six alternatives, names the approved action, offers rollback and
lists the newest audit entries. The page's script is checked offline; no browser runs here."""

import json
import re
import shutil
import subprocess

import pytest

import server
from test_warehouse_approval import propose, review  # noqa: F401 - shared dashboard fixture


def test_page_has_the_six_way_table_rollback_and_audit(review):
    browser, *_ = review
    html = browser.get("/").text
    for marker in ('id="rollback-request"', 'id="rollback-approve"', 'id="rollback-reject"',
                   'id="audit-list"', 'id="less-disruptive"', "Approve and execute: ",
                   "/api/rollback/request", "/api/rollback/review", "failed_preconditions",
                   "disruption_rank", "would_stop_observed_activity", "affected_functions",
                   "less_disruptive_eligible", "recent_audit", "approval_request",
                   'id="watch-panel"', 'id="watch-log"', 'id="watch-toggle"', "/api/watch", "last_scan"):
        assert marker in html, marker
    # The page never handles a grant; it only names proposals, actions and targets.
    assert "grant_id" not in html


def test_page_is_simplified_and_shows_the_lab_status(review):
    browser, *_ = review
    html = browser.get("/").text
    # Warehouse first; the reporting demo stays behind the mode switch.
    assert html.index('<option value="warehouse">') < html.index('<option value="reporting">')
    for marker in ('id="lab-strip"', 'id="lab-banner"', 'id="evidence-warning"', 'id="show-scans"',
                   "entry.kind !== 'scan'", "LAB_DOWN", "full_run_in_window", "s.complete",
                   "minutes: wh ? 60", "data.usage.calls", "selected_by === 'application'"):
        assert marker in html, marker
    # P2.5c: lab commands are copyable text; the page has no route that runs one.
    assert html.count("data-copy=") >= 6 and "demo.py attack exfil" in html and "/api/lab" not in html
    # The Content-Security-Policy allows nonce'd style blocks only: no inline style attributes.
    assert ' style="' not in html


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_page_script_parses(tmp_path):
    html = server.Path(server.__file__).with_name("dashboard.html").read_text(encoding="utf-8")
    script = re.search(r'<script nonce="__NONCE__">(.*)</script>', html, re.S).group(1)
    path = tmp_path / "dashboard.js"
    path.write_text(script.replace("__BOOTSTRAP__", "{}"), encoding="utf-8")
    assert subprocess.run(["node", "--check", str(path)], capture_output=True).returncode == 0


def test_executor_status_lists_the_newest_audit_entries(review):
    browser, app, reads, ref, journal = review
    for number in range(20):
        journal.append("audit", {"audit_id": f"AUD-{number:04d}", "created_at": "2026-11-13T00:00:00+00:00",
                                 "event_type": "decision_proposed", "subject_id": "DEC-1", "details": "x"})
    entries = browser.get("/api/executor").json()["recent_audit"]
    assert len(entries) == 15 and entries[0]["audit_id"] == "AUD-0019"


def test_proposal_json_carries_what_the_table_shows(review):
    browser, app, *_ = review
    propose(review, "block_one_destination")
    proposal = browser.get("/api/decision").json()["proposal"]
    assert proposal["less_disruptive_eligible"] == ["restrict_network_flow"]
    candidates = proposal["observed_comparison"]["candidates"]
    assert [c["action"] for c in candidates] == ["continue_monitoring", "restrict_network_flow",
        "block_one_destination", "disable_account", "activate_backup", "isolate_workstation"]
    for candidate in candidates:
        assert {"target", "disruption_rank", "would_stop_observed_activity", "affected_functions",
                "mission_requirement_met", "preconditions_hold", "failed_preconditions", "executable",
                "could_stop", "mission_disruption"} <= set(candidate)
    assert json.dumps(proposal).count("grant") == 0
