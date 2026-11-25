"""Refresh or check Bounded Response's vetted subset of MITRE ATT&CK and D3FEND (section T, task T1).

Run it from a clone:

    python dev/attack_knowledge.py --check                 # the copy in reference/attack/ is intact (offline)
    python dev/attack_knowledge.py --compare [--from DIR]  # it is exactly what the named releases give
    python dev/attack_knowledge.py --refresh [--from DIR]  # trim attack.json and d3fend.json again

`--compare` and `--refresh` read the releases that `reference/attack/selection.json` names: ATT&CK's
Enterprise STIX bundle, and D3FEND's ontology and full mappings. They download them, or read them from
`--from DIR` (`enterprise-attack-<release>.json`, `d3fend.json`, `d3fend-full-mappings.csv`). A refresh
rewrites `attack.json`, `d3fend.json` and `SOURCE.json` and prints SOURCE.json's new SHA-256, which a
reviewer pins in `product/techniques.py` (SOURCE_SHA256) once the diff is read. Standard library only:
nothing is installed, and nothing outside reference/attack/ is written.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from product import techniques  # noqa: E402

FOLDER = ROOT / "reference" / "attack"
ATTACK_URL = ("https://raw.githubusercontent.com/mitre-attack/attack-stix-data/v{release}/enterprise-attack/"
              "enterprise-attack-{release}.json")
D3FEND_ONTOLOGY_URL = "https://d3fend.mitre.org/ontologies/d3fend/{release}/d3fend.json"
D3FEND_MAPPINGS_URL = "https://d3fend.mitre.org/ontologies/d3fend/{release}/d3fend-full-mappings.csv"
DESCRIPTION_CHARS, DEFINITION_CHARS, VIA_CHARS = 600, 600, 160
CITATION = re.compile(r"\s*\(Citation:[^)]*\)")
LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
TAG = re.compile(r"<[^>]+>")


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "bounded-response-attack-knowledge"})
    with urllib.request.urlopen(request, timeout=300) as answer:  # noqa: S310 (fixed HTTPS URLs)
        return answer.read()


def releases(source: Path | None) -> tuple[dict, dict[str, tuple[str, bytes]]]:
    """The selection, and each release file as (its URL, its bytes): downloaded, or read from `source`."""
    selection = json.loads((FOLDER / "selection.json").read_text(encoding="utf-8"))
    attack, d3fend = selection["attack"]["release"], selection["d3fend"]["release"]
    wanted = {"attack": (ATTACK_URL.format(release=attack), f"enterprise-attack-{attack}.json"),
              "ontology": (D3FEND_ONTOLOGY_URL.format(release=d3fend), "d3fend.json"),
              "mappings": (D3FEND_MAPPINGS_URL.format(release=d3fend), "d3fend-full-mappings.csv")}
    files = {}
    for key, (url, name) in wanted.items():
        files[key] = (url, (source / name).read_bytes() if source is not None else _fetch(url))
    return selection, files


def _short(text: str, limit: int) -> str:
    """The first paragraph, without citations, links or markup, cut at a sentence within `limit`."""
    text = TAG.sub("", LINK.sub(r"\1", CITATION.sub("", text)))
    first = " ".join(text.strip().split("\n\n")[0].split())
    if len(first) <= limit:
        return first
    cut = first[:limit]
    end = cut.rfind(". ")
    return cut[:end + 1] if end > limit // 3 else cut.rstrip() + "…"


def trim_attack(selection: dict, bundle: bytes) -> dict:
    wanted = set(selection["attack"]["techniques"])
    found = {}
    for item in json.loads(bundle.decode("utf-8"))["objects"]:
        if item.get("type") != "attack-pattern" or item.get("revoked") or item.get("x_mitre_deprecated"):
            continue
        reference = next((ref for ref in item.get("external_references", []) if ref.get("source_name") == "mitre-attack"),
                         None)
        if reference is None or reference.get("external_id") not in wanted:
            continue
        technique_id = reference["external_id"]
        tactics = sorted({phase["phase_name"] for phase in item.get("kill_chain_phases", [])
                          if phase.get("kill_chain_name") == "mitre-attack"})
        found[technique_id] = {"name": item["name"], "parent": technique_id[:5] if "." in technique_id else None,
                               "tactics": tactics, "description": _short(item.get("description", ""), DESCRIPTION_CHARS),
                               "url": reference["url"]}
    missing = sorted(wanted - set(found))
    if missing:
        raise SystemExit(f"Not in ATT&CK {selection['attack']['release']} (or revoked, or deprecated): {', '.join(missing)}")
    return {"schema_version": 1, "release": selection["attack"]["release"], "domain": "enterprise-attack",
            "techniques": dict(sorted(found.items()))}


def trim_d3fend(selection: dict, ontology: bytes, mappings: bytes) -> dict:
    graph = json.loads(ontology.decode("utf-8"))["@graph"]
    by_label, nodes = {}, {}
    for node in graph:
        d3 = node.get("d3f:d3fend-id")
        if type(d3) is str and techniques.D3FEND_ID.fullmatch(d3):
            by_label[node.get("rdfs:label")] = d3
            nodes[d3] = node
    attack = set(selection["attack"]["techniques"])
    allowed = set(selection["d3fend"]["tactics"])
    tactic_of: dict[str, str] = {}
    edges: dict[str, dict[str, str]] = {}
    for row in csv.DictReader(io.StringIO(mappings.decode("utf-8"))):
        d3 = by_label.get(row["query_def_tech_label"])
        if d3 is None or row["def_tactic_label"] not in allowed:
            continue
        tactic_of.setdefault(d3, row["def_tactic_label"])
        if row["off_tech_id"] in attack:
            via = (f"{row['def_artifact_rel_label']} {row['def_artifact_label']}; the technique "
                   f"{row['off_artifact_rel_label']} {row['off_artifact_label']}")[:VIA_CHARS]
            current = edges.setdefault(row["off_tech_id"], {}).get(d3)
            if current is None or via < current:
                edges[row["off_tech_id"]][d3] = via
    named = {d3 for item in selection["kinds"].values() for d3 in item["d3fend"]}
    named |= {item["d3fend"] for item in selection["additions"]}
    chosen = {d3 for found in edges.values() for d3 in found} | named
    unknown = sorted(d3 for d3 in chosen if d3 not in nodes or d3 not in tactic_of)
    if unknown:
        raise SystemExit(f"Not a D3FEND {selection['d3fend']['release']} technique with a tactic: {', '.join(unknown)}")
    out = {}
    for d3 in sorted(chosen):
        node = nodes[d3]
        local = node["@id"].split(":", 1)[1]
        out[d3] = {"name": node["rdfs:label"], "tactic": tactic_of[d3],
                   "definition": _short(node.get("d3f:definition") or node["rdfs:label"], DEFINITION_CHARS),
                   "url": f"https://d3fend.mitre.org/technique/d3f:{local}/"}
    return {"schema_version": 1, "release": selection["d3fend"]["release"], "techniques": out,
            "counters": {key: dict(sorted(value.items())) for key, value in sorted(edges.items())}}


def dumps(value: dict) -> bytes:
    return (json.dumps(value, indent=1, ensure_ascii=False) + "\n").encode("utf-8")


def built(source: Path | None) -> tuple[dict[str, bytes], dict]:
    selection, files = releases(source)
    out = {"attack.json": dumps(trim_attack(selection, files["attack"][1])),
           "d3fend.json": dumps(trim_d3fend(selection, files["ontology"][1], files["mappings"][1]))}
    upstream = {key: {"url": url, "sha256": hashlib.sha256(data).hexdigest()} for key, (url, data) in files.items()}
    return out, upstream


def source_record(upstream: dict, out: dict[str, bytes]) -> dict:
    selection = json.loads((FOLDER / "selection.json").read_text(encoding="utf-8"))
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in out.items()}
    for name in ("NOTICE.md", "selection.json"):
        hashes[name] = hashlib.sha256((FOLDER / name).read_bytes()).hexdigest()
    return {"about": "The releases the vetted subset is trimmed from, and every file's SHA-256 (dev/attack_knowledge.py).",
            "attack": {"release": selection["attack"]["release"], "domain": "enterprise-attack",
                       "url": upstream["attack"]["url"], "sha256": upstream["attack"]["sha256"],
                       "terms": "ATT&CK Terms of Use: NOTICE.md"},
            "d3fend": {"release": selection["d3fend"]["release"], "ontology": upstream["ontology"],
                       "mappings": upstream["mappings"], "terms": "MIT License: NOTICE.md"},
            "retrieved": date.today().isoformat(), "files": dict(sorted(hashes.items()))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="check the vendored copy, offline")
    mode.add_argument("--compare", action="store_true", help="compare the copy with what the releases give")
    mode.add_argument("--refresh", action="store_true", help="trim the copy again from the releases")
    parser.add_argument("--from", dest="source", type=Path, help="read the release files from this folder")
    args = parser.parse_args(argv)
    if args.check:
        try:
            loaded = techniques.load(FOLDER)
        except techniques.KnowledgeError as error:
            print(f"reference/attack is not intact: {error}")
            return 1
        print(f"reference/attack is intact: ATT&CK {loaded.attack_release} ({len(loaded.attack)} techniques), "
              f"D3FEND {loaded.d3fend_release} ({len(loaded.d3fend)} techniques).")
        return 0
    out, upstream = built(args.source)
    if args.compare:
        recorded = json.loads((FOLDER / "SOURCE.json").read_text(encoding="utf-8"))
        problems = [f"{name} differs from what the releases give" for name, data in out.items()
                    if (FOLDER / name).read_bytes() != data]
        if recorded["attack"]["sha256"] != upstream["attack"]["sha256"]:
            problems.append("ATT&CK's bundle has another SHA-256 than SOURCE.json records")
        for key in ("ontology", "mappings"):
            if recorded["d3fend"][key]["sha256"] != upstream[key]["sha256"]:
                problems.append(f"D3FEND's {key} file has another SHA-256 than SOURCE.json records")
        print("reference/attack is what the named releases give." if not problems else "\n".join(problems))
        return 1 if problems else 0
    for name, data in out.items():
        (FOLDER / name).write_bytes(data)
    source = dumps(source_record(upstream, out))
    (FOLDER / "SOURCE.json").write_bytes(source)
    print(f"Wrote attack.json, d3fend.json and SOURCE.json. Review the diff, then pin SOURCE_SHA256 = "
          f"\"{hashlib.sha256(source).hexdigest()}\" in product/techniques.py.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
