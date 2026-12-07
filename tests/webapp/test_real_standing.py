"""A real system in an instance (REAL-1, D78), over the sign-in test system with a manifest that doesn't say its data
is synthetic.

With no consent record it observes only, whatever the operator's mode. A real system observes only through its
observation period: nothing is granted, and the mode can't be switched up. Once its review names what its owner
agreed to, every control waits for approval and only those may run. Once a kind is opted in, it runs automatically,
within limits stricter than the lab policy's. A report of its evidence goes out redacted, and a withdrawal is Observe
only at once.
"""

from __future__ import annotations

import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from dashboard import tick
from integrations.contract import tools as contract_tools
from product import consent, gate
from product.runtime_store import RuntimeJournal
from signin_dashboard import ATTACKER, analyze, connect, scripted
from webapp import create_app

KEY = "cd" * 32
NOW = datetime.now(timezone.utc)


def record(folder, *steps, kind="real") -> None:
    entry = {"kind": kind, "steps": [{"step": "recorded", "at": (NOW - timedelta(days=9)).isoformat(timespec="seconds"),
                                      "by": "person"}, *steps]}
    if kind == "real":
        entry.update(owner="the app's owner", reads="its agent contract's reads")
    entry["signature"] = consent.sign(bytes.fromhex(KEY), "signin", entry)
    (folder / consent.FILE).write_text(consent.serialize({"signin": entry}), encoding="utf-8")


def reviewed(*changes) -> dict:
    return {"step": "reviewed", "at": (NOW - timedelta(days=1)).isoformat(timespec="seconds"), "by": "person",
            "changes": list(changes), "flags_reviewed": True, "drill": "signin_copy"}


AUTOMATIC = {"step": "automatic", "at": (NOW - timedelta(hours=1)).isoformat(timespec="seconds"), "by": "person",
             "kind": "rate_limit"}


@pytest.fixture
def s(tmp_path, monkeypatch):
    private = tmp_path / "private"
    private.mkdir()
    (private / "lock.key").write_text(KEY + "\n", encoding="utf-8")
    monkeypatch.setitem(os.environ, "BRA_CONFIG_DIR", str(private))
    env = connect(tmp_path)
    manifest = env.connector.manifest
    env.connector.manifest = replace(manifest, data={k: v for k, v in manifest.data.items() if k != "data"})
    calls, choice = scripted(env, RuntimeJournal(tmp_path / "journal"), monkeypatch)
    app = create_app(watch_loop=False, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    contract_tools.captures._captures.clear()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield SimpleNamespace(browser=browser, app=app, system=env.system, calls=calls, choice=choice, env=env,
                              private=private)
    contract_tools.captures._captures.clear()
    consent.serve(None)


def autonomy_now(s) -> dict:
    return s.browser.get("/api/autonomy").json()


def test_a_system_nobody_recorded_observes_only_and_its_mode_cant_be_switched_up(s):
    view = autonomy_now(s)
    assert view["chosen_mode"] == "bounded_autonomy" and view["mode"] == "observe_only"
    assert view["allowed_modes"] == ["observe_only"] and view["write_block"] == "standing"
    assert view["standing"]["kind"] == "unknown" and view["standing"]["next"] == "bounded-agent consent signin"
    refused = s.browser.post("/api/autonomy", json={"mode": "approval_only"})
    assert refused.status_code == 409 and "Nobody has recorded" in refused.json()["error"]
    blockers = s.browser.get("/api/overview").json()["readiness"]["blockers"]
    assert [item["key"] for item in blockers if item["stops"] == "acting"] == ["standing"]
    assert s.app.state.grants.writes_allowed() is False


def test_a_real_system_in_its_observation_period_analyzes_and_applies_nothing(s):
    record(s.private)
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    proposal = s.browser.get("/api/response").json()["proposal"]
    assert proposal["action"] == "rate_limit_logins" and proposal["gate"]["outcome"] == "denied"
    assert "hasn't agreed" in proposal["gate"]["reason"]
    assert s.system.limits == {} and autonomy_now(s)["standing"]["line"].startswith("real: observing")


def test_after_its_review_only_what_its_owner_agreed_runs_each_after_approval(s):
    record(s.private, reviewed("rate_limit_logins", "lift_login_limit"))
    view = autonomy_now(s)
    assert view["mode"] == "approval_only" and view["write_block"] is None
    assert s.browser.post("/api/autonomy", json={"mode": "bounded_autonomy"}).status_code == 409
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    response = s.browser.get("/api/response").json()
    assert response["proposal"]["gate"]["outcome"] == "approval" and s.system.limits == {}

    connector = s.env.connector  # an action its owner never agreed to is denied, and never grantable
    policy = connector.pinned_policy(connector.references())
    refused = gate.judge({"operation": "disable_account", "target": "dana", "parameters": {}, "duration_seconds": None},
                         catalog=connector.catalog, policy=policy, now=NOW)
    assert refused["outcome"] == "denied" and "hasn't agreed" in refused["reason"]
    assert not connector.catalog.grantable("disable_account", "dana", policy)
    assert connector.catalog.grantable("rate_limit_logins", ATTACKER, policy)


def test_an_opted_in_kind_runs_automatically_within_the_real_limits_and_a_withdrawal_stops_everything(s):
    record(s.private, reviewed("rate_limit_logins", "lift_login_limit"), AUTOMATIC)
    assert autonomy_now(s)["mode"] == "bounded_autonomy"
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    s.choice.update(duration_seconds=300)
    analyze(s)
    longer = s.browser.get("/api/response").json()["proposal"]
    assert longer["gate"]["outcome"] == "approval" and any("120" in line for line in longer["gate"]["reasons"])
    assert s.system.limits == {}

    record(s.private, reviewed("rate_limit_logins", "lift_login_limit"), AUTOMATIC,
           {"step": "withdrawn", "at": NOW.isoformat(timespec="seconds"), "by": "person"})
    view = autonomy_now(s)
    assert view["mode"] == "observe_only" and "withdrew" in view["write_refusal"]
    assert s.app.state.grants.writes_allowed() is False


def test_a_report_of_a_real_systems_incident_goes_out_redacted(s, monkeypatch):
    record(s.private)
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    incidents = s.browser.get("/api/incidents").json()
    found = (incidents.get("incidents") if isinstance(incidents, dict) else incidents) or []
    assert found, incidents
    incident_id = found[0]["incident_id"]
    dashboard = s.app.state.dashboard
    built = dashboard.incident_report  # the report as built, before it goes out
    monkeypatch.setattr(dashboard, "incident_report",
                        lambda wanted: {**built(wanted), "note": "reach dana@example.com, password=hunter22"})
    body = s.browser.get(f"/api/incidents/{incident_id}/report?format=json").text
    assert "dana@example.com" not in body and "hunter22" not in body and "[redacted-email]" in body


def test_an_export_of_a_real_systems_records_goes_out_redacted(s, monkeypatch):
    record(s.private)
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    store = s.app.state.store
    kept = store.decisions()
    assert kept, "the analysis records its decision"
    monkeypatch.setattr(store, "decisions", lambda *args, **kwargs: [
        {**item, "reason": "reach dana@example.com with password=hunter22"} for item in kept])
    body = s.browser.get("/api/history/export").text
    assert body and "dana@example.com" not in body and "hunter22" not in body


def test_a_bounded_agent_export_is_redacted_unless_the_systems_data_is_synthetic(s, tmp_path):
    from bounded_agent import history, systems
    systems.save(systems.Attached(system="shop", kind="url", read_url="http://127.0.0.1:9100",
                                  control_url="http://127.0.0.1:9100"))
    assert history.redacted_for("shop") and history.redacted_for("never_attached")
    systems.save(systems.Attached(system="signin", kind="url", read_url="http://127.0.0.1:8780",
                                  control_url="http://127.0.0.1:8780", manifest="committed"))
    assert not history.redacted_for("signin")
