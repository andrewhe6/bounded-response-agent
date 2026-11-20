"""Install like a program (Q1, decision D26): the release wheel carries everything the agent reads at
run time, an installed agent finds it with no clone beside it, and `bounded-agent setup` makes the
private folder once. The wheel is built offline from a copy of this tree (setuptools, pinned in
requirements.txt), installed without its dependencies into a temporary folder, never published."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from bounded_agent import firstrun
from bounded_agent.ask import Asker, NeedsAnswer
from product import paths

REPO = Path(__file__).resolve().parents[1]
PACKAGES = ["product", "integrations", "webapp", "contract_kit", "bounded_agent"]
# What the agent reads at run time beside its packages (product/paths.py's `shipped`).
DATA = ["manifests", "reference", "templates", "deploy", "config"]
TOP_FILES = ["pyproject.toml", "README.md", "LICENSE", "server.py"]
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc")


def tree_files(folder: Path) -> set[str]:
    return {path.relative_to(REPO).as_posix() for path in folder.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"}


@pytest.fixture(scope="module")
def wheel(tmp_path_factory) -> Path:
    """The wheel, built from a copy of the tree (the build writes beside its sources)."""
    work = tmp_path_factory.mktemp("wheel")
    source, out = work / "source", work / "out"
    source.mkdir()
    for name in TOP_FILES:
        shutil.copy2(REPO / name, source / name)
    for name in PACKAGES + DATA:
        shutil.copytree(REPO / name, source / name, ignore=SKIP)
    built = subprocess.run(
        [sys.executable, "-c", "import sys; from setuptools import build_meta; print(build_meta.build_wheel(sys.argv[1]))",
         str(out)], cwd=source, capture_output=True, text=True, timeout=300)
    assert built.returncode == 0, built.stderr[-2000:]
    return out / built.stdout.strip().splitlines()[-1]


def test_the_wheel_carries_everything_the_agent_reads_at_run_time(wheel):
    names = set(zipfile.ZipFile(wheel).namelist())
    assert wheel.name == "bounded_response_agent-4.0.0-py3-none-any.whl"
    expected = set()
    for name in PACKAGES + DATA:
        expected |= tree_files(REPO / name)
    expected |= {"server.py"}
    missing = sorted(expected - names)
    assert not missing, f"the wheel lacks {missing[:10]}"
    # In particular: the dashboard, the templates, the kit, the committed manifests and references.
    for needed in ("webapp/static/index.html", "webapp/static/app.js", "templates/adapter/adapter.py",
                   "templates/adapter/Dockerfile", "contract_kit/system.py", "contract_kit/schemas/ready.schema.json",
                   "manifests/lock.json", "manifests/portal/manifest.json", "manifests/portal/reference.json",
                   "reference/warehouse_reference.json", "deploy/Dockerfile", "config/overrides.example.toml"):
        assert needed in names, needed
    # Nothing private, generated or clone-only.
    assert not [name for name in names if name.split("/")[0] in {"tests", "tools", "runtime", "secrets", ".venv", "docs"}]
    assert not [name for name in names if "__pycache__" in name or name.endswith(".pyc")]
    entry = next(name for name in names if name.endswith(".dist-info/entry_points.txt"))
    scripts = zipfile.ZipFile(wheel).read(entry).decode("utf-8")
    assert "bounded-agent = bounded_agent.cli:main" in scripts and "bra =" not in scripts


def test_an_installed_agent_finds_its_files_with_no_clone_beside_it(wheel, tmp_path):
    site = tmp_path / "site"
    installed = subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps", "--no-index", "--quiet",
                                "--disable-pip-version-check", "--target", str(site), str(wheel)],
                               capture_output=True, text=True, timeout=300)
    assert installed.returncode == 0, installed.stderr[-2000:]
    probe = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(site)!r})\n"
        "from pathlib import Path\n"
        "from product import paths\n"
        "from integrations.contract.manifest import load\n"
        "from integrations.warehouse.reference import REFERENCE_PATH\n"
        "from bounded_agent import check_setup\n"
        "portal = load('portal')\n"
        "print(json.dumps({'clone': paths.CLONE, 'root': str(paths.ROOT), 'runtime': str(paths.runtime_dir()),\n"
        "  'hint': paths.runtime_hint(), 'portal_pinned': portal.pinned, 'portal_folder': str(portal.folder),\n"
        "  'reference': REFERENCE_PATH.is_file(), 'template': paths.shipped('config/overrides.example.toml').is_file(),\n"
        "  'adapter': paths.shipped('templates/adapter/adapter.py').is_file(),\n"
        "  'pins': check_setup.pinned_requirements()}))\n")
    environment = {key: value for key, value in os.environ.items()
                   if key not in {paths.ENV, paths.RUNTIME_ENV, paths.RUNTIME_ROOT_ENV, paths.SYSTEM_ENV,
                                  "PYTHONPATH"}}
    shown = subprocess.run([sys.executable, "-c", probe], cwd=tmp_path, capture_output=True, text=True,
                           timeout=120, env=environment)
    assert shown.returncode == 0, shown.stderr[-2000:]
    found = json.loads(shown.stdout)
    assert found["clone"] is False and Path(found["root"]) == site
    # An installed agent keeps its runtime state outside its packages, and outside every repository.
    assert Path(found["runtime"]) == Path.home() / ".bounded-response-runtime" / "default" == Path(found["hint"])
    assert found["portal_pinned"] is True and Path(found["portal_folder"]) == site / "manifests" / "portal"
    assert found["reference"] and found["template"] and found["adapter"]
    assert found["pins"] == {"mcp": "2.2.0", "openai": "3.19.2", "starlette": "1.7.0", "uvicorn": "0.54.0"}


# ----- Q1c: bounded-agent setup -----

KEY = "synthetic-gateway-key-never-printed-41c9"


def test_setup_makes_the_private_folder_once_and_never_prints_the_key(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "home" / ".bounded-response-conf"
    monkeypatch.setenv(paths.ENV, str(folder))
    asked = []
    asker = Asker(interactive=True, read=lambda question: asked.append(question) or "",
                  secret=lambda question: asked.append(question) or KEY, write=print)
    asker.answers["base_url"] = "https://gateway.example.test/v1"
    assert firstrun.main(asker=asker, check=False) == 0
    out = capsys.readouterr().out
    assert KEY not in out and "Created the configuration folder" in out
    overrides = (folder / "overrides.toml").read_text(encoding="utf-8")
    assert 'base_url = "https://gateway.example.test/v1"' in overrides and f'model = "{firstrun.DEFAULT_MODEL}"' in overrides
    assert overrides.startswith("# Written by bounded-agent setup") and "Copy this file" not in overrides
    assert (folder / "llm_gateway_key.txt").read_text(encoding="utf-8") == KEY + "\n"
    assert asked == ["The model name [gpt-4.1-nano]: ", "The model gateway's API key (not shown): "]
    from product import monitor
    settings = monitor.load_settings(folder / "overrides.toml")  # the file the Monitor reads, valid
    assert monitor.load_api_key(settings.api_key_file) == KEY
    if os.name == "posix":
        assert (folder.stat().st_mode & 0o777) == 0o700 and ((folder / "llm_gateway_key.txt").stat().st_mode & 0o777) == 0o600
    # Run again, it changes nothing that exists and asks nothing.
    before = {path.name: path.read_bytes() for path in folder.iterdir()}
    silent = Asker(interactive=False)
    assert firstrun.main(asker=silent, check=False) == 0
    out = capsys.readouterr().out
    assert "Kept the configuration folder" in out and "Kept overrides.toml" in out and "Kept the key file" in out
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before


def test_setup_refuses_a_folder_in_a_repository_and_a_bad_gateway(tmp_path, monkeypatch, capsys):
    clone = tmp_path / "clone"
    (clone / ".git").mkdir(parents=True)
    monkeypatch.setenv(paths.ENV, str(clone / "conf"))
    assert firstrun.main(asker=Asker({"base_url": "https://gateway.example.test/v1"}), check=False) == 1
    assert "inside the git repository" in capsys.readouterr().out and not (clone / "conf").exists()
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    for bad in ("http://gateway.example.test/v1", "https://user:pw@gateway.example.test/v1", 'https://a"b'):
        assert firstrun.main(asker=Asker({"base_url": bad}, interactive=False), check=False) == 1
        assert "Setup stopped" in capsys.readouterr().out
    assert not (tmp_path / "conf" / "overrides.toml").exists()
    # With no terminal, the key comes only from a file the answers name, never from the answers.
    with pytest.raises(NeedsAnswer, match="api_key_file"):
        firstrun.setup(Asker({"base_url": "https://gateway.example.test/v1", "api_key": KEY}, interactive=False),
                       say=lambda text: None)
    key_file = tmp_path / "key.txt"
    key_file.write_text(KEY + "\n", encoding="utf-8")
    assert firstrun.main(base_url="http://127.0.0.1:9000/v1", model="local-model", key_file=key_file,
                         asker=None, check=False) == 0
    assert (tmp_path / "conf" / "llm_gateway_key.txt").read_text(encoding="utf-8") == KEY + "\n"
    assert KEY not in capsys.readouterr().out


def test_setup_runs_the_first_checks_and_says_what_comes_next(tmp_path, monkeypatch, capsys):
    from bounded_agent import check_setup
    from product.integration import Check

    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    monkeypatch.setattr(check_setup, "base_checks", lambda: [Check("OK", "Python", "3.14")])
    answers = {"base_url": "https://gateway.example.test/v1", "api_key_file": str(tmp_path / "key.txt")}
    (tmp_path / "key.txt").write_text(KEY, encoding="utf-8")
    assert firstrun.main(asker=Asker(answers, interactive=False)) == 0
    out = capsys.readouterr().out
    assert "[ OK ] Python: 3.14" in out and "Next: bounded-agent attach" in out
