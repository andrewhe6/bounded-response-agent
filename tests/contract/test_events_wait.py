"""Events as they arrive (SPEED-2): on a system that serves agent contract 1.4.0 the watch waits for the next event
between scans instead of sleeping, an older system is scanned as before, and the conformance check measures a
waiting read."""

from __future__ import annotations

import asyncio
import threading
import time
from urllib.parse import urlsplit

from integrations.contract import conformance
from integrations.contract.client import ContractClient
from integrations.contract.scan import Scanner, waits_for_events
from integrations.contract.settings import ContractSettings
from notes_system import NotesSystem
from product.watch import Watch


def client_of(notes: NotesSystem, sent: list[str], version: str | None = None) -> ContractClient:
    def transport(method, url, headers, body):
        parts = urlsplit(url)
        route = parts.path + (f"?{parts.query}" if parts.query else "")
        sent.append(route)
        status, answer = notes.contract.handle(method, route, {"Authorization": "Bearer " + "r" * 32}, body)
        if version is not None and route == "/ready":
            answer = {**answer, "contract_version": version}  # an older system
        return status, answer
    return ContractClient(ContractSettings(system="notes", read_url="http://127.0.0.1:1", control_url="http://127.0.0.1:2",
                                           read_token_file=None, control_token_file=None),
                          transport=transport)


def test_which_versions_let_a_read_wait():
    assert [waits_for_events(version) for version in ("1.4.0", "1.5.2", "1.3.0", "2.0.0", "x", None)] == [
        True, True, False, False, False, False]


def test_a_scanner_waits_only_on_a_system_that_serves_1_4_0(monkeypatch):
    notes, sent = NotesSystem(read_token=None), []
    scanner = Scanner(manifest=type("M", (), {"system": "notes", "actions": [], "data": {}})())
    client = client_of(notes, sent)
    assert scanner.wait(client, 1) is False  # nothing scanned yet
    scanner.run_id, scanner.sequence, scanner.waits = notes.contract.run_id, 0, True
    notes.read("key-staff")
    began = time.monotonic()
    assert scanner.wait(client, 3) is True and time.monotonic() - began < 0.5  # an event is there: at once
    assert sent[-1] == "/events?after=0&limit=1&wait=3"
    scanner.sequence = notes.contract._sequence
    later = threading.Timer(0.3, lambda: notes.read("key-staff"))
    later.start()
    began = time.monotonic()
    assert scanner.wait(client, 9) is True and time.monotonic() - began < 2  # woken by the next one
    later.join()
    assert sent[-1].endswith("&wait=3")  # never past the client's own bound, within its timeout
    scanner.waits = False  # a 1.3.0 system: the watch sleeps between scans, as before
    assert scanner.wait(client, 2) is False and sent[-1].endswith("&wait=3")
    assert scanner.wait(lambda route: {}, 2) is False  # a plain reader can't wait


def test_the_watch_waits_only_where_its_scanner_can():
    class Plain:
        pass

    class Waiting:
        def __init__(self):
            self.calls = []

        def wait(self, reader, seconds):
            self.calls.append(seconds)
            return True

    watch = Watch.__new__(Watch)
    watch.enabled, watch.reader, watch.scanner = True, object(), Plain()
    assert asyncio.run(watch.wait_for_events(2)) is False
    watch.scanner = Waiting()
    assert asyncio.run(watch.wait_for_events(0.5)) is False  # less than a second left: the loop sleeps it
    assert asyncio.run(watch.wait_for_events(1.9)) is True and watch.scanner.calls == [1.9]
    watch.enabled = False
    assert asyncio.run(watch.wait_for_events(2)) is False


def test_the_system_check_measures_a_waiting_read():
    notes, sent = NotesSystem(read_token=None), []
    notes.read("key-staff")
    client = client_of(notes, sent)
    ready = client.read("/ready")
    found = conformance._waiting(client, ready)
    assert found.status == "OK" and "answers within its wait" in found.detail
    assert conformance._waiting(client, {**ready, "contract_version": "1.3.0"}) is None  # not asked of 1.3.0
