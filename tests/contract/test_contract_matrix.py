"""A contract system through the whole agent, from its manifest alone (O5's and O17's done-when).

The notes service (tests/support/notes_system.py), served by contract_kit and run in process, goes through
the matrix's kinds of rows on a real dashboard: ambient work is never analyzed; an unapproved
helper's uploads are restricted under bounded autonomy (decision D23: the restrict_flow kind, named
by both the pinned manifest and the pinned policy); a key's misuse waits for approval and is
revoked; Bounded Response's own control explains the next attempts without a model call; a failed service
is repaired after approval. Investigation and Response get fake model replies; the fake Response picks
what the instructions ask for from the comparison. Nothing here names the notes service in
Python outside its own test fixture.
"""

from __future__ import annotations

from dataclasses import replace

from starlette.testclient import TestClient

from contract_fixture import connected
from fakes import FakeModel, final, final_report, proposal, settings
from integrations.contract import tools as contract_tools
from product import autonomy, investigation
from product.response import ResponseRunner
from product.investigation import InvestigationRunner
from product.runtime_store import RuntimeJournal
from dashboard import log, restore, tick
from webapp import create_app, deps
from contract_dashboard import analyze, approve, MONITORING
from contract_dashboard import n  # noqa: F401 - a fixture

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
    # The next attempt is denied by Bounded Response's own control: contained, with no model call.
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
        chosen = proposal(action=MONITORING, target="", event_ids=[client.evidence.data["events"][-1]["event_id"]],
                          reference_ids=["BASE-NOTES", "POL-NOTES-RESPONSE"])
        chosen["other_options"] = [{"action": other, "would_stop": "Synthetic", "why_not": f"Synthetic impact of {other}"}
                                  for other in env.connector.profile.actions if other != MONITORING]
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
            assert browser.get("/api/response").json()["proposal"]["action"] == MONITORING
    finally:
        contract_tools.captures._captures.clear()
