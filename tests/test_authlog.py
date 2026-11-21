"""A Linux authentication log as the second event source (Q15), observed only, under the same rule.

attach's `auth` log format turns a synthetic SSH host's sshd lines into the contract's standard
`login` events in the generated adapter, which declares no action. Its draft holds the standard rule
for repeated failed sign-ins; pinned, the agent flags a burst of failures exactly as it does on the
demo sign-in app, analyzes it, and can only keep monitoring: nothing is ever sent to the host.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from starlette.testclient import TestClient

from bounded_agent import adapter
from bounded_agent import draft as drafting
from bounded_agent.ask import Asker
from fakes import FakeModel, final, final_report, proposal, settings
from integrations.contract import tools as contract_tools
from integrations.contract.client import ContractClient
from integrations.contract.connector import ContractConnector
from integrations.contract.settings import ContractSettings
from product import investigation
from product.detection.rules import STANDARD_RULES
from product.investigation import InvestigationRunner
from product.response import ResponseRunner
from product.runtime_store import RuntimeJournal
from test_attach import home  # noqa: F401 - the fixture
from test_attach_adapter import answers, location
from test_dashboard_watch import tick
from webapp import create_app, deps

LINES = [b"Nov 20 12:00:01 bastion sshd[1201]: Failed password for invalid user admin from 198.51.100.7 port 41200 ssh2",
         *(f"Nov 20 12:00:0{n} bastion sshd[12{n:02d}]: Failed password for dana from 198.51.100.7 port 4120{n} ssh2"
           .encode() for n in range(2, 7)),
         b"Nov 20 12:00:09 bastion sshd[1209]: Invalid user oracle from 198.51.100.9 port 40000",
         b"Nov 20 12:00:10 bastion sshd[1210]: Accepted publickey for alice from 198.51.100.21 port 50022 ssh2",
         b"Nov 20 12:00:11 bastion CRON[99]: pam_unix(cron:session): session opened for user root"]


def stand_in(path) -> str:
    return f"stand-in-{Path(path).name}-0123456789"


def bastion(home, tmp_path):
    """The adapter attach generates for the SSH host: its output read with the `auth` format, no action."""
    found, _ = location(home, services={"bastion": []})
    given = answers(home, actions=[], log_services="bastion", log_format_bastion="auth")
    del given["logs"], given["app_admin_token_file"]
    config = adapter.plan(found, Asker(given, interactive=False), lambda text: None, "authlog")
    module = adapter.template_module()
    app = module.Adapter({**config, "state_dir": str(tmp_path / "state")}, call=lambda **_: (200, None),
                         secret=stand_in)
    app.poll_health()  # the running adapter polls the host's health check; here, once
    return config, app


def test_sshd_lines_become_standard_login_events_and_the_host_offers_nothing(home, tmp_path):
    config, app = bastion(home, tmp_path)
    log = config["logs"][0]
    assert log["gelf"] == "bastion" and config["actions"] == []
    assert sum(app._line(log, raw) for raw in LINES) == 8  # the cron line is no sign-in
    events = [(event["outcome"], event["detail"]) for event in app.contract._events if event["event_type"] == "login"]
    assert events[0] == ("denied", {"user": "admin", "address": "198.51.100.7", "method": "password"})
    assert events[6] == ("denied", {"user": "oracle", "address": "198.51.100.9"})
    assert events[7] == ("allowed", {"user": "alice", "address": "198.51.100.21", "method": "publickey"})
    read = {"Authorization": f"Bearer {stand_in('/run/secrets/agent_read_token')}"}
    assert app.contract.handle("GET", "/capabilities", read)[1]["actions"] == []


@pytest.fixture
def observed(home, tmp_path, monkeypatch):
    config, app = bastion(home, tmp_path)
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "read.token").write_text(stand_in("agent_read_token") + "\n", encoding="utf-8")
    (secrets / "control.token").write_text(stand_in("agent_control_token") + "\n", encoding="utf-8")
    url = "http://127.0.0.1:8790"
    settings_ = ContractSettings(system="authlog", read_url=url, control_url="http://127.0.0.1:8791",
                                 read_token_file=secrets / "read.token", control_token_file=secrets / "control.token")
    sent = []

    def transport(method, target, headers, body):
        if method == "POST":
            sent.append(target)
        parts = urlsplit(target)
        return app.contract.handle(method, parts.path + (f"?{parts.query}" if parts.query else ""), headers, body)
    # The draft from the host's own answers, reviewed and pinned as it is.
    manifest, reference = drafting.draft(ContractClient(settings_, transport))
    folder = tmp_path / "manifests"
    (folder / "authlog").mkdir(parents=True)
    raw = {name: (json.dumps(value, indent=2) + "\n").encode()
           for name, value in (("manifest.json", manifest), ("reference.json", reference))}
    for name, data in raw.items():
        (folder / "authlog" / name).write_bytes(data)
    (folder / "lock.json").write_text(json.dumps({"lock_version": 1, "systems": {"authlog": {
        name.split(".")[0]: hashlib.sha256(data).hexdigest() for name, data in raw.items()}}}), encoding="utf-8")
    connector = ContractConnector(settings_, transport=transport, manifests=folder)
    calls = []

    async def fake_investigation(client, run_id, minutes, progress):
        calls.append("investigation")
        report = final_report(event_ids=[client.evidence.data["events"][-1]["event_id"]],
                              reference_ids=[connector.baseline_id], risk_level="needs_review", response_review=True)
        return await InvestigationRunner(FakeModel(report), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(run_id=run_id, minutes=minutes)

    async def fake_response(client, report, digest, progress):
        calls.append("response")
        chosen = proposal(action="continue_monitoring", target="",
                          event_ids=[event["event_id"] for event in client.evidence.data["events"][-6:]],
                          reference_ids=[connector.baseline_id, connector.policy_id])
        chosen["alternatives"] = []
        return await ResponseRunner(FakeModel(final(chosen)), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(report=report, evidence_digest=digest)

    journal = RuntimeJournal(tmp_path / "journal")
    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation)
    monkeypatch.setattr(deps, "run_live_response", fake_response)
    monkeypatch.setattr(deps, "load_settings", settings)
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)
    server = create_app(watch_loop=False, connector=connector)
    server.state.watch.reader = connector.reader()
    contract_tools.captures._captures.clear()
    with TestClient(server, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = server.state.dashboard_token
        yield SimpleNamespace(browser=browser, app=server, adapter=app, log=config["logs"][0], connector=connector,
                              manifest=manifest, calls=calls, sent=sent)
    contract_tools.captures._captures.clear()


def test_the_same_rule_flags_the_host_and_the_agent_only_watches(observed):
    o = observed
    assert o.manifest["actions"] == [] and o.manifest["rules"][0] == {"standard": "repeated_failed_logins"}
    assert o.connector.manifest.pinned and list(o.connector.catalog.REGISTRY) == ["continue_monitoring"]
    tick(o.browser, o.app)
    for raw in LINES[:6]:
        o.adapter._line(o.log, raw)
    tick(o.browser, o.app)  # flags the burst
    flagged = [line["text"] for line in o.app.state.watch.log if line["kind"] == "alert"]
    rule = STANDARD_RULES["repeated_failed_logins"]["id"]
    assert any(f"{rule}," in text and "198.51.100.7" in text for text in flagged), flagged
    tick(o.browser, o.app)  # it settled: one analysis
    assert o.calls == ["investigation", "response"]
    response = o.browser.get("/api/response").json()
    assert response["proposal"]["action"] == "continue_monitoring"
    assert o.sent == []  # observe-only: nothing was ever sent to the host
