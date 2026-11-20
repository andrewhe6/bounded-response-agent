"""A contract system through the whole agent, from its manifest alone (O5's and O17's done-when).

The notes service (tests/notes_system.py), served by contract_kit and run in process, goes through
the matrix's kinds of rows on a real dashboard: ambient work is never analyzed; an unapproved
helper's uploads are restricted under bounded autonomy (decision D23: the restrict_flow kind, named
by both the pinned manifest and the pinned policy); a key's misuse waits for approval and is
revoked; the agent's own control explains the next attempts without a model call; a failed service
is repaired after approval. Investigation and Response get fake model replies; the fake Response picks
what the instructions ask for from the checked comparison. Nothing here names the notes service in
Python outside its own test fixture.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from contract_fixture import connected
from fakes import FakeModel, final, final_report, proposal, settings
from integrations.contract import tools as contract_tools
from product import autonomy, investigation
from product.response import ResponseRunner, model_free
from product.investigation import InvestigationRunner
from product.runtime_store import RuntimeJournal
from test_dashboard_watch import log, restore, tick
from webapp import create_app, deps

INVESTIGATION = "continue_monitoring"


def faithful(connector, evidence):
    """The least disruptive eligible action that stops every suspicious unit, and what it cites."""
    context = {"latest_sequence": evidence.data["latest_sequence"], "run_id": evidence.run_id,
               "health": evidence.health, "controls": evidence.controls,
               "mission_dependencies": [], "anomalies": evidence.anomalies}
    checked = connector.comparison(evidence.data["events"], connector.reviewed_baseline(), context)
    stopping = [item for item in checked["candidates"] if item["action"] != INVESTIGATION and item["preconditions_hold"]
                and item["executable"] and item["would_stop_observed_activity"]]
    if not stopping:
        return INVESTIGATION, "", [evidence.data["events"][-1]["event_id"]]
    best = min(stopping, key=lambda item: item["disruption_rank"])
    return best["action"], best["target"], best["supporting_event_ids"][-12:]


@pytest.fixture
def n(tmp_path, monkeypatch):
    env = connected(tmp_path)
    journal = RuntimeJournal(tmp_path / "journal")
    calls, says = [], {"risk_level": "needs_review", "response_review": True}

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        cited = [client.evidence.data["events"][-1]["event_id"]]
        return await InvestigationRunner(FakeModel(final_report(event_ids=cited, reference_ids=["BASE-NOTES"], **says)),
                                   client, investigation.capped(replace(settings(), max_api_rounds=8)), progress).run(
            run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest, progress):
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        if model_free(report, "contract"):
            result = await ResponseRunner(None, client, effective).run(report=report, evidence_digest=digest)
            if result["status"] != "needs_model":
                return result
        calls.append("response")
        action, target, cited = faithful(env.connector, client.evidence)
        chosen = proposal(action=action, target=target, event_ids=cited,
                          reference_ids=["BASE-NOTES", "POL-NOTES-RESPONSE"])
        chosen["alternatives"] = [{"action": other, "tradeoff": f"Synthetic impact of {other}"}
                                  for other in env.connector.profile.actions if other != action]
        return await ResponseRunner(FakeModel(final(chosen)), client, effective, progress).run(
            report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation)
    monkeypatch.setattr(deps, "run_live_response", fake_response)
    monkeypatch.setattr(deps, "load_settings", settings)
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)
    app = create_app(watch_loop=False, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    contract_tools.captures._captures.clear()
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield SimpleNamespace(browser=browser, app=app, notes=env.notes, calls=calls, says=says, env=env)
    contract_tools.captures._captures.clear()


def analyze(n):
    tick(n.browser, n.app)  # flags the new activity
    tick(n.browser, n.app)  # it settled: one analysis runs
    task = getattr(n.app.state, "executor_task", None)
    if task is not None and not task.done():
        n.browser.portal.call(lambda: task)
    return n.browser.get("/api/overview").json()


def approve(n):
    proposal_ = n.browser.get("/api/response").json()["proposal"]
    exact = {key: proposal_[key] for key in ("proposal_id", "action", "target")}
    reply = n.browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True})
    assert reply.status_code == 200, reply.text
    n.browser.portal.call(lambda: n.app.state.executor_task)
    return n.browser.get("/api/overview").json()["execution"]


def test_ambient_work_is_never_analyzed(n):
    for _ in range(3):
        n.notes.read("key-staff")
        n.notes.export(2048)
        tick(n.browser, n.app)
    assert n.calls == [] and n.app.state.watch.pending == []


def test_an_unapproved_helper_is_restricted_under_bounded_autonomy(n):
    n.notes.export(4096, process="export-helper")
    overview = analyze(n)
    response, execution = overview["response"], overview["execution"]
    assert response["proposal"] is not None, (response, overview["analysis"], log(n.browser))
    assert response["proposal"]["action"] == "restrict_export_flow" and response["operator_choice"] == "policy"
    assert execution["status"] == "verified" and execution["authorized_by"] == "policy"
    assert n.notes.restricted is True and n.calls == ["investigation", "response"]
    # The next attempt is denied by the agent's own control: contained, with no model call.
    tick(n.browser, n.app)
    n.notes.export(4096, process="export-helper")
    tick(n.browser, n.app)
    tick(n.browser, n.app)
    assert n.calls == ["investigation", "response"] and "contained" in log(n.browser, "agent")[-1]


def test_with_autonomy_off_the_restriction_waits_for_approval(n):
    assert n.browser.post("/api/autonomy", json={"mode": autonomy.OFF}).status_code == 200
    n.notes.export(4096, process="export-helper")
    overview = analyze(n)
    assert overview["response"]["proposal"]["action"] == "restrict_export_flow"
    assert overview["execution"]["status"] != "verified" and n.notes.restricted is False
    assert approve(n)["status"] == "verified" and n.notes.restricted is True


def test_a_keys_misuse_is_revoked_after_approval(n):
    n.notes.export(4096, process="sync-script", account="key-ops", destination="elsewhere.example.test")
    overview = analyze(n)
    assert overview["response"]["proposal"]["action"] == "revoke_key"
    assert overview["response"]["proposal"]["approval_required"] is True and "key-ops" not in n.notes.revoked
    assert approve(n)["status"] == "verified" and "key-ops" in n.notes.revoked


def test_a_failed_service_is_repaired_after_approval(n):
    tick(n.browser, n.app)
    n.notes.crash_exporter()
    tick(n.browser, n.app)
    tick(n.browser, n.app)
    pending = n.browser.get("/api/rollback").json()["proposal"]
    assert pending and (pending["kind"], pending["action"]) == ("repair", "restart_exporter"), (
        n.browser.get("/api/rollback").json(), log(n.browser))
    assert restore(n.browser, n.app)["status"] == "restored" and n.notes.exporter_up is True


def test_a_pinned_draft_with_no_comparison_is_analyzed_through_to_monitoring(tmp_path, monkeypatch):
    """Found live (Q7): a reviewed draft has no comparison, and Response stopped as unavailable on
    the comparison's missing request lists. Its starter rule flags a refused key use; Investigation and
    Response then run, and Response can only propose continued monitoring, as the docs say."""
    import hashlib
    import json

    from bounded_agent import draft as drafting

    manifest, reference = drafting.draft(connected(tmp_path / "read").connector.client)
    folder = tmp_path / "manifests" / "notes"
    folder.mkdir(parents=True)
    for name, value in (("manifest.json", manifest), ("reference.json", reference)):
        (folder / name).write_text(json.dumps(value), encoding="utf-8")
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()  # noqa: E731
    (tmp_path / "manifests" / "lock.json").write_text(json.dumps({"lock_version": 1, "systems": {"notes": {
        "manifest": digest(folder / "manifest.json"), "reference": digest(folder / "reference.json")}}}),
        encoding="utf-8")
    env = connected(tmp_path / "pinned", manifests=tmp_path / "manifests")
    assert env.connector.manifest.pinned and "comparison" not in env.connector.manifest.data
    journal, results = RuntimeJournal(tmp_path / "journal"), []

    async def fake_investigation(client, run_id, minutes, progress):
        cited = [client.evidence.data["events"][-1]["event_id"]]
        report = final_report(event_ids=cited, reference_ids=["BASE-NOTES"], risk_level="needs_review",
                              response_review=True)
        return await InvestigationRunner(FakeModel(report), client, investigation.capped(replace(settings(), max_api_rounds=8)),
                                   progress).run(run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest_, progress):
        chosen = proposal(action=INVESTIGATION, target="", event_ids=[client.evidence.data["events"][-1]["event_id"]],
                          reference_ids=["BASE-NOTES", "POL-NOTES-RESPONSE"])
        chosen["alternatives"] = [{"action": other, "tradeoff": f"Synthetic impact of {other}"}
                                  for other in env.connector.profile.actions if other != INVESTIGATION]
        results.append(await ResponseRunner(FakeModel(final(chosen)), client,
                                            investigation.capped(replace(settings(), max_api_rounds=8)), progress).run(
            report=report, evidence_digest=digest_))
        return results[-1]

    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation)
    monkeypatch.setattr(deps, "run_live_response", fake_response)
    monkeypatch.setattr(deps, "load_settings", settings)
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)
    app = create_app(watch_loop=False, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    contract_tools.captures._captures.clear()
    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
            browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
            env.notes.revoked.add("key-ops")
            env.notes.read("key-ops")  # a refused key use: the draft's starter rule flags it
            tick(browser, app)
            tick(browser, app)
            assert any(line.startswith("flagged: a key use at notes-api was refused") for line in log(browser, "alert"))
            assert results and results[-1]["status"] == "completed", results
            assert browser.get("/api/response").json()["proposal"]["action"] == INVESTIGATION
    finally:
        contract_tools.captures._captures.clear()
