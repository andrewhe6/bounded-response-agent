"""Q4: a person reviews an attached system's manifest part by part and pins it in the local lock
(decision D27); and the two threats section Q adds: T24, a local lock edited outside the review or a
pin without one, and T25, an attach that reaches beyond its location. Synthetic manifests (the notes
fixture and the portal's) in a temporary private folder; nothing real is read or started."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


from bounded_agent import attach, firstrun, review, systems
from bounded_agent.ask import Asker
from contract_fixture import transport_for
from integrations.contract import local_lock
from integrations.contract.connector import ContractConnector
from integrations.contract.manifest import load, load_map
from integrations.contract.settings import ContractSettings
from notes_system import NotesSystem
from product import paths
from attach_docker import FakeDocker, port
from attach_docker import home, notes_listener  # noqa: F401 - a fixture
from review_draft import drafted_signin, NOW

REPO = Path(__file__).resolve().parents[2]
NOTES = REPO / "tests" / "fixtures" / "manifests" / "notes"
CONFIRM = {f"confirm_{part}": True for part in local_lock.PARTS}


def attached(home, system="notes", source=NOTES) -> systems.Attached:
    record = systems.Attached(system=system, kind="url", read_url="http://127.0.0.1:8790",
                              control_url="http://127.0.0.1:8791", manifest="local")
    systems.save(record)
    for path in source.iterdir():
        shutil.copy2(path, record.folder / path.name)
    return record


def pinned(record, said=None, **answers):
    """One confirmation, from a script's answers (Q19a)."""
    return review.review(record.system, Asker({"act": True, "reviewer": "Ana", **answers}, interactive=False),
                         (said if said is not None else []).append, now=NOW)


def walked(record, said=None, **answers):
    """`--parts`: each part confirmed in turn, as before Q19."""
    return review.review(record.system, Asker({**CONFIRM, "reviewer": "Ana", **answers}, interactive=False),
                         (said if said is not None else []).append, now=NOW, parts=True)


def connector_for(system="notes"):
    import os
    os.environ[paths.SYSTEM_ENV] = system
    try:
        settings = ContractSettings(system, "http://127.0.0.1:8790", "http://127.0.0.1:8791", None, None,
                                    manifest="local")
        return ContractConnector(settings, transport=transport_for(NotesSystem()))
    finally:
        del os.environ[paths.SYSTEM_ENV]


def test_nothing_is_pinned_until_every_part_is_confirmed(home):
    record = attached(home)
    before = {name: (record.folder / name).read_bytes() for name in ("manifest.json", "reference.json")}
    said = []
    assert pinned(record, said, act=False) == 1  # Q19a: one screen, one question, answered no
    text = "\n".join(said)
    for part in ("Wording: Notes service", "Detection:", "Comparison:", "Reference:", "Policy:", "--details"):
        assert part in text, part  # EASE-4: one line a part
    assert "never proof of intent" not in text and "Title: Notes service" not in text
    assert "Nothing pinned and nothing changed" in said[-1]
    said = []
    assert review.review(record.system, Asker({"act": False}, interactive=False), said.append, details=True) == 1
    text = "\n".join(said)
    for part in ("Wording:", "Detection:", "Comparison:", "Reference:", "Policy:", "never proof of intent",
                 "Title: Notes service"):
        assert part in text, part
    assert {name: (record.folder / name).read_bytes() for name in before} == before
    said = []
    assert walked(record, said, confirm_comparison=False) == 1  # --parts walks, and stops where it isn't confirmed
    assert "The comparison isn't confirmed. Nothing pinned" in said[-1]
    assert not (home / "conf" / local_lock.LOCK).exists() and load("notes", local=True).pinned is False
    assert "Policy:" not in "\n".join(said)
    said = []
    assert pinned(record, said) == 0
    entry = json.loads((home / "conf" / local_lock.LOCK).read_text(encoding="utf-8"))["systems"]["notes"]
    assert entry["scripted"] is True  # confirmed from an answers file
    manifest = load("notes", local=True)
    assert entry["manifest"] == manifest.digest and entry["reference"] == manifest.reference_digest
    assert entry["reviewer"] == "Ana" and entry["reviewed_at"] == "2026-11-19T21:30:00+00:00"
    assert entry["parts"] == list(local_lock.PARTS) and len(entry["signature"]) == 64 and "map" not in entry
    assert manifest.pinned and manifest.lock_name == "the local lock (reviewed by Ana on 2026-11-19)"
    assert any("Pinned notes in the local lock, reviewed by Ana" in line for line in said)
    connector = connector_for()
    assert connector.describe()["lock"] == "the local lock (reviewed by Ana on 2026-11-19)"
    policy = connector.references().lookup("response_policies", "POL-NOTES-RESPONSE")["record"]
    assert connector.pinned_policy(connector.references()) is not None
    assert connector.catalog.grantable("revoke_key", "key-ops", policy) is True
    assert "restrict_export_flow" in connector.catalog.AUTONOMY_ELIGIBLE
    # The key is never printed.
    assert (home / "conf" / local_lock.KEY).read_text(encoding="utf-8").strip() not in "\n".join(said)


def test_t24_a_lock_edited_outside_the_review_or_copied_observes_only(home):
    record = attached(home)
    assert pinned(record) == 0
    lock = home / "conf" / local_lock.LOCK
    original = lock.read_text(encoding="utf-8")

    def refused(text: str):
        manifest = load("notes", local=True)
        assert manifest.pinned is False, text
        assert text in manifest.problem, manifest.problem
        connector = connector_for()
        policy = connector.references().lookup("response_policies", "POL-NOTES-RESPONSE")["record"]
        assert connector.catalog.grantable("revoke_key", "key-ops", policy) is False  # every grant refused
        assert connector.catalog.AUTONOMY_ELIGIBLE == frozenset() and connector.describe()["lock"] is None

    # Edited by hand: another reviewer, or a part dropped.
    lock.write_text(original.replace('"Ana"', '"Mallory"'), encoding="utf-8")
    refused("changed outside the review, or copied")
    for signature in ("é" * 64, "\ud800" * 64):  # FINAL-08: a signature in another script is refused, never an error
        data = json.loads(original)
        data["systems"]["notes"]["signature"] = signature
        lock.write_text(json.dumps(data), encoding="utf-8")
        refused("changed outside the review, or copied")
    data = json.loads(original)
    data["systems"]["notes"]["parts"] = ["wording"]
    lock.write_text(json.dumps(data), encoding="utf-8")
    refused("isn't one a review writes")
    # A pin with no review: the committed lock's shape (digests alone), or digests without a signature.
    data = json.loads(original)
    data["systems"]["notes"] = {key: data["systems"]["notes"][key] for key in ("manifest", "reference")}
    lock.write_text(json.dumps(data), encoding="utf-8")
    refused("isn't one a review writes")
    # Copied from another computer: signed under another key.
    lock.write_text(original, encoding="utf-8")
    key = home / "conf" / local_lock.KEY
    key.write_text("0" * 64 + "\n", encoding="utf-8")
    refused("changed outside the review, or copied")
    key.unlink()
    refused("key is missing")
    # Restored, it pins again; an edited manifest then observes until it is reviewed again.
    assert pinned(record) == 0 and load("notes", local=True).pinned
    path = record.folder / "manifest.json"
    path.write_text(path.read_text(encoding="utf-8").replace("Notes service (test system)", "Notes, edited"),
                    encoding="utf-8")
    refused("changed since the local lock (reviewed by Ana on 2026-11-19)")


def test_a_reviewed_map_is_pinned_with_its_manifest(home):
    source = REPO / "manifests" / "portal"
    record = attached(home, "portal", source)
    assert pinned(record) == 0
    manifest = load("portal", local=True)
    assert manifest.pinned and manifest.lock_entry["map"]
    assert load_map(manifest)["status"] == "pinned"
    assert "pinned in the local lock (reviewed by Ana" in load_map(manifest)["detail"]
    path = record.folder / "map.json"
    path.write_text(path.read_text(encoding="utf-8").replace('"reviewed_on"', ' "reviewed_on"', 1), encoding="utf-8")
    assert load_map(load("portal", local=True))["status"] == "unpinned"  # the map changed: it only adds caution
    assert load("portal", local=True).pinned  # the manifest itself is still the reviewed one


def test_files_changed_during_the_review_are_not_pinned(home):
    record = attached(home)
    path = record.folder / "manifest.json"

    def read(question):
        if "Let Bounded Response act" in question:  # changed while the person reads the one screen
            path.write_text(path.read_text(encoding="utf-8").replace("Notes service (test system)", "Changed"),
                            encoding="utf-8")
        return "y"
    said = []
    asker = Asker({"reviewer": "Ana"}, interactive=True, read=read, write=said.append)
    assert review.review("notes", asker, said.append, now=NOW) == 1
    assert "changed during the review" in said[-1] and not (home / "conf" / local_lock.LOCK).exists()


def test_the_review_opens_the_editor_on_request_and_checks_the_draft(home):
    record = attached(home)
    opened, asked = [], []
    replies = iter(["", *["y"] * 6])
    asker = Asker(interactive=True, read=lambda question: asked.append(question) or next(replies),
                  write=lambda text: None)
    assert review.review("notes", asker, lambda text: None, open_files=opened.extend, now=NOW, edit=True) == 0
    assert opened == [record.folder / "manifest.json", record.folder / "reference.json"]
    # EASE-4: the editor only with --edit, and no name asked: the lock records this computer's user.
    assert asked[0].startswith("Press Enter when you have saved") and not any("name" in item for item in asked)
    assert local_lock.entries(home / "conf")[0]["notes"]["reviewer"] == review._user()
    broken = attached(home, "broken")
    (broken.folder / "manifest.json").write_text("{}", encoding="utf-8")
    said = []
    assert pinned(broken, said) == 1 and "No manifest" not in said[-1] and "Fix it" in said[-1]


def test_a_committed_manifest_is_reviewed_in_a_pull_request_not_here(home):
    record = systems.Attached(system="portal", kind="url", read_url="http://127.0.0.1:8775",
                              control_url="http://127.0.0.1:8775", manifest="committed")
    systems.save(record)
    said = []
    assert review.review("portal", Asker(CONFIRM, interactive=False), said.append) == 1
    assert "reviewed in a pull request" in said[0]


def test_detach_removes_the_pin_and_setup_makes_the_key_once(home, monkeypatch):
    from bounded_agent import agents, detach

    record = attached(home)
    assert pinned(record) == 0
    monkeypatch.setattr(agents, "answers_as", lambda port, system, timeout=3.0: False)
    assert detach.detach("notes", Asker({"remove": True}, interactive=False), lambda text: None) == 0
    assert "notes" not in local_lock.raw(home / "conf")
    key = (home / "conf" / local_lock.KEY).read_text(encoding="utf-8")
    said = []
    (home / "conf" / "overrides.toml").write_text('api_key_file = "k.txt"\n', encoding="utf-8")
    (home / "conf" / "k.txt").write_text("synthetic-key-0123456789\n", encoding="utf-8")
    assert firstrun.setup(Asker(interactive=False), say=said.append) == 0
    assert "Kept the local lock's key." in said and (home / "conf" / local_lock.KEY).read_text(encoding="utf-8") == key


def test_t25_attach_reaches_nothing_beyond_its_location(home, notes_listener, monkeypatch):
    """Fixed reads of a local engine only; nothing written outside this computer's two folders; the
    system's own folder unchanged; never a socket, a remote host or a container command."""
    _, live = notes_listener
    project = home / "project"
    docker = FakeDocker(project, {"api": [port(live)]})
    (project / "compose.yaml").write_text("services: {api: {image: api}}\n", encoding="utf-8")
    before = {path: path.read_bytes() for path in project.rglob("*") if path.is_file()}
    status = attach.attach("notes-demo", Asker({"control_url": f"http://127.0.0.1:{live}", "system_data": "synthetic"},
                                               interactive=False),
                           say=lambda text: None, runner=docker,
                           start=lambda record, port=None: __import__("bounded_agent.agents").agents.Status(
                               True, 8001, "running"))
    assert status == 0
    assert {path: path.read_bytes() for path in project.rglob("*") if path.is_file()} == before
    written = [path for path in home.rglob("*") if path.is_file() and project not in path.parents]
    roots = (home / "conf", home / "runtime")
    assert written and all(any(root in path.parents for root in roots) for path in written)
    allowed = (["docker", "context", "inspect"], ["docker", "compose", "ls"], ["docker", "compose", "-p"])
    assert all(any(command[:len(prefix)] == prefix for prefix in allowed) for command in docker.commands)
    assert all(command[-3:] == ["config", "--format", "json"] for command in docker.commands
               if command[:3] == ["docker", "compose", "-p"])
    # A remote engine or a container is refused before any command runs.
    for variable, value in (("DOCKER_HOST", "ssh://admin@example.test"), ("BRA_IN_CONTAINER", "1")):
        monkeypatch.setenv(variable, value)
        said = []
        assert attach.attach("notes-demo", Asker(interactive=False), say=said.append, runner=docker) == 1
        assert "engine" in said[-1] or "container" in said[-1]
        monkeypatch.delenv(variable)


# ----- Q19: let it act in one step (D38) -----

class Agent:
    """A system's background agent, as the review stops and starts it."""

    def __init__(self, running: bool = True) -> None:
        self.calls, self.running = [], running

    def status(self, record):
        from bounded_agent import agents
        return agents.Status(self.running, 8001 if self.running else None, "running" if self.running else "stopped")

    def stop(self, record):
        self.calls.append("stop")
        return self.status(record)

    def start(self, record, port=None):
        self.calls.append(("start", port))
        return self.status(record)


def test_the_drafted_sign_in_apps_offers_let_one_confirmation_limit_a_client_on_its_own(home):
    """Q19b, Q19c: the protected targets kept, the five-minute limit taken, one yes: the files are
    pinned, the tokens made, the project restarted with exactly the printed command, the settings
    name the tokens, and the instance restarts once. The gate then lets a five-minute limit on a test
    client run on its own, and denies one on loopback."""
    from bounded_agent import compose, identities
    from integrations.contract.catalog import Catalog
    from product import gate
    from attach_docker import Visible

    record = drafted_signin(home)
    settings_before = (record.folder / "integrations.toml").read_text(encoding="utf-8")
    docker, visible, agent, said = FakeDocker(home / "project", {"signin": []}, name="signin-demo"), Visible(), Agent(), []
    status = review.review("signin", Asker({"act": True, "reviewer": "Ana"}, interactive=False), said.append, now=NOW,
                           runner=docker, visible=visible, agent=agent)
    text = "\n".join(said)
    assert status == 0, text
    # EASE-4: the policy's line says what may run on its own and what is never acted on.
    assert "Policy: rate_limit_logins may run on its own within the automatic limits; 5 control(s) need your " \
           "approval; never acted on: account admin; client 127.0.0.1, ::1" in text
    assert "rate_limit_logins may run on its own for one client outside the protected ones, for at most 300" in text
    override = record.folder / identities.OVERRIDE
    command = ["docker", "compose", "-p", "signin-demo", "-f", str(home / "project" / "compose.yaml"), "-f",
               str(override), "up", "-d"]
    assert compose.shown(command) in text and visible.runs == [(command, str(home / "project"))]
    assert all((record.folder / "secrets" / name).is_file() for name in identities.TOKENS)
    settings = (record.folder / "integrations.toml").read_text(encoding="utf-8")
    added = ['read_token_file = "secrets/read.token"', 'control_token_file = "secrets/control.token"']
    lines = settings_before.splitlines()
    at = next(index for index, line in enumerate(lines) if line.startswith("control_url")) + 1
    assert settings.splitlines() == lines[:at] + added + lines[at:]  # after control_url, the rest kept
    assert agent.calls == ["stop", ("start", 8001)] and "Restarted the instance for signin" in text
    manifest = load("signin", local=True)
    assert manifest.pinned and next(item for item in manifest.actions if item["name"] == "rate_limit_logins")["autonomy"]
    reference = json.loads(manifest.reference_path.read_text(encoding="utf-8"))
    policy = reference["response_policies"][0]
    assert policy["autonomy"]["eligible_actions"] == ["rate_limit_logins"] and policy["autonomy"]["max_per_window"] == 5
    assert policy["limits"]["actions"]["rate_limit_logins"] == {
        "automatic": {"targets": ["0.0.0.0/0", "::/0"], "max_duration_seconds": 300,
                      "parameters": {"per_minute": {"minimum": 1, "maximum": 10}}},
        "hard": {"max_duration_seconds": 3600, "max_per_target": {"count": 3, "window_seconds": 900}}}
    catalog = Catalog(manifest)
    now = datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc)

    def judged(target, duration=300):
        return gate.judge({"operation": "rate_limit_logins", "target": target, "parameters": {"per_minute": 1},
                           "duration_seconds": duration}, catalog=catalog, policy=policy, now=now)["outcome"]
    assert judged("198.51.100.7") == "automatic" and judged("127.0.0.1") == "denied" and judged("::1") == "denied"
    assert judged("198.51.100.7", 600) == "approval"  # longer than five minutes waits for a person


def test_a_no_writes_nothing_and_the_protected_targets_can_be_edited(home):
    from attach_docker import Visible

    record = drafted_signin(home)
    before = {path.name: path.read_bytes() for path in record.folder.iterdir() if path.is_file()}
    visible, agent, said = Visible(), Agent(), []
    asker = Asker({"act": False, "protected.client": "127.0.0.1, ::1, 198.51.100.99", "autonomy.rate_limit_logins": True},
                  interactive=False)
    assert review.review("signin", asker, said.append, now=NOW, visible=visible, agent=agent) == 1
    assert "client 127.0.0.1, ::1, 198.51.100.99" in "\n".join(said)  # shown, then declined
    assert {path.name: path.read_bytes() for path in record.folder.iterdir() if path.is_file()} == before
    assert not (record.folder / "secrets").exists() and not (home / "conf" / local_lock.LOCK).exists()
    assert visible.runs == [] and agent.calls == []
    said = []
    bad = Asker({"act": True, "protected.client": "not-an-address"}, interactive=False)
    assert review.review("signin", bad, said.append, now=NOW, visible=visible, agent=agent) == 1
    assert "each an IP address: not not-an-address" in said[-1] and not (home / "conf" / local_lock.LOCK).exists()
    # Declining the five-minute limit leaves every control needing approval.
    said = []
    asker = Asker({"act": True, "reviewer": "Ana", "autonomy.rate_limit_logins": False, "restart": False},
                  interactive=False)
    assert review.review("signin", asker, said.append, now=NOW, visible=visible, agent=Agent(running=False)) == 0
    policy = json.loads(load("signin", local=True).reference_path.read_text(encoding="utf-8"))["response_policies"][0]
    assert "autonomy" not in policy and "actions" not in policy["limits"] and visible.runs == []
    assert "Start its instance to let it act: bounded-agent start signin" in said[-1]


def test_the_short_screen_never_hides_an_action_allowed_without_approval(home):
    """EASE-4 (D67): one line a part, but the policy's line still says what runs without a person; `--reviewer`
    names the lock's reviewer, and a bad one stops before anything is shown."""
    record = attached(home)
    manifest = json.loads((record.folder / "manifest.json").read_text(encoding="utf-8"))
    reference = json.loads((record.folder / "reference.json").read_text(encoding="utf-8"))
    policy = review._policy(manifest, reference)
    first = next(item["name"] for item in manifest["actions"] if not item.get("autonomy"))
    policy["approval_required_for"] = [name for name in policy.get("approval_required_for", []) if name != first]
    line = review.summarize(manifest, reference)["policy"]
    assert f"{first} allowed without approval: check this" in line and "never acted on:" in line
    assert review.short_todo("no list here", record.folder) == ["no list here"]
    said = []
    assert review.review("notes", Asker({"act": True}, interactive=False), said.append, now=NOW, reviewer="Ana B") == 0
    assert local_lock.entries(home / "conf")[0]["notes"]["reviewer"] == "Ana B"
    said = []
    assert review.review("notes", Asker({"act": True}, interactive=False), said.append, reviewer=" ") == 1
    assert said == ["--reviewer: A name of up to 80 characters."]


def test_a_policy_draft_is_pinned_only_by_the_review(home):
    """DASH-8: the policy editor's draft, beside the reference, is shown by the review and pinned only with its one
    confirmation; then it is part of the reference, and the draft is gone."""
    record = attached(home)
    reference_path = record.folder / "reference.json"
    reference = json.loads(reference_path.read_text(encoding="utf-8"))
    policy = next(item for item in reference["response_policies"] if item["id"] == "POL-NOTES-RESPONSE")
    drafted = json.loads(json.dumps(policy))
    drafted["autonomy"]["max_per_window"] = 1
    (record.folder / review.DRAFT).write_text(json.dumps(drafted), encoding="utf-8")
    before = reference_path.read_bytes()
    said = []
    assert pinned(record, said, act=False) == 1
    assert "Policy draft (from the policy editor)" in "\n".join(said) and any("max_per_window: 2 -> 1" in line for line in said)
    assert reference_path.read_bytes() == before and (record.folder / review.DRAFT).is_file()
    assert pinned(record) == 0
    kept = json.loads(reference_path.read_text(encoding="utf-8"))
    assert next(item for item in kept["response_policies"] if item["id"] == "POL-NOTES-RESPONSE")["autonomy"]["max_per_window"] == 1
    assert not (record.folder / review.DRAFT).exists()


def test_the_review_says_which_parts_a_recipe_filled(home):
    """USE-4 (D76): a service read by a reviewed recipe is named on the review's screen."""
    record = attached(home)
    record.recipes = {"web": "nginx"}
    systems.save(record)
    said: list[str] = []
    assert pinned(record, said, act=False) == 1
    assert any(line.startswith("Recipe: web is read as the reviewed nginx recipe says") and "no admin call" in line
               for line in said)
