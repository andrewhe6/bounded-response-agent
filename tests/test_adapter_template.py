"""The adapter template (O13b) and the kit's vendoring tool: an app's logs, health and admin API
become the agent contract, with nothing chosen by the agent and nothing printed.

The template's adapter runs in process here, over a temporary log file and a fake admin API.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import re
from pathlib import Path

import pytest

import contract_kit

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "adapter"
READ, CONTROL, ADMIN = "wiki-read-token-0123456789", "wiki-control-token-0123456789", "wiki-admin-token-0123456789"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


adapter_module = load(TEMPLATE / "adapter.py", "adapter_template")
vendor_kit = load(REPO / "tools" / "vendor_kit.py", "vendor_kit")


class App:
    """A fake app's admin API and health URLs: what the adapter may call."""

    def __init__(self):
        self.calls, self.denied, self.disabled, self.up = [], False, False, {"web": True, "exporter": True}

    def __call__(self, *, method, url, token, body=None, timeout=5):
        self.calls.append((method, url, token))
        if url.endswith("/healthz"):
            service = "web" if "web:" in url else "exporter"
            return (200 if self.up[service] else 503), None
        if token != ADMIN:
            return 401, None
        if url.endswith("/backup-job/deny"):
            self.denied = True
        elif url.endswith("/backup-job/allow"):
            self.denied = False
        elif url.endswith("/backup-job"):
            return 200, {"denied": self.denied}
        elif url.endswith("/editor-17/disable"):
            return 500, None  # the app refuses
        elif url.endswith("/editor-17"):
            return 200, {"disabled": self.disabled}
        elif url.endswith("/probes/export"):
            return 200, {"outcome": "denied" if self.denied else "allowed"}
        elif url.endswith("/admin/restart"):
            return 204, None
        return 200, None


@pytest.fixture
def wiki(tmp_path):
    config = json.loads((TEMPLATE / "adapter.example.json").read_text(encoding="utf-8"))
    log = tmp_path / "wiki.jsonl"
    log.write_text("", encoding="utf-8")
    config["logs"][0]["path"] = str(log)
    config["state_dir"] = str(tmp_path / "state")
    secrets = {"/run/secrets/agent_read_token": READ, "/run/secrets/agent_control_token": CONTROL,
               "/run/secrets/app_admin_token": ADMIN}
    app = App()
    adapter = adapter_module.Adapter(config, call=app, secret=secrets.__getitem__)
    return adapter, app, log, config


def get(adapter, path):
    return adapter.contract.handle("GET", path, {"Authorization": f"Bearer {READ}"})


def post(adapter, path, body):
    return adapter.contract.handle("POST", path, {"Authorization": f"Bearer {CONTROL}"}, json.dumps(body).encode())


def write(log: Path, *entries, raw: str = ""):
    with log.open("a", encoding="utf-8", newline="\n") as target:
        target.write("".join(json.dumps(entry) + "\n" for entry in entries) + raw)


def test_log_lines_become_contract_events_and_counters(wiki):
    adapter, app, log, _ = wiki
    write(log, {"kind": "page_view", "user": "ana", "page": "Home"},
          {"kind": "login", "user": "bo", "result": "bad_password", "client": {"ip": "192.0.2.4"}},
          {"kind": "export", "job": "backup-job", "account": "svc-backup", "destination": "backup.example.test",
           "result": "ok", "bytes": 4096},
          {"kind": "unmapped", "x": 1}, {"kind": "page_view", "user": "x" * 300, "page": "Too long"},
          raw='{"kind": "page_view", "user": "half')
    assert adapter.poll_logs() == 3  # the unmapped, the oversized and the unfinished lines aren't events
    events = get(adapter, "/events")[1]["events"]
    assert [(e["event_id"], e["event_type"], e["outcome"]) for e in events] == [
        ("wik-000001", "page_view", "allowed"), ("wik-000002", "login", "denied"), ("wik-000003", "export_upload", "allowed")]
    assert events[1]["detail"] == {"user": "bo", "address": "192.0.2.4"}
    write(log, raw='", "page": "Later"}\n')  # the rest of the unfinished line arrives
    assert adapter.poll_logs() == 1 and get(adapter, "/health")[1]["business"] == {"count": 2, "unit": "page_views"}
    series = {(item["name"], tuple(sorted(item["labels"].items()))): item["value"] for item in get(adapter, "/metrics")[1]["series"]}
    assert series[("bytes_out", (("destination", "backup.example.test"), ("outcome", "allowed")))] == 4096
    log.write_text("", encoding="utf-8")  # rotated
    write(log, {"kind": "page_view", "user": "cy", "page": "Home"})
    assert adapter.poll_logs() == 1


def gelf(tag, line, **extra):
    return json.dumps({"version": "1.1", "host": "docker-desktop", "short_message": line, "_tag": tag,
                       "_container_name": f"wiki-{tag}-1", **extra}).encode()


def test_a_services_own_output_arrives_over_gelf_and_plain_lines_match_reviewed_patterns(wiki):
    # Q3: an off-the-shelf app logs to its output; Docker's GELF driver sends each line to the adapter.
    _, app, _, config = wiki
    config = copy.deepcopy(config)
    config["logs"] = [{"gelf": "web", "type_field": "kind", "patterns": [
        {"regex": r"router: completed (?P<method>[A-Z]+) (?P<path>/\S*) for (?P<client>[0-9.]+):\d+, (?P<status>\d{3})",
         "kind": "request"},
        {"regex": r"Failed authentication attempt for (?P<user>\S+) from (?P<client>[0-9.]+)", "kind": "login_failed"}],
        "map": {"request": {"event_type": "web_request", "source_asset": "web", "outcome_field": "status",
                            "outcomes": {"200": "allowed", "303": "allowed", "404": "denied"}, "business": True,
                            "detail": {"path": "path", "status": "status", "address": "client"}},
                "login_failed": {"event_type": "login", "source_asset": "web", "outcome": "denied",
                                 "detail": {"user": "user", "address": "client"}},
                "page_view": {"event_type": "page_view", "source_asset": "web", "outcome": "allowed",
                              "detail": {"user": "user"}}}}]
    config["counters"] = [{"series": "requests", "from_event": "web_request", "labels": ["outcome"], "unit": "requests"}]
    secrets = {"/run/secrets/agent_read_token": READ, "/run/secrets/agent_control_token": CONTROL,
               "/run/secrets/app_admin_token": ADMIN}
    adapter = adapter_module.Adapter(config, call=app, secret=secrets.__getitem__)
    lines = ["2026/11/19 10:00:00 ...routing/logger.go:102:func1() [I] router: completed GET /explore for "
             "172.20.0.1:51000, 200 OK in 3.1ms",
             "2026/11/19 10:00:01 ...auth.go:170 [W] Failed authentication attempt for mallory from 172.20.0.1: bad",
             json.dumps({"kind": "page_view", "user": "ana"}),
             "2026/11/19 10:00:02 an unmatched line is no event"]
    assert all(adapter.receive(gelf("web", line)) for line in lines)
    assert adapter.receive(gelf("db", "another service's line")) is False  # no log configured for it
    assert adapter.receive(b"\x1e\x0f" + b"chunk") is False and adapter.receive(b"not json") is False
    import gzip
    assert adapter.receive(gzip.compress(gelf("web", json.dumps({"kind": "page_view", "user": "bo"}))))
    assert adapter.poll_logs() == 4
    events = get(adapter, "/events")[1]["events"]
    assert [(e["event_type"], e["outcome"]) for e in events] == [
        ("web_request", "allowed"), ("login", "denied"), ("page_view", "allowed"), ("page_view", "allowed")]
    assert events[0]["detail"] == {"path": "/explore", "status": 200, "address": "172.20.0.1"}
    assert events[1]["detail"] == {"user": "mallory", "address": "172.20.0.1"}
    assert get(adapter, "/health")[1]["business"]["count"] == 1
    # A service that floods is bounded: the oldest lines are dropped first.
    for number in range(adapter_module.MAX_QUEUED + 5):
        adapter.receive(gelf("web", json.dumps({"kind": "page_view", "user": f"u{number}"})))
    assert len(adapter.gelf["web"]) == adapter_module.MAX_QUEUED


def test_an_admin_call_may_patch(wiki):
    _, app, _, config = wiki
    config = copy.deepcopy(config)
    config["actions"][1]["apply"] = {"method": "PATCH", "url": "http://web:8080/admin/users/editor-17",
                                     "body": {"prohibit_login": True}}
    secrets = {"/run/secrets/agent_read_token": READ, "/run/secrets/agent_control_token": CONTROL,
               "/run/secrets/app_admin_token": ADMIN}
    adapter = adapter_module.Adapter(config, call=app, secret=secrets.__getitem__)
    assert adapter.contract.handle("GET", "/capabilities", {"Authorization": f"Bearer {READ}"})[0] == 200


def test_health_polls_record_changes_and_the_mission(wiki):
    adapter, app, _, _ = wiki
    adapter.poll_health()
    assert get(adapter, "/health")[1]["healthy"] is True
    app.up["web"] = False
    adapter.poll_health()
    health = get(adapter, "/health")[1]
    assert health["healthy"] is False and health["services"]["web"] == {"available": False}
    assert get(adapter, "/events")[1]["events"][-1]["event_type"] == "health_condition"


def test_controls_are_only_the_configured_admin_calls_with_the_admin_token(wiki):
    adapter, app, _, _ = wiki
    run = adapter.contract.run_id
    flow = "exporter/backup-job>backup.example.test"
    applied = post(adapter, "/controls/restrict_export_flow", {"operation_id": "OP-000000000001", "target": flow,
                                                                "run_id": run})[1]
    assert applied["status"] == "applied" and app.denied and applied["in_effect"] is True
    assert ("POST", "http://web:8080/admin/export-flows/backup-job/deny", ADMIN) in app.calls
    probe = post(adapter, "/probes/export", {"operation_id": "OP-000000000002", "run_id": run})[1]
    assert probe["outcome"] == "denied"
    refused = post(adapter, "/controls/disable_account", {"operation_id": "OP-000000000003", "target": "editor-17",
                                                           "run_id": run})[1]
    assert refused["status"] == "refused" and refused["reason"] == "app_refused"
    repaired = post(adapter, "/controls/restart_exporter", {"operation_id": "OP-000000000004", "target": "exporter",
                                                             "run_id": run})[1]
    assert repaired["status"] == "applied"
    assert {url for _, url, _ in app.calls} <= {
        "http://web:8080/admin/export-flows/backup-job/deny", "http://web:8080/admin/export-flows/backup-job",
        "http://web:8080/admin/probes/export", "http://web:8080/admin/users/editor-17/disable",
        "http://web:8080/admin/users/editor-17", "http://exporter:8081/admin/restart"}
    for call in ("/controls/restrict_export_flow", "/events"):
        assert ADMIN not in json.dumps(get(adapter, call)[1])


def test_the_configuration_is_strict(wiki, tmp_path):
    _, app, _, config = wiki
    secrets = {"/run/secrets/agent_read_token": READ, "/run/secrets/agent_control_token": CONTROL,
               "/run/secrets/app_admin_token": ADMIN}
    for change in (lambda c: c.update(shell="rm -rf /"),
                   lambda c: c["actions"][0]["apply"].update(url="https://evil.example/hook"),
                   lambda c: c["actions"][0]["apply"].update(method="TRACE"),
                   lambda c: c["actions"][0].update(kind="delete_everything"),
                   lambda c: c["logs"][0].update(gelf="web"),  # a file or a service's output, not both
                   lambda c: c["logs"][0].update(patterns=[{"regex": "(", "kind": "x"}]),
                   lambda c: c["logs"][0].update(patterns=[{"regex": "x" * 501, "kind": "x"}]),
                   lambda c: c["logs"][0].update(command="tail -f /var/log/syslog")):
        broken = copy.deepcopy(config)
        change(broken)
        with pytest.raises(ValueError):
            adapter_module.Adapter(broken, call=app, secret=secrets.__getitem__)
    with pytest.raises(ValueError, match="secret"):
        bad = tmp_path / "token"
        bad.write_text("short", encoding="utf-8")
        adapter_module.read_secret(str(bad))


def test_the_deployment_id_survives_a_restart(wiki):
    adapter, app, _, config = wiki
    secrets = {"/run/secrets/agent_read_token": READ, "/run/secrets/agent_control_token": CONTROL,
               "/run/secrets/app_admin_token": ADMIN}
    again = adapter_module.Adapter(config, call=app, secret=secrets.__getitem__)
    assert again.deployment_id == adapter.deployment_id and re.fullmatch(r"dep-[0-9a-f]{16}", again.deployment_id)
    assert again.contract.run_id != adapter.contract.run_id  # a restart is a new run


def test_the_container_and_compose_snippet_are_hardened():
    dockerfile = (TEMPLATE / "Dockerfile").read_text(encoding="utf-8")
    assert "USER 10001" in dockerfile and "FROM python:3.14-slim" in dockerfile
    assert not re.search(r"curl|wget|ADD https?://|docker\.sock", dockerfile)
    compose = (TEMPLATE / "compose.adapter.yaml").read_text(encoding="utf-8")
    ports = re.findall(r'-\s+"([^"]+)"', compose)
    assert ports and all(port.startswith("127.0.0.1:") for port in ports)
    for needed in ("read_only: true", "cap_drop: [ALL]", "no-new-privileges:true", 'bounded-response.agent: "read"',
                   ":ro"):
        assert needed in compose, needed
    assert "docker.sock" not in compose and "privileged" not in compose and "network_mode: host" not in compose


def test_the_kit_vendors_with_hashes_that_a_check_verifies(tmp_path):
    copy_dir = vendor_kit.vendor(tmp_path)
    source = json.loads((copy_dir / "SOURCE.json").read_text(encoding="utf-8"))
    assert set(source["files"]) >= {"__init__.py", "validate.py", "system.py", "listener.py",
                                    *(f"schemas/{name}.schema.json" for name in contract_kit.ROUTES)}
    assert all(b"\r\n" not in (copy_dir / name).read_bytes() for name in source["files"])
    assert vendor_kit.check(tmp_path) == []
    (copy_dir / "system.py").write_text("tampered", encoding="utf-8")
    (copy_dir / "extra.py").write_text("", encoding="utf-8")
    assert vendor_kit.check(tmp_path) == ["system.py changed", "extra.py isn't in SOURCE.json"]
