"""Records out from an instance (FINAL-06), on the in-process sign-in app with scripted models: the watch's scan starts
a round, the audit journal's lines and a closed incident's report (USE-3's) go to a JSON-lines file with their chain,
a real system's leave redacted, and `/api/health` and `status` say how far each destination took them."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from bounded_agent import terminal
from dashboard import tick
from integrations.contract import tools as contract_tools
from product import records_out
from product.records_out import FileOut, ForwardSettings
from product.runtime_store import RuntimeJournal
from signin_dashboard import ATTACKER, analyze, connect, scripted
from terminal_agent import agent_for
from webapp import create_app, deps


@pytest.fixture
def f(tmp_path, monkeypatch):
    out = tmp_path / "records.jsonl"
    monkeypatch.setattr(deps, "load_forward_settings", lambda: ForwardSettings(file=FileOut(out), every_seconds=10))
    env = connect(tmp_path)
    journal = RuntimeJournal(tmp_path / "journal")
    calls, choice = scripted(env, journal, monkeypatch)
    app = create_app(watch_loop=False, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    contract_tools.captures._captures.clear()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield SimpleNamespace(browser=browser, app=app, dashboard=app.state.dashboard, system=env.system,
                              calls=calls, choice=choice, out=out, journal=journal)
    contract_tools.captures._captures.clear()


def taken(f) -> list[dict]:
    return [json.loads(line) for line in f.out.read_text(encoding="utf-8").splitlines()] if f.out.exists() else []


def an_incident_closes(f) -> str:
    """Repeated failed sign-ins, analyzed; the incident closes."""
    f.choice.update(action="disable_account", target="dana")
    f.system.failures(ATTACKER, 6)
    made = analyze(f)["response"]["proposal"]
    f.dashboard.close_incident("closed", "a synthetic close")
    return made["incident_id"]


def test_a_scan_sends_the_audit_journal_and_a_closed_incidents_report_with_their_chain(f):
    incident_id = an_incident_closes(f)
    f.dashboard.forwarder.last_round = None  # due now
    tick(f.browser, f.app)  # the scan starts a round
    task = f.dashboard.forward_task
    assert task is not None
    f.browser.portal.call(lambda: task)
    lines = taken(f)
    assert records_out.check_lines(lines) is None
    kinds = [line["type"] for line in lines]
    assert "audit" in kinds and kinds[-1] == "incident" and all(line["system"] == "signin" for line in lines)
    report = lines[-1]["record"]
    assert report["incident"]["incident_id"] == incident_id and report["incident"]["status"] == "closed"
    assert {"flagged", "decisions", "timeline", "limitations"} <= set(report)  # USE-3's fields
    assert not any(line["redacted"] for line in lines)
    journal_lines = [line for line in lines if line["type"] == "audit"]
    assert all(line["journal"]["digest"] and line["record"]["audit_id"].startswith("AUD-") for line in journal_lines)
    text = f.out.read_text(encoding="utf-8")
    assert f.app.state.api_token not in text and f.app.state.dashboard_token not in text and "grant_id" not in text
    # The next round sends nothing twice.
    f.browser.portal.call(f.dashboard.forward_round)
    assert len(taken(f)) == len(lines)
    # `/api/health` and `status` say how far the file took them.
    health = agent_for(f).get("/api/health")
    (row,) = health["forward"]["destinations"]
    assert row["to"] == "a JSON-lines file, records.jsonl" and row["seq"] == len(lines) and row["last_error"] is None
    assert str(f.out.parent) not in json.dumps(health)
    assert f"records out to a JSON-lines file, records.jsonl: {len(lines)} sent in all" in terminal.health_lines(
        {"system": "signin", "health": health})


def test_a_real_systems_records_leave_redacted(f, monkeypatch):
    an_incident_closes(f)
    f.journal.append("audit", {"audit_id": "AUD-00000000REAL", "created_at": "2026-12-07T12:00:00+00:00",
                               "event_type": "watch_switched", "subject_id": "watch",
                               "details": "asked by ops@example.com"})
    monkeypatch.setattr(f.dashboard, "standing", lambda: SimpleNamespace(synthetic=False))
    f.browser.portal.call(f.dashboard.forward_round)
    lines = taken(f)
    assert lines and all(line["redacted"] for line in lines) and "ops@example.com" not in json.dumps(lines)
    assert any(line["record"].get("details") == "asked by [redacted-email]" for line in lines)
    assert records_out.check_lines(lines) is None
