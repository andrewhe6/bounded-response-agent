"""The adapter template (O13b) and the kit's vendoring tool: an app's logs, health and admin API
become the agent contract, with nothing chosen by Bounded Response and nothing printed.

The template's adapter runs in process here, over a temporary log file and a fake admin API.
"""

from __future__ import annotations

import copy
import json
import re

import pytest

import contract_kit
from adapter_app import adapter_module, ADMIN, App, CONTROL, load, READ, REPO, TEMPLATE, write

vendor_kit = load(REPO / "dev" / "vendor_kit.py", "vendor_kit")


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


# ----- FIX-4: targeted controls through an adapter -----

LIMIT = {"parameters": {"per_minute": 3}, "duration_seconds": 120}


def test_a_targeted_control_puts_its_target_and_parameters_in_their_fixed_places(wiki):
    adapter, app, _, _ = wiki
    run = adapter.contract.run_id
    capabilities = get(adapter, "/capabilities")[1]
    limit = next(item for item in capabilities["actions"] if item["name"] == "rate_limit_logins")
    assert (limit["target_type"], limit["target_format"], limit["protected_targets"]) == ("client", "ip_address",
                                                                                          ["127.0.0.1"])
    assert limit["max_duration_seconds"] == 300
    applied = post(adapter, "/controls/rate_limit_logins", {"operation_id": "OP-000000000011", "target": "192.0.2.4",
                                                            "run_id": run, **LIMIT})[1]
    assert applied["status"] == "applied" and app.limits == {"192.0.2.4": 3}
    assert ("POST", "http://web:8080/admin/login-limits", ADMIN) in app.calls
    assert {"client": "192.0.2.4", "per_minute": 3} in app.bodies  # the body, with only its placeholders filled
    held = get(adapter, "/controls")[1]["controls"]["rate_limit_logins"]["targets"]
    assert [item["target"] for item in held] == ["192.0.2.4"]
    for number, (target, body) in enumerate((
            ("127.0.0.1", LIMIT), ("not-an-address", LIMIT),  # protected; not of its format
            ("192.0.2.5", {"parameters": {"per_minute": 99}, "duration_seconds": 120}),  # out of its bounds
            ("192.0.2.5", {"parameters": {"per_minute": 3}, "duration_seconds": 9999}))):  # longer than its limit
        status, answer = post(adapter, "/controls/rate_limit_logins", {"operation_id": f"OP-0000000000{20 + number}",
                                                                       "target": target, "run_id": run, **body})
        assert status >= 400 or answer["status"] == "refused", (target, answer)
    assert set(app.limits) == {"192.0.2.4"}  # nothing else reached the app
    lifted = post(adapter, "/controls/lift_login_limit", {"operation_id": "OP-000000000031", "target": "192.0.2.4",
                                                          "run_id": run})[1]
    assert lifted["status"] == "applied" and app.limits == {}
    assert ("DELETE", "http://web:8080/admin/login-limits/192.0.2.4", ADMIN) in app.calls


def test_a_temporary_control_is_lifted_by_the_adapters_own_clock_and_at_its_next_start(wiki):
    adapter, app, _, config = wiki
    now = [adapter.contract.clock()]
    adapter.contract.clock = lambda: now[0]
    post(adapter, "/controls/rate_limit_logins", {"operation_id": "OP-000000000041", "target": "192.0.2.4",
                                                  "run_id": adapter.contract.run_id, **LIMIT})
    adapter.poll()
    assert app.limits == {"192.0.2.4": 3}
    from datetime import timedelta
    now[0] += timedelta(seconds=121)
    adapter.poll()  # no request needed: the adapter's poll lifts it when its time is up
    assert app.limits == {}
    assert get(adapter, "/events")[1]["events"][-1]["event_type"] == "control_changed"
    # Applied, then the adapter stops before its time is up: its next start lifts it (the new run holds nothing)
    post(adapter, "/controls/rate_limit_logins", {"operation_id": "OP-000000000042", "target": "192.0.2.6",
                                                  "run_id": adapter.contract.run_id, **LIMIT})
    assert app.limits == {"192.0.2.6": 3}
    secrets = {"/run/secrets/agent_read_token": READ, "/run/secrets/agent_control_token": CONTROL,
               "/run/secrets/app_admin_token": ADMIN}
    app.refuse_lift = True
    adapter_module.Adapter(config, call=app, secret=secrets.__getitem__)
    assert app.limits == {"192.0.2.6": 3}  # the app refused: still listed for the next start
    app.refuse_lift = False
    adapter_module.Adapter(config, call=app, secret=secrets.__getitem__)
    assert app.limits == {}
    assert json.loads((adapter.state_dir / adapter_module.TEMPORARY).read_text(encoding="utf-8")) == {
        "rate_limit_logins": []}


def test_a_targeted_actions_calls_are_strict(wiki):
    _, app, _, config = wiki
    secrets = {"/run/secrets/agent_read_token": READ, "/run/secrets/agent_control_token": CONTROL,
               "/run/secrets/app_admin_token": ADMIN}

    def limit(c):
        return next(action for action in c["actions"] if action["name"] == "rate_limit_logins")
    for change in (lambda c: limit(c)["apply"].update(body={"client": "fixed", "per_minute": "{per_minute}"}),  # no target
                   lambda c: limit(c)["apply"].update(url="http://web:8080/admin/{target}/x/{target}"),  # twice
                   lambda c: limit(c)["apply"].update(body={"client": "{target}"}),  # a parameter left out
                   lambda c: limit(c)["apply"].update(body={"client": "{target}", "per_minute": "{other}"}),
                   lambda c: limit(c)["lift"].update(url="http://web:8080/admin/{target}?{x}"),
                   lambda c: limit(c)["state"].update(url="https://evil.example/{target}"),
                   lambda c: limit(c).update(target_format="anything"),
                   lambda c: limit(c).update(protected_targets=["not-an-address"]),
                   lambda c: limit(c).update(parameters={"per_minute": [1, 30]}),
                   lambda c: limit(c).update(kind="repair")):
        broken = copy.deepcopy(config)
        change(broken)
        with pytest.raises(ValueError):
            adapter_module.Adapter(broken, call=app, secret=secrets.__getitem__)


def test_the_system_check_passes_an_adapter_with_a_targeted_control(wiki, tmp_path):
    """The contract's conformance checks (`bounded-agent verify-system`) cover the adapter's targeted controls."""
    from urllib.parse import urlsplit

    from integrations.contract.client import ContractClient
    from integrations.contract.conformance import verify
    from integrations.contract.settings import ContractSettings

    adapter, _, log, _ = wiki
    write(log, {"kind": "login", "user": "bo", "result": "bad_password", "client": {"ip": "192.0.2.4"}})
    adapter.poll_logs()
    (tmp_path / "read.token").write_text(READ + "\n", encoding="utf-8")
    (tmp_path / "control.token").write_text(CONTROL + "\n", encoding="utf-8")
    settings = ContractSettings(system="wiki", read_url="http://127.0.0.1:8790", control_url="http://127.0.0.1:8791",
                                read_token_file=tmp_path / "read.token", control_token_file=tmp_path / "control.token")

    def transport(method, url, headers, body):
        parts = urlsplit(url)
        return adapter.contract.handle(method, parts.path + (f"?{parts.query}" if parts.query else ""), headers, body)
    checks = {check.name: check for check in verify(settings, ContractClient(settings, transport))}
    failed = {name: check.detail for name, check in checks.items() if check.status == "FAIL"}
    assert failed == {}
    assert "1 targeted, 1 temporary" in checks["Actions"].detail


def test_a_health_url_that_answers_a_page_is_up():
    """USE-4's live check: nginx's health URL answers its default page, not JSON. The adapter keeps the status, so the
    service is up; an answer it can't parse never turns a 200 into "unreachable"."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Pages(BaseHTTPRequestHandler):
        def do_GET(self):
            status, kind, body = {"/": (200, "text/html", b"<!doctype html><title>Welcome</title>"),
                                  "/healthz": (200, "application/json", b'{"status": "pass"}'),
                                  "/down": (503, "text/html", b"<p>down</p>")}[self.path]
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        assert adapter_module.http_json("GET", base + "/", None) == (200, adapter_module.NOT_JSON)
        assert adapter_module.http_json("GET", base + "/healthz", None) == (200, {"status": "pass"})
        assert adapter_module.http_json("GET", base + "/down", None) == (503, None)
    finally:
        server.shutdown()
        server.server_close()


def test_an_admin_answer_that_isnt_json_is_no_answer(wiki):
    """A page from a proxy or an error handler at a control's URLs never reads as a control applied, lifted or in
    place: only a health poll accepts an answer that isn't JSON."""
    adapter, *_ = wiki
    adapter.call = lambda **_: (200, adapter_module.NOT_JSON)
    assert adapter._app(method="GET", url="http://app/state", token=None, body=None) == (0, None)
    adapter.poll_health()
    assert all(adapter.health_status.values())
