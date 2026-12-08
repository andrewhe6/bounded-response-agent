"""Watch the watcher (FINAL-04): an instance that stopped without a clean stop can't say so itself. Its local API token
stays in its runtime folder (a clean stop removes it), so the hub, which looks each minute, and `start`, before it
starts one again, say it once through the system's notification channels (FINAL-03), and `status` and the hub's page
show it. Folders are this test's own; nothing runs or listens."""

from __future__ import annotations

import os
import time

import pytest

from bounded_agent import agents, hub, systems, terminal
from product import paths
from product.notify import Notifier, NotifySettings

RECORD = systems.Attached(system="kiosk", kind="url", read_url="http://127.0.0.1:8780",
                          control_url="http://127.0.0.1:8780")


@pytest.fixture
def folders(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path / "conf"))
    monkeypatch.setenv(paths.RUNTIME_ROOT_ENV, str(tmp_path / "runtime"))
    return tmp_path


def left_token(system: str, age: float) -> int:
    """The token a run that ended without a clean stop left, `age` seconds old; its time in ns."""
    folder = agents.runtime(system)
    folder.mkdir(parents=True, exist_ok=True)
    token = folder / agents.TOKEN
    token.write_text("synthetic-token-0123456789\n", encoding="utf-8")
    then = time.time() - age
    os.utime(token, (then, then))
    return token.stat().st_mtime_ns


def recorder(sent: list) -> Notifier:
    return Notifier(NotifySettings(desktop=True), "kiosk", None,
                    send=lambda channel, notes, more: sent.extend(item.view() for item in notes))


def test_a_token_left_behind_is_said_once_until_another_run_leaves_one(folders):
    assert agents.unclean(RECORD) is None  # no token: it stopped cleanly, or never ran
    left_token("kiosk", 30)
    assert agents.unclean(RECORD) is None  # too new: it may be starting
    stamp = left_token("kiosk", 600)
    assert agents.unclean(RECORD) == stamp
    sent: list = []
    said: list = []
    assert agents.notice_unclean(RECORD, said.append, notifier=recorder(sent)) is True
    (note,) = sent
    assert note["kind"] == "not_answering" and "stopped without a clean stop" in note["words"]
    assert "synthetic-token" not in str(note) and said == ["kiosk: its instance stopped without a clean stop (notified)"]
    assert agents.notice_unclean(RECORD, said.append, notifier=recorder(sent)) is False and len(sent) == 1
    left_token("kiosk", 300)  # another run, another token
    assert agents.notice_unclean(RECORD, said.append, notifier=recorder(sent)) is True and len(sent) == 2
    # With no channels set up it is still said where someone looks.
    left_token("kiosk", 200)
    assert agents.notice_unclean(RECORD, said.append) is True
    assert said[-1] == "kiosk: its instance stopped without a clean stop"
    # An instance in a container keeps its runtime folder there: its engine says more.
    assert agents.unclean(systems.Attached(**{**RECORD.__dict__, "mode": "container"})) is None


def test_the_hub_looks_at_every_attached_system_and_status_says_it(folders, monkeypatch):
    systems.save(RECORD)
    other = systems.Attached(**{**RECORD.__dict__, "system": "till"})
    systems.save(other)
    left_token("kiosk", 600)
    assert hub.look_at_instances() == ["kiosk"] and hub.look_at_instances() == []
    row = hub.describe(RECORD, None)
    assert row["unclean"] is True and row["health"] is None
    assert hub.describe(other, None)["unclean"] is False
    said: list = []
    terminal.status(said.append, connect=lambda record: None)
    assert "  its last run ended without a clean stop: start it again (bounded-agent start kiosk)" in said
    assert not any("start it again (bounded-agent start till)" in line for line in said)
