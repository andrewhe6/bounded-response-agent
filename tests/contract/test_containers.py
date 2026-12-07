"""Container-level controls (OPT-3, decision D80): a fixed catalog over one opted-in service of a local Compose
project, run as fixed docker commands on this computer's engine only, verified by the container's readback, never
automatic, never trusted code's pick and never on a real system."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import subprocess
from datetime import datetime

import pytest

from contract_fixture import MANIFESTS, connected
from contract_runs import journaled, keyops_upload, proposed
from integrations.contract import containers, manifest as manifests
from integrations.contract.catalog import Catalog
from product import gate
from product.grants import GrantAuthority
from product.runtime_store import RuntimeJournal

SPEC = {"project": "notes-demo", "service": "exporter", "network": "office", "disruption": 6,
        "label": "the exporter's container", "could_stop": "everything the exporter does",
        "mission_disruption": "exports stop until it is undone"}
CONTAINER = "c0ffee" * 10 + "abcd"
REAL_DOCKER = containers.Containers._docker  # before conftest's guard: these tests hand it a fake docker CLI


@pytest.fixture(autouse=True)
def fake_docker_only(monkeypatch):
    monkeypatch.setattr(containers.Containers, "_docker", REAL_DOCKER)


class Docker:
    """The docker CLI of a computer with one opted-in container, recording each command."""

    def __init__(self, *, label="control", fail=None):
        self.commands, self.label, self.fail = [], label, fail
        self.state = {"running": True, "paused": False, "connected": True, "started": "2026-12-06T10:00:00Z"}

    def __call__(self, command, **options):
        self.commands.append(command)
        assert command[0] == "docker" and options.get("timeout") == 30 and "shell" not in options
        verb = command[1:3] if command[1] == "network" else command[1:2]
        if self.fail == verb[-1]:
            return subprocess.CompletedProcess(command, 1, "", "error")
        out = ""
        if verb == ["ps"]:
            out = CONTAINER + "\n"
        elif verb == ["inspect"]:
            out = json.dumps([{"Config": {"Labels": {"com.docker.compose.project": "notes-demo",
                                                      "com.docker.compose.service": "exporter",
                                                      containers.LABEL: self.label}},
                               "State": {"Running": self.state["running"], "Paused": self.state["paused"],
                                         "StartedAt": self.state["started"]},
                               "NetworkSettings": {"Networks": {"notes-demo_office": {}} if self.state["connected"]
                                                   else {"notes-demo_default": {}}}}])
        elif verb == ["network", "disconnect"]:
            self.state["connected"] = False
        elif verb == ["network", "connect"]:
            self.state["connected"] = True
        elif verb == ["pause"]:
            self.state["paused"] = True
        elif verb == ["unpause"]:
            self.state["paused"] = False
        elif verb == ["restart"]:
            self.state.update(running=True, paused=False, started="2026-12-06T11:00:00Z")
        return subprocess.CompletedProcess(command, 0, out, "")


def local(runner):
    return None


def test_each_operation_is_a_fixed_command_on_the_opted_in_container_verified_by_its_readback():
    docker = Docker()
    controls = containers.Containers(SPEC, docker, local)
    assert controls.apply("disconnect_service")["connected"] is False
    assert controls.apply("reconnect_service")["connected"] is True
    assert controls.apply("pause_service")["paused"] is True
    assert controls.apply("unpause_service")["paused"] is False
    assert controls.apply("restart_service")["started_at"] == "2026-12-06T11:00:00Z"
    changes = [command for command in docker.commands if command[1] not in ("ps", "inspect")]
    assert changes == [["docker", "network", "disconnect", "notes-demo_office", CONTAINER],
                       ["docker", "network", "connect", "notes-demo_office", CONTAINER],
                       ["docker", "pause", CONTAINER], ["docker", "unpause", CONTAINER],
                       ["docker", "restart", "--time", "10", CONTAINER]]
    assert containers.in_effect("pause_service", controls.read()) is False
    with pytest.raises(containers.ContainerProblem):
        controls.apply("rm")


@pytest.mark.parametrize("docker, refusal", [
    (Docker(label="read"), local),                                   # not opted in for control
    (Docker(fail="pause"), local),                                   # the command failed
    (Docker(), lambda runner: "DOCKER_HOST points at another engine"),  # never another engine
])
def test_nothing_runs_unless_the_local_engine_has_the_opted_in_container(docker, refusal):
    controls = containers.Containers(SPEC, docker, refusal)
    with pytest.raises(containers.ContainerProblem):
        controls.apply("pause_service")
    assert docker.state["paused"] is False
    assert not any(command[1] == "pause" for command in docker.commands) or docker.fail == "pause"


@pytest.mark.parametrize("change", [
    lambda s: s.update(project="bad name"), lambda s: s.update(service="-x"), lambda s: s.pop("network"),
    lambda s: s.update(disruption=9), lambda s: s.update(label=""), lambda s: s.update(extra=1),
    lambda s: s.update(operations=[]), lambda s: s.update(operations=["pause_service", "pause_service"]),
    lambda s: s.update(operations=["unpause_service"])])
def test_the_spec_is_checked(change):
    spec = copy.deepcopy(SPEC)
    change(spec)
    with pytest.raises(ValueError):
        containers.validate(spec)


def opted_in(tmp_path, *, data="synthetic"):
    manifest = json.loads((MANIFESTS / "notes" / "manifest.json").read_text(encoding="utf-8"))
    reference = json.loads((MANIFESTS / "notes" / "reference.json").read_text(encoding="utf-8"))
    manifest.update(container_controls=copy.deepcopy(SPEC), data=data)
    policy = reference["response_policies"][0]
    names = ["disconnect_service", "reconnect_service", "pause_service", "unpause_service", "restart_service"]
    policy["allowed_actions"] += names
    policy["approval_required_for"] += names
    folder = tmp_path / "manifests"
    (folder / "notes").mkdir(parents=True)
    for name, value in (("manifest.json", manifest), ("reference.json", reference)):
        (folder / "notes" / name).write_text(json.dumps(value), encoding="utf-8")
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()  # noqa: E731
    (folder / "lock.json").write_text(json.dumps({"lock_version": 1, "systems": {"notes": {
        "manifest": digest(folder / "notes" / "manifest.json"),
        "reference": digest(folder / "notes" / "reference.json")}}}), encoding="utf-8")
    return folder, manifest, reference


def test_the_catalog_lists_them_last_and_the_gate_always_asks_a_person(tmp_path):
    folder, data, reference = opted_in(tmp_path)
    catalog = Catalog(manifests.load("notes", folder))
    forward = [entry.name for entry in catalog.FORWARD]
    assert forward[-2:] == ["disconnect_service", "pause_service"] and catalog.REPAIR == "restart_exporter"
    assert catalog.CONTAINER_REPAIR == "restart_service" and catalog.repair("restart_service").container
    assert not ({"disconnect_service", "pause_service"} & catalog.AUTONOMY_ELIGIBLE)
    policy = reference["response_policies"][0]
    assert catalog.policy_covers(policy)

    def judged(**options):
        return gate.judge({"operation": "pause_service", "target": "exporter"}, catalog=catalog, policy=policy,
                          now=datetime(2026, 12, 6), **options)
    assert judged()["outcome"] == "approval" and "container-level" in judged()["reason"]
    assert judged(chosen_by="trusted_code")["outcome"] == "denied"
    real = gate.judge({"operation": "pause_service", "target": "exporter"}, catalog=catalog,
                      policy={**policy, "consented_actions": ["pause_service"]}, now=datetime(2026, 12, 6))
    assert real["outcome"] == "denied"


def test_only_a_synthetic_system_may_have_them(tmp_path):
    _, data, _ = opted_in(tmp_path)
    for change in (lambda d: d.update(data="real"), lambda d: d.pop("data"),
                   lambda d: d["actions"][0].update(name="pause_service")):
        broken = copy.deepcopy(data)
        change(broken)
        with pytest.raises(ValueError):
            manifests.validate(broken)


def test_an_approved_container_control_runs_once_is_read_back_and_its_undo_too(tmp_path):
    folder, *_ = opted_in(tmp_path)
    env = connected(tmp_path / "env", manifests=folder)
    docker = Docker()
    env.connector.containers = containers.Containers(SPEC, docker, local)
    made, report, client = proposed(env, "pause_service", "exporter", keyops_upload(env))
    candidate = next(item for item in made["observed_comparison"]["candidates"] if item["action"] == "pause_service")
    assert candidate["would_stop_observed_activity"] is False and candidate["category"] == "control"
    grants = GrantAuthority(env.connector.grant_checks())
    grant = asyncio.run(grants.issue(made, report, client))
    assert grant is not None
    before_write, sent = journaled()
    executor = env.connector.executor(grants, RuntimeJournal(tmp_path / "journal"), before_write)
    result = asyncio.run(executor.execute(grant, made, report, client))
    assert result["status"] == "verified", result
    assert docker.state["paused"] is True and sent == [("pause_service", sent[0][1])]
    assert [command[1] for command in docker.commands].count("pause") == 1
    assert result["control_event_id"].startswith("ctr-")
    found = asyncio.run(env.connector.lookup({"operation_id": "OP-00000000AB01", "action": "pause_service",
                                              "dispatches": [{}]}))
    assert (found["verdict"], found["in_effect"]) == ("applied", True)
    # its undo, as the operator approves one
    rollback = {"rollback_id": "RBK-000000000001", "action": "unpause_service", "reverses": "pause_service",
                "target": "exporter", "run_id": made["run_id"], "control_event_id": result["control_event_id"]}
    assert asyncio.run(executor.check_rollback(rollback)) is None
    docker.state["paused"] = False  # undone outside Bounded Response: nothing to undo now
    assert asyncio.run(executor.check_rollback(rollback)) == "denied_not_in_effect"


def test_a_container_control_that_fails_its_readback_is_reported_and_never_resent(tmp_path):
    folder, *_ = opted_in(tmp_path)
    env = connected(tmp_path / "env", manifests=folder)
    docker = Docker(fail="pause")
    env.connector.containers = containers.Containers(SPEC, docker, local)
    made, report, client = proposed(env, "pause_service", "exporter", keyops_upload(env))
    grants = GrantAuthority(env.connector.grant_checks())
    grant = asyncio.run(grants.issue(made, report, client))
    executor = env.connector.executor(grants, RuntimeJournal(tmp_path / "journal"), journaled()[0])
    result = asyncio.run(executor.execute(grant, made, report, client))
    assert result["status"] == "failed" and result["reason"] == "apply_failed", result
    assert [command[1] for command in docker.commands].count("pause") == 1 and docker.state["paused"] is False


def test_a_service_may_offer_only_some_of_them():
    spec = {**SPEC, "operations": ["restart_service"]}
    containers.validate(spec)
    assert [item["name"] for item in containers.actions(spec)] == ["restart_service"]
    docker = Docker()
    controls = containers.Containers(spec, docker, local)
    with pytest.raises(containers.ContainerProblem):
        controls.apply("pause_service")
    assert controls.apply("restart_service")["running"] is True
