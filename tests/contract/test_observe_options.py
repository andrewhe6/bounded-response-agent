"""The choices that change nothing (OPT-5, decision D82), as the watch keeps them: gather evidence once per incident,
watch closer for a reviewed time with lower thresholds that end by themselves, a wait that ends at its deadline or at
new evidence, and an escalation that holds its units' flags for a person. None changes anything in the system."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from product.detection import rules
from test_contract_detection import connected


@pytest.fixture
def watch(tmp_path):
    from product import watch as watch_loop
    from stage_stub import Stages

    env = connected(tmp_path)
    stages = Stages()
    made = watch_loop.Watch(connector=env.connector, stages=stages, start_analysis=stages.start,
                            reader=env.connector.reader(), baseline=env.connector.reviewed_baseline)
    yield made
    rules.closer_end()


def test_watching_closer_lowers_a_threshold_for_its_time_only():
    since = datetime(2026, 12, 6, tzinfo=timezone.utc)
    rules.watch_closer(["203.0.113.9"], 50, since, since + timedelta(minutes=30))
    try:
        assert rules._closer_count(6, "203.0.113.9", since + timedelta(minutes=1)) == 3
        assert rules._closer_count(6, "203.0.113.9", since + timedelta(minutes=31)) == 6  # it ended by itself
        assert rules._closer_count(6, "198.51.100.1", since + timedelta(minutes=1)) == 6  # another unit: unchanged
        assert rules._closer_count(3, "203.0.113.9", since + timedelta(minutes=1)) == 2   # never below 2
        with pytest.raises(ValueError):
            rules.watch_closer(["x"], 40, since, since + timedelta(minutes=1))           # at most halved
    finally:
        rules.closer_end()
    assert rules.CLOSER == {}


def test_gather_evidence_flags_a_second_look_once_per_incident(watch):
    assert watch.start_gather("INC-1", "the window is too short") is True
    assert [item["id"].split("-")[0] for item in watch.pending] == ["gather"]
    assert watch.start_gather("INC-1", "again") is False
    assert len(watch.pending) == 1
    assert watch.observing["gathered"] == ["INC-1"]


def test_watch_closer_scans_faster_and_ends_by_itself(watch):
    usual = watch.scan_seconds
    watch.start_closer(["203.0.113.9"], percent=50, seconds=60, scan_seconds=2, incident="INC-1")
    assert watch.scan_seconds == 2 and "203.0.113.9" in rules.CLOSER
    assert watch.observe_view()["closer"]["percent"] == 50
    watch._observe_tick(watch.clock() + timedelta(seconds=61))
    assert watch.observing["closer"] is None and watch.scan_seconds == usual and rules.CLOSER == {}
    assert any("watching closer ended" in item["text"] for item in watch.log)


def test_a_wait_ends_at_its_deadline_with_a_second_look_or_at_new_evidence(watch):
    watch.start_wait(seconds=120, incident="INC-1")
    watch._observe_tick(watch.clock() + timedelta(seconds=30))
    assert watch.observing["wait"] is not None and watch.pending == []
    watch._observe_tick(watch.clock() + timedelta(seconds=121))
    assert watch.observing["wait"] is None and watch.pending[0]["id"].startswith("wait-")
    watch.pending.clear()
    watch.start_wait(seconds=120, incident="INC-2")
    watch._flag("N1-evt-000009", {"event_id": "evt-000009"}, rule="N1")
    watch._observe_tick(watch.clock())
    assert watch.observing["wait"] is None and [item["id"] for item in watch.pending] == ["N1-evt-000009"]


def test_an_escalation_holds_its_units_flags_until_a_person_clears_it(watch, monkeypatch):
    from product import watch_observe

    monkeypatch.setattr(watch_observe, "activity", lambda item: ("export", item["event"]["client"]))
    watch.escalate(["203.0.113.9"], reason="looks deliberate", incident="INC-1")
    watch._flag("N1-a", {"event_id": "evt-1", "client": "203.0.113.9"}, rule="N1")
    watch._flag("N1-b", {"event_id": "evt-2", "client": "198.51.100.1"}, rule="N1")
    assert watch._escalation_hold() is False  # one flag of another unit is left for an analysis
    assert [item["id"] for item in watch.pending] == ["N1-b"]
    assert watch.observe_view()["escalated"][0]["held"] == 1
    assert watch.clear_escalation("INC-1", "a person") is not None
    assert watch.observe_view()["escalated"] == [] and watch.clear_escalation("INC-1", "a person") is None


def test_what_is_in_force_survives_a_restart(watch, tmp_path):
    saved: dict = {}

    class Store:
        def get_setting(self, name):
            return saved.get(name)

        def set_setting(self, name, value):
            saved[name] = value
            return True

    watch.store = Store()
    watch.start_closer(["203.0.113.9"], percent=50, seconds=600, scan_seconds=2, incident="INC-1")
    watch.escalate(["10.0.0.5"], reason="needs a person", incident="INC-2")
    rules.closer_end()
    watch.observing = {}
    watch._observe_load()
    assert watch.observing["closer"]["subjects"] == ["203.0.113.9"] and "203.0.113.9" in rules.CLOSER
    assert watch.observing["escalated"][0]["incident"] == "INC-2"
    asyncio.run(asyncio.sleep(0))


def test_a_gather_reads_the_container_runtime_once_only_where_the_project_opted_in(tmp_path):
    """OPT-5a: the analysis that answers a gather reads the runtime (D21's read-only reads) into its capture, bound by
    its digest; another analysis, or a system with no opted-in project, reads none."""
    from product import option_kinds

    env = connected(tmp_path)
    connector = env.connector

    class Reader:
        project, problem, reads = "notes", None, 0

        def read(self):
            Reader.reads += 1
            return {"web": {"state": "running", "health": "healthy", "restarts": 0, "rx_bytes": 1, "tx_bytes": 2,
                            "networks": []}}

    async def capture():
        return await connector.capture(5)

    plain = asyncio.run(capture())
    connector.runtime = Reader()
    usual = asyncio.run(capture())
    assert Reader.reads == 0 and plain.runtime is None and usual.runtime is None

    async def gathered():
        option_kinds.RUNTIME_READ.set(True)
        return await connector.capture(5)

    deeper = asyncio.run(gathered())
    assert Reader.reads == 1 and deeper.runtime["web"]["state"] == "running"
    assert deeper.export()["runtime"] == deeper.runtime and "runtime" not in usual.export()
    environment = asyncio.run(deeper.call_tool("get_it_environment", {})).structured_content
    assert environment["container_runtime"]["web"]["health"] == "healthy"
    assert connector.replay(deeper.export(), deeper.digest()).runtime == deeper.runtime
    assert option_kinds.RUNTIME_READ.get() is False  # set in the analysis's own task only
