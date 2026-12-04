"""Bounded Response's SQLite store: what survives a restart, its bounds, and failing closed (M1c)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from product import agent_store, store_rows
from product.agent_store import AgentStore
from product.integration_settings import StorageSettings

NOW = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)


def test_a_new_database_is_migrated_and_reopened_with_its_data(tmp_path):
    path = tmp_path / "runtime" / "agent.sqlite3"
    store = AgentStore(path)
    assert store.available and store.problem is None and store.status()["path"] == "agent.sqlite3"
    assert store.set_setting("autonomy_mode", "approval_only")
    assert store.save_cursor("a" * 24, 17, [{"id": "evt-000017", "event": {"event_id": "evt-000017"}}])
    assert store.add_offered("a" * 24, "evt-000020")
    assert store.save_controls({"restrict_network_flow": {"run_id": "a" * 24, "control_event_id": "evt-000022"}},
                               [{"proposal_id": "DEC-1", "action": "restrict_network_flow"}])
    store.close()

    again = AgentStore(path)
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == agent_store.SCHEMA_VERSION
    assert again.get_setting("autonomy_mode") == "approval_only"
    assert again.get_setting("missing", "default") == "default"
    assert again.load_cursor() == {"run_id": "a" * 24, "sequence": 17, "resync": False,
                                   "pending": [{"id": "evt-000017", "event": {"event_id": "evt-000017"}}]}
    assert again.save_cursor("a" * 24, 18, [], resync=True) and again.load_cursor()["resync"] is True
    assert again.load_offered("a" * 24) == {"evt-000020"} and again.load_offered("b" * 24) == set()
    controls, executions = again.load_controls()
    assert controls["restrict_network_flow"]["control_event_id"] == "evt-000022"
    assert executions == [{"proposal_id": "DEC-1", "action": "restrict_network_flow"}]


def test_a_new_run_replaces_the_old_cursor_and_offers():
    store = AgentStore.in_memory()
    store.save_cursor("a" * 24, 5, [])
    store.add_offered("a" * 24, "evt-000003")
    store.save_cursor("b" * 24, 2, [])
    store.add_offered("b" * 24, "evt-000001")
    assert store.load_cursor()["run_id"] == "b" * 24
    assert store.load_offered("a" * 24) == set() and store.load_offered("b" * 24) == {"evt-000001"}


def test_the_model_ledger_counts_a_window_and_prunes_old_entries():
    store = AgentStore.in_memory()
    store.record_calls(NOW - timedelta(days=3), 4)
    store.record_calls(NOW - timedelta(minutes=70), 2)
    store.record_calls(NOW - timedelta(minutes=10), 3)
    store.record_calls(NOW, 0)  # nothing spent, nothing recorded
    assert store.calls_since(NOW - timedelta(hours=1)) == [(NOW - timedelta(minutes=10), 3)]
    assert [calls for _, calls in store.calls_since(NOW - timedelta(days=10))] == [2, 3]  # the 3-day-old one is gone
    assert store.calls_since(NOW - timedelta(hours=2), kind="other") == []


def test_the_autonomy_ledger_keeps_a_week():
    store = AgentStore.in_memory()
    store.record_autonomy(NOW - timedelta(days=8), "DEC-OLD", "restrict_network_flow", "verified")
    store.record_autonomy(NOW, "DEC-NEW", "restrict_network_flow", "authorized")
    assert [entry["proposal_id"] for entry in store.autonomy_since(NOW - timedelta(days=30))] == ["DEC-NEW"]


def test_incidents_and_their_timelines_are_bounded(monkeypatch):
    monkeypatch.setattr(agent_store, "MAX_INCIDENT_EVENTS", 2)
    store = AgentStore.in_memory()
    store.limits = StorageSettings(incidents_kept=3, incident_days=3650)  # RUN-1: a setting now
    for index in range(5):
        incident = {"incident_id": f"INC-{index}", "run_id": "a" * 24, "status": "closed",
                    "opened_at": (NOW + timedelta(minutes=index)).isoformat(), "closed_at": None}
        store.save_incident(incident)
        for event in range(3):
            store.add_incident_event(incident["incident_id"], {"at": NOW.isoformat(), "kind": "note", "n": event})
    assert [item["incident_id"] for item in store.incidents()] == ["INC-4", "INC-3", "INC-2"]
    assert [event["n"] for event in store.incident_events("INC-4")] == [1, 2]
    assert store.incident_events("INC-0") == []
    store.save_incident({"incident_id": "INC-5", "run_id": None, "status": "open",
                         "opened_at": (NOW + timedelta(hours=1)).isoformat(), "closed_at": None})
    assert store.open_incident()["incident_id"] == "INC-5"


def test_an_unusable_database_reads_empty_and_says_why(tmp_path):
    blocked = tmp_path / "runtime"
    blocked.write_text("a file where the folder should be", encoding="utf-8")
    store = AgentStore(blocked / "agent.sqlite3")
    assert not store.available and "unavailable" in store.problem
    assert store.set_setting("x", 1) is False and store.get_setting("x", "fallback") == "fallback"
    assert store.load_cursor() is None and store.load_offered("a" * 24) == set()
    assert store.load_controls() == ({}, []) and store.incidents() == [] and store.calls_since(NOW) == []
    assert AgentStore(None).status() == {"available": False, "problem": "Persistence is off for this server.",
                                         "path": None}


def test_a_newer_schema_is_refused(tmp_path):
    path = tmp_path / "agent.sqlite3"
    sqlite3.connect(path).execute(f"PRAGMA user_version = {agent_store.SCHEMA_VERSION + 1}")
    store = AgentStore(path)
    assert not store.available and store.problem


def test_a_value_too_large_to_store_changes_nothing(monkeypatch):
    store = AgentStore.in_memory()
    store.set_setting("small", 1)
    monkeypatch.setattr(store_rows, "MAX_VALUE_BYTES", 16)  # where a row's value is written (CODE-4)
    assert store.set_setting("large", "x" * 100) is False
    assert store.available and store.get_setting("large") is None and store.get_setting("small") == 1


def test_a_failing_database_disables_the_store():
    store = AgentStore.in_memory()
    store._db.close()  # simulate the file disappearing under the server
    assert store.set_setting("x", 1) is False
    assert not store.available and "failed" in store.problem


def test_grants_are_never_stored():
    assert "grant" not in " ".join(agent_store.MIGRATIONS[1]).lower()
    with pytest.raises(AttributeError):
        AgentStore.in_memory().save_grant  # no such method: grants live only in server memory
