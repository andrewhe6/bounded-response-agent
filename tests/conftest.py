"""Keep every test away from the developer's private settings, Bounded Response's real database, a lab
running on this computer and the server's own watch loop."""

import os
import tempfile
from pathlib import Path

# Before any instance module is imported: a private folder that doesn't exist, so nothing read
# at import time or by a subprocess a test starts comes from the developer's private files; and a
# runtime root of the tests' own, never the attached systems' (~/.bounded-response-runtime).
os.environ["BRA_CONFIG_DIR"] = str(Path(tempfile.gettempdir()) / "bra-tests-private-config-absent")
os.environ["BRA_RUNTIME_ROOT"] = str(Path(tempfile.gettempdir()) / "bra-tests-runtime-root")
# And a home of their own for the login entry (Q21c): a test never writes the user's login items.
os.environ["BRA_LOGIN_HOME"] = str(Path(tempfile.gettempdir()) / "bra-tests-login-home")
os.environ.pop("BRA_SYSTEM", None)
# Setup may take OpenAI's key from the shell (EASE-1): no test ever sees the developer's.
os.environ.pop("OPENAI_API_KEY", None)

import pytest  # noqa: E402

from integrations.contract import containers  # noqa: E402
from integrations.warehouse import deps as warehouse_deps  # noqa: E402
from product import integration_settings, investigation  # noqa: E402
from product.agent_store import AgentStore  # noqa: E402
from product.operations import SystemLock  # noqa: E402
from webapp import deps  # noqa: E402
from webapp.watch_wiring import WatchWiring  # noqa: E402

REAL_WATCH_LOOP = WatchWiring.start_watch_loop


@pytest.fixture(autouse=True)
def agent_environment():
    """`bounded-agent` sets its folder variables (BRA_*) in this process: each test ends with the
    ones it started with."""
    saved = {key: value for key, value in os.environ.items() if key.startswith("BRA_")}
    yield
    for key in [key for key in os.environ if key.startswith("BRA_") and key not in saved]:
        del os.environ[key]
    os.environ.update(saved)


@pytest.fixture(autouse=True)
def no_private_integration_settings(tmp_path_factory, monkeypatch):
    """Both private files read as absent: no test reads the real ones, or the key they name."""
    absent = tmp_path_factory.getbasetemp() / "private-settings-absent"
    monkeypatch.setattr(integration_settings, "INTEGRATIONS_PATH", absent / "integrations.toml")
    monkeypatch.setattr(investigation, "CONFIG_PATH", absent / "overrides.toml")


@pytest.fixture(autouse=True)
def private_agent_store(monkeypatch, tmp_path):
    """Each app a test creates gets its own empty in-memory store, never runtime/agent.sqlite3, and
    its system locks live in the test's own folder, never the one real instances share."""
    monkeypatch.setattr(deps, "open_store", AgentStore.in_memory)
    monkeypatch.setattr(deps, "system_lock", lambda connector, key: SystemLock(connector, key, tmp_path / "locks"))


@pytest.fixture(autouse=True)
def no_real_lab_or_watch_loop(monkeypatch):
    """The connector's reader refuses, as an unreachable lab would, so no test reads a lab on this
    computer; tests hand the watch the vendored lab's reader instead. No app starts its own watch
    loop either: tests tick the watch themselves (`real_watch_loop` lets one start it)."""
    def refused(path):
        raise ValueError("Warehouse read unavailable or malformed: tests never read a real lab.") from OSError()
    monkeypatch.setattr(warehouse_deps, "read_docker", refused)

    def no_engine(self, *arguments):  # OPT-3: a container-level control's readback reaches no Docker engine
        raise containers.ContainerProblem("Tests never reach a Docker engine.")
    monkeypatch.setattr(containers.Containers, "_docker", no_engine)
    monkeypatch.setattr(WatchWiring, "start_watch_loop", lambda self: None)


@pytest.fixture
def real_watch_loop(monkeypatch):
    monkeypatch.setattr(WatchWiring, "start_watch_loop", REAL_WATCH_LOOP)
