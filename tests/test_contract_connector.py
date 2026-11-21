"""The contract connector (O5): a system that serves the agent contract, from its pinned manifest.

The notes service runs in process behind it (tests/contract_fixture.py). Every read is checked
against the contract and the run; a capture is consistent and bound by a digest; an unpinned
manifest observes only; and a whole dashboard runs over it.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from contract_fixture import MANIFESTS, connected
from integrations.contract import manifest as manifests
from integrations.contract.client import ContractProblem
from integrations.contract.settings import validate
from notes_system import FLOW
from product import registry
from product.integration import Connector
from webapp import create_app

FIXTURE = json.loads((MANIFESTS / "notes" / "manifest.json").read_text(encoding="utf-8"))


def control(env, action, target, operation="OP-0000000000A1"):
    return env.notes.contract.handle("POST", f"/controls/{action}", {"Authorization": f"Bearer {env.secrets.joinpath('control.token').read_text().strip()}"},
                                     json.dumps({"operation_id": operation, "target": target,
                                                 "run_id": env.notes.contract.run_id}).encode())[1]


def test_the_registry_builds_it_and_the_settings_are_strict(tmp_path):
    assert "contract" in registry.names() and registry.setup("contract").id == "contract"
    good = validate({"system": "notes", "read_url": "http://127.0.0.1:8790", "control_url": "http://notes-adapter:8791",
                     "read_token_file": "secrets/read.token"}, tmp_path)
    assert good.control_url == "http://notes-adapter:8791" and good.read_token_file == tmp_path / "secrets/read.token"
    for bad in ({"system": "notes"}, {"system": "Notes", "read_url": "http://127.0.0.1:1"},
                {"system": "notes", "read_url": "https://127.0.0.1:8790"},
                {"system": "notes", "read_url": "http://192.0.2.1:8790"},
                {"system": "notes", "read_url": "http://127.0.0.1:8790/path"},
                {"system": "notes", "read_url": "http://user:pw@127.0.0.1:8790"},
                {"system": "notes", "read_url": "http://127.0.0.1:8790", "shell": "x"}):
        with pytest.raises(ValueError):
            validate(bad, tmp_path)


def test_it_implements_the_interface_and_describes_the_system(tmp_path):
    env = connected(tmp_path)
    connector = env.connector
    assert isinstance(connector, Connector) and connector.id == "contract" and connector.manifest.pinned
    described = connector.describe()
    assert described["title"] == "Notes service (test system)" and described["pinned"] is True
    assert described["labels"]["actions"]["restrict_export_flow"] == "Restrict the export helper's flow"
    assert described["labels"]["actions"]["allow_export_flow"] == "Lift the export flow restriction"
    assert described["business"] == {"label": "Reads per minute", "unit": "reads"}
    assert connector.catalog.AUTONOMY_ELIGIBLE == {"restrict_export_flow"}
    assert connector.catalog.forward("restrict_export_flow").target == FLOW
    assert connector.catalog.repair("restart_exporter") is not None and connector.catalog.forward("restart_exporter") is None
    assert connector.system_key() == "notes@http://127.0.0.1:8790"


def test_the_scan_reads_what_changed_bound_to_the_run(tmp_path):
    env = connected(tmp_path)
    scanner, reader = env.connector.scanner(), env.connector.reader()
    env.notes.read("key-staff")
    first = scanner.scan(reader)
    assert first["run_changed"] is True and [e["event_id"] for e in first["new"]] == ["nts-000001", "nts-000002"]
    assert first["business"] == 1 and first["healthy"] is True and first["complete"] is True
    assert env.connector.business_count(first) == 1
    control(env, "restrict_export_flow", FLOW)
    env.notes.export(100)
    second = scanner.scan(reader)
    assert second["run_changed"] is False and [e["event_type"] for e in second["new"]] == ["control_changed", "export_upload"]
    assert env.connector.applied_controls(second["controls"]) == ["restrict_export_flow"]
    assert second["control_events"] == {"restrict_export_flow": "nts-000003"}
    assert second["metrics"]["series"] and len(second["events"]) == 4
    env.notes.reset()
    third = scanner.scan(reader)
    assert third["run_changed"] is True and third["events"] == [] and third["control_events"] == {}


def test_lost_events_and_a_changed_system_are_named(tmp_path):
    from notes_system import NotesSystem
    env = connected(tmp_path, NotesSystem(retained_events=3))
    scanner = env.connector.scanner()
    scanner.scan(env.connector.reader())
    for _ in range(3):
        env.notes.read("key-staff")
    scan = scanner.scan(env.connector.reader())
    assert scan["gap"] is True and scan["complete"] is False
    # A manifest whose actions the system doesn't offer: incompatible until reviewed.
    changed = tmp_path / "manifests"
    shutil.copytree(MANIFESTS, changed)
    data = json.loads((changed / "notes" / "manifest.json").read_text(encoding="utf-8"))
    data["actions"][0]["target"] = "exporter/other>export.example.test"
    (changed / "notes" / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    other = connected(tmp_path, manifests=changed).connector
    with pytest.raises(ContractProblem) as refused:
        other.scanner().scan(other.reader())
    assert refused.value.kind == "incompatible" and other.read_problem(refused.value).fix


def test_a_capture_is_consistent_and_investigation_reads_only_it(tmp_path):
    env = connected(tmp_path)
    env.notes.read("key-staff")
    env.notes.export(2048, destination="elsewhere.example.test")
    evidence = asyncio.run(env.connector.capture(5))
    assert evidence.mode == "contract" and len(evidence.digest()) == 64 and asyncio.run(evidence.is_current())
    assert evidence.data["latest_sequence"] == 3 and evidence.profile.event_id_pattern == "^nts-[0-9]{6}$"
    events = asyncio.run(evidence.call_tool("get_it_recent_events", {"minutes": 5, "limit": 100})).structured_content
    assert events["status"] == "ok" and [e["event_id"] for e in events["events"]] == ["nts-000001", "nts-000002",
                                                                                       "nts-000003"]
    environment = asyncio.run(evidence.call_tool("get_it_environment", {})).structured_content
    assert environment["system"] == "notes" and environment["controls"]["controls"]["revoke_key"]["in_effect"] is False
    catalog = asyncio.run(evidence.call_tool("get_reference_catalog", {})).structured_content
    assert catalog["status"] == "ok" and "POL-NOTES-RESPONSE" in catalog["ids"]["response_policies"]
    digest = evidence.digest()
    env.notes.read("key-ops")  # a newer event alone leaves the capture current (Q12)
    assert asyncio.run(evidence.is_current()) and evidence.digest() == digest
    env.notes.restricted = True  # a control changed outside the agent makes it stale
    assert not asyncio.run(evidence.is_current()) and evidence.digest() == digest
    stale = asyncio.run(evidence.call_tool("get_it_recent_events", {"minutes": 5, "limit": 10})).structured_content
    assert stale["status"] == "stale_evidence"


def test_an_unpinned_manifest_observes_only(tmp_path):
    folder = tmp_path / "manifests"
    shutil.copytree(MANIFESTS, folder)
    path = folder / "notes" / "manifest.json"
    path.write_text(path.read_text(encoding="utf-8").replace("Notes service (test system)", "Notes service, edited"),
                    encoding="utf-8")
    connector = connected(tmp_path, manifests=folder).connector
    assert connector.manifest.pinned is False and "observing only" in connector.describe()["status"]
    assert connector.catalog.AUTONOMY_ELIGIBLE == frozenset()
    assert connector.pinned_policy(connector.references()) is None
    policy = connector.references().lookup("response_policies", "POL-NOTES-RESPONSE")["record"]
    assert connector.catalog.grantable("revoke_key", "key-ops", policy) is False


def test_a_stopped_operation_is_looked_up_never_resent(tmp_path):
    env = connected(tmp_path)
    control(env, "revoke_key", "key-ops", "OP-0000000000B1")
    assert asyncio.run(env.connector.lookup({"operation_id": "OP-0000000000B1"}))["verdict"] == "applied"
    control(env, "restore_key", "key-ops", "OP-0000000000B2")
    assert asyncio.run(env.connector.lookup({"operation_id": "OP-0000000000B1"}))["verdict"] == "reversed"
    assert asyncio.run(env.connector.lookup({"operation_id": "OP-0000000000BF"}))["verdict"] == "not_applied"


def test_a_whole_dashboard_runs_over_a_contract_system(tmp_path):
    env = connected(tmp_path)
    app = create_app(watch_loop=False, connector=env.connector)
    browser = TestClient(app, base_url="http://127.0.0.1:8000")
    browser.headers.update({"X-Dashboard-Token": app.state.dashboard_token})
    env.notes.read("key-staff")
    app.state.watch.reader = env.connector.reader()
    app.state.watch.seen()
    asyncio.run(app.state.watch.tick())
    overview = browser.get("/api/overview").json()
    assert overview["connector"]["title"] == "Notes service (test system)" and overview["connector"]["pinned"] is True
    assert overview["system"]["last_scan"]["business"] == 1 and overview["map"]["topology"]["title"] == "Notes service"


@pytest.mark.parametrize("change", [
    lambda m: m.update(shell="x"),
    lambda m: m["actions"][1].update(autonomy=True),                      # only restrict_flow may
    lambda m: m["actions"][4].update(reversal="unrestart"),               # a repair has no reversal
    lambda m: m["actions"][0].update(reversal="revoke_key"),              # a name used twice
    lambda m: m.update(event_id_pattern="nts-[0-9]+"),                    # unanchored
    lambda m: m.update(mission="Survive the attack in the expected answer."),  # no scenario words
    lambda m: m.update(contract_major=2),
    lambda m: m["map"]["edges"].append({"id": "x", "from": "api", "to": "nowhere", "label": "x", "sides": "rl"}),
])
def test_a_malformed_manifest_is_refused(change):
    data = json.loads(json.dumps(FIXTURE))
    change(data)
    with pytest.raises(ValueError):
        manifests.validate(data)


def test_every_pinned_digest_is_current():
    for folder in (manifests.MANIFESTS, MANIFESTS):
        for system, pinned in manifests.lock(folder).items():
            loaded = manifests.load(system, folder)
            assert loaded.pinned, (folder, system)
            expected = {"manifest": loaded.digest, "reference": loaded.reference_digest}
            if "map" in pinned:  # S3: a reviewed map beside the manifest, pinned too
                found = manifests.load_map(loaded, folder)
                assert found["status"] == "pinned", (folder, system, found["detail"])
                expected["map"] = found["digest"]
            assert pinned == expected
    assert (manifests.MANIFESTS / "lock.json").is_file()
