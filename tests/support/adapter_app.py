"""A small app behind the adapter template, and the template loaded in process."""

from __future__ import annotations
import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEMPLATE = REPO / "templates" / "adapter"
READ, CONTROL, ADMIN = "wiki-read-token-0123456789", "wiki-control-token-0123456789", "wiki-admin-token-0123456789"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


adapter_module = load(TEMPLATE / "adapter.py", "adapter_template")


class App:
    """A fake app's admin API and health URLs: what the adapter may call."""

    def __init__(self):
        self.calls, self.denied, self.disabled, self.up = [], False, False, {"web": True, "exporter": True}
        self.limits, self.bodies, self.refuse_lift = {}, [], False  # FIX-4: the sign-in limits, by client

    def __call__(self, *, method, url, token, body=None, timeout=5):
        self.calls.append((method, url, token))
        self.bodies.append(body)
        if url.endswith("/healthz"):
            service = "web" if "web:" in url else "exporter"
            return (200 if self.up[service] else 503), None
        if token != ADMIN:
            return 401, None
        if url == "http://web:8080/admin/login-limits" and method == "POST":
            self.limits[body["client"]] = body["per_minute"]
            return 201, None
        if url.startswith("http://web:8080/admin/login-limits/"):
            client = url.rsplit("/", 1)[1]
            if method == "DELETE":
                if self.refuse_lift:
                    return 503, None
                self.limits.pop(client, None)
                return 204, None
            return 200, {"limited": client in self.limits}
        if url.endswith("/backup-job/deny"):
            self.denied = True
        elif url.endswith("/backup-job/allow"):
            self.denied = False
        elif url.endswith("/backup-job"):
            return 200, {"denied": self.denied}
        elif url.endswith("/editor-17/disable"):
            return 500, None  # the app refuses
        elif url.endswith("/editor-17"):
            return 200, {"disabled": self.disabled}
        elif url.endswith("/probes/export"):
            return 200, {"outcome": "denied" if self.denied else "allowed"}
        elif url.endswith("/admin/restart"):
            return 204, None
        return 200, None


def write(log: Path, *entries, raw: str = ""):
    with log.open("a", encoding="utf-8", newline="\n") as target:
        target.write("".join(json.dumps(entry) + "\n" for entry in entries) + raw)
