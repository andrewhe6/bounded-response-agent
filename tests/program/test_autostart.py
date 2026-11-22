"""Start at login (Q21c, decision D40): one per-user entry while any attached system wants it.

Each platform's entry is written in a temporary home and nowhere else, names the program by its
absolute path and runs `start --at-login`; it is removed with the last system that wants it (the
last `autostart off`, or `detach`). `start --at-login` starts each such system's instance.
"""

from __future__ import annotations

import plistlib

import pytest

from bounded_agent import agents, autostart, detach, systems
from bounded_agent.ask import Asker
from attach_docker import record_for
from attach_docker import home  # noqa: F401 - a fixture

PROGRAM = ["/opt/agent/bin/bounded-agent"]


def files(root):
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


@pytest.mark.parametrize("platform,where", [
    ("win32", "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup/bounded-agent.cmd"),
    ("darwin", "Library/LaunchAgents/org.bounded-response.agent.plist"),
    ("linux", ".config/autostart/bounded-agent.desktop"),
])
def test_each_platforms_entry_is_written_in_the_home_and_removed_with_the_last_system(home, platform, where):
    user = home / "user-home"
    user.mkdir()
    options = dict(home=user, platform=platform, environ={}, command=PROGRAM)
    first, second = record_for(home, "notes"), record_for(home, "portal")
    for record in (first, second):
        systems.save(record)
    said = []
    assert autostart.sync(said.append, **options) is False and files(user) == []  # nobody wants it yet
    assert autostart.set_for("notes", True, said.append, **options) == 0
    assert autostart.set_for("portal", True, said.append, **options) == 0
    assert files(user) == [where]
    text = (user / where).read_text(encoding="utf-8")
    if platform == "darwin":
        plist = plistlib.loads((user / where).read_bytes())
        assert plist["ProgramArguments"] == [*PROGRAM, "start", "--at-login"] and plist["RunAtLoad"] is True
    else:
        assert f'"{PROGRAM[0]}" start --at-login' in text
    assert autostart.set_for("notes", False, said.append, **options) == 0 and files(user) == [where]  # portal wants it
    assert autostart.set_for("portal", False, said.append, **options) == 0 and files(user) == []
    assert any("removed" in line for line in said)


def test_attach_asks_and_detach_removes_the_entry(home, monkeypatch):
    user = home / "user-home"
    monkeypatch.setenv(autostart.HOME_ENV, str(user))
    record = record_for(home)
    record.autostart = True
    systems.save(record)
    assert autostart.sync(lambda text: None) is True and len(files(user)) == 1
    monkeypatch.setattr(agents, "stop", lambda record: agents.Status(False, None, "not running"))
    monkeypatch.setattr("bounded_agent.terminal.connect", lambda record, **options: None)
    assert detach.detach("notes", Asker({"remove": True}, interactive=False), lambda text: None) == 0
    assert files(user) == []  # the last system that wanted it is gone


def test_start_at_login_starts_each_agent_that_wants_it(home):
    for name, wants in (("notes", True), ("portal", False)):
        record = record_for(home, name)
        record.autostart = wants
        systems.save(record)
    started, said = [], []
    assert autostart.start_all(said.append, start=lambda record: started.append(record.system)
                               or agents.Status(True, 8001, "running")) == 0
    assert started == ["notes"] and said == ["notes: http://127.0.0.1:8001"]
