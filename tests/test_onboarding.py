"""Onboarding a system (O13): the adapter template's starter manifest, `bra connect`'s drafts, and the
agent's own container.

The template's adapter (an example wiki) runs in process behind the contract connector with the
template's starter manifest, pinned in a test lock: the agent reads it and flags from its manifest
alone. `bra connect` drafts a valid, unpinned manifest from a running system's own answers. The
agent's image and Compose override keep to loopback, read-only, no capability and no socket.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
from pathlib import Path

import pytest

from contract_fixture import connected
from integrations.contract.connector import ContractConnector
from integrations.contract.manifest import load, validate
from integrations.contract.settings import ContractSettings
from product.reference_store import validate_envelope
from test_adapter_template import ADMIN, CONTROL, READ, App, adapter_module, write

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "adapter"


def tool(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_starter_manifest_runs_the_template_adapter_from_data_alone(tmp_path):
    manifest = json.loads((TEMPLATE / "manifest.example.json").read_text(encoding="utf-8"))
    validate(manifest)
    validate_envelope(json.loads((TEMPLATE / "reference.example.json").read_text(encoding="utf-8")))
    folder = tmp_path / "manifests" / "wiki"
    folder.mkdir(parents=True)
    shutil.copyfile(TEMPLATE / "manifest.example.json", folder / "manifest.json")
    shutil.copyfile(TEMPLATE / "reference.example.json", folder / "reference.json")
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()  # noqa: E731
    (tmp_path / "manifests" / "lock.json").write_text(json.dumps({"lock_version": 1, "systems": {"wiki": {
        "manifest": digest(folder / "manifest.json"), "reference": digest(folder / "reference.json")}}}),
        encoding="utf-8")
    config = json.loads((TEMPLATE / "adapter.example.json").read_text(encoding="utf-8"))
    log = tmp_path / "wiki.jsonl"
    log.write_text("", encoding="utf-8")
    config["logs"][0]["path"], config["state_dir"] = str(log), str(tmp_path / "state")
    secrets = {"/run/secrets/agent_read_token": READ, "/run/secrets/agent_control_token": CONTROL,
               "/run/secrets/app_admin_token": ADMIN}
    adapter = adapter_module.Adapter(config, call=App(), secret=secrets.__getitem__)
    (tmp_path / "read.token").write_text(READ, encoding="utf-8")

    def transport(method, url, headers, body):
        return adapter.contract.handle(method, url.split(":8790", 1)[1], headers, body)
    settings = ContractSettings("wiki", "http://wiki-adapter:8790", "http://wiki-adapter:8790",
                                tmp_path / "read.token", None)
    connector = ContractConnector(settings, transport=transport, manifests=tmp_path / "manifests")
    assert connector.manifest.pinned and connector.title == "Wiki (example)"
    write(log, {"kind": "export", "job": "backup-job", "account": "svc-backup", "destination": "backup.example.test",
                "result": "ok", "bytes": 10},
          {"kind": "export", "job": "copy-tool", "account": "editor-17", "destination": "paste.example.test",
           "result": "ok", "bytes": 99})
    adapter.poll()
    scan = connector.scanner().scan(connector.reader())
    flags = [connector.classify(event, connector.reviewed_baseline()) for event in scan["new"]]
    # The services' first health reads, the approved backup, then the copy tool's upload outside the baseline.
    assert [flag[0] if flag else None for flag in flags] == [None, None, None, "W1"]


def test_bra_connect_drafts_a_valid_manifest_that_observes_only(tmp_path):
    env = connected(tmp_path)
    connect = tool("connect_system")
    manifest, reference = connect.draft(env.connector.client)
    validate(manifest)
    validate_envelope(reference)
    assert manifest["system"] == "notes" and manifest["title"].endswith("(draft)")
    assert {action["name"] for action in manifest["actions"]} == {
        "restrict_export_flow", "revoke_key", "block_export_destination", "set_read_only", "restart_exporter"}
    assert not any(action["autonomy"] for action in manifest["actions"]) and "comparison" not in manifest
    assert reference["response_policies"][0]["approval_required_for"] == reference["response_policies"][0][
        "allowed_actions"][1:]
    out = tmp_path / "drafts"
    folder = out / "notes"
    folder.mkdir(parents=True)
    for name, value in (("manifest.json", manifest), ("reference.json", reference)):
        (folder / name).write_text(json.dumps(value), encoding="utf-8")
    assert load("notes", out).pinned is False  # a draft is never pinned


def test_the_agents_container_keeps_to_loopback_and_holds_no_socket(monkeypatch):
    dockerfile = (REPO / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    assert "USER 10002" in dockerfile and "BRA_IN_CONTAINER=1" in dockerfile and "FROM python:3.14-slim" in dockerfile
    assert not re.search(r"docker\.sock|curl|wget|ADD https?://", dockerfile)
    compose = (REPO / "deploy" / "compose.agent.yaml").read_text(encoding="utf-8")
    ports = re.findall(r'-\s+"([^"]+:[0-9]+:[0-9]+)"', compose)
    assert ports and all(port.startswith("127.0.0.1:") for port in ports)
    for needed in ("read_only: true", "cap_drop: [ALL]", "no-new-privileges:true", ":/config:ro"):
        assert needed in compose, needed
    assert "docker.sock" not in compose and "privileged" not in compose and "network_mode" not in compose
    import server
    monkeypatch.delenv("BRA_IN_CONTAINER", raising=False)
    with pytest.raises(SystemExit, match="only for the agent's container"):
        server.main(["--listen-all"])
