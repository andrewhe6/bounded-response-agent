"""Transports and credentials (O9): HTTP with the control identity, or one fixed program in one fixed
service of the system's local Compose project; never another engine, never from a container.
"""

from __future__ import annotations

import asyncio
import io
import json
import subprocess
from dataclasses import replace

import pytest

from contract_fixture import connected
from contract_kit import exec_control
from contract_kit.listener import serve
from integrations.contract import docker_local
from integrations.contract.client import ContractProblem
from integrations.contract.settings import validate
from notes_system import CONTROL_TOKEN
from product.grants import GrantAuthority
from product.runtime_store import RuntimeJournal
from test_contract_executor import journaled, keyops_upload, proposed


def local(command, **options):
    """A runner that answers `docker context inspect` as a local engine would."""
    return subprocess.CompletedProcess(command, 0, stdout="npipe:////./pipe/docker_engine\n", stderr="")


def test_exec_settings_are_exact(tmp_path):
    good = validate({"system": "notes", "read_url": "http://127.0.0.1:8790", "control_via": "exec",
                     "exec_dir": "system", "exec_service": "notes-api", "exec_program": "contract-control"}, tmp_path)
    assert (good.control_via, good.exec_dir, good.exec_service) == ("exec", tmp_path / "system", "notes-api")
    for bad in ({"control_via": "ssh"}, {"control_via": "exec"},
                {"control_via": "exec", "exec_dir": "x", "exec_service": "notes-api", "exec_program": "sh -c rm"},
                {"control_via": "exec", "exec_dir": "x", "exec_service": "Notes API", "exec_program": "ctl"},
                {"exec_dir": "x"}):
        with pytest.raises(ValueError):
            validate({"system": "notes", "read_url": "http://127.0.0.1:8790", **bad}, tmp_path)


def test_only_this_computers_engine_and_never_from_a_container(monkeypatch):
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.delenv("BRA_IN_CONTAINER", raising=False)
    assert docker_local.refusal(local) is None
    remote = lambda command, **options: subprocess.CompletedProcess(command, 0, stdout="tcp://192.0.2.9:2376", stderr="")  # noqa: E731
    assert "isn't this computer's" in docker_local.refusal(remote)
    monkeypatch.setenv("DOCKER_HOST", "tcp://192.0.2.9:2376")
    assert "another engine" in docker_local.refusal(local)
    monkeypatch.delenv("DOCKER_HOST")
    monkeypatch.setenv("BRA_IN_CONTAINER", "1")
    assert "container" in docker_local.refusal(local)


def test_a_control_through_the_fixed_program_needs_no_token_at_the_agent(tmp_path, monkeypatch):
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("BRA_IN_CONTAINER", raising=False)
    env = connected(tmp_path)
    folder = tmp_path / "system"
    folder.mkdir()
    (folder / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
    ran = []

    def program(command, **options):
        if command[:2] == ["docker", "context"]:
            return local(command)
        ran.append((command, options["cwd"]))
        kind, name = command[-2:]
        status, answer = env.notes.contract.handle("POST", f"/{kind}/{name}",
                                                   {"Authorization": f"Bearer {CONTROL_TOKEN}"},
                                                   options["input"].encode())
        return subprocess.CompletedProcess(command, 0 if status == 200 else 1, stdout=json.dumps(answer), stderr="")
    env.connector.client.settings = replace(env.settings, control_via="exec", control_token_file=None,
                                            exec_dir=folder, exec_service="notes-api", exec_program="contract-control")
    env.connector.client.runner = program
    made, report, client = proposed(env, "revoke_key", "key-ops", keyops_upload(env))
    grants = GrantAuthority(env.connector.grant_checks())
    grant = asyncio.run(grants.issue(made, report, client))
    executor = env.connector.executor(grants, RuntimeJournal(tmp_path / "j"), journaled()[0])
    result = asyncio.run(executor.execute(grant, made, report, client))
    assert result["status"] == "verified", result
    assert [command for command, _ in ran] == [
        ["docker", "compose", "exec", "-T", "notes-api", "contract-control", "controls", "revoke_key"],
        ["docker", "compose", "exec", "-T", "notes-api", "contract-control", "probes", "key_read"]]
    assert all(cwd == folder for _, cwd in ran)
    monkeypatch.setenv("BRA_IN_CONTAINER", "1")
    with pytest.raises(ContractProblem) as refused:
        env.connector.client.send("controls", "restore_key", {"operation_id": "OP-0000000000FF",
                                                             "target": "key-ops", "run_id": made["run_id"]})
    assert refused.value.kind == "settings"


def test_the_control_program_forwards_with_the_token_it_holds(tmp_path, monkeypatch, capsys):
    env = connected(tmp_path)
    server = serve(env.notes.contract, "127.0.0.1", 0)
    try:
        token = tmp_path / "control.token"
        token.write_text(CONTROL_TOKEN, encoding="utf-8")
        monkeypatch.setenv("CONTRACT_CONTROL_URL", f"http://127.0.0.1:{server.server_address[1]}")
        monkeypatch.setenv("CONTRACT_CONTROL_TOKEN_FILE", str(token))
        body = json.dumps({"operation_id": "OP-0000000000E1", "target": "key-ops", "run_id": env.notes.contract.run_id})
        assert exec_control.main(["controls", "revoke_key"], io.StringIO(body)) == 0
        assert json.loads(capsys.readouterr().out)["status"] == "applied" and "key-ops" in env.notes.revoked
        assert exec_control.main(["controls", "revoke key"], io.StringIO(body)) == 1
        assert json.loads(capsys.readouterr().out) == {"error": "invalid_request"}
        monkeypatch.setenv("CONTRACT_CONTROL_URL", "http://192.0.2.1:9")
        assert exec_control.main(["controls", "revoke_key"], io.StringIO(body)) == 1
        assert CONTROL_TOKEN not in capsys.readouterr().out
    finally:
        server.shutdown()
        server.server_close()
