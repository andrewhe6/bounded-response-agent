"""A fake Docker and loopback contract listeners, for attaching a system in a test."""

from __future__ import annotations
import json
import subprocess
from pathlib import Path
import pytest
from bounded_agent import compose, systems
from contract_kit.listener import serve
from notes_system import NotesSystem
from product import paths

APP_PASSWORD = "app-db-password-never-copied-5521"


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A private folder that `bounded-agent setup` prepared (its local lock's key), and a runtime root
    of this test's own."""
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    monkeypatch.setenv(paths.RUNTIME_ROOT_ENV, str(tmp_path / "runtime"))
    monkeypatch.delenv(paths.RUNTIME_ENV, raising=False)
    monkeypatch.delenv(paths.SYSTEM_ENV, raising=False)
    (tmp_path / "conf").mkdir()
    from bounded_agent import review
    review.key(tmp_path / "conf")
    return tmp_path


@pytest.fixture
def notes_listener():
    """The notes service's contract on a free loopback port, reads open."""
    notes = NotesSystem(read_token=None)
    server = serve(notes.contract, "127.0.0.1", 0)
    yield notes, server.server_address[1]
    server.shutdown()


class FakeDocker:
    """`docker context inspect`, `docker compose ls`, `docker compose config` and a service's last
    lines (`docker compose logs`, Q18c), answered."""

    def __init__(self, project_dir: Path, ports: dict[str, list[dict]], labels: dict | None = None,
                 logs: dict[str, list[str]] | None = None, name: str = "notes-demo",
                 images: dict[str, str] | None = None) -> None:
        self.project_dir, self.ports, self.labels, self.logs, self.name = project_dir, ports, labels or {}, logs or {}, name
        self.images = images or {}  # USE-4: a service's image, which a recipe may match
        self.commands: list[list[str]] = []
        project_dir.mkdir(parents=True, exist_ok=True)

    def __call__(self, command, **options):
        assert type(command) is list and all(type(part) is str for part in command)  # never a shell
        self.commands.append(command)
        if command[:3] == ["docker", "context", "inspect"]:
            return subprocess.CompletedProcess(command, 0, "npipe:////./pipe/docker_engine\n", "")
        if command == compose.LIST:
            return subprocess.CompletedProcess(command, 0, json.dumps([
                {"Name": self.name, "Status": "running(2)", "ConfigFiles": str(self.project_dir / "compose.yaml")}]), "")
        if command[:2] == ["docker", "compose"] and command[4:-1] == ["logs", "--no-color", "--tail", "50"]:
            service = command[-1]
            return subprocess.CompletedProcess(command, 0, "".join(f"{service}-1  | {line}\n"
                                                                    for line in self.logs.get(service, [])), "")
        if command[:2] == ["docker", "compose"] and command[-3:] == ["config", "--format", "json"]:
            services = {name: {"image": self.images.get(name, f"{name}:local"), "ports": ports, "environment": {"DB_PASSWORD": APP_PASSWORD},
                               "networks": {"default": None}, "labels": self.labels.get(name, {}),
                               "healthcheck": {"test": ["CMD", "curl", "-f", "http://localhost:8000/health"]}}
                        for name, ports in self.ports.items()}
            return subprocess.CompletedProcess(command, 0, json.dumps(
                {"name": self.name, "services": services, "networks": {"default": {"name": f"{self.name}_default"}},
                 "secrets": {"db": {"file": "/somewhere/db.txt"}}}), "")
        raise AssertionError(f"attach ran a command it may not: {command}")


def port(published: int, target: int = 8000, host_ip: str = "127.0.0.1") -> dict:
    return {"mode": "ingress", "host_ip": host_ip, "target": target, "published": str(published), "protocol": "tcp"}


class Visible:
    """`docker compose up`, as the person would watch it run: recorded, never run."""

    def __init__(self, returncode: int = 0) -> None:
        self.returncode, self.runs = returncode, []

    def __call__(self, command, **options):
        assert type(command) is list and all(type(part) is str for part in command)  # never a shell
        self.runs.append((command, options.get("cwd")))
        return subprocess.CompletedProcess(command, self.returncode)


def record_for(home, system="notes", port=None) -> systems.Attached:
    record = systems.Attached(system=system, kind="compose", read_url="http://127.0.0.1:18775",
                              control_url="http://127.0.0.1:18775", project="notes-demo",
                              files=[str(home / "project" / "compose.yaml")], service="api", port=port)
    systems.save(record)
    return record


@pytest.fixture
def signin_listener():
    """The vendored sign-in app (contract 1.2.0) on a free loopback port, its reads open, as the lab's
    app serves them until Bounded Response's identities arrive."""
    from signin_system import SignInSystem

    app = SignInSystem(read_token=None)
    server = serve(app.contract, "127.0.0.1", 0)
    yield app, server.server_address[1]
    server.shutdown()
