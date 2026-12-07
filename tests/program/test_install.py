"""Install like a program (Q1, decision D26): the release wheel carries everything Bounded Response reads at
run time, an installed agent finds it with no clone beside it, and `bounded-agent setup` makes the
private folder once. The wheel is built offline from a copy of this tree (setuptools, pinned in
requirements.txt), installed without its dependencies into a temporary folder, never published."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from bounded_agent import firstrun
from bounded_agent.ask import Asker, NeedsAnswer
from product import paths

REPO = Path(__file__).resolve().parents[2]
PACKAGES = ["product", "integrations", "webapp", "contract_kit", "bounded_agent"]
# What Bounded Response reads at run time beside its packages (product/paths.py's `shipped`).
DATA = ["manifests", "reference", "skills", "templates", "deploy", "config"]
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
    assert wheel.name == "bounded_response_agent-5.0.0-py3-none-any.whl"
    expected = set()
    for name in PACKAGES + DATA:
        expected |= tree_files(REPO / name)
    expected |= {"server.py"}
    missing = sorted(expected - names)
    assert not missing, f"the wheel lacks {missing[:10]}"
    # In particular: the dashboard, the templates, the kit, the committed manifests and references.
    for needed in ("webapp/static/index.html", "webapp/static/app.js", "bounded_agent/hub_static/hub.js",
                   "bounded_agent/hub_static/index.html", "templates/adapter/adapter.py",
                   "templates/adapter/Dockerfile", "contract_kit/system.py", "contract_kit/schemas/ready.schema.json",
                   "manifests/lock.json", "manifests/portal/manifest.json", "manifests/portal/reference.json",
                   "reference/warehouse_reference.json", "reference/attack/SOURCE.json", "skills/index.json",
                   "skills/evidence/SKILL.md", "deploy/Dockerfile",
                   "config/overrides.example.toml", "config/requirements.lock"):
        assert needed in names, needed
    # Nothing private, generated or clone-only.
    assert not [name for name in names if name.split("/")[0] in {"tests", "dev", "runtime", "secrets", ".venv", "docs"}]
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
        "from product import techniques\n"
        "from bounded_agent import lockfile\n"
        "portal = load('portal')\n"
        "print(json.dumps({'clone': paths.CLONE, 'root': str(paths.ROOT), 'runtime': str(paths.runtime_dir()),\n"
        "  'hint': paths.runtime_hint(), 'portal_pinned': portal.pinned, 'portal_folder': str(portal.folder),\n"
        "  'reference': REFERENCE_PATH.is_file(), 'template': paths.shipped('config/overrides.example.toml').is_file(),\n"
        "  'adapter': paths.shipped('templates/adapter/adapter.py').is_file(),\n"
        "  'techniques': techniques.knowledge() is not None,\n"
        "  'pins': check_setup.pinned_requirements(), 'lock': lockfile.digest(), 'lock_file': str(lockfile.path())}))\n")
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
    assert found["reference"] and found["template"] and found["adapter"] and found["techniques"]
    assert found["pins"] == {"mcp": "2.2.0", "openai": "3.19.2", "starlette": "1.7.0", "uvicorn": "0.54.0"}
    # H3a: the installed program finds the release's lock beside its packages, the same bytes as the clone's.
    assert Path(found["lock_file"]) == site / "config" / "requirements.lock"
    assert found["lock"] == hashlib.sha256((REPO / "config" / "requirements.lock").read_bytes()).hexdigest()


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
    assert KEY not in out and "Created the private folder" in out
    overrides = (folder / "overrides.toml").read_text(encoding="utf-8")
    assert 'base_url = "https://gateway.example.test/v1"' in overrides and f'model = "{firstrun.DEFAULT_MODEL}"' in overrides
    assert overrides.startswith("# Written by bounded-agent setup") and "Copy this file" not in overrides
    assert (folder / "llm_gateway_key.txt").read_text(encoding="utf-8") == KEY + "\n"
    assert asked == ["The model name [gpt-4.1-nano]: ", "The model's API key (not shown): "]
    from product import investigation
    settings = investigation.load_settings(folder / "overrides.toml")  # the file the Investigation agent reads, valid
    assert investigation.load_api_key(settings.api_key_file) == KEY
    if os.name == "posix":
        assert (folder.stat().st_mode & 0o777) == 0o700 and ((folder / "llm_gateway_key.txt").stat().st_mode & 0o777) == 0o600
    # Run again, it changes nothing that exists and asks nothing.
    before = {path.name: path.read_bytes() for path in folder.iterdir()}
    silent = Asker(interactive=False)
    assert firstrun.main(asker=silent, check=False) == 0
    out = capsys.readouterr().out
    assert "Kept the private folder" in out and "Kept overrides.toml" in out and "Kept the key file" in out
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


def test_setup_offers_openai_another_gateway_or_no_model_for_now(tmp_path, monkeypatch, capsys):
    """Q7: nobody types OpenAI's URL, and a model can wait: with none, Bounded Response watches and flags."""
    monkeypatch.setenv(paths.ENV, str(tmp_path / "openai"))
    replies = iter(["1", ""])  # OpenAI, the default model
    asker = Asker(interactive=True, read=lambda question: next(replies), secret=lambda question: KEY,
                  write=lambda text: None)
    assert firstrun.main(asker=asker, check=False) == 0
    overrides = (tmp_path / "openai" / "overrides.toml").read_text(encoding="utf-8")
    assert f'base_url = "{firstrun.OPENAI}"' in overrides and KEY not in capsys.readouterr().out
    # None for now: no model settings, no key, but the local lock's key, so attach won't set up again.
    monkeypatch.setenv(paths.ENV, str(tmp_path / "none"))
    assert firstrun.main(no_model=True, asker=None, check=False) == 0
    assert "No model for now" in capsys.readouterr().out
    folder = tmp_path / "none"
    assert sorted(path.name for path in folder.iterdir()) == ["lock.key"]
    # Setup again adds one; everything that exists is kept.
    key_file = tmp_path / "key.txt"
    key_file.write_text(KEY, encoding="utf-8")
    assert firstrun.main(asker=Asker({"model_provider": "openai", "api_key_file": str(key_file)},
                                     interactive=False), check=False) == 0
    assert sorted(path.name for path in folder.iterdir()) == ["llm_gateway_key.txt", "lock.key", "overrides.toml"]
    # A script that names neither a provider nor a URL is told which key to give.
    monkeypatch.setenv(paths.ENV, str(tmp_path / "script"))
    assert firstrun.main(asker=Asker({}, interactive=False), check=False) == 1
    assert '"model_provider"' in capsys.readouterr().out


def test_openai_asks_no_model_name_and_may_take_the_key_from_the_shell(tmp_path, monkeypatch, capsys):
    """EASE-1 (D67): OpenAI takes the default model unasked, and the OPENAI_API_KEY this shell has set after one
    yes, copied into the key file and never printed; the note on what a model is sent is one line."""
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    monkeypatch.setenv(firstrun.ENV_KEY, KEY)
    asked = []
    asker = Asker(interactive=True, read=lambda prompt: asked.append(prompt) or ("1" if prompt.startswith("Choose") else ""),
                  secret=lambda prompt: pytest.fail("the key was asked for although the shell has it"),
                  write=lambda text: None)
    assert firstrun.main(asker=asker, check=False) == 0
    assert asked == ["Choose 1-3 [openai]: ", f"Use the {firstrun.ENV_KEY} this shell has set? (copied into the key file, "
                                              "never shown) [Y/n]: "]
    folder = tmp_path / "conf"
    overrides = (folder / "overrides.toml").read_text(encoding="utf-8")
    assert f'model = "{firstrun.DEFAULT_MODEL}"' in overrides and f'base_url = "{firstrun.OPENAI}"' in overrides
    assert (folder / "llm_gateway_key.txt").read_text(encoding="utf-8") == KEY + "\n"
    out = capsys.readouterr().out
    assert KEY not in out and firstrun.SENDS in out and "model-inputs.md" in firstrun.SENDS
    assert "edit its model line" in out
    # No to the shell's key: it is typed, without echo.
    monkeypatch.setenv(paths.ENV, str(tmp_path / "typed"))
    typed = Asker(interactive=True, read=lambda prompt: "1" if prompt.startswith("Choose") else "n",
                  secret=lambda prompt: "typed-key-never-printed-0042", write=lambda text: None)
    assert firstrun.main(asker=typed, check=False) == 0
    assert (tmp_path / "typed" / "llm_gateway_key.txt").read_text(encoding="utf-8") == "typed-key-never-printed-0042\n"
    # A script names another model with --model, and uses the shell's key only when its answers say so.
    monkeypatch.setenv(paths.ENV, str(tmp_path / "script"))
    assert firstrun.main(asker=Asker({"model_provider": "openai"}, interactive=False), check=False) == 1
    assert '"api_key_file"' in capsys.readouterr().out and not (tmp_path / "script" / "overrides.toml").exists()
    assert firstrun.main(asker=Asker({"model_provider": "openai", "model": "gpt-4.1-mini", "api_key_env": True},
                                     interactive=False), check=False) == 0
    assert 'model = "gpt-4.1-mini"' in (tmp_path / "script" / "overrides.toml").read_text(encoding="utf-8")
    assert (tmp_path / "script" / "llm_gateway_key.txt").read_text(encoding="utf-8") == KEY + "\n"
    # A gateway's key is never taken from OpenAI's variable.
    monkeypatch.setenv(paths.ENV, str(tmp_path / "gateway"))
    assert firstrun.main(asker=Asker({"base_url": "https://gateway.example.test/v1", "api_key_env": True},
                                     interactive=False), check=False) == 1
    assert KEY not in capsys.readouterr().out


def test_a_local_server_takes_no_key_unless_it_needs_one(tmp_path, monkeypatch, capsys):
    """FINAL-01 (D85): setup's gateway choice takes a local server that serves the Responses API on loopback. Its
    model's name has no default, and it is asked for a key only when the person says it needs one: otherwise the key
    file holds a placeholder that loads as any key does, so nothing that reads it changes."""
    from product import investigation

    monkeypatch.setenv(firstrun.ENV_KEY, KEY)  # never sent to anything but OpenAI's API
    monkeypatch.setenv(paths.ENV, str(tmp_path / "local"))
    asked, replies = [], iter(["2", "http://127.0.0.1:1234/v1", "", "local-model-7b", ""])
    asker = Asker(interactive=True, read=lambda prompt: asked.append(prompt) or next(replies),
                  secret=lambda prompt: pytest.fail("a key was asked for although the local server needs none"),
                  write=print)
    assert firstrun.main(asker=asker, check=False) == 0
    assert asked == ["Choose 1-3 [openai]: ",
                     "The base URL of the gateway or local server (an OpenAI-compatible Responses API): ",
                     "The model's name, as the local server lists it: ",  # Enter: there is no default to take
                     "The model's name, as the local server lists it: ",
                     "Does the local server need an API key? (most need none) [y/N]: "]
    settings = investigation.load_settings(tmp_path / "local" / "overrides.toml")
    assert (settings.base_url, settings.model) == ("http://127.0.0.1:1234/v1", "local-model-7b")
    assert investigation.load_api_key(settings.api_key_file) == firstrun.NO_KEY
    out = capsys.readouterr().out
    assert "That server is on this computer" in out and "with a placeholder" in out and KEY not in out
    # One that needs a key is given it, typed without echo and never printed.
    monkeypatch.setenv(paths.ENV, str(tmp_path / "keyed"))
    keyed = Asker({"base_url": "http://localhost:8200/v1", "model": "served-model", "api_key_needed": True},
                  interactive=True, read=lambda prompt: pytest.fail(prompt), secret=lambda prompt: KEY, write=print)
    assert firstrun.main(asker=keyed, check=False) == 0
    assert (tmp_path / "keyed" / "llm_gateway_key.txt").read_text(encoding="utf-8") == KEY + "\n"
    assert KEY not in capsys.readouterr().out
    # A script: the model's name is required, and no key is written unless it names a key file.
    monkeypatch.setenv(paths.ENV, str(tmp_path / "script"))
    local = {"base_url": "http://127.0.0.1:1234/v1"}
    assert firstrun.main(asker=Asker(local, interactive=False), check=False) == 1
    assert '"model"' in capsys.readouterr().out and not (tmp_path / "script" / "overrides.toml").exists()
    assert firstrun.main(asker=Asker({**local, "model": "local-model-7b"}, interactive=False), check=False) == 0
    key = tmp_path / "script" / "llm_gateway_key.txt"
    assert key.read_text(encoding="utf-8") == firstrun.NO_KEY + "\n"
    # Run again with the key file gone, it writes the placeholder again, asking nothing.
    key.unlink()
    assert firstrun.main(asker=Asker(interactive=False), check=False) == 0
    assert key.read_text(encoding="utf-8") == firstrun.NO_KEY + "\n" and "with a placeholder" in capsys.readouterr().out
    # A gateway off this computer still needs its key: the placeholder is a local server's alone.
    monkeypatch.setenv(paths.ENV, str(tmp_path / "remote"))
    assert firstrun.main(asker=Asker({"base_url": "https://gateway.example.test/v1", "api_key_needed": False},
                                     interactive=False), check=False) == 1
    assert '"api_key_file"' in capsys.readouterr().out and not (tmp_path / "remote" / "overrides.toml").exists()


def test_a_setup_stopped_half_way_writes_no_model_settings(tmp_path, monkeypatch, capsys):
    """Found live (Q7): on Windows a closed input can look like a terminal. Setup then takes the
    defaults, stops at the key, and must leave no model settings without their key behind."""
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))

    def closed(question):
        raise EOFError
    asker = Asker(interactive=True, read=closed, secret=closed, write=lambda text: None)
    assert firstrun.main(asker=asker, check=False) == 1
    assert '"api_key_file"' in capsys.readouterr().out
    assert not (tmp_path / "conf" / "overrides.toml").exists()


def test_a_null_or_piped_input_is_no_terminal():
    """On Windows the null device says it is a terminal; the asker asks the console instead (Q7)."""
    probe = [sys.executable, "-c", "from bounded_agent.ask import at_terminal; print(at_terminal())"]
    for stdin in (subprocess.DEVNULL, subprocess.PIPE):
        shown = subprocess.run(probe, cwd=REPO, stdin=stdin, capture_output=True, text=True, timeout=60)
        assert shown.returncode == 0 and shown.stdout.strip() == "False", shown.stderr


INSTALLERS = REPO / "install"


def test_the_installers_install_this_version_with_uv_and_nothing_else():
    """The release's one-line installers (Q7): uv, pinned, installs Python 3.14 and this version's
    wheel, from the release or from a wheel file; no administrator rights, no shell profile edit of
    their own, nothing but Bounded Response's setup afterwards."""
    from product import __version__

    sh = (INSTALLERS / "install.sh").read_text(encoding="utf-8")
    ps1 = (INSTALLERS / "install.ps1").read_text(encoding="utf-8")
    for text, version in ((sh, "VERSION"), (ps1, "Version")):
        # This version's wheel, by the name the build gives it, on this version's release.
        assert (f'{"VERSION=" if text is sh else "$Version = "}"{__version__}"' in text
                and f"/releases/download/v${version}" in text
                and f"\"bounded_response_agent-${version}-py3-none-any.whl\"" in text
                and '"https://github.com/andrewhe6/bounded-response-agent"' in text)
        assert "uv tool install --force --python 3.14" in text and "bounded-agent setup" in text
        # An upgrade stops the running instances first (found live: Windows won't replace files in use),
        # and starts the same ones again after the install (found live, revision 12).
        assert (-1 < text.index("bounded-agent stop --all") < text.index("uv tool install --force")
                < text.index("bounded-agent start --again") < text.index("bounded-agent setup --offer-attach"))
        # A first install offers to go on to attach; an upgrade doesn't.
        assert "bounded-agent setup --offer-attach" in text
        # From a clone, with no wheel named: built by uv into a temporary folder, from the clone's
        # pyproject.toml, never the clone's own build folder (which keeps deleted modules).
        assert 'uv build --quiet --python 3.14 --out-dir' in text and '^name = "bounded-response-agent"$' in text
        # Run as a file, the script says when the terminal it came from can't find the command yet.
        assert "This terminal can't find bounded-agent yet" in text
        assert "BRA_WHEEL" in text and "BRA_NO_SETUP" in text
        assert re.search(r"https://astral\.sh/uv/\$(UV_VERSION|UvVersion)/install\.(sh|ps1)", text)
        code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        for forbidden in ("sudo", "Set-ExecutionPolicy", "RunAs", "docker run", "docker compose up", "chmod"):
            assert forbidden not in code, forbidden
    assert re.search(r'UV_VERSION="\d+\.\d+\.\d+"', sh) and re.search(r'\$UvVersion = "\d+\.\d+\.\d+"', ps1)
    assert sh.startswith("#!/bin/sh") and "set -eu" in sh and "\r" not in sh
    # From `irm | iex`: everything in one script block, and no `exit`, which would close the person's shell.
    assert ps1.count("& {") == 1 and ps1.rstrip().endswith("} @args") and not re.search(r"(?m)^\s*exit\b", ps1)


@pytest.mark.skipif(shutil.which("sh") is None, reason="no POSIX sh here")
def test_the_shell_installer_parses():
    checked = subprocess.run(["sh", "-n", str(INSTALLERS / "install.sh")], capture_output=True, text=True, timeout=60)
    assert checked.returncode == 0, checked.stderr


@pytest.mark.skipif(shutil.which("powershell") is None, reason="no Windows PowerShell here")
def test_the_powershell_installer_parses():
    script = ("$errors = $null; [void][System.Management.Automation.Language.Parser]::ParseFile("
              f"'{INSTALLERS / 'install.ps1'}', [ref]$null, [ref]$errors); $errors.Count")
    checked = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                             capture_output=True, text=True, timeout=120)
    assert checked.returncode == 0 and checked.stdout.strip() == "0", checked.stdout + checked.stderr


def test_setup_runs_the_first_checks_and_says_what_comes_next(tmp_path, monkeypatch, capsys):
    from bounded_agent import check_setup
    from product.integration import Check

    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    monkeypatch.setattr(check_setup, "base_checks", lambda: [Check("OK", "Python", "3.14"),
                                                             Check("WARN", "Model", "none set up", "bounded-agent setup")])
    answers = {"base_url": "https://gateway.example.test/v1", "api_key_file": str(tmp_path / "key.txt")}
    (tmp_path / "key.txt").write_text(KEY, encoding="utf-8")
    assert firstrun.main(asker=Asker(answers, interactive=False)) == 0
    out = capsys.readouterr().out
    assert firstrun.NEXT in out and "bounded-agent attach" in firstrun.NEXT
    # EASE-1: only what warns or fails, and how many passed.
    assert "[ OK ]" not in out and "[WARN] Model: none set up" in out and "1 check(s) passed." in out
    assert "Setup OK." in out


def first_install(tmp_path, monkeypatch, reply="", projects=("running(2)",), interactive=True, labeled=()):
    """`bounded-agent setup --offer-attach` as the installer runs it on a first install."""
    from bounded_agent import check_setup, compose
    from bounded_agent.attach import Labeled
    from product.integration import Check

    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    monkeypatch.setattr(check_setup, "base_checks", lambda: [Check("OK", "Python", "3.14")])
    asked, attached = [], []
    asker = Asker({"model_provider": "none"}, interactive=interactive,
                  read=lambda prompt: asked.append(prompt) or reply)
    found = [compose.Project(f"shop{index}", status, (tmp_path / "compose.yaml",))
             for index, status in enumerate(projects)]
    marked = [Labeled(project, compose.Summary(project.name, {}, ()), 8780) for project in found if project.name in labeled]
    status = firstrun.main(asker=asker, offer_attach=True, projects=lambda: found, labeled=lambda: marked,
                           attach=lambda location, onward: attached.append((location, onward.answers)) or 0)
    return status, asked, attached


def test_a_first_install_offers_to_attach_a_running_project(tmp_path, monkeypatch, capsys):
    status, asked, attached = first_install(tmp_path, monkeypatch)
    assert status == 0 and attached == [(None, {})]  # Enter takes yes: the guided attach, which asks which project
    assert asked == ["A Compose project runs on this computer (shop0). Attach Bounded Response to it now? [Y/n]: "]
    assert firstrun.NEXT not in capsys.readouterr().out


def test_one_yes_attaches_the_labeled_projects(tmp_path, monkeypatch, capsys):
    """EASE-2 (D67): setup's offer names the projects that say how they attach, and its yes answers attach's
    own "Attach these N projects, watching only?"."""
    status, asked, attached = first_install(tmp_path, monkeypatch, projects=("running(2)", "running(1)"),
                                            labeled=("shop0", "shop1"))
    assert status == 0 and attached == [(None, {"attach_labeled": True})]
    assert asked == ["2 Compose project(s) say how they attach (shop0, shop1). Attach Bounded Response to them now, "
                     "watching only until you review? [Y/n]: "]
    # No: nothing is attached, and nothing answers attach's question for a later run.
    status, asked, attached = first_install(tmp_path, monkeypatch, reply="n", labeled=("shop0",))
    assert status == 0 and attached == [] and len(asked) == 1 and "Attach Bounded Response to it now" in asked[0]
    assert firstrun.NEXT in capsys.readouterr().out


@pytest.mark.parametrize("case", ["no", "nothing runs", "no terminal"])
def test_no_attach_offer_without_a_running_project_a_terminal_or_a_yes(tmp_path, monkeypatch, capsys, case):
    status, asked, attached = first_install(
        tmp_path, monkeypatch, reply="n" if case == "no" else "",
        projects=("exited(1)",) if case == "nothing runs" else ("running(1)",), interactive=case != "no terminal")
    assert status == 0 and attached == [] and len(asked) == (1 if case == "no" else 0)
    assert firstrun.NEXT in capsys.readouterr().out
