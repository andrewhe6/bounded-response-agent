"""A drafted sign-in system, ready for the review."""

from __future__ import annotations
from datetime import datetime, timezone
from bounded_agent import systems
from attach_docker import home, notes_listener  # noqa: F401 - a fixture

NOW = lambda: datetime(2026, 11, 19, 21, 30, tzinfo=timezone.utc)  # noqa: E731


def drafted_signin(home) -> systems.Attached:
    """The sign-in app as attach leaves it after Q18a: drafted, watched, with no token yet."""
    from bounded_agent import draft as drafting
    from draft_client import signin_client

    project = home / "project"
    record = systems.Attached(system="signin", kind="compose", read_url="http://127.0.0.1:8780",
                              control_url="http://127.0.0.1:8780", project="signin-demo", directory=str(project),
                              files=[str(project / "compose.yaml")], service="signin", manifest="local", port=8001)
    systems.save(record)
    manifest, reference = drafting.draft(signin_client(home))
    drafting.write(record.folder, manifest, reference)
    systems.write_settings(record)
    return record
