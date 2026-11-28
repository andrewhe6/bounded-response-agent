"""Q3: an adapter for a Compose project that serves no agent contract, generated from its
`docker compose config` and the person's answers. Docker is the fake in test_attach.py; nothing is
built or started, and the app's admin token comes from a file and is never printed."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bounded_agent import adapter, attach, compose, systems, vendoring
from bounded_agent.ask import Asker
from product import paths
from attach_docker import FakeDocker, port
from attach_docker import home  # noqa: F401 - a fixture
from attach_answers import ADMIN, answers, location, REQUEST

def test_the_health_urls_come_from_the_services_own_health_checks(home):
    found, _ = location(home)
    assert adapter.health_urls(found) == [("api", "http://api:8000/health"), ("worker", "http://worker:8000/health")]


def test_the_adapter_is_written_from_the_answers_and_checked_by_the_template(home, monkeypatch):
    found, docker = location(home)
    monkeypatch.setattr(adapter, "free_udp", lambda port: True)
    monkeypatch.setattr(adapter.localhost, "listening", lambda port: port == 8790)
    said = []
    record = adapter.offer(found, Asker(answers(home), interactive=False), said.append, name=None, container=False)
    assert record.adapter and record.service == "agent-adapter" and record.read_identity == "bearer"
    assert record.adapter_ports == {"read": 8791, "control": 8792, "gelf": 12201}  # 8790 was taken
    assert record.read_url == "http://127.0.0.1:8791" and record.agent_read_url == "http://agent-adapter:8791"
    # It listens on the ports it publishes: its listener checks the Host against them (found live, Q7).
    written = json.loads((record.folder / "adapter" / "adapter.json").read_text(encoding="utf-8"))["listen"]
    assert (written["read"], written["control"], written["gelf"]) == (8791, 8792, 12201)
    assert record.log_services == ["api"] and record.networks == ["default"] and record.docker_project == "notes-demo"
    folder = record.folder / "adapter"
    template = paths.shipped("templates/adapter")
    assert (folder / "adapter.py").read_bytes() == (template / "adapter.py").read_bytes().replace(b"\r\n", b"\n")
    assert vendoring.check(folder) == []  # the vendored kit is intact
    config = json.loads((folder / "adapter.json").read_text(encoding="utf-8"))
    assert config["health"] == [{"service": "api", "url": "http://api:8000/health"},
                                {"service": "worker", "url": "http://worker:8000/health"}]
    assert config["mission"] == {"requirement": "Staff can read their notes.", "service": "api"}
    assert config["listen"]["gelf"] == 12201 and config["secrets"]["admin_token"] == "/run/secrets/app_admin_token"
    assert (record.folder / "secrets" / adapter.ADMIN_TOKEN).read_text(encoding="utf-8").strip() == ADMIN
    assert ADMIN not in "\n".join(said) and ADMIN not in (folder / "adapter.json").read_text(encoding="utf-8")
    assert not [command for command in docker.commands if "up" in command or "build" in command]


def test_the_override_routes_the_output_and_keeps_the_adapter_hardened(home, monkeypatch):
    found, _ = location(home)
    monkeypatch.setattr(adapter, "free_udp", lambda port: True)
    monkeypatch.setattr(adapter.localhost, "listening", lambda port: False)
    record = adapter.offer(found, Asker(answers(home), interactive=False), lambda text: None, name=None,
                           container=False)
    systems.save(record)
    from bounded_agent import identities
    identities.make(record)
    said = []
    commands = adapter.commands(record, said.append)
    text = (record.folder / adapter.OVERRIDE).read_text(encoding="utf-8")
    assert commands == [["docker", "compose", "-p", "notes-demo", "-f", str(home / "project" / "compose.yaml"), "-f",
                         str(record.folder / adapter.OVERRIDE), "up", "-d", "--build"]]
    assert f"-f {record.folder / adapter.OVERRIDE} up -d --build" in said[0]  # printed as it runs
    assert "recreates api" in said[0]
    for line in ('read_only: true', 'cap_drop: [ALL]', 'user: "10001"', '"127.0.0.1:8790:8790"',
                 '"127.0.0.1:8791:8791"', '"127.0.0.1:12201:12201/udp"', 'bounded-response.agent: "read"',
                 "secrets: [agent_read_token, agent_control_token, app_admin_token]",
                 '  api:\n    logging:\n      driver: gelf', 'gelf-address: "udp://127.0.0.1:12201"', 'tag: "api"'):
        assert line in text, line
    assert "worker:\n    logging" not in text  # only the services whose output the adapter reads
    for forbidden in ("docker.sock", "privileged", "network_mode", "0.0.0.0:", "cap_add"):
        assert forbidden not in text
    assert (record.folder / "secrets" / "read.token").resolve().as_posix() in text


def test_attach_offers_the_adapter_when_no_service_serves_the_contract(home, monkeypatch):
    found, docker = location(home)
    monkeypatch.setattr(adapter, "free_udp", lambda port: True)
    monkeypatch.setattr(adapter.localhost, "listening", lambda port: False)
    said = []
    status = attach.attach("notes-demo", Asker(answers(home), interactive=False), say=said.append, runner=docker,
                           prober=lambda url, token=None: None)
    text = "\n".join(said)
    assert status == 0 and "No service of notes-demo answers the agent contract" in text
    assert "Start notes-demo with the adapter" in text and "Run it, then: bounded-agent attach notes" in text
    record = systems.load("notes")
    assert record.adapter and (record.folder / adapter.OVERRIDE).is_file()
    assert not (record.folder / "compose.identities.yaml").exists()  # the adapter's override mounts the tokens
    # Declined: nothing is attached.
    other = Asker({"adapter": False}, interactive=False)
    said = []
    assert adapter.offer(found, other, said.append, name="other", container=False) is None
    assert "No adapter" in said[-1] and systems.load("other") is None


def test_without_admin_calls_the_system_is_observed_only(home, monkeypatch):
    found, _ = location(home)
    monkeypatch.setattr(adapter, "free_udp", lambda port: True)
    monkeypatch.setattr(adapter.localhost, "listening", lambda port: False)
    said = []
    given = answers(home, actions=[])
    del given["app_admin_token_file"]
    record = adapter.offer(found, Asker(given, interactive=False), said.append, name=None, container=False)
    assert "observe this system only" in "\n".join(said)
    assert "admin_token" not in json.loads((record.folder / "adapter" / "adapter.json").read_text())["secrets"]
    systems.save(record)
    from bounded_agent import identities
    identities.make(record)
    adapter.commands(record, lambda text: None)
    assert "app_admin_token" not in (record.folder / adapter.OVERRIDE).read_text(encoding="utf-8")


def test_the_template_refuses_what_the_answers_get_wrong(home, monkeypatch):
    found, _ = location(home)
    monkeypatch.setattr(adapter, "free_udp", lambda port: True)
    bad_regex = answers(home)
    bad_regex["logs"][0]["patterns"] = [{"regex": "(", "kind": "request"}]
    bad_url = answers(home)
    bad_url["actions"][0]["apply"]["url"] = "https://evil.example/hook"
    for given in (bad_regex, bad_url, answers(home, health=[])):
        with pytest.raises(ValueError):
            adapter.plan(found, Asker(given, interactive=False), lambda text: None, "notes")


def test_a_standard_kind_keeps_the_standard_shape(home):
    """Q9 (contract 1.1.0): a login kind from JSON lines says how it went, and its user and address
    come from the fields the person names (guessed where a name suggests one), so Bounded Response's rules
    read it like every other source's."""
    found, _ = location(home)
    given = answers(home, actions=[], log_services="worker", log_format_worker="json", json_kinds_worker="login,export",
                    json_outcome_field_worker="", json_detail_worker="who,remote_addr,path")
    del given["logs"], given["app_admin_token_file"]
    with pytest.raises(ValueError, match="says how it went"):
        adapter.plan(found, Asker(given, interactive=False), lambda text: None, "notes")
    given["json_outcome_field_worker"] = "result"
    with pytest.raises(ValueError):  # nothing in "who" says it holds the user: the person names it
        adapter.plan(found, Asker(given, interactive=False), lambda text: None, "notes")
    given["json_login_user_worker"] = "who"
    rules = adapter.plan(found, Asker(given, interactive=False), lambda text: None, "notes")["logs"][0]["map"]
    assert rules["login"]["detail"] == {"path": "path", "user": "who", "address": "remote_addr"}
    assert rules["export"]["detail"] == {"who": "who", "remote_addr": "remote_addr", "path": "path"}


def test_the_log_formats_need_no_regular_expression(home, tmp_path):
    """Q7: a web access log or JSON lines, chosen by name, become contract events in the template adapter."""
    found, _ = location(home)
    given = answers(home, actions=[], log_services="api,worker", log_format_api="access",
                    log_format_worker="json", json_kinds_worker="login,export", json_outcome_field_worker="result",
                    json_detail_worker="user,client.ip")
    del given["logs"], given["app_admin_token_file"]
    config = adapter.plan(found, Asker(given, interactive=False), lambda text: None, "notes")
    access, json_lines = config["logs"]
    assert access["gelf"] == "api" and len(access["patterns"]) == 6 and json_lines["type_field"] == "event"
    assert config["counters"] == [adapter.REQUEST_COUNTER]  # the anomaly detector learns the request rate
    module = adapter.template_module()
    app = module.Adapter({**config, "state_dir": str(tmp_path / "state")}, call=lambda **_: (200, None),
                         secret=lambda path: f"stand-in-{Path(path).name}-0123456789")
    lines = [(access, b'172.18.0.1 - mallory [19/Nov/2026:10:00:00 +0000] "POST /user/login?token=abc123 HTTP/1.1" '
                      b'401 12 "-" "curl/8"'),
             (access, b'INFO:     172.18.0.1:5000 - "GET /notes/1 HTTP/1.1" 200 OK'),
             (access, b"2026/11/19 10:00:00 [notice] worker process started"),
             # The health checks on the URL the adapter polls itself: routine, never an event.
             (access, b'::1 - - [19/Nov/2026:10:00:01 +0000] "GET /health HTTP/1.1" 200 2 "" "curl/8"'),
             (access, b'172.18.0.9 - - [19/Nov/2026:10:00:02 +0000] "GET /health?full=1 HTTP/1.1" 200 2 "" "-"'),
             (json_lines, b'{"event": "login", "user": "bob", "client": {"ip": "10.0.0.9"}, "result": "forbidden"}'),
             (json_lines, b'{"event": "export", "user": "bob", "result": "queued"}'),
             (json_lines, b'{"event": "heartbeat"}')]
    assert sum(app._line(log, raw) for log, raw in lines) == 4  # what no format names is skipped
    events = [(event["event_type"], event["source_asset"], event["outcome"], event["detail"])
              for event in app.contract._events]
    assert events == [
        ("http_request", "api", "denied", {"client": "172.18.0.1", "user": "mallory", "method": "POST",
                                           "path": "/user/login", "status": 401}),
        ("http_request", "api", "allowed", {"client": "172.18.0.1", "user": None, "method": "GET",
                                            "path": "/notes/1", "status": 200}),
        ("login", "worker", "denied", {"user": "bob", "address": "10.0.0.9"}),  # the standard shape (Q9)
        ("export", "worker", "observed", {"user": "bob", "client_ip": None})]
    assert "abc123" not in json.dumps(events)  # a query string never reaches Bounded Response
    assert app.business_count == 1 and {key[1]: value for key, value in app.contract._metrics.items()} == {
        (("outcome", "denied"),): 1, (("outcome", "allowed"),): 1}
    assert app._line(access, b'::1 - - [19/Nov/2026:10:00:03 +0000] "GET /healthy-cats HTTP/1.1" 200 2') == 1  # only /health


def test_the_patterns_and_controls_can_be_typed_at_the_terminal(home):
    replies = iter(["y", REQUEST, "request", "web_request", "status", '{"200": "allowed"}', "n"])
    asker = Asker(interactive=True, read=lambda question: next(replies), write=lambda text: None)
    patterns, rules = adapter.ask_patterns("api", asker)
    assert patterns == [{"regex": REQUEST, "kind": "request"}]
    assert rules["request"] == {"event_type": "web_request", "source_asset": "api",
                                "detail": {"method": "method", "path": "path", "client": "client", "status": "status"},
                                "outcome_field": "status", "outcomes": {"200": "allowed"}}
    replies = iter(["y", "suspend_ops", "4", "ops", "5", "Suspend ops.", "4", "http://api:8000/admin/ops/off", "n",
                    "undo_suspend_ops", "", "4", "http://api:8000/admin/ops/on", "n",
                    "1", "http://api:8000/admin/ops", "off", "true", "n"])
    asker = Asker(interactive=True, read=lambda question: next(replies), write=lambda text: None)
    actions = adapter.ask_actions(asker)
    assert actions[0]["kind"] == "disable_account" and actions[0]["disruption"] == 5
    assert actions[0]["apply"] == {"method": "PATCH", "url": "http://api:8000/admin/ops/off"}
    assert actions[0]["state"] == {"method": "GET", "url": "http://api:8000/admin/ops", "field": "off", "equals": True}


# ----- Q18c: the log format from the logs (D38) -----

ACCESS = ['172.18.0.1 - - [19/Nov/2026:10:00:00 +0000] "GET /notes/1 HTTP/1.1" 200 12 "-" "curl/8"',
          'INFO:     172.18.0.1:5000 - "POST /login HTTP/1.1" 401 Unauthorized']
JSON = ['{"event": "login", "user": "bob", "ip": "10.0.0.9", "result": "denied"}',
        '{"event": "export", "user": "bob"}', '{"type": "heartbeat"}', '{"event": "login", "user": "ann"}',
        '{"event": "logout", "user": "ann"}']
AUTH = ["Nov 20 12:00:02 bastion sshd[1202]: Failed password for dana from 198.51.100.7 port 41202 ssh2",
        "Nov 20 12:00:09 bastion sshd[1209]: Invalid user oracle from 198.51.100.9 port 40000",
        "Nov 20 12:00:10 bastion sshd[1210]: Accepted publickey for alice from 198.51.100.21 port 50022 ssh2"]


def test_the_format_that_reads_most_of_a_services_lines_is_proposed():
    assert adapter.guess_format(ACCESS * 5 + ["worker started"]) == adapter.Guess("access", 10, 11)
    assert adapter.guess_format(AUTH + ["Nov 20 bastion CRON[9]: session opened", ""]) == adapter.Guess("auth", 3, 4)
    # JSON lines: the kind field is the first of event, event_type, type and kind that 80% have.
    assert adapter.guess_format(JSON) == adapter.Guess("json", 5, 5, "event")
    assert adapter.guess_format(JSON[:3]).kind_field is None  # only two of three name an event
    # Mixed lines go to the format that reads the most, if it reads at least half.
    assert adapter.guess_format(ACCESS + AUTH).format == "auth"
    assert adapter.guess_format(ACCESS + ["a", "b", "c"]) == adapter.Guess(None, 2, 5)
    assert adapter.guess_format(["", "  "]) == adapter.Guess(None, 0, 0)
    assert str(adapter.Guess("access", 42, 50)) == "42 of 50 lines read as web access lines"


def test_the_logs_read_is_exactly_one_fixed_command_and_nothing_read_is_shown(home):
    assert compose.logs_command("notes-demo", "api") == ["docker", "compose", "-p", "notes-demo", "logs", "--no-color",
                                                          "--tail", "50", "api"]
    for project, service in (("Not A Project", "api"), ("notes-demo", "api; rm -rf /"), ("notes-demo", "")):
        with pytest.raises(ValueError):
            compose.logs_command(project, service)
    secret = '{"event": "login", "user": "bob", "token": "never-shown-0123"}'
    docker = FakeDocker(home / "project", {"api": [port(9)]}, logs={"api": [secret] * 4})
    said = []
    found = adapter.read_guess("notes-demo", "api", said.append, runner=docker)
    assert found == adapter.Guess("json", 4, 4, "event")
    assert docker.commands[-1] == compose.logs_command("notes-demo", "api")
    assert said == ["api: 4 of 4 lines read as JSON lines."] and "never-shown" not in "".join(said)


def test_a_labeled_adapter_system_is_named_after_its_service_and_watches_only(home, monkeypatch):
    """Q18d, settled 2026-11-21: a project whose label names one service's output is named after
    that service (the SSH host's `bastion`), with its format from the label and no admin call."""
    found, docker = location(home, services={"bastion": []})
    monkeypatch.setattr(adapter, "free_udp", lambda port: True)
    monkeypatch.setattr(adapter.localhost, "listening", lambda port: False)
    said = []
    record = adapter.offer(found, Asker({}, interactive=False, assume_yes=True), said.append, name=None,
                           container=False, labeled={"bastion": "auth"}, runner=docker)
    config = json.loads((record.folder / "adapter" / "adapter.json").read_text(encoding="utf-8"))
    assert record.system == "bastion" and config["actions"] == [] and "admin_token" not in config["secrets"]
    assert config["logs"][0]["map"]["login_denied_0"]["event_type"] == "login"
    assert not [command for command in docker.commands if "logs" in command]  # the label named the format
    found, _ = location(home, services={"web": [], "worker": []})
    record = adapter.offer(found, Asker({}, interactive=False, assume_yes=True), said.append, name=None,
                           container=False, labeled={"web": "access", "worker": "access"}, runner=docker)
    assert record.system == "notes_demo"  # two labeled services: the project's name


def test_the_proposed_format_is_the_default_and_the_readable_services_are_read(home, monkeypatch):
    """Q18c: with no answer for them, the services whose output a format reads are proposed, each
    with its format, and JSON lines with their kind field."""
    found, docker = location(home, services={"api": [port(9)], "worker": [], "db": []})
    docker.logs = {"api": ACCESS * 3, "worker": JSON, "db": ["database system is ready to accept connections"]}
    given = answers(home, actions=[], json_kinds_worker="login", json_outcome_field_worker="result",
                    json_detail_worker="user,ip")
    del given["logs"], given["app_admin_token_file"]
    said = []
    config = adapter.plan(found, Asker(given, interactive=False), said.append, "notes", runner=docker)
    assert [log["gelf"] for log in config["logs"]] == ["api", "worker"]  # db's lines read as none of them
    assert config["logs"][1]["type_field"] == "event"
    assert "db: no format reads at least half of its 1 lines." in said
    assert not any("ready to accept" in line or "bob" in line for line in said)


# ----- EASE-6: an adapter in one confirmation (D67) -----

def offered(home, monkeypatch, services, logs, reply=""):
    """The adapter offered at a terminal: every question it asks, and what it said."""
    found, docker = location(home, services=services)
    docker.logs = logs
    monkeypatch.setattr(adapter, "free_udp", lambda port: True)
    monkeypatch.setattr(adapter.localhost, "listening", lambda port: False)
    asked, said = [], []

    def read(prompt):
        asked.append(prompt)
        if len(asked) > 12:
            raise EOFError  # a question asked again and again ends the test
        return reply(prompt) if callable(reply) else reply
    asker = Asker(interactive=True, read=read, write=said.append)
    record = adapter.offer(found, asker, said.append, name=None, container=False, runner=docker)
    return record, asked, said


def test_attach_proposes_the_adapter_and_asks_one_question(home, monkeypatch):
    """What attach can find it proposes; the person confirms it once, and it observes only (no admin call)."""
    record, asked, said = offered(home, monkeypatch, {"api": [port(9)], "worker": [], "db": []},
                                  {"api": ACCESS * 3, "worker": AUTH, "db": ["ready to accept connections"]})
    assert asked == ["Add this adapter to notes-demo? [Y/n]: "]
    text = "\n".join(said)
    assert "  reads: api (access), worker (auth)" in text and "  not read: db" in text
    assert "  health: api http://api:8000/health, worker http://worker:8000/health" in text
    assert "  mission: api keeps serving its users. (business counted in requests)" in text
    assert "  controls: 0: none, so Bounded Response only observes it until its adapter.json names an admin call" in text
    config = json.loads((record.folder / "adapter" / "adapter.json").read_text(encoding="utf-8"))
    assert record.system == "notes_demo" and config["actions"] == [] and "admin_token" not in config["secrets"]
    assert [log["gelf"] for log in config["logs"]] == ["api", "worker"] and config["mission"]["service"] == "api"
    assert not (record.folder / "secrets" / adapter.ADMIN_TOKEN).exists()


def test_only_what_attach_cant_find_is_asked_and_a_no_writes_nothing(home, monkeypatch):
    """A service no format reads, alone, is the person's to describe; a no to the proposal writes nothing."""
    replies = {"Choose 1-4: ": "1"}  # access lines, for the one service nothing proposes
    record, asked, said = offered(home, monkeypatch, {"web": [port(9)]}, {"web": ["started", "ready"]},
                                  reply=lambda prompt: replies.get(prompt, ""))
    assert asked == ["Choose 1-4: ", "Add this adapter to notes-demo? [Y/n]: "]
    assert record is not None and "  reads: web (access)" in "\n".join(said)
    record, asked, said = offered(home, monkeypatch, {"api": [port(9)]}, {"api": ACCESS * 3},
                                  reply=lambda prompt: "n" if prompt.startswith("Add this adapter") else "")
    assert record is None and asked == ["Add this adapter to notes-demo? [Y/n]: "]
    assert said[-1].startswith("Nothing written. Say yes and edit notes_demo's adapter.json afterwards")
