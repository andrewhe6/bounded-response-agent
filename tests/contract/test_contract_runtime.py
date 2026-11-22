"""Container-runtime signals, read-only (O10, decision D21): three fixed Docker reads of an opted-in
local project become counters, and anything else is refused before a command runs.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace

import pytest

from contract_fixture import connected
from integrations.contract.runtime import RuntimeReader, size
from integrations.contract.settings import validate

IDS = ["a1b2c3d4e5f6", "0f1e2d3c4b5a"]


class Engine:
    """A local Docker engine's answers to the three fixed reads, and a record of every command."""

    def __init__(self, labeled=True, endpoint="npipe:////./pipe/docker_engine"):
        self.commands, self.labeled, self.endpoint, self.tx = [], labeled, endpoint, 1000

    def __call__(self, command, **options):
        self.commands.append(command)
        if command[:2] == ["docker", "context"]:
            out = self.endpoint
        elif command[:3] == ["docker", "compose", "-p"]:
            out = "\n".join(json.dumps({"ID": cid, "Service": service, "State": "running"})
                            for cid, service in zip(IDS, ("notes-api", "exporter")))
        elif command[:2] == ["docker", "inspect"]:
            labels = {"bounded-response.agent": "read"} if self.labeled else {}
            out = json.dumps([{"Config": {"Labels": labels}, "State": {"Status": "running", "Health": {"Status": "healthy"}},
                               "RestartCount": index} for index, _ in enumerate(IDS)])
        else:
            out = "\n".join(json.dumps({"ID": cid, "NetIO": f"{index + 1}.5kB / {self.tx}B"})
                            for index, cid in enumerate(IDS))
        return subprocess.CompletedProcess(command, 0, stdout=out, stderr="")


@pytest.fixture(autouse=True)
def local_engine(monkeypatch):
    for name in ("DOCKER_HOST", "DOCKER_CONTEXT", "BRA_IN_CONTAINER"):
        monkeypatch.delenv(name, raising=False)


def test_the_three_fixed_reads_become_counters():
    engine = Engine()
    services = RuntimeReader("notes", engine).read()
    assert services["exporter"] == {"state": "running", "health": "healthy", "restarts": 1, "rx_bytes": 2500,
                                    "tx_bytes": 1000, "networks": []}
    assert [command[:4] for command in engine.commands] == [
        ["docker", "context", "inspect", "--format"], ["docker", "compose", "-p", "notes"],
        ["docker", "inspect", *IDS[:2]], ["docker", "stats", "--no-stream", "--format"]]
    names = {(item["name"], item["labels"]["service"]) for item in RuntimeReader.series(services)}
    assert ("docker_net_tx_bytes", "exporter") in names and ("docker_restarts", "notes-api") in names
    assert size("1.5MiB") == 1572864 and size("12B") == 12 and size("lots") is None


def test_a_project_without_the_opt_in_label_or_on_another_engine_is_never_read(monkeypatch):
    unlabeled = Engine(labeled=False)
    reader = RuntimeReader("notes", unlabeled)
    assert reader.read() is None and "opt-in label" in reader.problem
    assert not any(command[1] == "stats" for command in unlabeled.commands)
    remote = Engine(endpoint="tcp://192.0.2.9:2376")
    reader = RuntimeReader("notes", remote)
    assert reader.read() is None and len(remote.commands) == 1  # refused before any project read
    monkeypatch.setenv("BRA_IN_CONTAINER", "1")
    inside = Engine()
    assert RuntimeReader("notes", inside).read() is None and inside.commands == []
    with pytest.raises(ValueError):
        RuntimeReader("notes; rm -rf /", Engine())
    with pytest.raises(ValueError):
        validate({"system": "notes", "read_url": "http://127.0.0.1:8790", "docker_project": "Notes App"}, ".")


def test_the_scan_learns_the_runtime_counters_beside_the_systems(tmp_path):
    env = connected(tmp_path)
    engine = Engine()
    env.connector.runtime = RuntimeReader("notes", engine)
    scan = env.connector.scanner().scan(env.connector.reader())
    names = {item["name"] for item in scan["metrics"]["series"]}
    assert {"docker_net_tx_bytes", "docker_restarts"} <= names and scan["runtime"]["exporter"]["state"] == "running"
    assert env.connector.describe()["runtime"] == {"project": "notes", "status": "read, read-only"}
    assert not any("stop" in command or "pause" in command or "restart" in command for command in engine.commands)
    settings = validate({"system": "notes", "read_url": "http://127.0.0.1:8790", "docker_project": "notes"}, tmp_path)
    assert replace(settings).docker_project == "notes"
