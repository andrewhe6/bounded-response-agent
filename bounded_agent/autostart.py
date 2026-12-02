"""Start the instances at login (Q21c, decision D40): one per-user entry while any system wants it.

    bounded-agent autostart on|off SYSTEM     whether this system's instance starts when you log in
    bounded-agent start --at-login            what the entry runs: each such system's instance

Attach asks "Start this instance when you log in? [Y/n]" (`--yes` takes yes; answers-file key
`autostart`), and the answer is kept in the system's record. While any attached system has it on,
one entry in this user's own login items runs `bounded-agent start --at-login`, naming the installed
program by its absolute path; it needs no administrator rights and is removed when no system wants
it (the last `autostart off`, or `detach`). A disabled instance starts disabled: its store keeps that.

- Windows: `bounded-agent.cmd` in the user's Startup folder.
- macOS: `~/Library/LaunchAgents/<LABEL>.plist`, with `RunAtLoad`.
- Linux and others: `~/.config/autostart/bounded-agent.desktop` (the freedesktop autostart folder).
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Callable, Mapping
from xml.sax.saxutils import escape

from bounded_agent import private, systems

LABEL = "org.bounded-response.agent"
NAME = "bounded-agent"
HOME_ENV = "BRA_LOGIN_HOME"  # another home whose login items this writes (the tests')


def program() -> list[str]:
    """The installed program by its absolute path; a clone's Python and module otherwise."""
    found = shutil.which(NAME)
    if found:
        return [str(Path(found).resolve())]
    return [str(Path(sys.executable).resolve()), "-m", "bounded_agent"]


def entry_path(home: Path | None = None, platform: str | None = None, environ: Mapping[str, str] | None = None) -> Path:
    environ = os.environ if environ is None else environ
    other = environ.get(HOME_ENV)
    home = Path(home or other or Path.home())
    platform = platform or sys.platform
    if platform == "win32":
        appdata = Path((None if other else environ.get("APPDATA")) or home / "AppData" / "Roaming")
        return appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / f"{NAME}.cmd"
    if platform == "darwin":
        return home / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    return home / ".config" / "autostart" / f"{NAME}.desktop"


def entry_text(command: list[str], platform: str | None = None) -> str:
    platform = platform or sys.platform
    if platform == "win32":
        quoted = " ".join(f'"{part}"' for part in command)
        return f"@echo off\r\nrem Written by bounded-agent: starts the attached systems' instances at login.\r\n" \
               f"start \"\" /min {quoted} start --at-login\r\n"
    if platform == "darwin":
        arguments = "".join(f"\n    <string>{escape(part)}</string>" for part in [*command, "start", "--at-login"])
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                '<plist version="1.0">\n<dict>\n'
                f"  <key>Label</key>\n  <string>{LABEL}</string>\n"
                f"  <key>ProgramArguments</key>\n  <array>{arguments}\n  </array>\n"
                "  <key>RunAtLoad</key>\n  <true/>\n</dict>\n</plist>\n")
    quoted = " ".join('"' + part.replace("\\", "\\\\").replace('"', '\\"') + '"' for part in command)
    return ("[Desktop Entry]\nType=Application\nName=Bounded Response\n"
            "Comment=Starts the attached systems' instances at login\n"
            f"Exec={quoted} start --at-login\nX-GNOME-Autostart-enabled=true\nNoDisplay=true\n")


def wanted() -> list[str]:
    return [record.system for record in systems.attached() if record.autostart]


def sync(say: Callable[[str], None] = print, *, home: Path | None = None, platform: str | None = None,
         environ: dict | None = None, command: list[str] | None = None) -> bool:
    """Write the login entry while any system wants it, and remove it when none does; True when it exists."""
    path = entry_path(home, platform, environ)
    if wanted():
        text = entry_text(command or program(), platform)
        try:
            same = path.read_text(encoding="utf-8") == text
        except OSError:
            same = False
        if not same:
            private.write(path, text, replace=True, mode=0o644)
            say(f"The instances start when you log in ({path}).")
        return True
    if path.exists():
        path.unlink()
        say(f"No attached system starts at login any more: removed {path}.")
    return False


def set_for(system: str, on: bool, say: Callable[[str], None] = print, **options) -> int:
    record = systems.load(system)
    if record is None:
        say(f"{system} isn't attached (bounded-agent list).")
        return 1
    record.autostart = on
    systems.save(record)
    say(f"{system}'s instance {'starts' if on else 'no longer starts'} when you log in.")
    sync(say, **options)
    return 0


def start_all(say: Callable[[str], None] = print, *, start=None) -> int:
    """`bounded-agent start --at-login`: each system that wants it; a disabled one starts disabled."""
    from bounded_agent import agents

    start = start or agents.start
    failed = 0
    for record in systems.attached():
        if not record.autostart or record.mode == "container":
            continue
        state = start(record)
        say(f"{record.system}: {state.url if state.running else state.detail}")
        failed += 0 if state.running else 1
    return 1 if failed else 0
