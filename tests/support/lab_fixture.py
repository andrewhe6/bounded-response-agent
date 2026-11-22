"""The vendored warehouse lab (tests/fixtures/warehouse_lab/) running in process, for offline tests.

From contract 3.0.0 the lab is three modules that import each other by name (`service`,
`components`, `traffic`), so they load from the fixture folder under those names. Each lab gets
its own token path and an in-memory request function, both restored after the test. No timer
runs: ambient business traffic advances only when a test calls `tick(labs)`.
"""

from copy import deepcopy
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

LAB_CODE = Path(__file__).resolve().parents[1] / "fixtures" / "warehouse_lab"
ROLES = ("orders", "workstation", "workstation-08", "gateway", "external", "inventory", "reporting")


def load_service(monkeypatch):
    """The fixture's `service` module; `components` and `traffic` import the same one."""
    monkeypatch.syspath_prepend(str(LAB_CODE))
    import service

    return service


def start_lab(tmp_path, monkeypatch):
    """Every lab service in memory, wired to each other: (service module, labs by role, request)."""
    service = load_service(monkeypatch)
    monkeypatch.setattr(service, "TOKEN_PATH", tmp_path / "private-control-token")
    labs = {name: service.make_service(name) for name in ROLES}

    def request(url, body=None, authenticated=False):
        parsed = urlsplit(url)
        role = parsed.hostname if parsed.hostname in labs else "orders"
        if body is None:
            return deepcopy(labs[role].get(parsed.path, parse_qs(parsed.query)))
        return deepcopy(labs[role].post(parsed.path, body, parsed.port == 8001))

    monkeypatch.setattr(service, "request", request)
    return service, labs, request


def tick(labs, count=1):
    """Run `count` ambient ticks on the current run, as the lab's own schedule would."""
    for _ in range(count):
        assert labs["orders"].traffic.tick(), "no active run for an ambient tick"
