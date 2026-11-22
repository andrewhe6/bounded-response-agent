"""The vendored lab fixture and contract match their SOURCE.json and the README's pinned tag (C2a)."""

import ast
import hashlib
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests" / "fixtures" / "warehouse_lab"
CONTRACT = REPO / "integrations" / "warehouse" / "contract"
VENDORED = (FIXTURE, CONTRACT)


def source(folder: Path) -> dict:
    return json.loads((folder / "SOURCE.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("folder", VENDORED, ids=lambda folder: folder.name)
def test_vendored_bytes_match_source_json(folder):
    record = source(folder)
    assert set(record) == {"repository", "path", "tag", "tag_status", "commit", "sha256_lf"}
    assert record["repository"] == "andrewhe6/bounded-response-docker" and record["path"] == "warehouse/"
    assert re.fullmatch(r"warehouse-v\d+\.\d+\.\d+", record["tag"])
    assert re.fullmatch(r"[0-9a-f]{40}", record["commit"])
    present = {path.relative_to(folder).as_posix() for path in folder.rglob("*")
               if path.is_file() and "__pycache__" not in path.parts and path.name != "SOURCE.json"}
    assert present == set(record["sha256_lf"])
    for name, digest in record["sha256_lf"].items():
        data = (folder / name).read_bytes()
        assert b"\r\n" not in data, f"{name} lost its LF bytes; check .gitattributes"
        assert hashlib.sha256(data).hexdigest() == digest, name


def test_fixture_and_contract_come_from_one_release():
    fixture, contract = source(FIXTURE), source(CONTRACT)
    assert (fixture["tag"], fixture["commit"]) == (contract["tag"], contract["commit"])
    version = fixture["tag"].removeprefix("warehouse-v")
    service = (FIXTURE / "service.py").read_text(encoding="utf-8")
    assert f'CONTRACT_VERSION = "{version}"' in service
    assert json.loads((CONTRACT / "examples" / "ready.json").read_text(encoding="utf-8"))[
        "contract_version"].split(".")[0] == version.split(".")[0]


def test_the_demo_guide_pins_the_vendored_tag():
    guide = (REPO / "docs" / "guides" / "demo.md").read_text(encoding="utf-8")  # the demo from a clone, out of the README (Q7)
    tag = source(FIXTURE)["tag"]
    clones = re.findall(r"git clone --branch (\S+) https://github\.com/andrewhe6/bounded-response-docker", guide)
    pins = re.findall(r"pinned here:\s+\*\*`([^`]+)`\*\*", guide)
    assert clones == [tag] and pins == [tag]
    # Every other mention, such as the Troubleshooting checkout, moves with the pin too, in the README too.
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert set(re.findall(r"warehouse-v\d+\.\d+\.\d+", guide)) == {tag}
    assert set(re.findall(r"warehouse-v\d+\.\d+\.\d+", readme)) <= {tag}


def test_attributes_keep_vendored_files_lf():
    rules = (REPO / ".gitattributes").read_text(encoding="utf-8")
    for folder in VENDORED:
        assert f"{folder.relative_to(REPO).as_posix()}/** text eol=lf" in rules


def test_no_application_module_imports_the_fixture():
    skipped = {"tests", "environments", ".venv", "runtime", ".git"}
    for path in REPO.rglob("*.py"):
        relative = path.relative_to(REPO)
        if relative.parts[0] in skipped or "__pycache__" in relative.parts:
            continue
        text = path.read_text(encoding="utf-8")
        assert "warehouse_lab" not in text and "fixtures" not in text, relative
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [alias.name for alias in node.names] + [getattr(node, "module", None) or ""]
                assert not any(name == "service" or name.startswith("tests") for name in names), relative
