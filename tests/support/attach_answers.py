"""The answers a person gives when attach writes an adapter."""

from __future__ import annotations
from pathlib import Path
from bounded_agent import locate
from bounded_agent.ask import Asker
from attach_docker import FakeDocker, port
from attach_docker import home  # noqa: F401 - a fixture

ADMIN = "synthetic-app-admin-token-77aa1"
REQUEST = r"router: completed (?P<method>[A-Z]+) (?P<path>/\S*) for (?P<client>[0-9.]+):\d+, (?P<status>\d{3})"


def answers(tmp_path: Path, **more) -> dict:
    (tmp_path / "admin.token").write_text(ADMIN + "\n", encoding="utf-8")
    base = {
        "adapter": True, "system": "notes",
        "logs": [{"gelf": "api", "type_field": "kind", "patterns": [{"regex": REQUEST, "kind": "request"}],
                  "map": {"request": {"event_type": "web_request", "source_asset": "api", "outcome_field": "status",
                                      "outcomes": {"200": "allowed", "401": "denied"}, "business": True,
                                      "detail": {"path": "path", "status": "status"}}}}],
        "mission_requirement": "Staff can read their notes.",
        "actions": [{"name": "suspend_ops", "kind": "disable_account", "target": "ops", "disruption": 3,
                     "description": "Suspend the ops account.", "reversal": "restore_ops",
                     "apply": {"method": "PATCH", "url": "http://api:8000/admin/users/ops", "body": {"off": True}},
                     "lift": {"method": "PATCH", "url": "http://api:8000/admin/users/ops", "body": {"off": False}},
                     "state": {"method": "GET", "url": "http://api:8000/admin/users/ops", "field": "off",
                               "equals": True}}],
        "app_admin_token_file": str(tmp_path / "admin.token"), "started": False,
        "system_data": "synthetic"}  # REAL-1a: a test system's data is synthetic
    return {**base, **more}


def location(home, services=None):
    docker = FakeDocker(home / "project", services or {"api": [port(9)], "worker": []})
    return locate.resolve("notes-demo", Asker(interactive=False), runner=docker), docker
