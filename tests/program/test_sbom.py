"""A bill of materials and the audit (TRUST-3, decision D77), offline.

`dev/sbom.py` writes a CycloneDX 1.6 document from the lock alone; `dev/release_assets.py` puts it beside the
release's other files with `SHA256SUMS`; `dev/lock.py --audit` holds a release for a known vulnerability with a fix
only. The audit's report is a fake here: the real one reads the advisory database, before a release.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from bounded_agent import lockfile
from product import __version__

REPO = Path(__file__).resolve().parents[2]


def load(name: str):
    """A dev/ script by its file: putting dev/ on sys.path would shadow modules of the same name."""
    spec = importlib.util.spec_from_file_location(f"dev_{name}", REPO / "dev" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


sbom, lock, assets = load("sbom"), load("lock"), load("release_assets")
TEXT = (REPO / lockfile.LOCK).read_text(encoding="utf-8")


def test_every_locked_package_is_a_component_with_its_hashes_and_marker():
    document = sbom.bom(TEXT)
    found = lockfile.entries(TEXT)
    assert document["bomFormat"] == "CycloneDX" and document["specVersion"] == "1.6"
    components = {item["name"]: item for item in document["components"]}
    assert set(components) == {item.name for item in found.values()}
    for item in found.values():
        component = components[item.name]
        assert component["purl"] == f"pkg:pypi/{lockfile.normalized(item.name)}@{item.version}" == component["bom-ref"]
        assert [entry["content"] for entry in component["externalReferences"][0]["hashes"]] == list(item.hashes)
        marker = [prop["value"] for prop in component.get("properties", []) if prop["name"] == "python:environment-marker"]
        assert marker == ([item.marker] if item.marker else [])
    subject = document["metadata"]["component"]
    assert subject["name"] == "bounded-response-agent" and subject["version"] == __version__ and "hashes" not in subject
    lock_digest = [prop["value"] for prop in document["metadata"]["properties"] if prop["name"].endswith("lock-sha256")]
    assert lock_digest == [hashlib.sha256(TEXT.encode()).hexdigest()]


def test_what_needs_each_package_follows_the_locks_via_lines():
    document = sbom.bom(TEXT)
    graph = {item["ref"]: item["dependsOn"] for item in document["dependencies"]}
    refs = {item["bom-ref"] for item in document["components"]} | {document["metadata"]["component"]["bom-ref"]}
    assert set(graph) == refs and all(set(needs) <= refs for needs in graph.values())
    found = lockfile.entries(TEXT)
    direct = sorted(f"pkg:pypi/{name}@{found[name].version}" for name in lock.direct_pins())
    assert graph[f"bounded-response-agent@{__version__}"] == direct  # the four pins of pyproject.toml
    assert f"pkg:pypi/cffi@{found['cffi'].version}" in graph[f"pkg:pypi/cryptography@{found['cryptography'].version}"]
    assert "pkg:pypi/pydantic@" + found["pydantic"].version in graph[f"pkg:pypi/mcp@{found['mcp'].version}"]


def test_the_same_lock_and_wheel_give_the_same_bytes():
    first, again = sbom.render(sbom.bom(TEXT, "5.1.0", "a" * 64)), sbom.render(sbom.bom(TEXT, "5.1.0", "a" * 64))
    assert first == again and b"timestamp" not in first
    other = sbom.render(sbom.bom(TEXT, "5.1.0", "b" * 64))
    assert json.loads(first)["serialNumber"] != json.loads(other)["serialNumber"]
    assert json.loads(first)["metadata"]["component"]["hashes"] == [{"alg": "SHA-256", "content": "a" * 64}]


def test_a_lock_whose_via_names_a_package_it_doesnt_hold_is_refused(tmp_path, capsys):
    broken = "h11==0.16.0 \\\n    --hash=sha256:" + "d" * 64 + "\n    # via\n    #   uvicorn\n"
    with pytest.raises(ValueError, match="uvicorn"):
        sbom.bom(broken)
    path = tmp_path / "requirements.lock"
    path.write_text(broken, encoding="utf-8")
    assert sbom.main(["--check"], lock=path) == 1
    assert "No bill of materials" in capsys.readouterr().out
    with pytest.raises(ValueError, match="names no package"):
        sbom.bom("# nothing\n")


def test_check_reads_the_lock_and_writes_nothing(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(sbom, "default_out", lambda version=__version__: tmp_path / "out.cdx.json")
    assert sbom.main(["--check"]) == 0
    assert f"{len(lockfile.entries(TEXT))} packages" in capsys.readouterr().out
    assert not (tmp_path / "out.cdx.json").exists()


def report(*vulns):
    return json.dumps({"dependencies": [{"name": "h11", "version": "0.16.0", "vulns": list(vulns)},
                                        {"name": "idna", "version": "3.20", "vulns": []}], "fixes": []})


def fake_audit(stdout: str, code: int = 1, stderr: str = ""):
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, code, stdout, stderr)
    return run, calls


def test_the_audit_holds_the_release_only_for_a_vulnerability_with_a_fix(capsys):
    run, calls = fake_audit(report({"id": "GHSA-1", "fix_versions": ["0.17.0"]}, {"id": "PYSEC-2", "fix_versions": []}))
    assert lock.audit(run) == 1
    printed = capsys.readouterr().out
    assert "h11 0.16.0: GHSA-1, fixed in 0.17.0" in printed and "h11 0.16.0: PYSEC-2, no fix yet" in printed
    assert "2 known vulnerabilities, 1 with a fix: the release waits" in printed
    assert "--require-hashes" in calls[0] and calls[0][-2:] == ["--format", "json"]

    run, _ = fake_audit(report({"id": "PYSEC-2", "fix_versions": []}))
    assert lock.audit(run) == 0
    assert "none with a fix yet" in capsys.readouterr().out

    run, _ = fake_audit(report(), code=0)
    assert lock.audit(run) == 0
    assert capsys.readouterr().out.strip() == "No known vulnerabilities found in 2 packages."


def test_an_audit_that_didnt_run_holds_the_release(capsys):
    run, _ = fake_audit("", code=1, stderr="network unreachable")
    assert lock.audit(run) == 1
    printed = capsys.readouterr().out
    assert "network unreachable" in printed and "didn't run" in printed


def test_the_release_files_are_the_wheel_installers_lock_and_bill_with_their_digests(tmp_path):
    tree = tmp_path / "tree"
    for name in assets.COPIED:
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_bytes((REPO / name).read_bytes())
    wheel = tmp_path / "bounded_response_agent-5.1.0-py3-none-any.whl"
    wheel.write_bytes(b"not really a wheel")
    out = tmp_path / "out"
    files = assets.collect(tree, wheel, out)
    assert [path.name for path in files] == [wheel.name, "install.ps1", "install.sh", "requirements.lock",
                                             "bounded-response-agent-5.1.0.cdx.json", "SHA256SUMS"]
    sums = (out / "SHA256SUMS").read_text(encoding="ascii").splitlines()
    assert sums == [f"{hashlib.sha256((out / name).read_bytes()).hexdigest()}  {name}"
                    for name in sorted(path.name for path in files[:-1])]
    bill = json.loads((out / "bounded-response-agent-5.1.0.cdx.json").read_text(encoding="utf-8"))
    assert bill["metadata"]["component"]["hashes"][0]["content"] == hashlib.sha256(b"not really a wheel").hexdigest()


def test_a_wheel_that_isnt_bounded_responses_is_refused():
    assert assets.version_of(Path("bounded_response_agent-5.1.0-py3-none-any.whl")) == "5.1.0"
    for name in ("other-1.0-py3-none-any.whl", "bounded_response_agent-5.1.0.tar.gz"):
        with pytest.raises(ValueError):
            assets.version_of(Path(name))


def test_the_release_files_never_overwrite_a_folder_with_something_in_it(tmp_path, monkeypatch, capsys):
    (tmp_path / "kept.txt").write_text("mine", encoding="utf-8")
    monkeypatch.setattr(assets, "export", lambda ref, into: "c" * 40)
    monkeypatch.setattr(assets, "build_wheel", lambda tree, out: Path("bounded_response_agent-5.1.0-py3-none-any.whl"))
    assert assets.main(["HEAD", "--out", str(tmp_path)]) == 1
    assert "isn't empty" in capsys.readouterr().out
    assert [path.name for path in tmp_path.iterdir()] == ["kept.txt"]
