"""USE-2: `check <system>`, `status`, the hub and the dashboard's Controls say what keeps an instance from watching,
analyzing or acting, and the one command that fixes each; a running instance in its own words, one that doesn't run
from its files."""

from __future__ import annotations

import json
import subprocess

import pytest

from bounded_agent import check_setup, compose, systems, why
from product import autonomy, paths
from signin_dashboard import s  # noqa: F401 - a fixture
from terminal_agent import agent_for
from webapp import deps


def overview_blockers(s):
    return {item["key"]: item for item in s.browser.get("/api/overview").json()["readiness"]["blockers"]}


def test_the_instance_says_what_keeps_it_from_acting_and_the_page_shows_it(s, monkeypatch):
    monkeypatch.setattr(deps, "model_configured", lambda: True)
    assert overview_blockers(s) == {}
    assert s.browser.post("/api/autonomy", json={"mode": autonomy.OFF}).status_code == 200
    found = overview_blockers(s)
    assert found["approval_only"]["stops"] == "acting automatically"
    assert found["approval_only"]["fix"].startswith("bounded-agent mode ") and found["approval_only"]["fix"].endswith(" bounded")
    monkeypatch.setattr(deps, "model_configured", lambda: False)
    assert overview_blockers(s)["no_model"]["fix"] == "bounded-agent setup"
    summary = s.browser.get("/api/overview").json()["readiness"]["summary"]
    assert summary.startswith("not analyzing: no model is set up")


def test_a_running_instance_is_read_in_its_own_words_and_the_terminal_adds_the_headless_note(s, monkeypatch):
    monkeypatch.setattr(deps, "model_configured", lambda: False)
    record = systems.Attached(system="signin", kind="url", read_url="http://127.0.0.1:8780",
                              control_url="http://127.0.0.1:8780")
    found = why.blockers(record, agent_for(s))
    assert [item.key for item in found][:1] == ["no_model"]
    overview = s.browser.get("/api/overview").json()
    overview["watch"]["analyze_headless"] = False
    assert [item.key for item in why.from_overview(record, overview)][-1] == "headless"


@pytest.fixture
def attached(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    monkeypatch.setenv(paths.RUNTIME_ROOT_ENV, str(tmp_path / "runtime"))
    record = systems.Attached(system="shop", kind="compose", read_url="http://127.0.0.1:8901",
                              control_url="http://127.0.0.1:8901", project="shop", directory=str(tmp_path / "shop"),
                              files=[str(tmp_path / "shop" / "compose.yaml")], service="adapter")
    systems.save(record)
    return record


def test_the_start_command_is_attachs_and_a_system_by_url_has_none(attached):
    assert why.start_command(attached) == compose.shown(["docker", "compose", *attached.compose_args(), "up", "-d"])
    (attached.folder / "compose.identities.yaml").write_text("services: {}\n", encoding="utf-8")
    assert "compose.identities.yaml" in why.start_command(attached)
    by_url = systems.Attached(system="notes", kind="url", read_url="http://127.0.0.1:8950", control_url="http://127.0.0.1:8950")
    assert why.start_command(by_url) is None
    from bounded_agent import demo
    assert why.start_command(systems.Attached(system=demo.SYSTEM, kind="url", read_url=demo.URL,
                                              control_url=demo.URL)) == "bounded-agent demo"


def test_an_instance_that_doesnt_run_is_read_from_its_files(attached, monkeypatch):
    from product import investigation
    monkeypatch.setattr(investigation, "model_configured", lambda path=None: True)
    found = {item.key: item for item in why.blockers(attached)}
    assert found["not_running"].fix == "bounded-agent start shop"
    assert found["unpinned"].fix == "bounded-agent review shop"  # no manifest drafted yet
    assert "no_model" not in found


def fake_ls(projects):
    def runner(command, **options):
        if command[:2] == ["docker", "version"] or command[:2] == ["docker", "info"]:
            return subprocess.CompletedProcess(command, 0, "{}", "")
        return subprocess.CompletedProcess(command, 0, json.dumps(projects), "")
    return runner


def test_check_looks_whether_the_tokens_are_mounted(attached, monkeypatch):
    monkeypatch.setattr(compose.docker_local, "refusal", lambda runner: None)
    secrets = attached.folder / "secrets"
    secrets.mkdir(parents=True)
    (secrets / "control.token").write_text("x" * 32 + "\n", encoding="utf-8")
    files = attached.files[0]
    stopped = fake_ls([{"Name": "shop", "Status": "exited(2)", "ConfigFiles": files}])
    assert why.mounted(attached, runner=stopped).key == "unreachable"
    bare = fake_ls([{"Name": "shop", "Status": "running(2)", "ConfigFiles": files}])
    tokens = why.mounted(attached, runner=bare)
    assert tokens.key == "tokens" and tokens.fix == why.start_command(attached)
    override = str(attached.folder / "compose.identities.yaml")
    mounted = fake_ls([{"Name": "shop", "Status": "running(2)", "ConfigFiles": f"{files},{override}"}])
    assert why.mounted(attached, runner=mounted) is None


def test_check_system_adds_the_section(attached, monkeypatch):
    monkeypatch.setenv(paths.SYSTEM_ENV, "shop")
    monkeypatch.setattr(why, "mounted", lambda record, runner=None: None)
    results = check_setup.why_checks(lab=True)
    names = {result.name for result in results}
    assert {"Not watching", "Not acting"} <= names
    (start,) = [result for result in results if result.fix == "bounded-agent start shop"]
    assert start.status == "WARN"
    monkeypatch.delenv(paths.SYSTEM_ENV)
    assert check_setup.why_checks(lab=True) == []


def test_a_stopped_instances_records_are_checked_again_only_once_they_change(tmp_path):
    """The hub asks every two seconds: the chain check, which reads every journal, runs again only after a change."""
    from types import SimpleNamespace

    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "audit.jsonl").write_text("{}\n", encoding="utf-8")
    calls = []

    def check(folder):
        calls.append(folder)
        return SimpleNamespace(status="FAIL" if len(calls) > 1 else "OK")

    assert why.records_broken(runtime, check) is False
    assert why.records_broken(runtime, check) is False and len(calls) == 1
    (runtime / "audit.jsonl").write_text("{}\n{}\n", encoding="utf-8")
    assert why.records_broken(runtime, check) is True and len(calls) == 2
