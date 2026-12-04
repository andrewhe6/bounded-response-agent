"""Bounded storage (RUN-1), offline.

Incidents and requests are pruned by count and age, never an open incident or a request that still waits; the
journals rotate by size with the chain carried into the next file, and the check reads every kept file and finds one
removed or edited by hand; `agent.log` rotates while the instance writes it; each limit is a `[storage]` setting, and
`status` and the dashboard show each part's size.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from product import chain, integration_settings, paths, runtime_store, storage
from product.agent_store import AgentStore
from product.integration_settings import StorageSettings
from product.runtime_store import RuntimeJournal

NOW = datetime.now(timezone.utc)


def audit(number: int) -> dict:
    return {"audit_id": f"AUD-{number:04d}", "created_at": "2026-12-04T12:00:00+00:00", "event_type": "note",
            "subject_id": f"S-{number}", "details": "x" * 200}


@pytest.fixture
def private(tmp_path, monkeypatch):
    folder = tmp_path / "private"
    folder.mkdir()
    monkeypatch.setenv(paths.ENV, str(folder))
    return folder


# ----- the settings -----

def test_the_storage_table_loads_with_its_defaults_and_refuses_what_is_out_of_range(tmp_path):
    path = tmp_path / "integrations.toml"
    path.write_text('[contract]\nbase_url = "http://127.0.0.1:1"\n', encoding="utf-8")
    assert integration_settings.load_storage_settings(path) == StorageSettings()
    path.write_text('[contract]\n[storage]\nincidents_kept = 50\njournal_files = 2\n', encoding="utf-8")
    found = integration_settings.load_storage_settings(path)
    assert (found.incidents_kept, found.journal_files, found.log_files) == (50, 2, 3)
    for bad in ("incidents_kept = 5", "journal_megabytes = 0", "log_files = 1.5", "unknown = 1"):
        path.write_text(f"[contract]\n[storage]\n{bad}\n", encoding="utf-8")
        with pytest.raises(ValueError, match=r"\[storage\]"):
            integration_settings.load_storage_settings(path)
        with pytest.raises(ValueError):  # a bad [storage] table makes the whole file invalid
            integration_settings.connector_table(path)
    assert integration_settings.storage_settings(tmp_path) == StorageSettings()  # invalid: the defaults


def test_the_settings_in_force_are_read_again_once_the_file_changes(tmp_path):
    path = tmp_path / "integrations.toml"
    path.write_text("[contract]\n[storage]\nlog_files = 4\n", encoding="utf-8")
    assert integration_settings.storage_settings(tmp_path).log_files == 4
    path.write_text("[contract]\n[storage]\nlog_files = 7\n", encoding="utf-8")
    stamp = path.stat().st_mtime_ns + 10_000_000
    import os
    os.utime(path, ns=(stamp, stamp))
    assert integration_settings.storage_settings(tmp_path).log_files == 7


# ----- the store -----

def incident(number: int, *, status: str = "closed", days_ago: float = 0) -> dict:
    at = (NOW - timedelta(days=days_ago) + timedelta(seconds=number)).isoformat()
    return {"incident_id": f"INC-{number}", "run_id": "r" * 24, "status": status, "opened_at": at,
            "closed_at": at if status == "closed" else None}


def test_closed_incidents_go_by_count_and_age_and_an_open_one_never_does():
    store = AgentStore.in_memory()
    store.limits = StorageSettings(incidents_kept=3, incident_days=30)
    store.save_incident(incident(0, status="open", days_ago=400))  # open: kept whatever its age
    store.save_incident(incident(1, days_ago=40))                  # closed and older than 30 days
    for number in range(2, 7):
        store.save_incident(incident(number))
        store.add_incident_step(f"INC-{number}", {"at": NOW.isoformat(), "text": "a step"})
    kept = [item["incident_id"] for item in store.incidents()]
    assert kept == ["INC-6", "INC-5", "INC-4", "INC-0"]
    assert store.incident_steps("INC-2") == [] and store.incident_steps("INC-6") != []
    counts = store.counts()
    assert counts["incidents"] == 4 and counts["incident_steps"] == 3


def test_settled_requests_go_by_count_and_age_and_one_that_waits_never_does():
    store = AgentStore.in_memory()
    store.limits = StorageSettings(requests_kept=2, request_days=30)

    def request(number: int, state: str) -> None:
        assert store.save_request({"action_id": f"OP-{number:012d}", "operation": "block_client",
                                   "target": f"198.51.100.{number}", "connector": "kiosk"}, state)

    request(1, "approval")          # waits: never pruned
    for number in range(2, 6):
        request(number, "rejected")
    left = {item["action_id"]: item["state"] for item in store.requests(limit=50)}
    assert left == {"OP-000000000005": "rejected", "OP-000000000004": "rejected", "OP-000000000001": "approval"}
    # by age: a settled request older than its days goes at the next prune, at start or as one is saved
    assert store.prune(NOW + timedelta(days=31)) == {"incidents": 0, "requests": 2}
    assert [item["action_id"] for item in store.requests(limit=50)] == ["OP-000000000001"]


def test_the_undos_offered_of_one_run_are_bounded():
    store = AgentStore.in_memory()
    store.limits = StorageSettings(seen_events_kept=3)
    for number in range(6):
        store.add_offered("r" * 24, f"key-{number}")
    assert len(store.load_offered("r" * 24)) == 3


def test_the_watch_keeps_the_newest_of_its_own_events_by_their_place_in_the_run():
    from product.watch_scan import _sequence
    found = sorted({"evt-000010", "evt-000002", "evt-000101", "odd"}, key=_sequence)
    assert found == ["odd", "evt-000002", "evt-000010", "evt-000101"]


# ----- the journals -----

def rotating(tmp_path, monkeypatch, files: int = 2) -> RuntimeJournal:
    monkeypatch.setattr(runtime_store, "MEGABYTE", 1024)  # a "megabyte" of 1 KiB: four lines a file
    return RuntimeJournal(tmp_path / "runtime", StorageSettings(journal_megabytes=1, journal_files=files))


def test_a_journal_rotates_by_size_and_its_chain_goes_on_in_the_next_file(tmp_path, monkeypatch, private):
    journal = rotating(tmp_path, monkeypatch, files=5)
    for number in range(1, 11):
        journal.append("audit", audit(number))
    folder = journal.directory
    rotated = chain.rotated_files(folder / "audit.jsonl")
    assert [generation for generation, _ in rotated] == list(range(len(rotated))) and len(rotated) >= 2
    last = rotated[-1][1].name
    first_line = json.loads((folder / "audit.jsonl").read_text(encoding="utf-8").splitlines()[0])
    previous = json.loads(chain.head_path(folder / last).read_text(encoding="utf-8"))
    assert first_line["prev"] == previous["head"] != chain.GENESIS  # the chain carries over
    verdict = journal.verify("audit")
    assert verdict.status == "intact" and verdict.count == 10 and f"{len(rotated)} rotated files kept" in verdict.detail
    assert [item["audit_id"] for item in journal.tail("audit", 5)] == [f"AUD-{n:04d}" for n in (10, 9, 8, 7, 6)]
    assert journal.sizes()["audit"]["files"] == len(rotated) + 1


def test_only_the_newest_rotated_files_stay_and_the_check_says_how_many_went(tmp_path, monkeypatch, private):
    journal = rotating(tmp_path, monkeypatch, files=2)
    for number in range(1, 26):
        journal.append("audit", audit(number))
    rotated = chain.rotated_files(journal.directory / "audit.jsonl")
    assert len(rotated) == 2
    verdict = journal.verify("audit")
    assert verdict.status == "intact", verdict
    assert "removed by rotation" in verdict.detail and verdict.count < 25


@pytest.mark.parametrize("damage,where", [
    (lambda folder: (folder / "audit.000001.jsonl").unlink(), "audit.000001.jsonl"),
    (lambda folder: (folder / "audit.000000.jsonl").write_text(
        (folder / "audit.000000.jsonl").read_text(encoding="utf-8").replace("S-2", "S-9"), encoding="utf-8"),
     "audit.000000.jsonl"),
    (lambda folder: replaced(folder, "audit.000001", "audit.000000"), "audit.000001.jsonl"),
])
def test_a_kept_file_removed_edited_or_replaced_is_a_break(tmp_path, monkeypatch, private, damage, where):
    journal = rotating(tmp_path, monkeypatch, files=5)
    for number in range(1, 11):
        journal.append("audit", audit(number))
    damage(journal.directory)
    verdict = journal.verify("audit")
    assert verdict.status == "broken" and where in verdict.where, verdict


def replaced(folder: Path, name: str, other: str) -> None:
    """A kept file and its head, replaced by another intact one: each verifies alone, but the chain doesn't go on."""
    for suffix in (".jsonl", ".head"):
        (folder / f"{name}{suffix}").write_bytes((folder / f"{other}{suffix}").read_bytes())


def test_a_rotated_files_verdict_is_kept_while_it_is_unchanged(tmp_path, monkeypatch, private):
    journal = rotating(tmp_path, monkeypatch, files=5)
    for number in range(1, 11):
        journal.append("audit", audit(number))
    checked = []
    original = chain.verify_file
    monkeypatch.setattr(chain, "verify_file", lambda *args: checked.append(args[0].name) or original(*args))
    first = journal.verify("audit")
    rotated = len(checked) - 1
    assert rotated >= 2 and journal.verify("audit") == first
    assert len(checked) == rotated + 2  # the second check read only the current file again
    monkeypatch.setattr(chain, "_checked", {f"other-{n}": ((), first) for n in range(300)})
    assert journal.verify("audit") == first and len(chain._checked) == rotated  # past its bound it starts over


def test_a_rotated_file_that_cant_be_removed_stays_outside_the_chain(tmp_path, monkeypatch, private):
    journal = rotating(tmp_path, monkeypatch, files=1)
    original = Path.unlink

    def stuck(self, *args, **kwargs):
        if ".0000" in self.name:
            raise PermissionError("held by another program")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", stuck)
    for number in range(1, 13):
        journal.append("audit", audit(number))
    assert len(chain.rotated_files(journal.directory / "audit.jsonl")) > 1  # left behind, never read
    assert journal.verify("audit").status == "intact"


def test_rotation_without_a_private_folder_keeps_an_unsigned_chain(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path / "absent"))
    journal = rotating(tmp_path, monkeypatch, files=10)
    for number in range(1, 9):
        journal.append("audit", audit(number))
    verdict = journal.verify("audit")
    assert verdict.status == "unsigned" and verdict.count == 8


def test_a_journal_from_before_the_chain_rotates_and_its_lines_stay_counted(tmp_path, monkeypatch, private):
    folder = tmp_path / "runtime"
    folder.mkdir()
    (folder / "audit.jsonl").write_text("".join(json.dumps(audit(n)) + "\n" for n in (1, 2, 3, 4)), encoding="utf-8")
    journal = rotating(tmp_path, monkeypatch)
    journal.append("audit", audit(5))
    assert journal.verify("audit").status == "intact"
    assert [item["audit_id"] for item in journal.tail("audit", 3)] == ["AUD-0005", "AUD-0004", "AUD-0003"]


# ----- agent.log -----

def test_the_log_rotates_past_its_size_and_keeps_the_newest_files(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "MEGABYTE", 10)
    log = tmp_path / "agent.log"
    limits = StorageSettings(log_megabytes=1, log_files=2)
    log.write_text("short\n", encoding="utf-8")
    assert not storage.rotate_log(log, limits)
    for number in range(4):
        log.write_text(f"run {number}: a line longer than ten bytes\n", encoding="utf-8")
        assert storage.rotate_log(log, limits)
        assert log.read_bytes() == b""
    assert [each.name for each in storage.rotated_logs(log)] == ["agent.1.log", "agent.2.log"]
    assert (tmp_path / "agent.1.log").read_text(encoding="utf-8").startswith("run 3")
    assert (tmp_path / "agent.2.log").read_text(encoding="utf-8").startswith("run 2")


CHILD = """
import sys
from pathlib import Path
from product import storage
from product.integration_settings import StorageSettings
log = Path(sys.argv[1])
storage.MEGABYTE = 10
assert storage.adopt_log(log)
print("x" * 40, flush=True)
assert storage.rotate_log(log, StorageSettings(log_megabytes=1, log_files=3))
print("after the rotation", flush=True)
print("an error line", file=sys.stderr, flush=True)
"""


def test_an_instance_writes_on_at_the_start_of_its_emptied_log(tmp_path):
    """The parent hands the instance agent.log as its output, as `bounded-agent start` does; once the instance adopts
    it, the log is emptied in place under it, on Windows too, and its next lines start the new file."""
    log = tmp_path / "agent.log"
    root = Path(__file__).resolve().parents[2]
    with log.open("ab") as output:
        subprocess.run([sys.executable, "-c", CHILD, str(log)], stdout=output, stderr=subprocess.STDOUT,
                       cwd=root, check=True, timeout=60)
    assert log.read_text(encoding="utf-8").splitlines() == ["after the rotation", "an error line"]
    assert "x" * 40 in (tmp_path / "agent.1.log").read_text(encoding="utf-8")


# ----- the sizes -----

def test_usage_says_each_parts_size_and_the_limits(tmp_path, monkeypatch, private):
    folder = tmp_path / "runtime"
    store = AgentStore(folder / "agent.sqlite3")
    store.save_incident(incident(1))
    journal = rotating(tmp_path, monkeypatch)
    for number in range(1, 9):
        journal.append("audit", audit(number))
    (folder / "agent.log").write_bytes(b"started\n")
    found = storage.usage(folder, StorageSettings())
    assert set(found["parts"]) == {"store", "reports", "audit", "log"}
    audit_files = found["parts"]["audit"]["files"]
    assert audit_files == 3 and found["parts"]["store"]["bytes"] > 0
    assert found["parts"]["reports"] == {"bytes": 0, "files": 0}
    line = storage.usage_line(found)
    assert line.startswith("store ") and "audit " in line and "(3 files)" in line and "log 8 B" in line
    assert found["limits"]["journal"] == "10 MB a file, 5 rotated files kept"
    store.close()
    assert storage.amount(1536) == "1.5 KB" and storage.amount(3 << 30) == "3.0 GB"
