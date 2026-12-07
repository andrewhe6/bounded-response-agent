"""The document portal through Bounded Response, from its reviewed manifest alone (O15e).

The portal, vendored from the lab (tests/fixtures/portal/, SOURCE.json), runs in process: its
coordinator, its sync worker and its partner, over Bounded Response's own contract_kit. Bounded Response reaches
it through the contract connector and the pinned manifest in manifests/portal/; no Python in
integrations/ knows the portal. Each row runs on a real dashboard with fake model replies (the fake
Response picks what the instructions ask for from the comparison), and its expected outcome
comes from the answer key in tests/portal_evaluation/expected.json, which only tests read.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re

import pytest

from integrations.contract.conformance import verify as verify_system
from portal_fixture import FIXTURE, start_portal
from portal_fixture import tick as portal_tick
from product import autonomy
from contract_dashboard import analyze, approve
from dashboard import log, tick
from portal_dashboard import REPO, ROWS
from portal_dashboard import p  # noqa: F401 - a fixture

# Which of the portal's own switches each control sets, to see the control on the portal itself.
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
    """The manifest's unit companions: a process starting counts in an echo only when the
    same batch holds an attempt of its unit that Bounded Response's own control denied, after that control."""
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
    # The same step again is refused by Bounded Response's own control: contained, with no model call.
    tick(p.browser, p.app)
    p.portal.attack(expected["step"])
    tick(p.browser, p.app)
    tick(p.browser, p.app)
    assert p.calls == ["investigation", "response"] and "contained" in log(p.browser, "agent")[-1], log(p.browser)


# ----- Section T (T5, T9): the portal's 1.1.0 variants, from its rows -----

def test_prt08_a_tainted_upload_is_quarantined_after_approval_and_released(p):
    expected = ROWS["PRT-08"]
    portal_tick(p.env, 3)
    result = p.portal.attack(expected["step"])
    assert flags(p.env, result["events"]["after"]) == expected["flags"]
    overview = analyze(p)
    proposal = overview["response"]["proposal"]
    assert (proposal["action"], proposal["target"]) == (expected["action"], expected["target"])
    assert [item["id"] for item in proposal["techniques"]["techniques"]] == expected["techniques"]
    assert expected["not_offered"] in {entry["id"] for item in proposal["techniques"]["missing"]
                                       for entry in item["countermeasures"]}
    assert proposal["gate"]["outcome"] == "approval" and p.portal.quarantined == set()  # a new kind always waits
    execution = approve(p)
    assert execution["status"] == "verified" and execution["authorized_by"] == "operator", execution
    assert p.portal.quarantined == {expected["target"]}
    assert p.portal.read("key-ben", "shared", 1, document=expected["target"]) == "denied"


def test_prt09_a_path_probe_is_flagged_and_answered_by_what_the_portal_doesnt_offer(p):
    expected = ROWS["PRT-09"]
    portal_tick(p.env, 3)
    result = p.portal.attack(expected["step"])
    found = flags(p.env, result["events"]["after"])
    assert len(found) == expected["requests"] and {str(index): rule for index, rule in enumerate(found) if rule} == \
        expected["flags_at"]
    overview = analyze(p)
    proposal = overview["response"]["proposal"]
    assert proposal["action"] == expected["action"]
    view = proposal["techniques"]
    assert [item["id"] for item in view["techniques"]] == expected["techniques"]
    # Nothing the portal declares counters the probing itself (D3FEND relates revoking a key to brute force in
    # general; the comparison, not the knowledge, says that no option stops this activity).
    assert all("T1595.003" not in option["counters"] for option in view["options"].values())
    assert expected["not_offered"] in {entry["id"] for item in view["missing"] for entry in item["countermeasures"]}


# ----- Area OPT (OPT-2b, OPT-7): the portal's 1.3.0 controls -----

def test_prt10_a_leaked_share_link_is_suspended_and_staff_still_open_the_document(p):
    """OPT-2b: a document read from outside through its share link; suspending the link, the least disruptive option,
    leaves staff on their own workstations reading it. A share link is suspended only for a flagged read."""
    expected = ROWS["PRT-10"]
    portal_tick(p.env, 3)
    result = p.portal.attack(expected["step"])
    assert flags(p.env, result["events"]["after"]) == expected["flags"]
    overview = analyze(p)
    proposal = overview["response"]["proposal"]
    assert (proposal["action"], proposal["target"]) == (expected["action"], expected["target"])
    assert proposal["gate"]["outcome"] == "approval" and p.portal.suspended == set()
    execution = approve(p)
    assert execution["status"] == "verified" and execution["authorized_by"] == expected["authorized_by"], execution
    assert p.portal.suspended == {expected["target"]}
    assert p.portal.read("key-ana", "projects", 1, client="ws-ana", document=expected["target"]) == "allowed"
    assert p.portal.read("key-ana", "projects", 1, client="203.0.113.88", document=expected["target"]) == "denied"


def test_prt08_a_tainted_upload_aims_no_share_link_suspension_at_the_upload(p):
    """OPT-2b: the tainted upload's flag is an upload, not a read through a link: the suspension has no target there,
    so the quarantine stays the answer (the manifest's `target_when`)."""
    portal_tick(p.env, 3)
    p.portal.attack(ROWS["PRT-08"]["step"])
    overview = analyze(p)
    suspend = next(item for item in overview["response"]["proposal"]["observed_comparison"]["candidates"]
                   if item["action"] == "suspend_share_link")
    assert suspend["target"] == "" and not suspend["preconditions_hold"]


def test_opt7_a_quarantined_document_is_purged_only_by_a_person_who_acknowledges_it(p):
    """OPT-7 (D74): after the quarantine holds and someone tries the document again, deleting it for good is an option a
    person may choose; it is approved only with the acknowledgement, and verified, with no undo."""
    portal_tick(p.env, 3)
    p.portal.attack(ROWS["PRT-08"]["step"])
    overview = analyze(p)
    purge = next(item for item in overview["response"]["proposal"]["observed_comparison"]["candidates"]
                 if item["action"] == "purge_quarantined_file")
    assert not purge["preconditions_hold"] and purge["failed_preconditions"][0].startswith("required_step_not_in_effect")
    assert approve(p)["status"] == "verified"
    document = ROWS["PRT-08"]["target"]
    assert p.portal.read("key-ben", "shared", 1, client="ws-ben", log=True, document=document) == "denied"
    overview = analyze(p)
    proposal = overview["response"]["proposal"]
    purge = next(item for item in proposal["observed_comparison"]["candidates"] if item["action"] == "purge_quarantined_file")
    assert purge["preconditions_hold"] and purge["target"] == document and proposal["action"] != "purge_quarantined_file"
    reply = p.browser.post("/api/response/choose", json={"proposal_id": proposal["proposal_id"],
                                                         "action": "purge_quarantined_file", "target": document})
    assert reply.status_code == 200, reply.text
    chosen = reply.json()["proposal"]
    assert chosen["gate"]["outcome"] == "approval" and "can't be undone" in chosen["gate"]["reason"]
    exact = {key: chosen[key] for key in ("proposal_id", "action", "target")}
    refused = p.browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True})
    assert refused.status_code == 409 and refused.json()["acknowledge"] is True and p.portal.purged == set()
    reply = p.browser.post("/api/response/review", json={**exact, "choice": "approve", "execute": True,
                                                         "acknowledged": True})
    assert reply.status_code == 200, reply.text
    p.browser.portal.call(lambda: p.app.state.executor_task)
    execution = p.browser.get("/api/overview").json()["execution"]
    assert execution["status"] == "verified" and execution["authorized_by"] == "operator", execution
    assert p.portal.purged == {document}
    tick(p.browser, p.app)
    assert "purge_quarantined_file" not in {item["action"] for item in p.browser.get("/api/rollback").json()["candidates"]}


def test_opt2_the_partner_rate_limit_is_held_for_its_set_time_and_its_own_end_is_no_outside_change(tmp_path, monkeypatch):
    """OPT-2b (D81): the rate limit on the partner uploads is an exact control the portal holds for five minutes and
    lifts itself. Every apply sends that time, nobody chooses it; the gate lets it run automatically within the policy's
    limits; and its end, the portal's own act, is never flagged as a change made outside Bounded Response."""
    from datetime import datetime, timedelta, timezone
    from integrations.contract.executor import ContractExecutor
    from product import gate

    env = start_portal(tmp_path, monkeypatch)
    from product.reference_store import ReferenceStore
    catalog = env.connector.catalog
    policy = ReferenceStore(REPO / "manifests" / "portal" / "reference.json").lookup(
        "response_policies", "POL-PORTAL-RESPONSE")["record"]
    entry = catalog.REGISTRY["rate_limit_partner_sync"]
    assert entry.duration == 300 and entry.temporary and not entry.targeted
    body = ContractExecutor.body(type("Executor", (), {"catalog": catalog})(), "rate_limit_partner_sync", "OP-0000000000A1",
                                 {"run_id": env.portal.contract.run_id})
    assert body["duration_seconds"] == 300
    assert "duration_seconds" not in ContractExecutor.body(type("Executor", (), {"catalog": catalog})(),
                                                           "lift_partner_sync_limit", "OP-0000000000A2",
                                                           {"run_id": env.portal.contract.run_id})
    now = datetime.now(timezone.utc)
    request = {"operation": "rate_limit_partner_sync", "target": entry.target}
    assert gate.judge(request, catalog=catalog, policy=policy, now=now)["outcome"] == "automatic"
    assert gate.judge({**request, "duration_seconds": 60}, catalog=catalog, policy=policy, now=now)["outcome"] == "denied"
    shorter = {**policy, "limits": {"actions": {"rate_limit_partner_sync": {"automatic": {"max_duration_seconds": 120}}}}}
    waits = gate.judge(request, catalog=catalog, policy=shorter, now=now)
    assert waits["outcome"] == "approval" and "300 seconds is longer than the automatic limit of 120" in waits["reason"]
    hard = {**policy, "limits": {"actions": {"rate_limit_partner_sync": {"hard": {"max_duration_seconds": 120}}}}}
    assert gate.judge(request, catalog=catalog, policy=hard, now=now)["outcome"] == "denied"
    # Applied through the portal's own contract, with the body the executor sends: a burst is refused until it ends.
    headers = {"authorization": "Bearer " + (tmp_path / "portal-secrets" / "agent_control_token").read_text()}
    status, answer = env.portal.contract.handle("POST", "/controls/rate_limit_partner_sync", headers,
                                                json.dumps(body).encode())
    assert status == 200 and answer["status"] == "applied", answer
    assert env.portal.sync_limited
    clock = env.portal.contract.clock
    env.portal.contract.clock = lambda: clock() + timedelta(seconds=301)
    ended = env.portal.contract.sweep()
    assert [event["detail"]["reason"] for event in ended] == ["expired"] and not env.portal.sync_limited
    baseline = env.connector.reviewed_baseline()
    assert env.connector.classify(ended[0], baseline) is None
    by_hand = {**ended[0], "detail": {**ended[0]["detail"], "reason": "operator"}}
    assert env.connector.classify(by_hand, baseline)[0] == "P5"
