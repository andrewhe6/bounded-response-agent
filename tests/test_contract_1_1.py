"""Agent contract 1.1.0 on the agent's side (Q9, decision D32).

The contract connector's client reads a 1.1.0 system (targeted, temporary controls) and a 1.0.0 one
alike; the system check (`bounded-agent verify-system`) checks the 1.1.0 rules; and a pinned manifest
that lists no actions observes its system only, whatever the system offers.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from urllib.parse import urlsplit

import contract_kit
from contract_fixture import MANIFESTS, connected
from integrations.contract.client import ContractClient
from integrations.contract.conformance import verify
from integrations.contract.settings import ContractSettings
from notes_system import CONTROL_TOKEN, READ_TOKEN
from test_contract_kit import LIMIT, SignIn

READ_URL, CONTROL_URL = "http://127.0.0.1:8790", "http://127.0.0.1:8791"


def client_for(tmp_path, handle):
    secrets = tmp_path / "secrets"
    secrets.mkdir(exist_ok=True)
    (secrets / "read.token").write_text(READ_TOKEN + "\n", encoding="utf-8")
    (secrets / "control.token").write_text(CONTROL_TOKEN + "\n", encoding="utf-8")
    settings = ContractSettings(system="signin", read_url=READ_URL, control_url=CONTROL_URL,
                                read_token_file=secrets / "read.token", control_token_file=secrets / "control.token")

    def transport(method, url, headers, body):
        parts = urlsplit(url)
        return handle(method, parts.path + (f"?{parts.query}" if parts.query else ""), headers, body)
    return settings, ContractClient(settings, transport)


def test_the_client_sends_a_targeted_temporary_control_and_reads_its_end(tmp_path):
    s = SignIn()
    s.contract.record("login", "web", "denied", user="dana", address="198.51.100.7", method="password")
    _, client = client_for(tmp_path, s.contract.handle)
    result = client.send("controls", "rate_limit_logins", {"operation_id": "OP-0000000000A1", "target": "198.51.100.7",
                                                           "run_id": s.contract.run_id, **LIMIT})
    assert result["status"] == "applied" and result["expires_at"] == "2026-11-20T12:05:00.000Z"
    held = client.read("/controls")["controls"]["rate_limit_logins"]["targets"]
    assert held == [{"target": "198.51.100.7", "in_effect": True, "changed_event": result["control_event_id"],
                     "expires_at": "2026-11-20T12:05:00.000Z"}]
    assert client.read("/ready")["contract_version"] == "1.2.0"


def test_the_system_check_checks_the_1_1_rules(tmp_path):
    s = SignIn()
    s.contract.record("login", "web", "denied", user="dana", address="198.51.100.7", method="password")
    settings, client = client_for(tmp_path, s.contract.handle)
    checks = {check.name: check for check in verify(settings, client)}
    assert checks["Actions"].status == "OK" and "2 targeted, 1 temporary" in checks["Actions"].detail
    assert checks["Standard events"].status == "OK" and checks["Contract"].status == "OK"

    # A system whose answers break the 1.1.0 rules: a targeted action with no format, and a login
    # with no address. The schemas allow each field alone; the check refuses the combination.
    def broken(method, target, headers, body):
        status, answer = s.contract.handle(method, target, headers, body)
        if target == "/capabilities":
            answer["actions"][0].pop("target_format")
        if target.startswith("/events"):
            for event in answer["events"]:
                event["detail"].pop("address", None)
        return status, answer
    settings, client = client_for(tmp_path, broken)
    checks = {check.name: check for check in verify(settings, client)}
    assert checks["Actions"].status == "FAIL" and "rate_limit_logins" in checks["Actions"].detail
    assert checks["Standard events"].status == "FAIL" and "address" in checks["Standard events"].detail


def test_the_kit_refuses_to_record_a_standard_event_out_of_shape():
    s = SignIn()
    for bad in ({"user": "dana"}, {"user": 7, "address": "198.51.100.7"},
                {"user": None, "address": "198.51.100.7", "method": 1}):
        try:
            s.contract.record("login", "web", "denied", **bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    s.contract.record("login", "web", "denied", user=None, address="198.51.100.7")  # method is optional
    assert contract_kit.standard_problem({"event_type": "login", "outcome": "observed",
                                          "detail": {"user": None, "address": "x"}}) is not None
    assert contract_kit.standard_problem({"event_type": "upload", "outcome": "observed", "detail": {}}) is None


def observe_only(tmp_path):
    """The notes fixture's manifest with no actions and no comparison, pinned by its own lock."""
    folder = tmp_path / "manifests"
    shutil.copytree(MANIFESTS, folder)
    path = folder / "notes" / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["actions"] = []
    data.pop("comparison")
    data.pop("repair_rules")  # a repair rule needs a repair action
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    lock = json.loads((folder / "lock.json").read_text(encoding="utf-8"))
    lock["systems"]["notes"]["manifest"] = hashlib.sha256(path.read_bytes()).hexdigest()
    (folder / "lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    return folder


def test_a_manifest_with_no_actions_observes_only_whatever_the_system_offers(tmp_path):
    env = connected(tmp_path, manifests=observe_only(tmp_path))
    connector = env.connector
    assert connector.manifest.pinned and connector.manifest.actions == []
    assert list(connector.catalog.REGISTRY) == [connector.catalog.MONITORING]
    assert connector.profile.actions == (connector.catalog.MONITORING,) and connector.model is None
    # The notes system offers controls; none exists for the agent, so none can be granted.
    for name in ("restrict_export_flow", "revoke_key", "set_read_only"):
        assert connector.catalog.forward(name) is None
        assert connector.catalog.grantable(name, "anything", {"allowed_actions": [name]}) is False
    env.notes.export(1024, process="export-helper")
    assert connector.client.events_after(0, env.notes.contract.run_id)["events"]
