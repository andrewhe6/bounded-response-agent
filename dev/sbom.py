"""A bill of materials (TRUST-3, D77): a CycloneDX 1.6 JSON document made from the release's dependency lock.

    python dev/sbom.py                               writes build/release/bounded-response-agent-<version>.cdx.json
    python dev/sbom.py --wheel <wheel> --out <file>  with the wheel's digest, to the file named
    python dev/sbom.py --check                       offline: the lock reads into a whole document

Standard library only, and offline: it reads `config/requirements.lock` alone, so it names exactly what the
installers install. Every locked package is a component with its version, its package URL, the hashes the lock
allows (on its PyPI distribution, since each is one of several files), its environment marker and the packages that
need it; Bounded Response itself is the document's subject, with its wheel's SHA-256 when one is named. There is no
timestamp, and the serial number comes from the lock's and the wheel's digests, so the same lock and wheel give the
same bytes. `dev/release_assets.py` writes it beside the release's other files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bounded_agent import lockfile  # noqa: E402
from product import __version__  # noqa: E402

NAME = "bounded-response-agent"
ROOT_NAMES = {f"{NAME} (pyproject.toml)", NAME}
VIA = re.compile(r"^\s+#\s+via(?:\s+(.*))?$")
VIA_MORE = re.compile(r"^\s+#\s{2,}(\S.*)$")


def needed_by(text: str) -> dict[str, list[str]]:
    """Each locked package's `# via` names, as uv writes them under its entry: one on the line, or one per line."""
    found: dict[str, list[str]] = {}
    current: str | None = None
    listing = False
    for line in text.splitlines():
        entry = lockfile.ENTRY.match(line)
        if entry and not line.startswith(" "):
            current, listing = lockfile.normalized(entry[1]), False
            found[current] = []
            continue
        if current is None:
            continue
        via = VIA.match(line)
        if via:
            listing = not via[1]
            if via[1]:
                found[current].append(via[1].strip())
            continue
        more = VIA_MORE.match(line)
        if listing and more:
            found[current].append(more[1].strip())
            continue
        listing = False
    return found


def purl(name: str, version: str) -> str:
    return f"pkg:pypi/{lockfile.normalized(name)}@{version}"


def subject_ref(version: str) -> str:
    return f"{NAME}@{version}"


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bom(text: str, version: str = __version__, wheel_sha256: str | None = None) -> dict[str, Any]:
    """The document. A `# via` that names no locked package and not Bounded Response is a broken lock: ValueError."""
    entries = lockfile.entries(text)
    if not entries:
        raise ValueError("the lock names no package")
    needs = needed_by(text)
    root = subject_ref(version)
    depends: dict[str, set[str]] = {root: set()} | {purl(item.name, item.version): set() for item in entries.values()}
    for name, item in entries.items():
        for parent in needs.get(name, []):
            if parent in ROOT_NAMES:
                depends[root].add(purl(item.name, item.version))
            elif lockfile.normalized(parent) in entries:
                owner = entries[lockfile.normalized(parent)]
                depends[purl(owner.name, owner.version)].add(purl(item.name, item.version))
            else:
                raise ValueError(f"{item.name} is needed by {parent}, which the lock doesn't name")
    if not depends[root]:
        raise ValueError(f"the lock names nothing {NAME} needs directly")
    lock_sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
    subject: dict[str, Any] = {
        "type": "application", "bom-ref": root, "name": NAME, "version": version,
        "purl": f"pkg:github/andrewhe6/{NAME}@v{version}",
        "externalReferences": [{"type": "vcs", "url": f"https://github.com/andrewhe6/{NAME}"}]}
    if wheel_sha256:
        subject["hashes"] = [{"alg": "SHA-256", "content": wheel_sha256}]
    components = []
    for name in sorted(entries):
        item = entries[name]
        component: dict[str, Any] = {
            "type": "library", "bom-ref": purl(item.name, item.version), "name": item.name, "version": item.version,
            "purl": purl(item.name, item.version), "scope": "required",
            "externalReferences": [{"type": "distribution", "url": f"https://pypi.org/project/{name}/{item.version}/",
                                    "comment": "the lock allows any of these files",
                                    "hashes": [{"alg": "SHA-256", "content": digest} for digest in item.hashes]}]}
        if item.marker:
            component["properties"] = [{"name": "python:environment-marker", "value": item.marker}]
        components.append(component)
    serial = uuid.uuid5(uuid.NAMESPACE_URL, f"{NAME}/{version}/{lock_sha256}/{wheel_sha256 or ''}")
    return {
        "bomFormat": "CycloneDX", "specVersion": "1.6", "serialNumber": f"urn:uuid:{serial}", "version": 1,
        "metadata": {
            "tools": {"components": [{"type": "application", "name": "dev/sbom.py", "version": __version__}]},
            "component": subject,
            "properties": [{"name": "bounded-response:lock", "value": lockfile.LOCK},
                           {"name": "bounded-response:lock-sha256", "value": lock_sha256}]},
        "components": components,
        "dependencies": [{"ref": ref, "dependsOn": sorted(depends[ref])} for ref in [root] + sorted(set(depends) - {root})]}


def render(document: dict[str, Any]) -> bytes:
    return (json.dumps(document, indent=2, sort_keys=False, ensure_ascii=False) + "\n").encode("utf-8")


def default_out(version: str = __version__) -> Path:
    return ROOT / "build" / "release" / f"{NAME}-{version}.cdx.json"


def main(argv: list[str] | None = None, lock: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--wheel", type=Path, help="the release's wheel, whose SHA-256 the document names")
    parser.add_argument("--out", type=Path, help="where to write it (default: build/release/)")
    parser.add_argument("--check", action="store_true", help="read the lock into a document and write nothing")
    args = parser.parse_args(argv)
    lock = lock or ROOT / lockfile.LOCK
    text = lock.read_text(encoding="utf-8")
    try:
        document = bom(text, wheel_sha256=file_digest(args.wheel) if args.wheel else None)
    except ValueError as error:
        print(f"No bill of materials: {error}.")
        return 1
    count = len(document["components"])
    if args.check:
        print(f"Bill of materials: {count} packages from {lockfile.LOCK}, each with what needs it.")
        return 0
    out = args.out or default_out()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(render(document))
    print(f"Wrote {out}: {count} packages, CycloneDX 1.6, sha256 {file_digest(out)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
