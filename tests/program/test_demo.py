"""`bounded-agent demo` (USE-1, D43, D67): the vendored sign-in app on loopback, attached with the manifest this
build ships, a burst of failed sign-ins from a test client, and a stop that removes what the demo wrote. The app
runs in this process on free loopback ports; no instance, Docker or model is started."""

from __future__ import annotations

import hashlib
import json
import socket
import threading
from pathlib import Path

from bounded_agent import agents, attach, demo, identities, systems
from bounded_agent.ask import Asker
from attach_docker import FakeDocker
from attach_docker import home  # noqa: F401 - a fixture

REPO = Path(__file__).resolve().parents[2]


def _free() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_the_vendored_app_is_the_labs_bytes():
    """The wheel's copy and the tests' copy are the same tag's bytes, as SOURCE.json pins them."""
    folder = REPO / "bounded_agent" / "demo_app"
    source = json.loads((folder / "SOURCE.json").read_text(encoding="utf-8"))
    raw = (folder / "signin.py").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == source["sha256_lf"]["signin.py"]
    fixture = REPO / "tests" / "fixtures" / "signin"
    assert source == json.loads((fixture / "SOURCE.json").read_text(encoding="utf-8"))
    assert raw == (fixture / "signin.py").read_bytes().replace(b"\r\n", b"\n")


def test_the_demo_runs_attaches_with_the_shipped_manifest_and_stops(home, monkeypatch):
    contract, web = _free(), _free()
    monkeypatch.setattr(demo, "CONTRACT_PORT", contract)
    monkeypatch.setattr(demo, "WEB_PORT", web)
    monkeypatch.setattr(demo, "URL", f"http://127.0.0.1:{contract}")
    threads = []

    def launch(say):
        thread = threading.Thread(target=demo.serve, args=(contract, web), daemon=True)
        thread.start()
        threads.append(thread)
        return attach.wait_ready(demo.URL, sleep=lambda seconds: __import__("time").sleep(0.1), seconds=50)

    def attach_it(url, asker, say, name):
        return attach.attach(url, asker, say=say, name=name, runner=FakeDocker(home / "elsewhere", {"web": []}),
                             start=lambda record, port=None: agents.Status(True, 8001, "running"))
    said = []
    status = demo.start(said.append, asker=Asker(interactive=False), attach_it=attach_it, launch=launch,
                        status=lambda record: agents.Status(True, 8001, "running"))
    text = "\n".join(said)
    assert status == 0, text
    record = systems.load("signin")
    assert (record.manifest, record.control_via, record.read_url) == ("committed", "http", demo.URL)
    assert record.autostart is False and "Give the system the tokens" not in text
    tokens = [(identities.secrets_folder(record) / name).read_text(encoding="utf-8").strip() for name in identities.TOKENS]
    assert all(token not in text for token in tokens)  # never shown
    assert "[ OK ] GET /ready" in text and "Dashboard: http://127.0.0.1:8001" in text
    said = []
    assert demo.attack(said.append, count=3, every=0) == 0
    assert said[-1].startswith("3 failed sign-ins as dana from the test client 198.51.100.7: 3 denied")
    said = []
    assert demo.stop(said.append, sleep=lambda seconds: __import__("time").sleep(0.1)) == 0
    threads[0].join(10)
    assert not threads[0].is_alive() and not demo.running()
    assert systems.load("signin") is None and not (home / "conf" / "systems" / "signin").exists()
    assert not demo.folder().exists() and said[-1] == "The demo's sign-in app is stopped."


def test_the_demo_leaves_another_signin_alone(home):
    systems.save(systems.Attached(system="signin", kind="compose", read_url="http://127.0.0.1:8780",
                                  control_url="http://127.0.0.1:8780", project="signin-demo"))
    said = []
    assert demo.start(said.append, asker=Asker(interactive=False)) == 1
    assert "attached already, at signin-demo" in said[-1]
    said = []
    demo.stop(said.append)
    assert systems.load("signin") is not None and "it is left alone" in said[0]
