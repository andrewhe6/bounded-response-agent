"""S3: map drafts, and the reviewed map a person pins (product/flowmap.py).

The Mapper agent's naming becomes a draft beside the system's other drafts, with a TODO list and the
differences from the pinned map and the reviewed reference; suspicious flows are left out. A draft
can't be pinned as it is: `validate_map` refuses its draft-only parts, a flow whose ID isn't the
digest of its keys, a function citing a flow the map lacks and any scenario word. The contract
connector counts a map only when its lock pins exactly its bytes beside a pinned manifest.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from portal_fixture import start_portal
from product import flowmap
from mapper_graph import naming, portal_graph

REPO = Path(__file__).resolve().parents[2]


def portal_draft(tmp_path, monkeypatch, **options):
    env, graph = portal_graph(tmp_path, monkeypatch)
    references = env.connector.references()
    dependencies = [references.lookup("mission_dependencies", identifier)["record"]
                    for identifier in references.catalog()["ids"]["mission_dependencies"]]
    named = {**naming(graph), "model": "synthetic-test-model"}
    known = list(env.connector.describe()["labels"]["functions"])
    return env, graph, flowmap.draft(graph, named, system="portal", title="Document portal", known_functions=known,
                                     dependencies=dependencies, **options)


def reviewed(draft_map, day="2026-11-20"):
    return {**{key: value for key, value in draft_map.items() if key not in flowmap.DRAFT_KEYS}, "reviewed_on": day}


def test_a_draft_names_functions_leaves_suspicious_flows_out_and_lists_what_to_review(tmp_path, monkeypatch):
    env, graph, draft = portal_draft(tmp_path, monkeypatch)
    functions = {item["function"]: item for item in draft["functions"]}
    assert set(functions) == {"partner-sync", "document-reading"}
    suspicious = {edge["id"] for edge in graph["edges"] if edge["kind"] == "flow" and edge["suspicious"]}
    assert suspicious and not suspicious & {item["id"] for item in draft["flows"]}
    assert suspicious == {item["id"] for item in draft["left_out"]}
    sync = [item for item in draft["flows"] if "partner-sync" in item["functions"]]
    assert sync and all(item["routine"] for item in sync)
    assert any("staff-uploads" in item for item in draft["todo"]), "a known function the Mapper agent didn't name"
    assert any("wasn't sure" in item for item in draft["todo"])
    assert draft["differences"]["pinned_map"] is None
    assert draft["differences"]["reference"] == {
        "found": ["document-reading", "partner-sync"], "missed": ["scheduled-reports", "staff-uploads"],
        "added": [], "criticality_differs": []}
    assert [item["id"] for item in draft["dependencies"]] == ["DEP-MAP-PARTNER-SYNC", "DEP-MAP-DOCUMENT-READING"]
    flowmap._topology(draft["topology"])
    labels = {node["label"] for node in draft["topology"]["nodes"].values()}
    assert {"sync-worker", "partner.example.test", "portal-api"} <= labels
    assert next(node for node in draft["topology"]["nodes"].values()
                if node["label"] == "partner.example.test")["external"] is True


def test_a_draft_cannot_be_pinned_as_it_is_and_a_reviewed_one_can(tmp_path, monkeypatch):
    _, _, draft = portal_draft(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="This is a draft"):
        flowmap.validate_map(draft)
    with pytest.raises(ValueError, match="reviewed_on"):
        flowmap.validate_map({**reviewed(draft), "reviewed_on": None})
    good = reviewed(draft)
    assert flowmap.validate_map(json.loads(json.dumps(good)))["system"] == "portal"
    forged = json.loads(json.dumps(good))
    forged["flows"][0]["fields"]["process"] = "something-else"
    with pytest.raises(ValueError, match="digest of its keys"):
        flowmap.validate_map(forged)
    missing = json.loads(json.dumps(good))
    missing["functions"][0]["flows"].append("E-0000000000")
    with pytest.raises(ValueError, match="doesn't have"):
        flowmap.validate_map(missing)
    named = json.loads(json.dumps(good))
    named["functions"][0]["description"] = "Seen during the attack."
    with pytest.raises(ValueError, match="scenario"):
        flowmap.validate_map(named)


def test_the_differences_from_a_pinned_map(tmp_path, monkeypatch):
    _, graph, first = portal_draft(tmp_path, monkeypatch)
    pinned = reviewed(first)
    pinned["functions"][0]["criticality"] = "mission"
    pinned["functions"].append({"function": "staff-uploads", "label": "Staff uploads", "criticality": "business",
                                "flows": [], "services": [], "description": "Staff upload documents."})
    _, _, second = portal_draft(tmp_path / "again", monkeypatch, pinned=pinned)
    changes = second["differences"]["pinned_map"]
    assert changes["functions_removed"] == ["staff-uploads"] and changes["functions_changed"] == ["partner-sync"]
    assert changes["functions_added"] == []


def test_a_draft_is_written_beside_the_other_drafts_with_its_todo_list(tmp_path, monkeypatch):
    _, _, draft = portal_draft(tmp_path, monkeypatch)
    path = flowmap.write_draft(tmp_path / "drafts" / "portal", draft)
    assert json.loads(path.read_text(encoding="utf-8"))["draft"] is True
    todo = (path.parent / "MAP-TODO.md").read_text(encoding="utf-8")
    assert todo.startswith("# The portal map: a draft") and todo.count("- [ ] ") == len(draft["todo"])


def pinned_folder(tmp_path, draft_map, *, pin=True, edit=None):
    folder = tmp_path / "manifests"
    shutil.copytree(REPO / "manifests", folder)
    text = json.dumps(reviewed(draft_map), indent=2) + "\n"
    (folder / "portal" / "map.json").write_text(text, encoding="utf-8", newline="\n")
    if pin:
        lock = json.loads((folder / "lock.json").read_text(encoding="utf-8"))
        lock["systems"]["portal"]["map"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        (folder / "lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    if edit is not None:
        (folder / "portal" / "map.json").write_text(edit(text), encoding="utf-8", newline="\n")
    return folder


def test_the_contract_connector_counts_a_map_only_when_its_lock_pins_it(tmp_path, monkeypatch):
    env, _, draft = portal_draft(tmp_path / "a", monkeypatch)
    committed = env.connector.pinned_map()  # the portal's reviewed map, pinned in manifests/lock.json
    assert committed["status"] == "pinned" and committed["map"]["reviewed_on"]
    bare = tmp_path / "bare"
    shutil.copytree(REPO / "manifests", bare)
    (bare / "portal" / "map.json").unlink()
    assert start_portal(tmp_path / "f", monkeypatch, manifests=bare).connector.pinned_map()["status"] == "none"
    pinned = start_portal(tmp_path / "b", monkeypatch, manifests=pinned_folder(tmp_path / "b", draft)).connector
    assert pinned.manifest.pinned, "a lock entry with a map still pins the manifest"
    found = pinned.pinned_map()
    assert found["status"] == "pinned" and found["map"]["system"] == "portal" and len(found["digest"]) == 64
    unpinned = start_portal(tmp_path / "c", monkeypatch,
                            manifests=pinned_folder(tmp_path / "c", draft, pin=False)).connector
    assert unpinned.pinned_map()["status"] == "unpinned" and unpinned.pinned_map()["map"] is None
    edited = start_portal(tmp_path / "d", monkeypatch, manifests=pinned_folder(
        tmp_path / "d", draft, edit=lambda text: text.replace("2026-11-20", "2026-11-21"))).connector
    assert edited.pinned_map()["status"] == "unpinned"
    broken = start_portal(tmp_path / "e", monkeypatch, manifests=pinned_folder(
        tmp_path / "e", draft, edit=lambda text: text.replace('"map_version": 1', '"map_version": 2'))).connector
    assert broken.pinned_map()["status"] == "invalid"
