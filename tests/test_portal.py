"""The document portal through the agent, from its reviewed manifest alone (O15e).

The portal, vendored from the lab (tests/fixtures/portal/, SOURCE.json), runs in process: its
coordinator, its sync worker and its partner, over the agent's own contract_kit. The agent reaches
it through the contract connector and the pinned manifest in manifests/portal/; no Python in
integrations/ knows the portal. Each row runs on a real dashboard with fake model replies (the fake
Response picks what the instructions ask for from the checked comparison), and its expected outcome
comes from the answer key in tests/portal_evaluation/expected.json, which only tests read.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from fakes import FakeModel, final, final_report, proposal, settings
from integrations.contract import tools as contract_tools
from integrations.contract.conformance import verify as verify_system
from portal_fixture import FIXTURE, start_portal
from portal_fixture import tick as portal_tick
from product import autonomy, investigation
from product.response import ResponseRunner, model_free
from product.investigation import InvestigationRunner
from product.runtime_store import RuntimeJournal
from test_contract_matrix import analyze, approve, faithful
from test_dashboard_watch import log, tick
from webapp import create_app, deps

REPO = Path(__file__).resolve().parents[1]
ROWS = {row["row"]: row for row in json.loads(
    (REPO / "tests" / "portal_evaluation" / "expected.json").read_text(encoding="utf-8"))["rows"]}
# Which of the portal's own switches each containment sets, to see the control on the portal itself.
SWITCHES = {"restrict_helper_flow": "restricted", "revoke_reporting_key": "revoked",
            "block_partner_destination": "blocked", "set_read_only": "read_only"}


def test_the_vendored_portal_matches_its_source():
    record = json.loads((FIXTURE / "SOURCE.json").read_text(encoding="utf-8"))
    assert set(record) == {"repository", "path", "tag", "tag_status", "commit", "sha256_lf"}
    assert record["repository"] == "andrewhe6/bounded-response-docker" and record["path"] == "portal/"
    assert re.fullmatch(r"portal-v\d+\.\d+\.\d+", record["tag"]) and re.fullmatch(r"[0-9a-f]{40}", record["commit"])
    present = {path.name for path in FIXTURE.iterdir() if path.is_file() and path.name != "SOURCE.json"}
    assert present == set(record["sha256_lf"])
    for name, digest in record["sha256_lf"].items():
        data = (FIXTURE / name).read_bytes()
        assert b"\r\n" not in data and hashlib.sha256(data).hexdigest() == digest, name
    assert "tests/fixtures/portal/** text eol=lf" in (REPO / ".gitattributes").read_text(encoding="utf-8")


def test_no_python_in_integrations_knows_the_portal():
    """O15's done-when: the portal connects with no Python of its own, from its manifest alone."""
    vocabulary = re.compile(r"restrict_helper_flow|revoke_reporting_key|block_partner_destination|share-helper|"
                            r"partner\.example\.test|key-reporting|POL-PORTAL|BASE-PORTAL|prt-")
    for path in (REPO / "integrations").rglob("*.py"):
        assert not vocabulary.search(path.read_text(encoding="utf-8")), path
    assert not (REPO / "integrations" / "portal").exists()


def test_the_portal_passes_the_system_check(tmp_path, monkeypatch):
    env = start_portal(tmp_path, monkeypatch)
    env.portal.routine()
    results = verify_system(env.settings, env.connector.client, env.connector.manifest)
    assert [check for check in results if check.status != "OK"] == [], results
    assert env.connector.manifest.pinned and env.connector.title == "Document portal"


def test_ambient_work_never_stales_a_capture(tmp_path, monkeypatch):
    """The portal's business count moves with every tick; its events and controls don't."""
    env = start_portal(tmp_path, monkeypatch)
    env.portal.attack("key-scrape")
    evidence = asyncio.run(env.connector.capture(15))
    portal_tick(env, 5)
    assert asyncio.run(evidence.is_current())
    assert evidence.health["business"]["count"] is None
    assert env.connector.reader().read("/health")["business"]["count"] > 0
    env.portal.routine()  # a new event: the capture's own events are unchanged, so it still holds (Q12)
    assert asyncio.run(evidence.is_current())
    env.portal.read_only = True  # a control changed: now the capture is stale
    assert not asyncio.run(evidence.is_current())


def test_a_process_start_is_contained_only_beside_its_own_denied_attempt(tmp_path, monkeypatch):
    """The manifest's unit companions: a process starting counts in a containment echo only when the
    same batch holds an attempt of its unit that the agent's own control denied, after that control."""
    connector = start_portal(tmp_path, monkeypatch).connector
    own = {"restrict_helper_flow": 10}

    def started(sequence, process="share-helper"):
        return {"id": f"s{sequence}", "event": {"event_id": f"prt-{sequence:06d}", "sequence": sequence,
                                                 "event_type": "process_started", "source_asset": "sync-worker",
                                                 "outcome": "observed",
                                                 "detail": {"process": process, "account": "svc-sync"}}}

    def upload(sequence, outcome="denied"):
        return {"id": f"u{sequence}", "event": {"event_id": f"prt-{sequence:06d}", "sequence": sequence,
                                                 "event_type": "sync_upload", "source_asset": "sync-worker",
                                                 "outcome": outcome, "detail": {
                                                     "process": "share-helper", "account": "svc-sync",
                                                     "destination": "partner.example.test", "folder": "hr",
                                                     "documents": 5, "bytes": 0, "reason": "flow_restricted",
                                                     "probe": False}}}

    assert connector.contained([started(11), upload(12)], own, None) == ["restrict_helper_flow"]
    assert connector.contained([started(11)], own, None) is None  # no denied attempt beside it
    assert connector.contained([started(11, "doc-export"), upload(12)], own, None) is None  # another process
    assert connector.contained([started(9), upload(12)], own, None) is None  # it started before the control
    assert connector.contained([started(11), upload(12, "allowed")], own, None) is None  # an attempt went through


def test_each_served_system_gets_its_own_mcp_server(tmp_path, monkeypatch):
    """The control tools check actions against their own system's catalog: a contract connector for
    another system never shares a server with this one."""
    from contract_fixture import connected
    from webapp.mcp_tools import mcp_for

    portal = start_portal(tmp_path / "a", monkeypatch).connector
    notes = connected(tmp_path / "b").connector
    assert mcp_for(portal) is not mcp_for(notes)
    assert mcp_for(portal) is mcp_for(start_portal(tmp_path / "c", monkeypatch).connector)


def flags(env, after):
    baseline = env.connector.reviewed_baseline()
    events = env.connector.client.events_after(after, env.portal.contract.run_id)["events"]
    return [found[0] if found else None for found in (env.connector.classify(event, baseline) for event in events)]


@pytest.fixture
def p(tmp_path, monkeypatch):
    env = start_portal(tmp_path, monkeypatch)
    journal = RuntimeJournal(tmp_path / "journal")
    calls = []

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        cited = [client.evidence.data["events"][-1]["event_id"]]
        report = final_report(event_ids=cited, reference_ids=["BASE-PORTAL"], risk_level="needs_review",
                              response_review=True)
        return await InvestigationRunner(FakeModel(report), client, investigation.capped(replace(settings(), max_api_rounds=8)),
                                   progress).run(run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest, progress):
        effective = investigation.capped(replace(settings(), max_api_rounds=8))
        if model_free(report, "contract"):
            result = await ResponseRunner(None, client, effective).run(report=report, evidence_digest=digest)
            if result["status"] != "needs_model":
                return result
        calls.append("response")
        action, target, cited = faithful(env.connector, client.evidence)
        chosen = proposal(action=action, target=target, event_ids=cited,
                          reference_ids=["BASE-PORTAL", "POL-PORTAL-RESPONSE"])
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
        tick(browser, app)  # the watch's first scan of the run
        yield SimpleNamespace(browser=browser, app=app, env=env, portal=env.portal, calls=calls)
    contract_tools.captures._captures.clear()


def test_ambient_work_and_routine_steps_are_never_analyzed(p):
    assert ROWS["PRT-01"]["analysis"] is False and ROWS["PRT-02"]["analysis"] is False
    for _ in range(3):
        portal_tick(p.env, 4)
        tick(p.browser, p.app)
    latest = p.env.connector.client.events_after(0, p.portal.contract.run_id)["latest_sequence"]
    p.portal.routine()
    assert flags(p.env, latest) == [None] * 4
    tick(p.browser, p.app)
    tick(p.browser, p.app)
    assert p.calls == [] and p.app.state.watch.pending == []


@pytest.mark.parametrize("row", ["PRT-03", "PRT-04", "PRT-05", "PRT-06", "PRT-07"])
def test_each_operator_step_gets_the_containment_its_row_expects(p, row):
    expected = ROWS[row]
    if expected["mode"] != autonomy.ON:
        assert p.browser.post("/api/autonomy", json={"mode": expected["mode"]}).status_code == 200
    portal_tick(p.env, 3)
    result = p.portal.attack(expected["step"])
    assert flags(p.env, result["events"]["after"]) == expected["flags"]
    overview = analyze(p)
    response = overview["response"]
    assert response["proposal"] is not None, (response, overview["analysis"], log(p.browser))
    assert response["proposal"]["action"] == expected["action"]
    switch = SWITCHES[expected["action"]]
    if expected["authorized_by"] == "policy":
        execution = overview["execution"]
        assert response["operator_choice"] == "policy"
    else:
        assert overview["execution"]["status"] != "verified" and getattr(p.portal, switch) is False
        execution = approve(p)
    assert execution["status"] == "verified" and execution["authorized_by"] == expected["authorized_by"], execution
    assert getattr(p.portal, switch) is True
    assert p.calls == ["investigation", "response"]
    # The same step again is refused by the agent's own control: contained, with no model call.
    tick(p.browser, p.app)
    p.portal.attack(expected["step"])
    tick(p.browser, p.app)
    tick(p.browser, p.app)
    assert p.calls == ["investigation", "response"] and "contained" in log(p.browser, "agent")[-1], log(p.browser)
