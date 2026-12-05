"""FIX-3: a drafted comparison. The draft proposes one from what the system declares and its recent events, the
review shows it as a part of its own with what it would have proposed, and nothing counts until a person confirms
it; once confirmed, a control with one exact target is proposed. The notes fixture, in process; nothing real runs."""

from __future__ import annotations

import asyncio
import hashlib
import json

from bounded_agent import draft as drafting
from bounded_agent import draft_comparison, review, systems
from bounded_agent.ask import Asker
from contract_fixture import connected
from integrations.contract import local_lock
from integrations.contract.manifest import load, validate
from notes_system import DESTINATION, NotesSystem
from attach_docker import home  # noqa: F401 - a fixture
from review_draft import NOW

MONITORING = "continue_monitoring"


def routine(notes: NotesSystem) -> None:
    for _ in range(3):
        notes.export(1024)
        notes.read("key-staff")
        notes.read("key-ops")


def drafted(tmp_path):
    env = connected(tmp_path)
    routine(env.notes)
    found: dict = {}
    manifest, reference = drafting.draft(env.connector.client, comparison=found)
    return env, manifest, reference, found


def test_the_draft_proposes_a_comparison_from_what_the_system_declares(tmp_path):
    env, manifest, reference, found = drafted(tmp_path)
    validate(manifest)
    assert "comparison" not in manifest and not any("stops" in action for action in manifest["actions"])
    units = found["comparison"]["units"]
    # Units from the fields that hold each control's exact target, then the fields the event types that carry
    # them share: the one all three carry first, then the richest type's.
    assert units["fields"] == ["key", "destination", "asset", "account", "process", "note"]
    assert {source["match"]["event_type"]: source["fields"] for source in units["from"]} == {
        "key_use": {"key": "detail.key", "asset": "source_asset"},
        "note_read": {"key": "detail.key", "asset": "source_asset", "note": "detail.note"},
        "export_upload": {"destination": "detail.destination", "asset": "source_asset",
                          "account": "detail.account", "process": "detail.process"}}
    assert all(source["match"]["outcome"] == "allowed" for source in units["from"])
    # What each control stops, from its exact target; and why the others stop nothing listed.
    assert found["effects"] == {"revoke_key": {"stops": [{"key": "key-ops"}], "target_observed": "units"},
                                "block_export_destination": {"stops": [{"destination": DESTINATION}],
                                                             "target_observed": "units"}}
    assert found["not_drafted"] == {
        "restrict_export_flow": "no recent event carries export-helper",
        "set_read_only": "a degrade acts on notes-api, not on activity",
        "restart_exporter": "a repair acts on exporter, not on activity"}
    # The mission from /health, the functions the capabilities list, the counter that names a unit field.
    assert found["comparison"]["mission"] == {"healthy": True}
    assert set(found["comparison"]["functions"]) == {"note-reading", "export"}
    assert units["anomalies"] == {"series": ["bytes_out"], "labels": {"outcome": "allowed"}, "fields": ["destination"]}
    # The approved units are those the recent events show; what it would have proposed for each.
    export = {"key": None, "destination": DESTINATION, "asset": "exporter", "account": "svc-export",
              "process": "export-job", "note": None}
    assert export in found["approved"] and len(found["approved"]) == 5  # key_use and note_read apart, for each key
    proposed = {item["unit"]: item["proposed"] for item in found["preview"]}
    assert proposed == {
        f"- / {DESTINATION} / exporter / svc-export / export-job / -": "block_export_destination",
        "key-staff / - / notes-api / - / - / -": MONITORING, "key-staff / - / notes-api / - / - / note-0001": MONITORING,
        "key-ops / - / notes-api / - / - / -": "revoke_key", "key-ops / - / notes-api / - / - / note-0001": "revoke_key"}
    lines = draft_comparison.describe(found)
    assert "restrict_export_flow: nothing listed (no recent event carries export-helper)" in lines
    assert "  key-ops / - / notes-api / - / - / - (3 event(s)): revoke_key" in lines
    assert "Approved as ordinary: the 5 unit(s) the 15 recent events show" in lines
    # Written beside the draft, and the reviewer's list says so.
    drafting.write(tmp_path / "out", manifest, reference, comparison=found)
    assert json.loads((tmp_path / "out" / draft_comparison.FILE).read_text(encoding="utf-8")) == found
    assert draft_comparison.FILE in (tmp_path / "out" / "TODO.md").read_text(encoding="utf-8")


def test_the_most_flow_like_events_give_the_units_their_fields_first():
    """Found live on the portal: busier sign-in-like events filled the six fields first and `process` was dropped, so
    an unknown helper's uploads looked like the approved sync. The type whose events show the most parts of the
    controls' targets (a control the draft can't place included) now gives its fields first."""
    def action(name, kind, target, rank):
        return {"name": name, "kind": kind, "target": target, "disruption": rank, "executable": True,
                "could_stop": "x", "mission_disruption": "y"}
    actions = [action("restrict_helper_flow", "restrict_flow", "worker/helper>partner.test", 1),
               action("revoke_report_key", "revoke_credential", "key-r", 2),
               action("block_partner", "block_destination", "partner.test", 3)]
    reads = [{"event_type": "document_access", "outcome": "allowed", "source_asset": "api",
              "detail": {"key": key, "account": key[4:], "folder": "docs", "client": f"ws-{key[4:]}", "operation": "read"}}
             for key in ("key-a", "key-r", "key-c") for _ in range(3)]
    syncs = [{"event_type": "sync_upload", "outcome": "allowed", "source_asset": "worker",
              "detail": {"process": "sync-agent", "account": "svc", "destination": "partner.test", "folder": "shared"}}
             for _ in range(3)]
    found = draft_comparison.drafted(actions, reads + syncs, functions=[], counters=[], policy_id="POL-X")
    units = found["comparison"]["units"]
    assert units["from"][0]["match"]["event_type"] == "sync_upload"
    assert units["fields"] == ["key", "destination", "account", "asset", "folder", "process"]
    assert found["not_drafted"]["restrict_helper_flow"] == "no recent event carries helper"
    # So the helper's upload is a unit of its own, which the destination block stops.
    proposed = {item["unit"]: item["proposed"] for item in found["preview"]}
    assert proposed["- / partner.test / svc / worker / shared / sync-agent"] == "block_partner"


def test_with_no_recent_activity_nothing_is_drafted_and_a_stale_draft_goes(tmp_path):
    env = connected(tmp_path)
    found: dict = {}
    manifest, reference = drafting.draft(env.connector.client, comparison=found)
    assert found["comparison"] is None and found["preview"] == []
    folder = tmp_path / "out"
    folder.mkdir()
    (folder / draft_comparison.FILE).write_text("{}", encoding="utf-8")
    drafting.write(folder, manifest, reference, comparison=found)
    assert not (folder / draft_comparison.FILE).exists()
    assert "no recent event" in (folder / "TODO.md").read_text(encoding="utf-8")


def test_once_confirmed_a_control_with_one_exact_target_is_proposed(tmp_path):
    env, manifest, reference, found = drafted(tmp_path)
    manifest, reference = draft_comparison.apply(manifest, reference, found)
    validate(manifest)
    folder = tmp_path / "manifests" / "notes"
    folder.mkdir(parents=True)
    for name, value in (("manifest.json", manifest), ("reference.json", reference)):
        (folder / name).write_text(json.dumps(value), encoding="utf-8")
    digest = lambda name: hashlib.sha256((folder / name).read_bytes()).hexdigest()  # noqa: E731
    (folder.parent / "lock.json").write_text(json.dumps({"lock_version": 1, "systems": {"notes": {
        "manifest": digest("manifest.json"), "reference": digest("reference.json")}}}), encoding="utf-8")
    pinned = connected(tmp_path / "pinned", env.notes, manifests=folder.parent)
    assert pinned.connector.manifest.pinned and pinned.connector.model is not None

    def compared():
        evidence = asyncio.run(pinned.connector.response_capture(5, end=None))
        context = asyncio.run(evidence.call_tool("get_it_environment", {})).structured_content
        context["latest_sequence"] = evidence.data["latest_sequence"]
        checked = pinned.connector.comparison(evidence.data["events"], pinned.connector.reviewed_baseline(), context)
        return {item["action"]: item for item in checked["candidates"]}

    # The routine activity is approved: nothing to stop.
    assert not any(item["would_stop_observed_activity"] for item in compared().values())
    # A helper the recent events never showed uploads to the export destination: its block stops it.
    env.notes.export(2048, process="export-helper")
    candidates = compared()
    stopping = [name for name, item in candidates.items() if item["would_stop_observed_activity"]]
    assert stopping == ["block_export_destination"]
    assert candidates["block_export_destination"]["target"] == DESTINATION
    assert not candidates["revoke_key"]["would_stop_observed_activity"]


def test_the_review_adds_it_only_when_the_person_confirms_it(home, tmp_path):
    _, manifest, reference, found = drafted(tmp_path)
    record = systems.Attached(system="notes", kind="url", read_url="http://127.0.0.1:8790",
                              control_url="http://127.0.0.1:8791", manifest="local")
    systems.save(record)
    drafting.write(record.folder, manifest, reference, comparison=found)
    before = {name: (record.folder / name).read_bytes() for name in ("manifest.json", "reference.json")}

    def reviewed(said, **answers):
        return review.review("notes", Asker({"reviewer": "Ana", **answers}, interactive=False), said.append, now=NOW)

    said: list[str] = []
    assert reviewed(said, act=False, comparison=True) == 1  # confirmed, but the review isn't: nothing written
    text = "\n".join(said)
    assert "Comparison, as drafted (nothing counts until you confirm it):" in text
    assert "Comparison: units by key, destination, asset, account, process, note;" in text  # the summary shows it as confirmed
    assert {name: (record.folder / name).read_bytes() for name in before} == before
    said = []
    assert reviewed(said, act=True) == 0  # no answer: the drafted comparison stays out
    assert "Left out:" in "\n".join(said) and "comparison" not in load("notes", local=True).data
    assert (record.folder / draft_comparison.FILE).is_file()


def test_a_confirmed_drafted_comparison_is_pinned_with_the_manifest(home, tmp_path):
    _, manifest, reference, found = drafted(tmp_path)
    record = systems.Attached(system="notes", kind="url", read_url="http://127.0.0.1:8790",
                              control_url="http://127.0.0.1:8791", manifest="local")
    systems.save(record)
    drafting.write(record.folder, manifest, reference, comparison=found)
    said: list[str] = []
    assert review.review("notes", Asker({"reviewer": "Ana", "act": True, "comparison": True}, interactive=False),
                         said.append, now=NOW) == 0
    pinned = load("notes", local=True)
    assert pinned.pinned and pinned.data["comparison"] == found["comparison"]
    assert {action["name"]: action.get("stops") for action in pinned.data["actions"]}["revoke_key"] == [{"key": "key-ops"}]
    stored = json.loads(pinned.reference_path.read_text(encoding="utf-8"))
    assert stored["baselines"][0][draft_comparison.TABLE] == found["approved"]
    assert not (record.folder / draft_comparison.FILE).exists()
    assert local_lock.entries(home / "conf")[0]["notes"]["manifest"] == pinned.digest
