"""Onboarding a system (O13): the adapter template's starter manifest, `bounded-agent draft`'s drafts, and Bounded
Response's own container.

The template's adapter (an example wiki) runs in process behind the contract connector with the
template's starter manifest, pinned in a test lock: Bounded Response reads it and flags from its manifest
alone. `bounded-agent draft` drafts a valid, unpinned manifest from a running system's own answers. Bounded
Response's image and Compose override keep to loopback, read-only, no capability and no socket.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from contract_fixture import connected
from integrations.contract.connector import ContractConnector
from integrations.contract.manifest import load, validate
from integrations.contract.settings import ContractSettings
from bounded_agent import draft as drafting
from product import option_kinds
from product.reference_store import validate_envelope
from adapter_app import adapter_module, ADMIN, App, CONTROL, READ, write
from draft_client import signin_client

REPO = Path(__file__).resolve().parents[2]
TEMPLATE = REPO / "templates" / "adapter"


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


def test_the_draft_is_a_valid_manifest_that_observes_only(tmp_path):
    env = connected(tmp_path)
    manifest, reference = drafting.draft(env.connector.client)
    validate(manifest)
    validate_envelope(reference)
    assert manifest["system"] == "notes" and manifest["title"].endswith("(draft)")
    assert {action["name"] for action in manifest["actions"]} == {
        "restrict_export_flow", "revoke_key", "block_export_destination", "set_read_only", "restart_exporter"}
    assert not any(action["autonomy"] for action in manifest["actions"]) and "comparison" not in manifest
    drafted = reference["response_policies"][0]  # OPT-5: the core's options are allowed and never need approval
    assert drafted["approval_required_for"] == [name for name in drafted["allowed_actions"][1:]
                                                 if name not in option_kinds.CORE]
    assert drafted["observe_limits"] == option_kinds.default_limits()
    out = tmp_path / "drafts"
    folder = out / "notes"
    folder.mkdir(parents=True)
    for name, value in (("manifest.json", manifest), ("reference.json", reference)):
        (folder / name).write_text(json.dumps(value), encoding="utf-8")
    assert load("notes", out).pinned is False  # a draft is never pinned


def test_a_manifest_from_before_the_rename_still_loads(tmp_path):
    """Q8 (D37): a manifest drafted before revision 9 names the instances Monitor and Decision; it is read
    under the new names, and anything else is still refused."""
    env = connected(tmp_path)
    manifest, _ = drafting.draft(env.connector.client)
    instructions = manifest["instructions"]
    older = {**manifest, "instructions": {"monitor": instructions["investigation"],
                                          "decision": instructions["response"]}}
    validate(older)
    assert older["instructions"] == instructions
    for keys in ({"monitor": "x"}, {"investigation": "x", "decision": "y"}, {**instructions, "monitor": "x"}):
        with pytest.raises(ValueError, match="instructions"):
            validate({**manifest, "instructions": keys})


def test_the_draft_proposes_starter_detection_and_wording_from_what_the_system_reports(tmp_path):
    """Q7: a reviewer checks and confirms a starting point instead of writing rules from nothing."""
    from integrations.contract.detection import Detection

    env = connected(tmp_path)
    manifest, _ = drafting.draft(env.connector.client)
    validate(manifest)
    # One rule per event type's refused events, and one for a service that reports itself unavailable.
    assert [(rule["id"], rule["match"]) for rule in manifest["rules"]] == [
        ("N1", {"event_type": "export_upload", "outcome": "denied"}),
        ("N2", {"event_type": "key_use", "outcome": "denied"}),
        ("N3", {"event_type": "note_read", "outcome": "denied"}),
        ("N4", {"event_type": "health_condition", "detail.available": False})]
    assert manifest["labels"]["rules"] == {"N1": "Refused export upload", "N2": "Refused key use",
                                           "N3": "Refused note read", "N4": "Service unavailable"}
    detection = Detection(manifest, str)
    event = {"event_type": "key_use", "source_asset": "notes-api", "outcome": "denied", "detail": {}}
    assert detection.classify(event, {})[:2] == ("N2", "alert")
    assert detection.classify({**event, "outcome": "allowed"}, {}) is None  # ordinary work isn't flagged
    down = {"event_type": "health_condition", "source_asset": "web", "outcome": "failed",
            "detail": {"service": "web", "available": False}}
    assert detection.classify(down, {}) == ("N4", "alert", "web reports it is unavailable")
    # The counters the system reports are learned; a control's effect (denied, failed) is ignored.
    assert manifest["counters"]["scope"]["bytes_out"] == {"new": False, "spike_floor": 100_000, "drop_floor": None}
    assert manifest["counters"]["ignore"] == {"outcome": ["denied", "failed"]}
    # Each action is worded by its kind and exact target, not left as a placeholder.
    words = {action["name"]: (action["could_stop"], action["mission_disruption"]) for action in manifest["actions"]}
    assert words["revoke_key"] == ("every use of the credential key-ops", "whoever uses key-ops needs a new one")
    assert not any("Review:" in text for pair in words.values() for text in pair)
    drafting.write(tmp_path / "out", manifest, {"x": 1})
    todo = (tmp_path / "out" / "TODO.md").read_text(encoding="utf-8")
    assert "(export_upload, key_use, note_read)" in todo and "learn bytes_out" in todo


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
    with pytest.raises(SystemExit, match="only for Bounded Response's container"):
        server.main(["--listen-all"])


# ----- Q17: a complete draft for targeted controls (D38, D44) -----

def test_the_sign_in_app_drafts_whole_with_no_manifest_written_by_hand(tmp_path, monkeypatch):
    """Q17d: drafted with the shipped manifest hidden, the sign-in app's two targeted actions match the
    reviewed manifest; its policy protects loopback, the health checkers and admin; and the gate asks a
    person for a rate limit until the review's offer is taken (Q19)."""
    from datetime import datetime, timezone

    from bounded_agent import attach
    from integrations.contract import manifest as manifests
    from integrations.contract.catalog import Catalog
    from integrations.contract.manifest import Manifest
    from product import gate

    shipped = json.loads((REPO / "manifests" / "signin" / "manifest.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(manifests, "MANIFESTS", tmp_path / "no-manifests")  # this build ships none for it
    assert attach.committed_manifest("signin") is None
    manifest, reference = drafting.draft(signin_client(tmp_path))
    validate(manifest)
    validate_envelope(reference)
    fields = ("target", "target_type", "target_format", "target_from", "max_duration_seconds", "default_duration_seconds")
    drafted = {action["name"]: action for action in manifest["actions"]}
    for action in shipped["actions"]:
        mine = drafted[action["name"]]
        assert {key: mine.get(key) for key in fields} == {key: action.get(key) for key in fields}, action["name"]
        assert {name: (bounds["minimum"], bounds["maximum"]) for name, bounds in mine["parameters"].items()} == {
            name: (bounds["minimum"], bounds["maximum"]) for name, bounds in action["parameters"].items()}
        assert all(bounds["default"] == bounds["minimum"] for bounds in mine["parameters"].values())
        assert mine["reversal"] == action["reversal"] and mine["autonomy"] is False
    assert drafted["rate_limit_logins"]["could_stop"] == "what the client it names does beyond the limit, for a while"
    # A label is a phrase inside other sentences: the system's period goes (read oddly in the log, live).
    assert all(label and not label.endswith(".") for action in manifest["actions"]
               for label in (action["label"], action["reversal_label"]) if action["reversal"] or label is action["label"])
    assert drafted["purge_sessions"]["reversal_label"] is None  # 1.3.0's change with no undo (D74) has no reversal
    policy = reference["response_policies"][0]
    assert "autonomy" not in policy and policy["approval_required_for"] == [
        name for name in policy["allowed_actions"][1:] if name not in option_kinds.CORE]
    assert policy["limits"] == {"protected": {"client": ["127.0.0.1", "::1"], "account": ["admin"]}}

    catalog = Catalog(Manifest(manifest, tmp_path, "draft", "draft", pinned=False))
    now = datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc)

    def judged(operation, target, parameters, duration=None):
        return gate.judge({"operation": operation, "target": target, "parameters": parameters,
                           "duration_seconds": duration}, catalog=catalog, policy=policy, now=now)
    limit = judged("rate_limit_logins", "198.51.100.7", {"per_minute": 1}, 300)
    assert limit["outcome"] == "approval" and "always needs your approval" in limit["reason"]
    for target in ("127.0.0.1", "::1"):
        assert judged("rate_limit_logins", target, {"per_minute": 1}, 300)["outcome"] == "denied"
    assert judged("disable_account", "admin", {})["outcome"] == "denied"
    assert judged("disable_account", "dana", {})["outcome"] == "approval"


def test_a_target_the_standard_events_dont_name_is_asked_or_stops_with_its_key(tmp_path):
    """Q17b: with no `login` events to take a target from, the draft asks where it comes from
    (answers-file key `target_from.<action>`), and a script without that answer stops naming it."""
    from bounded_agent.ask import Asker, NeedsAnswer

    client = signin_client(tmp_path)

    class NoLogins:
        def read(self, route):
            answer = client.read(route)
            if route == "/capabilities":
                answer = {**answer, "event_types": ["control_changed"]}
            return answer
    with pytest.raises(drafting.NeedsTargetFrom, match='target_from.rate_limit_logins'):
        drafting.draft(NoLogins())
    # The app's six actions (1.1.0, and 1.3.0's purge): each takes its target from a client or an account.
    asker = Asker({f"target_from.{name}": "detail.client" if name in ("rate_limit_logins", "block_client")
                   else "detail.account"
                   for name in ("rate_limit_logins", "disable_account", "block_client", "end_sessions",
                                "reset_credential", "purge_sessions")}, interactive=False)
    ask = lambda item: asker.text(f"target_from.{item['name']}", "where", check=drafting.target_path)  # noqa: E731
    manifest, _ = drafting.draft(NoLogins(), ask_target=ask)
    assert [action["target_from"] for action in manifest["actions"]] == [
        "detail.client", "detail.account", "detail.client", "detail.account", "detail.account", "detail.account"]
    # FIX-6: a script without the answers is told every key it needs at once, not only the first.
    with pytest.raises(drafting.NeedsTargetFrom, match='"target_from.rate_limit_logins".*"target_from.reset_credential"'):
        drafting.draft(NoLogins(), ask_target=lambda item: Asker({}, interactive=False).text(
            f"target_from.{item['name']}", "where", check=drafting.target_path))
    assert NeedsAnswer  # still what one unanswered question raises
    with pytest.raises(ValueError, match="event path"):
        drafting.draft(NoLogins(), ask_target=lambda item: "not a path!")


def test_an_answer_that_no_recent_event_carries_is_refused():
    """FIX-6: an answer for `target_from.<action>` must be a field recent events carry in the target's format."""
    item = {"name": "isolate_host", "target_type": "host", "carried": {"detail.host": 4, "source_asset": 9}}
    check = drafting.answer_check(item)
    assert check("detail.host") == "detail.host"
    with pytest.raises(ValueError, match="No recent event carries a host in n; recent events carry detail.host"):
        check("n")
    assert "detail.host (4)" in drafting.question(item)
    # With no recent event to tell from, a well-formed path is taken, and the review checks it.
    assert drafting.answer_check({**item, "carried": {}})("detail.machine") == "detail.machine"
    events = [{"event_id": "x-000001", "event_type": "file_access", "outcome": "allowed", "source_asset": "ws-1",
               "detail": {"file": "a.txt", "address": "203.0.113.5", "size": 4}}]
    assert drafting.carried_fields(events, "ip_address") == {"detail.address": 1}
    assert drafting.carried_fields(events, "identifier") == {"detail.address": 1, "detail.file": 1, "source_asset": 1}
