"""`bounded-agent attach` (Q2, decision D26): locate a system, find its contract, make its identities,
check it, draft its manifest and run one instance for it; `list`, `start`, `stop` and `detach`.

Docker is a fake that answers the two fixed reads attach may run; the system is the notes service
(tests/support/notes_system.py) on a real loopback listener. Nothing here reaches a real project, starts a
real agent process or reads the developer's private folder."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from bounded_agent import agents, attach, cli, compose, container, detach, identities, locate, systems
from bounded_agent.ask import Asker
from contract_kit.listener import serve
from integrations.contract.connector import ContractConnector
from integrations.contract.settings import ContractSettings
from notes_system import NotesSystem
from product import paths
from attach_docker import APP_PASSWORD, FakeDocker, port, record_for, Visible
from attach_docker import home, notes_listener, signin_listener  # noqa: F401 - a fixture

REPO = Path(__file__).resolve().parents[2]


# ----- the two Docker reads (D26) -----

def test_compose_reads_are_fixed_local_and_keep_no_environment(tmp_path, monkeypatch):
    docker = FakeDocker(tmp_path, {"api": [port(18775)], "worker": []})
    listed = compose.projects(docker)
    assert [project.name for project in listed] == ["notes-demo"] and listed[0].directory == tmp_path
    summary = compose.config(project=listed[0], runner=docker)
    assert summary.project == "notes-demo" and set(summary.services) == {"api", "worker"}
    assert summary.services["api"].ports[0].published == 18775 and summary.services["api"].ports[0].loopback
    assert summary.services["api"].health_test == ("CMD", "curl", "-f", "http://localhost:8000/health")
    assert APP_PASSWORD not in repr(summary) and "db.txt" not in repr(summary)  # environment and secrets dropped
    assert docker.commands[1] == ["docker", "compose", "ls", "--all", "--format", "json"]
    assert docker.commands[-1] == ["docker", "compose", "-p", "notes-demo", "-f", str(tmp_path / "compose.yaml"),
                                   "config", "--format", "json"]
    # Never from a container, never another engine.
    monkeypatch.setenv("BRA_IN_CONTAINER", "1")
    with pytest.raises(compose.DockerUnavailable, match="container"):
        compose.projects(docker)
    monkeypatch.delenv("BRA_IN_CONTAINER")
    monkeypatch.setenv("DOCKER_HOST", "tcp://10.0.0.5:2375")
    with pytest.raises(compose.DockerUnavailable, match="another engine"):
        compose.config(project=listed[0], runner=docker)


def test_a_failed_config_never_echoes_its_error(tmp_path):
    def runner(command, **options):
        if command[:3] == ["docker", "context", "inspect"]:
            return subprocess.CompletedProcess(command, 0, "npipe:////./pipe/docker_engine", "")
        return subprocess.CompletedProcess(command, 1, "", f"error: DB_PASSWORD={APP_PASSWORD} is invalid")
    with pytest.raises(compose.DockerUnavailable) as raised:
        compose.config(directory=tmp_path, runner=runner)
    assert APP_PASSWORD not in str(raised.value) and "run it yourself" in str(raised.value)


# ----- Q2a: locate, and find the contract -----

def test_the_contract_is_found_by_one_read_per_loopback_port(tmp_path, notes_listener):
    _, live = notes_listener
    found = locate.probe(f"http://127.0.0.1:{live}")
    assert found.ready["system"] == "notes" and found.ready["read_identity"] == "none"
    guarded = NotesSystem()  # reads need the read token
    server = serve(guarded.contract, "127.0.0.1", 0)
    try:
        wants = locate.probe(f"http://127.0.0.1:{server.server_address[1]}")
        assert wants is not None and wants.ready is None
    finally:
        server.shutdown()
    assert locate.probe("http://127.0.0.1:9") is None  # nothing there
    docker = FakeDocker(tmp_path, {"api": [port(live), port(9, host_ip="0.0.0.0")], "web": [port(9)]})
    location = locate.resolve("notes-demo", Asker(interactive=False), runner=docker)
    found = locate.find_contract(location)
    assert [(item.service, item.url) for item in found] == [("api", f"http://127.0.0.1:{live}")]
    with pytest.raises(ValueError, match="127.0.0.1 or localhost"):
        locate.resolve("http://notes-api:8000", Asker(interactive=False))
    assert locate.system_name("Notes-Demo 2") == "notes_demo_2" and locate.system_name("9lives") == "lives"


def test_with_no_location_attach_asks_which_project(tmp_path):
    docker = FakeDocker(tmp_path, {"api": []})
    shown = []
    asker = Asker(interactive=True, read=lambda question: "1", write=shown.append)
    location = locate.resolve(None, asker, runner=docker)
    assert location.project.name == "notes-demo" and any("notes-demo" in line for line in shown)
    with pytest.raises(ValueError, match="No Compose project named nothing"):
        locate.resolve("nothing", asker, runner=docker)


# ----- the whole guided attach -----

def run_attach(home, docker, answers, *, text="notes-demo", yes=False, **options):
    """Attach, by a script. The notes listener's reads are open; unless a test says otherwise, attach
    treats it as a system whose reads need a token (the order before Q18a), so its identities are made."""
    said, started = [], []

    def start(record, port=None):
        started.append((record.system, port))
        return agents.Status(True, 8001, "running")
    options.setdefault("reads", lambda url: False)
    answers = {"system_data": "synthetic", **answers}  # REAL-1a: a test system's data is synthetic
    status = attach.attach(text, Asker(answers, interactive=False, assume_yes=yes), say=said.append, runner=docker,
                           start=start, **options)
    return status, "\n".join(said), started


def test_attach_goes_from_a_project_to_a_running_agent_that_observes_only(home, notes_listener):
    _, live = notes_listener
    docker = FakeDocker(home / "project", {"api": [port(live), port(live + 1, 8001)], "worker": []})
    status, said, started = run_attach(home, docker, {"control_url": f"http://127.0.0.1:{live}"})
    assert status == 0, said
    record = systems.load("notes")
    assert record.project == "notes-demo" and record.service == "api" and record.manifest == "local"
    assert record.agent_read_url == "http://api:8000" and record.networks == ["default"]
    folder = home / "conf" / "systems" / "notes"
    tokens = {name: (folder / "secrets" / name).read_text(encoding="utf-8").strip() for name in identities.TOKENS}
    assert all(len(token) >= 40 for token in tokens.values()) and len(set(tokens.values())) == 2
    written = "".join(path.read_text(encoding="utf-8") for path in folder.rglob("*") if path.is_file()
                      and path.parent.name != "secrets")
    for secret in (*tokens.values(), APP_PASSWORD):
        assert secret not in said and secret not in written  # tokens never shown; the app's environment never kept
    override = (folder / "compose.identities.yaml").read_text(encoding="utf-8")
    assert "  api:\n    secrets: [agent_read_token, agent_control_token]" in override
    assert (folder / "secrets" / "read.token").resolve().as_posix() in override
    assert f"-f {folder / 'compose.identities.yaml'} up -d" in said  # printed; a script that doesn't say yes
    assert not [command for command in docker.commands if "up" in command]  # never runs it
    settings = (folder / "integrations.toml").read_text(encoding="utf-8")
    assert f'read_url = "http://127.0.0.1:{live}"' in settings and 'manifest = "local"' in settings
    # Found live (Q16): the read token attach made is used even while reads are open, since its
    # override may make the system ask for it.
    assert 'read_token_file = "secrets/read.token"' in settings and 'control_token_file = "secrets/control.token"' in settings
    assert "[ OK ] GET /ready" in said and "Drafted the manifest" in said
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["system"] == "notes" and (folder / "TODO.md").is_file()
    assert started == [("notes", None)] and "runs: http://127.0.0.1:8001" in said
    # Bounded Response this attach configured loads the local draft, and observes only.
    os.environ[paths.SYSTEM_ENV] = "notes"
    try:
        connector = ContractConnector(ContractSettings("notes", f"http://127.0.0.1:{live}", f"http://127.0.0.1:{live}",
                                                       None, None, manifest="local"))
    finally:
        del os.environ[paths.SYSTEM_ENV]
    assert connector.manifest.pinned is False and connector.manifest.folder == folder
    assert "isn't pinned in the local lock: Bounded Response observes only" in connector.manifest.problem
    # Run again by the system's name, attach continues: the tokens and the draft are kept.
    status, said, _ = run_attach(home, docker, {}, text="notes")
    assert status == 0 and "Continuing with notes" in said and "Kept Bounded Response's tokens" in said
    assert "Kept the manifest" in said
    assert {name: (folder / "secrets" / name).read_text(encoding="utf-8").strip() for name in identities.TOKENS} == tokens


def test_attach_stops_with_the_fix_and_continues_later(home, notes_listener):
    _, live = notes_listener
    docker = FakeDocker(home / "project", {"api": [port(live)]})
    status, said, started = run_attach(home, docker, {"started": False})
    assert status == 0 and "Run it, then: bounded-agent attach notes" in said and not started
    # A project that serves no contract is told what to do, and nothing is attached.
    bare = FakeDocker(home / "bare", {"web": [port(9)]})
    status, said, _ = run_attach(home, bare, {})
    assert status == 1 and "No service of notes-demo answers the agent contract" in said
    # A name the system contradicts is refused.
    status, said, _ = run_attach(home, FakeDocker(home / "p", {"api": [port(live)]}), {}, text=f"http://127.0.0.1:{live}",
                                 name="other")
    assert status == 1 and "calls itself notes, not other" in said


def test_attach_runs_the_printed_up_only_once_the_person_says_yes(home, notes_listener):
    """D26, amended by Q7: the one command attach may run that changes a project, after a yes."""
    _, live = notes_listener
    docker = FakeDocker(home / "project", {"api": [port(live)]})
    visible, opened = Visible(), []
    replies = []
    asker = Asker({"control_url": f"http://127.0.0.1:{live}", "system_data": "synthetic"}, interactive=True,
                  read=lambda question: replies.append(question) or "", write=lambda text: None)
    said = []
    status = attach.attach("notes-demo", asker, say=said.append, runner=docker, visible=visible,
                           start=lambda record, port=None: agents.Status(True, 8001, "running"),
                           sleep=lambda seconds: None, open_page=opened.append, reads=lambda url: False)
    text = "\n".join(said)
    assert status == 0, text
    folder = home / "conf" / "systems" / "notes"
    expected = ["docker", "compose", "-p", "notes-demo", "-f", str(home / "project" / "compose.yaml"),
                "-f", str(folder / "compose.identities.yaml"), "up", "-d"]
    assert visible.runs == [(expected, str(home / "project"))]  # exactly the printed command, in the project
    assert f"Running: {compose.shown(expected)}" in text and any(question.startswith("Run it now?") for question in replies)
    assert ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"] in docker.commands  # local only
    assert "[ OK ] GET /ready" in text and opened == ["http://127.0.0.1:8001"]  # the dashboard, opened


def test_a_no_leaves_the_project_alone_and_a_failed_up_stops_with_the_fix(home, notes_listener):
    _, live = notes_listener
    docker = FakeDocker(home / "project", {"api": [port(live)]})
    visible = Visible()
    status, said, started = run_attach(home, docker, {"run_up": False, "started": False}, visible=visible)
    assert status == 0 and "Run it, then: bounded-agent attach notes" in said and not visible.runs and not started
    # A script that doesn't say run_up never runs it (no terminal: no yes).
    status, said, _ = run_attach(home, docker, {"started": False}, text="notes", visible=visible)
    assert status == 0 and not visible.runs
    failing = Visible(returncode=1)
    status, said, started = run_attach(home, docker, {"run_up": True}, text="notes", visible=failing)
    assert status == 1 and "docker compose up failed" in said and not started
    # A project that started but never answers the contract stops with what to check.
    status, said, _ = run_attach(home, docker, {"run_up": True}, text="notes", visible=Visible(),
                                 prober=lambda url, token=None: None, sleep=lambda seconds: None)
    assert status == 1 and "nothing answers the contract" in said and "docker compose -p notes-demo ps" in said


def test_up_runs_only_the_shape_attach_prints_on_this_computers_engine(tmp_path, monkeypatch):
    docker, visible = FakeDocker(tmp_path, {"api": []}), Visible()
    good = compose.up_command("notes-demo", [str(tmp_path / "compose.yaml")], [tmp_path / "o.yaml"], build=True)
    compose.up(good, tmp_path, runner=docker, visible=visible)
    assert visible.runs[0][0][-3:] == ["up", "-d", "--build"]
    for bad in (["docker", "compose", "-p", "notes-demo", "down", "--volumes"],
                ["docker", "compose", "-p", "notes-demo", "-f", "a.yaml", "up", "-d"],  # no override
                good[:-3] + ["exec", "api", "sh"], good + ["--remove-orphans"], ["sh", "-c", "docker compose up"],
                ["docker", "compose", "-p", "Not A Project", "-f", "a", "-f", "b", "up", "-d"]):
        with pytest.raises(ValueError):
            compose.up(bad, tmp_path, runner=docker, visible=visible)
    assert len(visible.runs) == 1
    monkeypatch.setenv("DOCKER_HOST", "tcp://10.0.0.5:2375")
    with pytest.raises(compose.DockerUnavailable, match="another engine"):
        compose.up(good, tmp_path, runner=docker, visible=visible)
    with pytest.raises(ValueError):
        compose.up_command("notes-demo", [], [tmp_path / "o.yaml"])


def test_a_project_started_with_the_agents_override_lists_only_its_own_files(home):
    """Found live (Q7): attached again, a project lists Bounded Response's earlier override as one of its
    files; passed twice to Compose, the merged file repeats itself and Compose refuses it."""
    override = home / "conf" / "systems" / "notes" / "compose.adapter.yaml"

    def runner(command, **options):
        if command[:3] == ["docker", "context", "inspect"]:
            return subprocess.CompletedProcess(command, 0, "npipe:////./pipe/docker_engine\n", "")
        return subprocess.CompletedProcess(command, 0, json.dumps([
            {"Name": "notes-demo", "Status": "running(2)",
             "ConfigFiles": f"{home / 'project' / 'compose.yaml'},{override}"},
            {"Name": "agent-only", "Status": "running(1)", "ConfigFiles": str(override)}]), "")
    listed = compose.projects(runner)
    assert [(project.name, project.files) for project in listed] == [("notes-demo", (home / "project" / "compose.yaml",))]
    command = compose.up_command("notes-demo", [str(home / "project" / "compose.yaml"), str(override)], [override])
    assert command.count(str(override)) == 1  # each file once


def test_attach_sets_up_a_computer_that_setup_hasnt_prepared(home, notes_listener):
    """Q7: one command after install. The model can wait: with none, Bounded Response watches and flags."""
    (home / "conf" / "lock.key").unlink()
    _, live = notes_listener
    docker = FakeDocker(home / "project", {"api": [port(live)]})
    status, said, started = run_attach(home, docker, {"model_provider": "none", "control_url": f"http://127.0.0.1:{live}"})
    assert status == 0, said
    assert "setting it up first" in said and "No model for now" in said and started
    assert (home / "conf" / "lock.key").is_file() and not (home / "conf" / "overrides.toml").exists()
    status, said, _ = run_attach(home, docker, {}, text="notes")  # set up once: not asked again
    assert status == 0 and "setting it up first" not in said


def test_a_system_with_a_committed_manifest_uses_it(home, monkeypatch):
    portal_ready = {"contract": "agent-contract", "contract_version": "1.0.0", "system": "portal",
                    "deployment_id": "dep-portal-1", "run_id": None, "ready": True, "read_identity": "none",
                    "time": "2026-11-19T12:00:00Z"}
    docker = FakeDocker(home / "portal", {"portal-api": [port(18775), port(18776, 8001)]})
    prober = lambda url, token=None: locate.Found(url, None, portal_ready) if url.endswith(":18775") else None
    location = locate.resolve("notes-demo", Asker(interactive=False), runner=docker)
    record = attach.contract_step(location, Asker({"control_via": "exec", "exec_service": "portal-api"},
                                                  interactive=False), lambda text: None, name=None, container=False,
                                  prober=prober)
    assert record.system == "portal" and record.manifest == "committed" and record.control_via == "exec"
    assert record.exec_program == "contract-control"
    text = systems.settings_text(record)
    assert 'manifest = "committed"' in text and 'control_via = "exec"' in text and "control_token_file" not in text
    said = []
    assert attach.manifest_step(record, said.append) == "committed" and "pinned in manifests/lock.json" in said[0]


# ----- folders, settings and Bounded Response's processes -----

def test_an_attached_system_has_its_own_settings_and_runtime(home):
    shown = subprocess.run(
        [sys.executable, "-c", "from product import integration_settings, investigation, paths; "
                               "print(integration_settings.INTEGRATIONS_PATH); print(investigation.CONFIG_PATH); "
                               "print(paths.runtime_dir())"],
        cwd=REPO, capture_output=True, text=True, timeout=60, env={**os.environ, paths.SYSTEM_ENV: "notes"})
    assert shown.returncode == 0, shown.stderr
    assert shown.stdout.splitlines() == [str(home / "conf" / "systems" / "notes" / "integrations.toml"),
                                         str(home / "conf" / "overrides.toml"), str(home / "runtime" / "notes")]
    os.environ[paths.SYSTEM_ENV] = "Not A Name"
    try:
        with pytest.raises(ValueError, match="short lowercase name"):
            paths.settings_dir()
    finally:
        del os.environ[paths.SYSTEM_ENV]


def test_start_runs_one_background_agent_on_a_free_port(home, monkeypatch):
    record_for(home, "other", port=8001)
    record = record_for(home)
    monkeypatch.setattr(agents.localhost, "listening", lambda port: port == 8002)
    answering = {"port": None}
    monkeypatch.setattr(agents, "answers_as", lambda port, system, timeout=3.0: port == answering["port"])
    spawned = []

    class Process:
        pid, returncode = 4242, None

        def poll(self):
            return None

    def spawn(command, **options):
        spawned.append((command, options))
        answering["port"] = int(command[-1])
        return Process()
    state = agents.start(record, spawn=spawn, wait=5)
    assert state.running and state.port == 8003  # 8001 is another system's, 8002 is in use
    command, options = spawned[0]
    assert command == [sys.executable, "-m", "bounded_agent", "serve", "notes", "--port", "8003"]
    assert options["env"][paths.SYSTEM_ENV] == "notes" and paths.RUNTIME_ENV not in options["env"]
    assert options["env"][paths.ENV] == str((home / "conf").resolve())
    assert options["stdin"] == subprocess.DEVNULL and options["stdout"].name.endswith("agent.log")
    assert json.loads((home / "runtime" / "notes" / "agent.json").read_text()) == {"pid": 4242, "port": 8003}
    assert systems.load("notes").port == 8003
    assert agents.start(record, spawn=spawn).running and len(spawned) == 1  # already running: not started twice
    # stop leaves the request Bounded Response watches, and waits for the port to close.
    listening = {8003}
    monkeypatch.setattr(agents.localhost, "listening", lambda port: port in listening)
    threading.Timer(0.3, lambda: listening.clear()).start()
    stopped = agents.stop(record, wait=5)
    assert not stopped.running and stopped.detail == "stopped"
    assert (home / "runtime" / "notes" / agents.STOP).read_text() == "stop\n"


def test_the_dashboard_says_which_agent_answers_without_a_token():
    from starlette.testclient import TestClient

    from fake_connector import KioskConnector, KioskSystem
    from webapp import create_app

    app = create_app(watch_loop=False, connector=KioskConnector(KioskSystem("kiosk-a")))
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        answer = client.get("/api/agent")
        assert answer.status_code == 200
        assert answer.json() == {"agent": "bounded-response-agent", "version": "6.0.0", "system": "kiosk"}
        assert client.get("/api/overview").status_code == 403  # everything else still wants the page's token
        assert client.get("/api/agent", headers={"host": "evil.example:8000"}).status_code == 403


def test_the_resilience_harness_faults_only_the_first_control(monkeypatch):
    # Q5's clone-only harness (dev/resilience.py) changes no shipped code: it wraps the client here.
    import importlib.util

    from integrations.contract import client

    monkeypatch.setattr(client.ContractClient, "send", client.ContractClient.send)  # restored afterwards
    spec = importlib.util.spec_from_file_location("resilience", REPO / "dev" / "resilience.py")
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    harness.install("lost")
    sent = []

    def transport(method, url, headers, body):
        sent.append(url)
        return 200, {"operation_id": json.loads(body)["operation_id"], "action": "revoke_key", "status": "applied",
                     "target": "key-ops", "run_id": "0123456789abcdef01234567", "reason": "applied", "control_event_id": "nts-000001",
                     "in_effect": True}
    settings = ContractSettings("notes", "http://127.0.0.1:8790", "http://127.0.0.1:8791", None, None)
    reader = client.ContractClient(settings, transport)
    body = {"operation_id": "OP-0000000000C1", "target": "key-ops", "run_id": "0123456789abcdef01234567"}
    with pytest.raises(client.ContractProblem) as lost:
        reader.send("controls", "revoke_key", body)
    assert lost.value.kind == "unreachable" and len(sent) == 1  # sent once; its answer lost
    answer = reader.send("controls", "revoke_key", {**body, "operation_id": "OP-0000000000C2"})
    assert answer["status"] == "applied" and len(sent) == 2  # every later control passes through unchanged


def test_the_server_stops_gracefully_on_a_stop_request(home, monkeypatch):
    import server

    monkeypatch.setenv(paths.RUNTIME_ENV, str(home / "rt"))
    (home / "rt").mkdir()
    (home / "rt" / server.STOP_FILE).write_text("stale")

    class Fake:
        should_exit = False
    fake = Fake()
    server.watch_stop_request(fake, interval=0.05)
    assert not (home / "rt" / server.STOP_FILE).exists()  # a stale request doesn't stop a new run
    time.sleep(0.2)
    assert fake.should_exit is False
    (home / "rt" / server.STOP_FILE).write_text("stop")
    deadline = time.monotonic() + 3
    while not fake.should_exit and time.monotonic() < deadline:
        time.sleep(0.05)
    assert fake.should_exit is True


def test_stop_all_stops_only_the_running_agents_before_an_upgrade(home, monkeypatch, capsys):
    """Found live (Q7): on Windows an upgrade can't replace an environment a running instance holds open."""
    for system in ("notes", "other", "third"):
        systems.save(record_for(home, system))
    running = {"notes", "third"}
    monkeypatch.setattr(agents, "status", lambda record: agents.Status(record.system in running, 8001, "running"))
    stopped = []

    def stop(record):
        stopped.append(record.system)
        running.discard(record.system)
        return agents.Status(False, None, "stopped")
    monkeypatch.setattr(agents, "stop", stop)
    assert cli.main(["stop", "--all"]) == 0
    assert stopped == ["notes", "third"] and "Stopped notes, third" in capsys.readouterr().out
    assert cli.main(["stop", "--all"]) == 0 and "No instance was running." in capsys.readouterr().out
    with pytest.raises(SystemExit, match="name a system, or give --all"):
        cli.main(["stop"])


def test_list_and_detach(home, monkeypatch, capsys):
    record = record_for(home, port=8001)
    identities.make(record)
    identities.write_override(record)
    (home / "runtime" / "notes").mkdir(parents=True)
    monkeypatch.setattr(agents, "answers_as", lambda port, system, timeout=3.0: False)
    monkeypatch.setattr(agents.localhost, "listening", lambda port: False)
    assert detach.show() == 0
    out = capsys.readouterr().out
    assert "notes" in out and "project notes-demo" in out and "local, watching; not yet allowed to act (bounded-agent review notes)" in out
    said = []
    assert detach.detach("notes", Asker({"remove": False}, interactive=False), said.append) == 0
    assert "Kept them." in said and (home / "conf" / "systems" / "notes").is_dir()
    said = []
    assert detach.detach("notes", Asker({"remove": True}, interactive=False), said.append) == 0
    assert not (home / "conf" / "systems" / "notes").exists() and not (home / "runtime" / "notes").exists()
    assert (home / "conf").is_dir() and (home / "runtime").is_dir()  # nothing outside the system's folders
    assert any("up -d --remove-orphans" in line for line in said)
    assert detach.detach("notes", Asker(interactive=False), said.append) == 1


def test_the_container_mode_writes_a_hardened_override_and_never_runs_it(home, monkeypatch):
    (home / "conf" / "lock.key").unlink()  # neither the lock nor its key yet
    (home / "conf" / "overrides.toml").write_text('api_key_file = "llm_gateway_key.txt"\n', encoding="utf-8")
    (home / "conf" / "llm_gateway_key.txt").write_text("synthetic-key-0000000000\n", encoding="utf-8")
    other = record_for(home, "other")
    identities.make(other)
    record = record_for(home)
    record.mode, record.agent_read_url, record.networks = "container", "http://api:8000", ["default", "backend"]
    monkeypatch.setattr(agents.localhost, "listening", lambda port: False)
    command = container.prepare(record)
    assert command.endswith(f"up -d --build {container.service_name(record)}") and "-p notes-demo" in command
    text = (record.folder / container.OVERRIDE).read_text(encoding="utf-8")
    assert '"127.0.0.1:8001:8001"' in text and '"--port", "8001", "--listen-all"' in text and "read_only: true" in text and "cap_drop: [ALL]" in text
    assert "docker.sock" not in text and "network_mode" not in text and "privileged" not in text
    assert "/config/systems/notes:ro" in text and "systems/other" not in text  # only this system's tokens
    assert "llm_gateway_key.txt:ro" in text and "networks: [default, backend]" in text
    context = home / "runtime" / "notes" / "image"
    assert (context / "Dockerfile").is_file() and (context / "product" / "paths.py").is_file()
    assert (context / "manifests" / "lock.json").is_file() and not list(context.rglob("__pycache__"))
    requirements = (context / "requirements.txt").read_text(encoding="utf-8")
    assert "mcp==2.2.0" in requirements and "pytest" not in requirements and "setuptools" not in requirements
    record.docker_project = "notes-demo"
    settings = systems.settings_text(record)
    assert 'read_url = "http://api:8000"' in settings  # Bounded Response reads on the project's network
    assert "docker_project" not in settings  # an instance in a container reaches no Docker
    # Settings kept from a host attach don't fit the container: attach says so instead of starting it.
    (record.folder / "integrations.toml").write_text('[contract]\nsystem = "notes"\nread_url = "http://127.0.0.1:18775"\n',
                                                    encoding="utf-8")
    assert "while this instance reaches the system at http://api:8000" in systems.stale_settings(record)
    with pytest.raises(attach.Stop, match="remove the file"):
        attach.run_step(record, lambda text: None)
    # A file that isn't there is never mounted (Docker would make a folder of it); the local lock
    # and its key are, read-only, once a review made them.
    (home / "conf" / "overrides.toml").unlink()
    assert "overrides.toml" not in container.override_text(record, context) and "lock" not in text
    for name in ("lock.json", "lock.key"):
        (home / "conf" / name).write_text("{}", encoding="utf-8")
    again = container.override_text(record, context)
    assert "/config/lock.json:ro" in again and "/config/lock.key:ro" in again
    dockerfile = (REPO / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    assert "chown 10002 /runtime" in dockerfile and "pyproject.toml" not in dockerfile


def test_the_checker_knows_an_attached_systems_store_and_port(home, monkeypatch):

    from bounded_agent import check_setup
    from integrations.contract.setup import ContractSetup
    from product import integration_settings

    record = record_for(home, port=8009)
    systems.write_settings(record)
    monkeypatch.setenv(paths.SYSTEM_ENV, "notes")
    monkeypatch.setattr(integration_settings, "INTEGRATIONS_PATH", record.folder / "integrations.toml")
    assert ContractSetup().served() == "contract/notes"  # as the server binds the runtime folder
    monkeypatch.setattr(agents, "answers_as", lambda port, system, timeout=3.0: port == 8009)
    assert check_setup.check_dashboard_port() == check_setup.Result("OK", "Port 8009", "notes's instance runs there")
    monkeypatch.setattr(agents, "answers_as", lambda port, system, timeout=3.0: False)
    monkeypatch.setattr(check_setup.localhost, "listening", lambda port: False)
    assert check_setup.check_dashboard_port().detail == "8009 for notes's instance"


def test_the_command_names_a_system_for_serve_and_check(home, monkeypatch):
    import server
    from bounded_agent import check_setup

    record_for(home, port=8007)
    served, checked = [], []
    monkeypatch.setattr(server, "main", lambda argv: served.append((argv, os.environ.get(paths.SYSTEM_ENV))))
    monkeypatch.setattr(check_setup, "main", lambda argv: checked.append(os.environ.get(paths.SYSTEM_ENV)) or 0)
    assert cli.main(["serve", "notes"]) == 0 and served == [(["--port", "8007"], "notes")]
    assert cli.main(["check", "notes", "--no-lab"]) == 0 and checked == ["notes"]
    with pytest.raises(SystemExit, match="isn't attached"):
        cli.main(["start", "nothing"])
    with pytest.raises(SystemExit, match="short lowercase name"):
        cli.main(["serve", "Bad-Name"])


# ----- Q18: attach with one command (D38, D39) -----

def test_a_system_whose_reads_are_open_is_watched_with_no_token_and_no_restart(home, signin_listener, monkeypatch):
    """Q18a, Q18e: the sign-in app, drafted, is watched at once: no secrets folder, no override, no
    `up`; its settings name no token file and analyze with no dashboard open; its instance observes."""
    from integrations.contract import manifest as manifests
    from integrations.contract.setup import ContractSetup

    monkeypatch.setattr(manifests, "MANIFESTS", home / "no-manifests")  # this build ships none for it
    _, live = signin_listener
    assert attach.reads_open(f"http://127.0.0.1:{live}") is True
    docker = FakeDocker(home / "project", {"signin": [port(live)]}, name="signin-demo")
    status, said, started = run_attach(home, docker, {}, text="signin-demo", reads=attach.reads_open)
    assert status == 0, said
    folder = home / "conf" / "systems" / "signin"
    assert not (folder / "secrets").exists() and not (folder / "compose.identities.yaml").exists()
    assert "up -d" not in said and not [command for command in docker.commands if "up" in command]
    assert "watches it now, with no token, no override and no restart" in said
    settings = (folder / "integrations.toml").read_text(encoding="utf-8")
    assert "token_file" not in settings and settings.endswith("[watch]\nanalyze_headless = true\n")
    assert started == [("signin", None)] and "Dashboard: http://127.0.0.1:8001" in said
    assert said.endswith("signin: watching; not yet allowed to act. Let it act: bounded-agent review signin")
    record = systems.load("signin")
    assert detach.pin_state(record) == "watching; not yet allowed to act (bounded-agent review signin)"
    from product import integration_settings
    monkeypatch.setattr(integration_settings, "INTEGRATIONS_PATH", folder / "integrations.toml")
    assert integration_settings.load_watch_settings().analyze_headless is True
    check = {item.name: item for item in ContractSetup().checks(live=False)}
    assert check["Manifest"].status == "WARN" and "watching; not yet allowed to act (bounded-agent review signin)" \
        in check["Manifest"].detail
    assert check["Control token"].detail.endswith("no control can be sent")
    connector = ContractConnector(ContractSettings("signin", f"http://127.0.0.1:{live}", f"http://127.0.0.1:{live}",
                                                   None, None, manifest="local"))
    assert connector.manifest.pinned is False  # it observes only, and refuses every grant


def test_yes_takes_every_default_and_runs_the_up_it_needs(home, signin_listener):
    """Q18b: by name, `--yes` takes the system's own name, controls over HTTP and the manifest this
    build ships, so its tokens are made and the project restarts with them, with no question."""
    _, live = signin_listener
    docker = FakeDocker(home / "project", {"signin": [port(live)]}, name="signin-demo")
    visible = Visible()
    status, said, started = run_attach(home, docker, {}, text="signin-demo", yes=True, reads=attach.reads_open,
                                       visible=visible, sleep=lambda seconds: None)
    assert status == 0, said
    record = systems.load("signin")
    assert (record.system, record.control_via, record.manifest) == ("signin", "http", "committed")
    assert record.autostart is True  # Q21c: --yes takes "start this instance when you log in"
    assert [run[0][-2:] for run in visible.runs] == [["up", "-d"]] and started == [("signin", None)]
    assert "manifest pinned in manifests/lock.json" in said


def test_yes_stops_at_a_question_with_no_safe_default_and_names_its_key(home, monkeypatch):
    """Q18b: a targeted action whose target the standard events don't name, and a service whose
    output no format reads, each stop `--yes` with the answers-file key to give."""
    from contract_kit.system import ContractSystem, Health, TargetedAction

    hosts = ContractSystem("fleet", "flt", "dep-fleet-1", "jobs", lambda: Health(True, "Jobs run.", {"web": True}, 0),
                           control_token="fleet-control-token-0123456789", event_types=["job"])
    hosts.add_action(TargetedAction("isolate_one", "isolate_host", "host", "identifier", "one host", "Isolate one host.",
                                    4, lambda on, target, parameters: None, lambda target: False,
                                    reversal="release_one"))
    hosts.new_run()
    server = serve(hosts, "127.0.0.1", 0)
    try:
        live = server.server_address[1]
        docker = FakeDocker(home / "fleet", {"web": [port(live)]}, name="fleet")
        status, said, _ = run_attach(home, docker, {}, text="fleet", yes=True, reads=attach.reads_open)
        assert status == 1 and '"target_from.isolate_one"' in said
        status, said, _ = run_attach(home, docker, {"target_from.isolate_one": "detail.host"}, text="fleet", yes=True,
                                     reads=attach.reads_open)
        assert status == 0, said
        manifest = json.loads((home / "conf" / "systems" / "fleet" / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["actions"][0]["target_from"] == "detail.host"
    finally:
        server.shutdown()
    bare = FakeDocker(home / "bare", {"web": [port(9)]}, logs={"web": ["starting", "ready to serve"]}, name="bare")
    status, said, _ = run_attach(home, bare, {}, text="bare", yes=True, prober=lambda url, token=None: None)
    assert status == 1 and "web: no format reads at least half of its 2 lines" in said and '"log_format_web"' in said
    assert "starting" not in said and "ready to serve" not in said  # nothing read is shown
    status, said, _ = run_attach(home, bare, {}, text=None, yes=True)
    assert status == 1 and "No Compose project on this computer has a bounded-response.attach label" in said


class Projects:
    """`docker compose ls` and each project's `config`, for several projects at once (Q18d)."""

    def __init__(self, home, projects: dict[str, FakeDocker]) -> None:
        self.projects, self.commands = projects, []

    def __call__(self, command, **options):
        self.commands.append(command)
        if command[:3] == ["docker", "context", "inspect"]:
            return subprocess.CompletedProcess(command, 0, "npipe:////./pipe/docker_engine\n", "")
        if command == compose.LIST:
            return subprocess.CompletedProcess(command, 0, json.dumps([
                {"Name": name, "Status": "running(1)", "ConfigFiles": str(fake.project_dir / "compose.yaml")}
                for name, fake in self.projects.items()]), "")
        return self.projects[command[3]](command, **options)


def test_labeled_projects_attach_watching_only_after_one_yes(home, signin_listener, monkeypatch):
    """Q18d: the projects whose services say how they attach are listed, attached after one yes, and
    a label never adds an action, autonomy or a pin; any other label value is ignored with a note."""
    _, live = signin_listener
    label = attach.LABEL
    signin = FakeDocker(home / "signin", {"signin": [port(live)]}, name="signin-demo",
                        labels={"signin": {label: f"contract:{live}"}})
    authlog = FakeDocker(home / "authlog", {"bastion": []}, name="authlog-demo", labels={"bastion": {label: "logs:auth"}})
    other = FakeDocker(home / "other", {"web": [port(8080, host_ip="0.0.0.0")], "db": []}, name="other",
                       labels={"web": {label: "contract:8080"}, "db": {label: "exec:anything"}})
    docker = Projects(home, {"signin-demo": signin, "authlog-demo": authlog, "other": other})
    said = []
    found = attach.labeled_projects(said.append, runner=docker)
    assert [(item.project.name, item.contract_port, item.logs) for item in found] == [
        ("authlog-demo", None, {"bastion": "auth"}), ("signin-demo", live, {})]
    # A port the service doesn't publish on loopback, and a value that is neither, are ignored with a note.
    assert sum("other: ignored bounded-response.attach" in line for line in said) == 2
    calls = []
    monkeypatch.setattr(attach, "_attach_one", lambda text, asker, label=None, **options: calls.append(
        (text, label.contract_port if label else None)) or 0)
    status, said, _ = run_attach(home, docker, {}, text=None)
    assert calls == [(None, None)]  # a script that didn't say yes: no batch; attach asks which project, as before
    assert "2 Compose project(s) say how they attach" in said and "authlog-demo: output read as bastion auth" in said
    calls.clear()
    status, said, _ = run_attach(home, docker, {}, text=None, yes=True)
    assert status == 0 and calls == [("authlog-demo", None), ("signin-demo", live)]
    calls.clear()
    status, _, _ = run_attach(home, docker, {"attach_labeled": True}, text=None)
    assert status == 0 and len(calls) == 2


def test_attach_ends_in_the_review_in_one_sitting(home, signin_listener):
    """EASE-3 (D67): at a terminal, attach goes on into the review of the draft it attached, a labeled one too:
    the same questions with their defaults, the one "Let Bounded Response act?", the restart with the tokens
    after its yes, and the dashboard opened only after."""
    _, live = signin_listener
    signin = FakeDocker(home / "signin", {"signin": [port(live)]}, name="signin-demo",
                        labels={"signin": {attach.LABEL: f"contract:{live}"}})
    asked, said, opened, visible = [], [], [], Visible()

    def read(prompt):
        asked.append(prompt)
        if len(asked) > 20:
            raise EOFError  # a question asked again and again would end the test, not hang it
        return "y" if prompt.startswith("\nLet Bounded Response act") else ""
    asker = Asker({"system_data": "synthetic"}, interactive=True, read=read, write=said.append)
    status = attach.attach(None, asker, say=said.append, runner=Projects(home, {"signin-demo": signin}),
                           start=lambda record, port=None: agents.Status(True, 8001, "running"),
                           reads=attach.reads_open, visible=visible, sleep=lambda seconds: None,
                           open_page=lambda url: opened.append((url, len(said))))
    text = "\n".join(said)
    assert status == 0, text
    assert asked[0] == "Attach these 1 projects, watching only? [Y/n]: "
    assert asked[-2] == "\nLet Bounded Response act on signin? [y/N]: "
    assert asked[-1] == "Restart signin-demo with its tokens now? [Y/n]: "
    record = systems.load("signin")
    assert detach.pin_state(record).startswith("pinned") and [run[0][-2:] for run in visible.runs] == [["up", "-d"]]
    pinned_at = next(index for index, line in enumerate(said) if line.startswith("Pinned signin in the local lock"))
    assert opened == [("http://127.0.0.1:8001", opened[0][1])] and opened[0][1] > pinned_at
    assert said[-1].startswith("signin: manifest pinned in the local lock (reviewed by ") and said[-1].endswith(
        "its controls run only after your approval, or automatically where its pinned policy allows it.")


def test_several_systems_are_attached_then_reviewed_in_turn(home, monkeypatch):
    """EASE-3: with several projects, every one is attached first, then each is reviewed, then each dashboard."""
    order = []
    projects = {f"shop{index}": FakeDocker(home / f"shop{index}", {"web": [port(9000 + index)]}, name=f"shop{index}",
                                           labels={"web": {attach.LABEL: f"contract:{9000 + index}"}})
                for index in (1, 2)}
    monkeypatch.setattr(attach, "_attach_one", lambda text, asker, label=None, **options: order.append(
        ("attach", text)) or attach.Attaching(systems.Attached(system=text, kind="compose", read_url="http://127.0.0.1:9000",
                                                control_url="http://127.0.0.1:9000"), None, False))
    monkeypatch.setattr(attach, "_finish", lambda done, asker, say, open_page, **options: order.append(
        ("review", done.record.system)) or 0)
    assert attach.attach(None, Asker({"attach_labeled": True}, interactive=True), say=lambda text: None,
                         runner=Projects(home, projects)) == 0
    assert order == [("attach", "shop1"), ("attach", "shop2"), ("review", "shop1"), ("review", "shop2")]


def test_a_label_may_name_the_control_program_and_nothing_else(home):
    """EASE-5 (D67), T39: `contract:<port>` may add `exec:<program>`, the program that runs in the labeled
    service; another word, a second program or a program name that isn't one is ignored with the label."""
    published = (compose.Port("127.0.0.1", 8769, 8000, "tcp"),)

    def labeled(value):
        return attach.label_of(compose.Service("adapter", published, labels={attach.LABEL: value}))
    assert labeled("contract:8769") == ("contract", 8769, None)
    assert labeled("contract:8769 exec:contract-control") == ("contract", 8769, "contract-control")
    for value in ("contract:8769 exec:Bad;rm", "contract:8769 exec:a exec:b", "contract:8769 run:contract-control",
                  "contract:8769 exec:", "logs:access exec:contract-control", "contract:9999 exec:contract-control"):
        assert labeled(value)[0] == "ignored", value


def test_a_compose_projects_controls_go_over_http_unless_its_label_names_a_program(home, notes_listener):
    """EASE-5 (D67): nobody is asked how a Compose project's controls go: over HTTP, unless the service's label
    names its control program (or the answers say otherwise)."""
    _, live = notes_listener
    asked = []

    def run(labels, answers=None):
        asked.clear()
        docker = FakeDocker(home / "project", {"api": [port(live)]}, labels=labels)
        asker = Asker(answers or {}, interactive=True, read=lambda prompt: asked.append(prompt) or "",
                      write=lambda text: None)
        location = locate.resolve("notes-demo", asker, runner=docker, say=lambda text: None)
        return attach.contract_step(location, asker, lambda text: None, name=None, container=False, runner=docker)
    record = run({})
    assert (record.control_via, record.exec_service, asked) == ("http", None, [])
    record = run({"api": {attach.LABEL: f"contract:{live} exec:contract-control"}})
    assert (record.control_via, record.exec_service, record.exec_program, asked) == ("exec", "api", "contract-control", [])
    record = run({"api": {attach.LABEL: f"contract:{live} exec:contract-control"}}, {"control_via": "http"})
    assert record.control_via == "http" and asked == []
    record = run({}, {"control_via": "exec", "exec_service": "api", "exec_program": "notes-control"})
    assert (record.control_via, record.exec_program) == ("exec", "notes-control")


def test_a_labeled_system_is_drafted_even_when_this_build_ships_its_manifest(home, signin_listener):
    """Q18d: a label never adds a pin, so the sign-in app attached by its label is drafted and watched,
    though this build ships a pinned manifest for it."""
    _, live = signin_listener
    signin = FakeDocker(home / "signin", {"signin": [port(live)]}, name="signin-demo",
                        labels={"signin": {attach.LABEL: f"contract:{live}"}})
    status, said, started = run_attach(home, Projects(home, {"signin-demo": signin}), {}, text=None, yes=True,
                                       reads=attach.reads_open)
    assert status == 0, said
    record = systems.load("signin")
    assert record.manifest == "local" and started == [("signin", None)]
    manifest = json.loads((record.folder / "manifest.json").read_text(encoding="utf-8"))
    assert not any(action["autonomy"] for action in manifest["actions"])
    assert not (record.folder / "secrets").exists() and "Let it act: bounded-agent review signin" in said


def test_detach_lists_what_its_agent_left_and_offers_each_lasting_undo_first(home, monkeypatch):
    """Q21b: before detach stops Bounded Response, it lists the controls still in effect; a temporary one
    ends by itself, and a lasting one the person keeps stays, with what that means."""
    from bounded_agent import terminal

    record = record_for(home)
    controls = {"controls": [
        {"action_id": "OP-00000000000A", "action": "rate_limit_logins", "target": "198.51.100.7", "label": "limit",
         "temporary": True, "expires_at": "2026-11-21T12:05:00Z"},
        {"action_id": "OP-00000000000B", "action": "disable_account", "target": "dana", "label": "disable one account",
         "temporary": False, "expires_at": None}], "paused": False}
    calls, order = [], []
    agent = terminal.Agent(record, lambda method, path, headers, body: calls.append(path) or (200, controls), "t" * 40)
    monkeypatch.setattr(agents, "stop", lambda record: order.append("stop") or agents.Status(False, None, "stopped"))
    said = []
    asker = Asker({"undo.OP-00000000000B": False, "remove": False}, interactive=False)
    assert detach.detach("notes", asker, said.append, agent=agent) == 0
    text = "\n".join(said)
    assert "limit on 198.51.100.7 (ends by itself at 2026-11-21T12:05:00Z)" in text
    assert "disable one account on dana (lasts until it is undone)" in text
    assert "It stays in effect. Once detached, Bounded Response can't undo it" in text
    assert calls == ["/api/controls"] and order == ["stop"]  # listed before it stopped; no undo was asked for


def test_stop_waits_for_the_agents_process_to_end(home):
    """Found live (revision 12): an upgrade right after `stop --all` couldn't replace the program's
    files, because a stopped agent's process ended a moment after its port closed. `stop` now waits
    for the process too."""
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
    try:
        assert agents.exited(process.pid, 0.2) is False  # still running
        assert agents.exited(process.pid, 10) is True     # ended
    finally:
        process.wait(timeout=10)
    assert agents.exited(process.pid, 0.5) is True        # gone


def test_detach_goes_on_past_a_file_still_in_use(home, monkeypatch):
    """Found live (revision 12): a runtime folder whose store another command held open stopped detach
    half way, with a traceback; it now removes what it can, finishes, and says what is left."""
    import shutil as shutil_module

    record = record_for(home)
    (home / "runtime" / "notes").mkdir(parents=True)
    monkeypatch.setattr(agents, "stop", lambda record: agents.Status(False, None, "stopped"))
    monkeypatch.setattr("bounded_agent.terminal.connect", lambda record, **options: None)
    real = shutil_module.rmtree

    def rmtree(path, *args, **kwargs):
        if "runtime" in str(path):
            raise PermissionError("in use")
        return real(path, *args, **kwargs)
    monkeypatch.setattr(detach.shutil, "rmtree", rmtree)
    said = []
    assert detach.detach("notes", Asker({"remove": True}, interactive=False), said.append) == 0
    assert not record.folder.exists() and (home / "runtime" / "notes").exists()
    assert "couldn't be removed: a file there is still in use" in said[-1]


def test_an_upgrade_starts_again_exactly_the_agents_it_stopped(home, monkeypatch):
    """Found live (revision 12): every upgrade left the instances stopped. `stop --all` remembers which
    it stopped, and `start --again` (the installer, after the install) starts those once."""
    from datetime import datetime, timedelta, timezone

    for name in ("notes", "portal", "shop"):
        systems.save(record_for(home, name))
    running = {"notes", "portal"}
    monkeypatch.setattr(agents, "status", lambda record: agents.Status(record.system in running, 8001, ""))
    said = []
    assert agents.stop_all(said.append, stop_one=lambda record: agents.Status(False, 8001, "stopped")) == 0
    assert said == ["Stopped notes, portal; bounded-agent start --again starts them again."]
    started = []
    start = lambda record: started.append(record.system) or agents.Status(True, 8002, "running")  # noqa: E731
    assert agents.start_again(said.append, start_one=start) == 0
    assert started == ["notes", "portal"] and said[-1] == "Started portal again: http://127.0.0.1:8002"
    # Used once: a second call starts nothing.
    assert agents.start_again(said.append, start_one=start) == 0 and started == ["notes", "portal"]
    assert said[-1] == "No instance to start again."
    # A record older than a day is ignored, and a `stop --all` that stopped nothing starts nothing.
    agents.stop_all(said.append, stop_one=lambda record: agents.Status(False, 8001, "stopped"))
    later = datetime.now(timezone.utc) + timedelta(days=2)
    assert agents.start_again(said.append, start_one=start, now=later) == 0 and started == ["notes", "portal"]
    running.clear()
    agents.stop_all(said.append)
    assert said[-1] == "No instance was running."
    assert agents.start_again(said.append, start_one=start) == 0 and started == ["notes", "portal"]


def test_a_contract_url_a_project_publishes_asks_how_its_controls_go(home, notes_listener):
    """FIX-11: found live, attaching the warehouse's adapter by its URL wrote HTTP controls with tokens it never
    holds, where its controls go through contract-control in its own service. The project that publishes the
    URL's port is found with the two fixed reads, and the person is asked; --answers takes it."""
    _, live = notes_listener
    docker = FakeDocker(home / "project", {"api": [port(live)], "worker": []})
    status, said, _ = run_attach(home, docker, {"control_via": "exec", "exec_service": "api"},
                                 text=f"http://127.0.0.1:{live}", reads=lambda url: True)
    assert status == 0, said
    assert "published by the Compose project notes-demo (its service api)" in said
    record = systems.load("notes")
    assert (record.kind, record.control_via, record.exec_service, record.exec_program) == (
        "url", "exec", "api", "contract-control")
    assert Path(record.directory) == home / "project"
    settings = (home / "conf" / "systems" / "notes" / "integrations.toml").read_text(encoding="utf-8")
    assert 'control_via = "exec"' in settings and 'exec_service = "api"' in settings
    assert not [command for command in docker.commands if "up" in command or "exec" in command]  # reads only
    assert all(command[:3] in (["docker", "compose", "ls"], ["docker", "compose", "-p"], ["docker", "context",
                                                                                          "inspect"])
               for command in docker.commands), docker.commands


def test_a_contract_url_no_project_publishes_says_its_controls_need_the_token(home, notes_listener):
    _, live = notes_listener
    docker = FakeDocker(home / "project", {"worker": []})  # nothing publishes that port
    status, said, _ = run_attach(home, docker, {}, text=f"http://127.0.0.1:{live}", yes=True)
    record = systems.load("notes")
    assert record.control_via == "http" and "published by the Compose project" not in said
    assert "Until it holds control.token, no control reaches it" in said and '"control_via": "exec"' in said


class Reattached(FakeDocker):
    """A project still running with the override of a system attached before, then detached (FIX-8)."""

    def __init__(self, project_dir, ports, override):
        super().__init__(project_dir, ports)
        self.override = override

    def __call__(self, command, **options):
        if command == compose.LIST:
            self.commands.append(command)
            return subprocess.CompletedProcess(command, 0, json.dumps([
                {"Name": self.name, "Status": "running(2)",
                 "ConfigFiles": f"{self.project_dir / 'compose.yaml'},{self.override}"}]), "")
        return super().__call__(command, **options)


def test_attaching_again_names_the_earlier_system_and_recreates_the_service_its_tokens_go_to(home):
    """FIX-8 (D63): found live, attaching the range again while it still ran with an earlier attach's tokens named
    it after its project and left its container on the old tokens, which refused the new ones."""
    override = home / "conf" / "systems" / "notes" / "compose.identities.yaml"
    docker = Reattached(home / "project", {"api": [port(18775)], "worker": []}, override)
    location = locate.resolve("notes-demo", Asker(interactive=False), runner=docker)
    assert location.project.overridden_by == ("notes",) and location.project.files == (home / "project" / "compose.yaml",)
    wants_a_token = lambda url, token: locate.Found(url, None, None)  # noqa: E731 - the old tokens are still mounted
    record = attach.contract_step(location, Asker({}, interactive=False, assume_yes=True), lambda line: None,
                                  name=None, container=False, prober=wants_a_token)
    assert record.system == "notes" and record.overridden is True  # not notes_demo
    command = identities.up_command(record, override)
    assert command[-4:] == ["up", "-d", "--force-recreate", "api"]
    visible = Visible()
    compose.up(command, home / "project", runner=docker, visible=visible, recreate=identities.recreated(record))
    assert visible.runs[0][0] == command
    for wrong in ((), ("worker",)):  # only exactly the one service, and only when it was asked for
        with pytest.raises(ValueError):
            compose.up(command, home / "project", runner=docker, visible=visible, recreate=wrong)
    with pytest.raises(ValueError):
        compose.up_command("notes-demo", [str(home / "project" / "compose.yaml")], [override], recreate=("api", "worker"))
    # A first attach, with no earlier override, runs exactly the command it did before.
    first = FakeDocker(home / "project", {"api": [port(18775)]})
    plain = attach.contract_step(locate.resolve("notes-demo", Asker(interactive=False), runner=first),
                                 Asker({}, interactive=False, assume_yes=True), lambda line: None, name=None,
                                 container=False, prober=wants_a_token)
    assert plain.system == "notes_demo" and plain.overridden is False
    assert identities.up_command(plain, override)[-2:] == ["up", "-d"]
