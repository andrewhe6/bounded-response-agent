"""The vetted subset of ATT&CK and D3FEND (section T, T1): pinned, strict, and knowledge only."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from product import techniques
from product.techniques import KnowledgeError, load

REPO = Path(__file__).resolve().parents[2]
FOLDER = REPO / "reference" / "attack"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def copy(tmp_path: Path) -> Path:
    target = tmp_path / "attack"
    shutil.copytree(FOLDER, target)
    return target


def repin(folder: Path) -> str:
    """Record every file's hash in SOURCE.json again, as a refresh does; returns SOURCE.json's new digest."""
    source = json.loads((folder / "SOURCE.json").read_text(encoding="utf-8"))
    source["files"] = {name: sha(folder / name) for name in techniques.FILES}
    (folder / "SOURCE.json").write_text(json.dumps(source, indent=1) + "\n", encoding="utf-8", newline="\n")
    return sha(folder / "SOURCE.json")


def test_the_pinned_digest_and_every_files_hash_are_recomputed():
    assert sha(FOLDER / "SOURCE.json") == techniques.SOURCE_SHA256
    recorded = json.loads((FOLDER / "SOURCE.json").read_text(encoding="utf-8"))
    assert sorted(recorded["files"]) == sorted(techniques.FILES)
    for name, digest in recorded["files"].items():
        assert sha(FOLDER / name) == digest, name
    assert recorded["attack"]["release"] == "20.1" and recorded["d3fend"]["release"] == "1.6.0"
    for part in (recorded["attack"], recorded["d3fend"]["ontology"], recorded["d3fend"]["mappings"]):
        assert part["url"].startswith("https://") and len(part["sha256"]) == 64


def test_the_shipped_subset_loads_with_its_attribution():
    vetted = techniques.knowledge()
    assert vetted is not None and techniques.problem() is None
    assert vetted.attack_release == "20.1" and vetted.d3fend_release == "1.6.0"
    assert vetted.name("T1110.001") == "Password Guessing" and vetted.name("D3-OTF") == "Outbound Traffic Filtering"
    notice = " ".join((FOLDER / "NOTICE.md").read_text(encoding="utf-8").split())
    assert "reproduced and distributed with the permission of The MITRE Corporation" in notice
    assert "MIT License" in notice and "never proof of intent and never authority" in notice


def test_the_check_tool_says_the_copy_is_intact():
    done = subprocess.run([sys.executable, str(REPO / "dev" / "attack_knowledge.py"), "--check"],
                          capture_output=True, text=True, timeout=60, cwd=REPO)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "is intact: ATT&CK 20.1" in done.stdout


@pytest.mark.parametrize("damage", ["byte", "unpinned", "notice", "shape", "kind", "addition", "parent"])
def test_any_damage_makes_the_whole_subset_unavailable(tmp_path, damage):
    folder = copy(tmp_path)
    pinned = techniques.SOURCE_SHA256
    if damage == "byte":
        (folder / "attack.json").write_bytes((folder / "attack.json").read_bytes().replace(b"Password", b"Passw0rd", 1))
    elif damage == "unpinned":
        pinned = "0" * 64
    elif damage == "notice":
        (folder / "NOTICE.md").unlink()
    else:
        name = {"shape": "attack.json", "parent": "attack.json"}.get(damage, "selection.json")
        data = json.loads((folder / name).read_text(encoding="utf-8"))
        if damage == "shape":
            data["techniques"]["T1110.001"]["url"] = "http://example.test/"
        elif damage == "parent":
            del data["techniques"]["T1110"]
            data["techniques"]["T1110.001"]["parent"] = "T1110"
        elif damage == "kind":
            data["kinds"]["rate_limit"]["d3fend"] = ["D3-NOPE"]
        else:
            data["additions"].append({"attack": "T9999", "d3fend": "D3-OTF", "why": "invented"})
        (folder / name).write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")
        pinned = repin(folder)
    with pytest.raises(KnowledgeError):
        load(folder, pinned)


def test_a_copy_repinned_after_a_reviewed_change_loads(tmp_path):
    folder = copy(tmp_path)
    data = json.loads((folder / "selection.json").read_text(encoding="utf-8"))
    data["additions"].append({"attack": "T1036", "d3fend": "D3-OTF", "why": "A reviewed note."})
    (folder / "selection.json").write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")
    loaded = load(folder, repin(folder))
    assert loaded.counters["T1036"]["D3-OTF"] == {"source": "reviewed", "via": "A reviewed note."}


def test_countermeasures_say_where_each_comes_from():
    vetted = techniques.knowledge()
    guessing = {item["id"]: item for item in vetted.countermeasures("T1110.001")}
    assert guessing["D3-CH"]["source"] == "d3fend" and guessing["D3-CH"]["via"].startswith("D3FEND relates them")
    assert guessing["D3-MFA"]["source"] == "reviewed"  # a reviewed addition says why, where D3FEND relates them too
    assert guessing["D3-AL"]["source"] == "reviewed" and "Locking" in guessing["D3-AL"]["via"]
    # A parent counts what counters its listed sub-techniques.
    assert "D3-MFA" in {item["id"] for item in vetted.countermeasures("T1110")}
    tactics = [item["tactic"] for item in vetted.countermeasures("T1110.003")]
    assert tactics == sorted(tactics, key=techniques.TACTICS.index)
    entry = vetted.technique("T1110.001")
    assert entry["parent"] == "T1110" and entry["tactics"] == ["credential-access"]
    assert entry["url"] == "https://attack.mitre.org/techniques/T1110/001" and "(Citation" not in entry["description"]
    assert vetted.technique("T0000") is None


def test_coverage_is_knowledge_and_a_partial_kind_only_counters_in_part():
    vetted = techniques.knowledge()
    limit = vetted.kind("rate_limit")
    assert limit["d3fend"] == ["D3-ITF"] and limit["partial"]
    seen = ["T1110.001", "T1078", "T9999"]
    assert vetted.coverage(limit["d3fend"], seen, limit["partial"]) == {
        "counters": [], "in_part": ["T1110.001"], "leaves_open": ["T1078"]}
    lock = vetted.kind("disable_account")
    assert vetted.coverage(lock["d3fend"], seen) == {"counters": ["T1110.001", "T1078"], "in_part": [],
                                                     "leaves_open": []}
    assert vetted.kind("failover") == {"d3fend": [], "partial": None} and vetted.kind("unknown") is None
    for kind in ("block_client", "end_sessions", "reset_credential", "quarantine_file"):
        assert vetted.kind(kind)["d3fend"], kind


def test_tags_are_vetted_ids_or_an_explicit_none():
    assert techniques.tags([], where="R1") == ()
    assert techniques.tags(["T1110.001"], where="S1") == ("T1110.001",)
    for bad in (["T1110.1"], ["T1110.001", "T1110.001"], "T1110", [1], ["T9999"], ["T1"] * 7):
        with pytest.raises(ValueError):
            techniques.tags(bad, where="R1")
    assert techniques.countermeasure_tags(["D3-OTF"], where="a") == ("D3-OTF",)
    for bad in (["D3-NOPE"], ["otf"], None):
        with pytest.raises(ValueError):
            techniques.countermeasure_tags(bad, where="a")
