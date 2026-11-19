"""One agent per system (O2, decision D22): its own runtime folder, its own port, a writer lease and
a system lock named for the system it is configured for.

Agents for two systems both write; a second agent for the same system observes only, whatever its
runtime folder; a runtime folder another connector's agent created is refused. Everything runs in
process over the kiosk (tests/fake_connector.py); the locks live in this test's own folder.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

import server
from fake_connector import KioskConnector, KioskSystem
from integrations.warehouse.connector import WarehouseConnector
from product import cli, paths
from product.agent_store import AgentStore
from product.operations import Lease, SystemLock, lease_name
from webapp import deps

REPO = Path(__file__).resolve().parents[1]


def agent(monkeypatch, runtime: Path, connector, port: int = 8000):
    """One agent: its connector, a store in its own runtime folder, its own port."""
    monkeypatch.setattr(deps, "open_store", lambda: AgentStore(runtime / "agent.sqlite3"))
    app = server.create_app(port=port, watch_loop=False, connector=connector)
    browser = TestClient(app, base_url=f"http://127.0.0.1:{port}")
    browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
    return app, browser


def writes(browser) -> tuple[bool, str | None]:
    autonomy = browser.get("/api/overview").json()["autonomy"]
    return autonomy["writes_allowed"], autonomy["write_refusal"]


def test_two_agents_for_two_systems_run_side_by_side(monkeypatch, tmp_path):
    # O2's done-when: one install, two systems, two runtime folders and two ports; both write.
    first, one = agent(monkeypatch, tmp_path / "kiosk-a", KioskConnector(KioskSystem("kiosk-a")), 8001)
    second, two = agent(monkeypatch, tmp_path / "kiosk-b", KioskConnector(KioskSystem("kiosk-b")), 8002)
    assert writes(one) == (True, None) and writes(two) == (True, None)
    assert (tmp_path / "kiosk-a" / "agent.sqlite3").is_file() and (tmp_path / "kiosk-b" / "agent.sqlite3").is_file()
    assert first.state.dashboard.lease.name != second.state.dashboard.lease.name
    # A second agent for system A, from a third runtime folder, observes only and says why.
    third, three = agent(monkeypatch, tmp_path / "kiosk-a-again", KioskConnector(KioskSystem("kiosk-a")), 8003)
    allowed, refusal = writes(three)
    assert allowed is False and refusal.startswith("Another agent on this computer writes to this system")
    assert three.get("/api/overview").json()["operations"]["lease"]["other_agent"] is True
    # Once the first agent stops, the second agent for system A may take over.
    first.state.dashboard.shutdown()
    assert writes(three) == (True, None)


def test_a_runtime_folder_serves_one_connector(monkeypatch, tmp_path):
    folder = tmp_path / "runtime"
    agent(monkeypatch, folder, KioskConnector(KioskSystem("kiosk-a")))
    monkeypatch.setattr(deps, "open_store", lambda: AgentStore(folder / "agent.sqlite3"))
    with pytest.raises(ValueError, match="belongs to the kiosk connector's agent.*BRA_RUNTIME_DIR"):
        server.create_app(watch_loop=False, connector=WarehouseConnector())
    store = AgentStore(folder / "agent.sqlite3")
    assert store.bind_connector("kiosk") and store.available
    assert not store.bind_connector("warehouse") and not store.available
    # The setup checker says so too, reading the store without changing it.
    import importlib.util
    spec = importlib.util.spec_from_file_location("check_setup", REPO / "tools" / "check_setup.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    before = (folder / "agent.sqlite3").read_bytes()
    result = checker.check_store(folder / "agent.sqlite3", connector="warehouse")
    assert result.status == "FAIL" and "belongs to the kiosk connector's agent" in result.detail
    assert "--runtime-dir" in result.fix and checker.check_store(folder / "agent.sqlite3", "kiosk").status == "OK"
    assert (folder / "agent.sqlite3").read_bytes() == before


def test_the_system_lock_excludes_a_second_holder_until_released(tmp_path):
    locks = tmp_path / "locks"
    first, second = SystemLock("kiosk", "memory:a", locks), SystemLock("kiosk", "memory:a", locks)
    other = SystemLock("kiosk", "memory:b", locks)
    assert first.acquire() and first.acquire()  # holding it again is a no-op
    assert not second.acquire() and other.acquire()
    first.release()
    assert second.acquire() and not first.acquire()
    second.release(), other.release()
    assert "memory:a" not in "".join(path.name for path in locks.iterdir())  # only a digest names the system
    # Leases on two stores for one system: the second is locked out and says so.
    one = Lease(AgentStore(tmp_path / "a.sqlite3"), name=lease_name("kiosk", "memory:a"),
                lock=SystemLock("kiosk", "memory:a", locks))
    two = Lease(AgentStore(tmp_path / "b.sqlite3"), name=lease_name("kiosk", "memory:a"),
                lock=SystemLock("kiosk", "memory:a", locks))
    assert one.hold() and not two.hold() and two.view()["other_agent"] is True
    one.release()
    assert two.hold() and two.view()["other_agent"] is False


def test_the_runtime_folder_follows_bra_runtime_dir(tmp_path, monkeypatch):
    monkeypatch.delenv(paths.RUNTIME_ENV, raising=False)
    assert paths.runtime_dir() == REPO / "runtime" and paths.runtime_hint() == "runtime/"
    monkeypatch.setenv(paths.RUNTIME_ENV, str(tmp_path / "rt"))
    assert paths.runtime_dir() == tmp_path / "rt" and paths.runtime_hint() == f"BRA_RUNTIME_DIR ({tmp_path / 'rt'})"
    # A fresh interpreter keeps its store and journals in the folder the variable names.
    shown = subprocess.run(
        [sys.executable, "-c", "from product import agent_store, runtime_store; "
                               "print(agent_store.DEFAULT_PATH); print(runtime_store.RUNTIME_DIR)"],
        cwd=REPO, capture_output=True, text=True, timeout=60,
        env={**__import__("os").environ, paths.RUNTIME_ENV: str(tmp_path / "rt")})
    assert shown.returncode == 0, shown.stderr
    assert shown.stdout.splitlines() == [str(tmp_path / "rt" / "agent.sqlite3"), str(tmp_path / "rt")]


def test_bra_serve_takes_both_folders_and_the_port(tmp_path, monkeypatch):
    monkeypatch.delenv(paths.ENV, raising=False)
    monkeypatch.delenv(paths.RUNTIME_ENV, raising=False)
    served = []
    monkeypatch.setattr(server, "main", lambda argv: served.append(argv))
    assert cli.main(["serve", "--port", "8124", "--config-dir", str(tmp_path / "conf-b"),
                     "--runtime-dir", str(tmp_path / "runtime-b")]) == 0
    assert served == [["--port", "8124"]]
    assert paths.config_dir() == (tmp_path / "conf-b").resolve()
    assert paths.runtime_dir() == (tmp_path / "runtime-b").resolve()
