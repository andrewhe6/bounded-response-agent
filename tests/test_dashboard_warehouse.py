"""C6b: the dashboard shows the lab's status, the monitor's terminal and a control panel that
names the proposed action, offers the alternatives and the undo, and lists the newest audit
entries. The page's script is checked offline; no browser runs here."""

import json
import re
import shutil
import subprocess

import pytest

import server
from test_warehouse_approval import propose, review  # noqa: F401 - shared dashboard fixture
from pathlib import Path


def test_page_has_the_six_way_table_rollback_and_audit(review):
    browser, *_ = review
    html = browser.get("/").text
    for marker in ('id="rollback-request"', 'id="rollback-approve"', 'id="rollback-reject"',
                   'id="audit-list"', 'id="less-disruptive"', "Approve and execute: ",
                   "/api/rollback/request", "/api/rollback/review", "failed_preconditions",
                   "disruption_rank", "would_stop_observed_activity", "affected_functions",
                   "less_disruptive_eligible", "recent_audit", "approval_request",
                   'id="watch-panel"', 'id="watch-log"', "/api/watch", "last_scan"):
        assert marker in html, marker
    # The page never handles a grant; it only names proposals, actions and targets.
    assert "grant_id" not in html


def test_page_is_the_lab_status_the_terminal_and_the_control_panel(review):
    browser, *_ = review
    html = browser.get("/").text
    # The lab's status across the top, then the monitor's terminal beside the control panel.
    order = [html.index(marker) for marker in ('id="lab-strip"', 'id="watch-log"', 'id="watch-now"',
                                               'id="control-panel"', 'id="decision-approve"',
                                               'id="decision-reject"')]
    assert order == sorted(order)
    for marker in ('id="lab-health"', 'id="lab-orders"', 'id="lab-controls"', 'id="lab-banner"',
                   'id="evidence-warning"', "LAB_DOWN", "full_run_in_window", "s.complete",
                   "data.usage.calls", "selected_by === 'application'",
                   # Every log line shows, with a tag for what the agent was doing; the current action is pinned.
                   "scan:'HEALTH'", "wait:'WAIT  '", "busy:'AGENT '", "data.activity.text", "expires_at",
                   # The control panel: why, impact, expiry, another eligible option, and the agent's
                   # answer to a rejection.
                   "p.reason", "p.mission_impact", "dataset.expires", 'id="other-options"',
                   "/api/decision/choose", "p.agent_note", "after_rejection === 'resuggested'",
                   "proposed_by === 'agent'", "window.confirm",
                   # Analyze now, shown only while flagged activity waits for the hourly budget.
                   'id="analyze-now"', "/api/analysis/start", "label === 'Analysis waiting'"):
        assert marker in html, marker
    # Removed for a simpler page: the reporting demo, the lab command list, and the Pause and
    # scan-filter controls. The page has no route that runs a lab command.
    for gone in ('id="monitor-mode"', "reporting-workstation", "/api/command", "/api/state", "data-copy=",
                 "demo.py attack", 'id="run-monitor"', "/api/monitor/start",
                 'id="watch-toggle"', 'id="show-scans"', "/api/lab"):
        assert gone not in html, gone
    # The page only reads the watch; it cannot switch it off.
    assert "method:'POST'" in html and "post('/api/watch'" not in html
    # The Content-Security-Policy allows nonce'd style blocks only: no inline style attributes.
    assert ' style="' not in html


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_page_script_parses(tmp_path):
    html = Path(server.__file__).with_name("dashboard.html").read_text(encoding="utf-8")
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
