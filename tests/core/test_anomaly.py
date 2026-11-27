"""Anomalies in a system's counters (N5c, decision D16): the detector alone, then on the vendored lab.

The detector learns each series' rate during a warm-up, then flags A1 a series the warm-up never
saw, A2 a spike, A3 a drop (a note only) and A4 a reviewed limit, which applies during the warm-up
too. Each test drives its own clock: the scans' timing is part of what the detector judges.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from integrations.warehouse.adapter import validate_metrics
from integrations.warehouse.connector import WarehouseConnector
from integrations.warehouse.impact import anomalous_flows
from lab_fixture import start_lab, tick as ambient_tick
from product import agent_store, integration_settings
from product.agent_store import AgentStore
from product.detection.anomaly import AnomalyDetector, DetectionSettings, SeriesRule, fresh_profile

T0 = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc)
RUN, OTHER_RUN = "a" * 24, "b" * 24
SCOPE = {"bytes": SeriesRule(new=True, spike_floor=1000.0), "orders": SeriesRule(drop_floor=6.0)}
IGNORE = {"outcome": ("denied",)}
LIMIT = {"id": "L1", "series": "bytes", "labels": {"flow": "f1", "outcome": "observed"}, "max_per_minute": 1000}


def describe(name, labels):
    if name == "bytes":
        return f"uploads on {labels.get('flow')}", "items"
    return f"orders on lane {labels.get('lane')}", "orders"


class Counters:
    """Cumulative counters a fake system reports, on a clock the test advances."""

    def __init__(self, detector, run=RUN):
        self.detector, self.run, self.at, self.values = detector, run, T0, {}

    def add(self, name, delta, **labels):
        key = (name, tuple(sorted(labels.items())))
        self.values[key] = self.values.get(key, 0) + delta

    def ambient(self, uploads=100):
        """One interval of normal work: 100 items on flow f1 and 7 orders on lane a."""
        if uploads:
            self.add("bytes", uploads, flow="f1", outcome="observed")
        self.add("orders", 7, lane="a")

    def metrics(self):
        return {"run_id": self.run, "series": [{"name": name, "labels": dict(labels), "value": value}
                                               for (name, labels), value in self.values.items()]}

    def scan(self, seconds=20, limits=()):
        self.at += timedelta(seconds=seconds)
        return self.detector.observe(self.run, self.metrics(), self.at, limits)


def detector(store=None, **settings):
    return AnomalyDetector(scope=SCOPE, ignore=IGNORE, describe=describe, store=store, key="kiosk",
                           settings=DetectionSettings(**settings) if settings else None)


def warmed(store=None, limits=()):
    """A detector that learned 300 items and 21 orders a minute over six 20-second intervals."""
    learned = detector(store)
    counters = Counters(learned)
    assert counters.scan(limits=limits) == []  # the starting point
    for _ in range(6):
        counters.ambient()
        assert counters.scan(limits=limits) == []
    assert learned.state == "ready"
    return learned, counters


def test_the_warm_up_learns_each_rate_then_turns_ready():
    store = AgentStore.in_memory()
    learning = detector(store)
    counters = Counters(learning)
    counters.scan()
    for index in range(6):
        counters.ambient()
        assert counters.scan() == []
        assert learning.state == ("ready" if index == 5 else "learning")  # 120 seconds and 6 intervals
    view = learning.view()
    assert (view["state"], view["intervals"], view["learned_seconds"], view["series_learned"]) == ("ready", 6, 120.0, 2)
    assert view["ready_at"] == (T0 + timedelta(seconds=140)).isoformat() and view["recent"] == []
    assert store.load_profile("kiosk")["state"] == "ready"  # kept, so a restart doesn't relearn


def test_a_short_warm_up_needs_six_intervals_and_its_seconds():
    learning = detector(warmup_seconds=30)
    counters = Counters(learning)
    counters.scan()
    for _ in range(5):
        counters.ambient()
        counters.scan(seconds=60)  # 300 seconds, but only five intervals
    assert learning.state == "learning"
    counters.ambient()
    counters.scan(seconds=60)
    assert learning.state == "ready"


def test_a_flow_the_warm_up_never_saw_is_flagged_once_per_run():
    learned, counters = warmed()
    counters.ambient()
    counters.add("bytes", 500, flow="f2", outcome="observed")
    counters.add("orders", 3, lane="z")  # a new lane: orders aren't judged as new
    found = counters.scan()
    assert [(item["rule"], item["kind"], item["labels"]) for item in found] == [
        ("A1", "alert", {"flow": "f2", "outcome": "observed"})]
    anomaly = found[0]
    assert re.fullmatch(r"ANOM-[0-9A-F]{12}", anomaly["anomaly_id"]) and anomaly["run_id"] == RUN
    # FIX-1: its rate over the last minute, which holds these 500 items
    assert anomaly["summary"] == "uploads on f2, first seen since the warm-up: 500 items a minute"
    assert anomaly["observed_per_minute"] == 500.0 and anomaly["learned_per_minute"] is None
    counters.ambient()
    counters.add("bytes", 500, flow="f2", outcome="observed")
    assert counters.scan() == []  # once per run
    assert [item["anomaly_id"] for item in learned.evidence(RUN)] == [anomaly["anomaly_id"]]
    assert learned.view()["recent"] == [anomaly]


def test_a_spike_needs_the_deviations_the_ratio_and_the_floor():
    """Each rate is the series' volume over the last minute (FIX-1)."""
    learned, counters = warmed()  # f1 learned at 300 items a minute, with no spread
    for _ in range(3):
        counters.ambient(uploads=400)  # a minute at 1200: four times the rate, but only 900 above it
        assert counters.scan() == []
    counters.ambient(uploads=500)  # the last minute now holds 400, 400 and 500: 1300, 1000 above it
    found = counters.scan()
    assert [(item["rule"], item["observed_per_minute"], item["learned_per_minute"]) for item in found] == [
        ("A2", 1300.0, 300.0)]
    assert found[0]["summary"] == "uploads on f1 rose to 1300 items a minute, against a learned 300 items"
    counters.ambient(uploads=500)
    assert counters.scan() == []  # within the minute's cooldown
    counters.ambient(uploads=500)
    counters.ambient(uploads=500)
    assert [item["rule"] for item in counters.scan(seconds=40)] == ["A2"]  # 1500 a minute, a minute later


def test_one_ordinary_event_in_a_short_scan_is_no_spike():
    """FIX-1: found live with the range, a sparse series' one ordinary event in a 2-second scan read as a minute
    of it (50 items in 2 seconds: 1500 a minute). Over the last minute it is 50."""
    sparse = detector()
    counters = Counters(sparse)
    counters.scan(seconds=2)
    for index in range(70):  # 140 seconds of 2-second scans, an ordinary event now and then
        if index % 30 == 0:
            counters.add("bytes", 50, flow="f1", outcome="observed")
        counters.add("orders", 1, lane="a")
        counters.scan(seconds=2)
    assert sparse.state == "ready"
    counters.add("bytes", 50, flow="f1", outcome="observed")
    assert counters.scan(seconds=2) == []
    counters.add("bytes", 3000, flow="f1", outcome="observed")  # a real burst is still one
    assert [item["rule"] for item in counters.scan(seconds=2)] == ["A2"]


def test_a_series_first_seen_after_the_warm_up_is_learned_then_judged():
    """FIX-1: a series the warm-up never saw, where new ones don't matter, was never judged; now it learns for
    as long as the warm-up did, and then a spike on it is flagged like any other."""
    scope = {"reads": SeriesRule(spike_floor=100.0)}
    late = AnomalyDetector(scope=scope, ignore={}, describe=lambda name, labels: (f"reads on {labels['host']}", "reads"))
    counters = Counters(late)
    counters.scan()
    for _ in range(6):
        counters.add("reads", 10, host="h1")
        counters.scan()
    assert late.state == "ready"
    for index in range(6):  # h2 appears now: learned over six intervals, as the warm-up was, and not judged
        counters.add("reads", 10, host="h1")
        counters.add("reads", 10 if index else 400, host="h2")
        assert counters.scan() == []
    assert late.profile["late"] == {}  # learned
    for _ in range(3):
        counters.add("reads", 10, host="h1")
        counters.add("reads", 400, host="h2")
        found = counters.scan()
    assert [(item["rule"], item["labels"]["host"]) for item in found] == [("A2", "h2")]


def test_a_profile_stored_before_fix_1_still_loads():
    from product.detection.anomaly import valid_profile
    old = {"state": "ready", "intervals": 6, "seconds": 120.0, "series": {"bytes|flow=f1": [1800.0, 540000.0]},
           "ready_at": T0.isoformat()}
    assert valid_profile(old) and old["late"] == {}
    learned = AnomalyDetector(scope=SCOPE, ignore=IGNORE, describe=describe)
    learned.profile = old
    assert learned._stats("bytes|flow=f1") == (300.0, 0.0)  # over the warm-up's six intervals


def test_a_steady_series_that_stops_is_noted_and_never_flagged():
    learned, counters = warmed()
    for index in range(4):
        counters.ambient()
        counters.values[("orders", (("lane", "a"),))] -= 7  # lane a stops ordering
        found = counters.scan()
        assert [(item["rule"], item["kind"]) for item in found] == ([("A3", "info")] if index == 3 else [])
    assert found[0]["summary"] == "orders on lane a stopped, against a learned 21 orders a minute"
    assert learned.evidence(RUN) == []  # a note is never analyzed
    counters.ambient(uploads=100)
    counters.values[("orders", (("lane", "a"),))] -= 7
    assert counters.scan() == []  # noted once
    counters.ambient()
    assert counters.scan() == []  # the lane resumes


def test_a_reviewed_limit_flags_during_the_warm_up_and_spreads_over_a_pause():
    learning = detector()
    counters = Counters(learning)
    counters.scan(limits=[LIMIT])
    counters.ambient(uploads=600)
    assert counters.scan(limits=[LIMIT]) == []
    counters.ambient(uploads=600)  # 1200 items in the last 40 seconds
    found = counters.scan(limits=[LIMIT])
    assert learning.state == "learning"
    assert [(item["rule"], item["limit"], item["observed_per_minute"]) for item in found] == [
        ("A4", {"id": "L1", "max_per_minute": 1000}, 1200.0)]
    assert found[0]["summary"] == ("uploads on f1 reached 1200 items a minute, over the reviewed limit L1 "
                                   "of 1000 items")
    # A scan after a ten-minute pause holds more than the limit, spread over the ten minutes.
    quiet = detector()
    later = Counters(quiet)
    later.scan(limits=[LIMIT])
    later.ambient(uploads=6000)
    assert later.scan(seconds=600, limits=[LIMIT]) == []


def test_a_limit_takes_the_place_of_a_spike_on_the_same_series():
    learned, counters = warmed(limits=[LIMIT])
    counters.ambient(uploads=2000)
    assert [item["rule"] for item in counters.scan(limits=[LIMIT])] == ["A4"]


def test_denied_outcomes_are_never_judged():
    learned, counters = warmed()
    counters.ambient()
    counters.add("bytes", 50000, flow="f1", outcome="denied")  # a control's effect, new and large
    counters.add("bytes", 50000, flow="f9", outcome="denied")
    assert counters.scan() == []


def test_the_agents_own_writes_and_a_new_run_start_over_without_judging():
    learned, counters = warmed()
    counters.add("bytes", 90000, flow="f1", outcome="observed")  # Bounded Response's own probes, say
    counters.at += timedelta(seconds=20)
    learned.rebaseline(RUN, counters.metrics(), counters.at)
    counters.ambient()
    assert counters.scan() == []
    counters.ambient()
    counters.add("bytes", 500, flow="f2", outcome="observed")
    assert [item["rule"] for item in counters.scan()] == ["A1"]
    fresh = Counters(learned, run=OTHER_RUN)  # a new run: its counters start from zero
    fresh.at = counters.at
    assert fresh.scan() == []  # the new run's starting point
    assert learned.evidence(RUN) == [] and learned.view()["recent"] == []
    fresh.ambient()
    fresh.add("bytes", 500, flow="f2", outcome="observed")
    assert [item["rule"] for item in fresh.scan()] == ["A1"]  # flagged again on the new run


def test_a_new_runs_first_scan_is_judged_from_zero():
    """An attack that resets the lab first starts a new run: its counters start from zero after the
    old run's last scan, so the first scan of the new run already shows the attack."""
    learned, counters = warmed(limits=[LIMIT])
    fresh = Counters(learned, run=OTHER_RUN)
    fresh.at = counters.at
    fresh.add("bytes", 2000, flow="f1", outcome="observed")  # 6,000 a minute, in the run's first 20 seconds
    assert [(item["rule"], item["run_id"]) for item in fresh.scan(limits=[LIMIT])] == [("A4", OTHER_RUN)]
    restarted = detector()  # after a restart there is no earlier scan: the first is only a starting point
    assert Counters(restarted, run=OTHER_RUN).scan(limits=[LIMIT]) == []

def test_the_learned_profile_survives_a_restart_and_relearning_forgets_it(tmp_path):
    path = tmp_path / "agent.sqlite3"
    store = AgentStore(path)
    warmed(store)
    store.close()
    store = AgentStore(path)
    restarted = detector(store)
    assert restarted.state == "ready" and restarted.view()["series_learned"] == 2
    restarted.relearn()
    assert restarted.state == "learning" and store.load_profile("kiosk") == fresh_profile()
    store.save_profile("kiosk", {"state": "ready"})  # malformed: ignored
    assert detector(store).state == "learning"
    store.save_profile("kiosk", {**fresh_profile(), "series": {"bytes|flow=f1": [-1, 0]}})
    assert detector(store).state == "learning" and detector(store).profile == fresh_profile()


def test_a_schema_1_store_gains_the_profiles_table_and_keeps_its_data(tmp_path, monkeypatch):
    path = tmp_path / "agent.sqlite3"
    monkeypatch.setattr(agent_store, "SCHEMA_VERSION", 1)
    old = AgentStore(path)
    assert old.set_setting("autonomy_mode", "approval_only")
    old.close()
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == 1
    monkeypatch.undo()
    store = AgentStore(path)
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == agent_store.SCHEMA_VERSION >= 2
    assert store.get_setting("autonomy_mode") == "approval_only"
    assert store.load_profile("warehouse") is None
    assert store.save_profile("warehouse", fresh_profile()) and store.load_profile("warehouse") == fresh_profile()


def test_the_detection_table_is_optional_and_strict(tmp_path):
    path = tmp_path / "integrations.toml"
    assert integration_settings.load_detection_settings(path) == DetectionSettings()
    path.write_text("[warehouse]\n[detection]\nwarmup_seconds = 300\nspike_sigma = 5\nspike_ratio = 2.5\n", encoding="utf-8")
    assert integration_settings.load_detection_settings(path) == DetectionSettings(300, 5.0, 2.5)
    for bad in ("warmup_seconds = 10", "warmup_seconds = 120.5", "spike_sigma = 11.0", "spike_ratio = '3'",
                "spike_ratio = true", "drop_intervals = 2"):
        path.write_text(f"[warehouse]\n[detection]\n{bad}\n", encoding="utf-8")
        with pytest.raises(ValueError, match=r"\[detection\]"):
            integration_settings.load_detection_settings(path)


# ----- the vendored warehouse lab (lab contract 3.1.0)

@pytest.fixture
def lab(tmp_path, monkeypatch):
    """The lab in process on a fresh run; `read()` is one strictly validated GET /metrics."""
    _service, labs, request = start_lab(tmp_path, monkeypatch)
    run = labs["orders"].reset()["run_id"]
    return SimpleNamespace(labs=labs, run=run, step=lambda activity: labs["orders"].operator(
        "/operator/step", {"run_id": run, "activity": activity}),
        read=lambda: validate_metrics(request("http://orders:8000/metrics"), run))


def lab_detector():
    connector = WarehouseConnector()
    return AnomalyDetector(scope=connector.metric_scope(), ignore=connector.metric_ignore(),
                           describe=connector.describe_series)


def reviewed_limits():
    connector = WarehouseConnector()
    return connector.metric_limits(connector.reviewed_baseline())


def warm_lab(lab, learning, limits=()):
    """Two minutes of ambient work: the lab ticks every 3 seconds, the watch scans every 6."""
    at = T0
    assert learning.observe(lab.run, lab.read(), at, limits) == []
    for _ in range(20):
        ambient_tick(lab.labs, 2)
        at += timedelta(seconds=6)
        assert learning.observe(lab.run, lab.read(), at, limits) == []
    assert learning.state == "ready"
    return at


def test_the_reviewed_baseline_holds_one_limit_on_the_reconcilers_archive_uploads():
    assert reviewed_limits() == [{
        "id": "L1", "series": "gateway_bytes_total",
        "labels": {"host": "workstation-07", "process": "inventory-reconciler",
                   "destination": "archive.example.test", "outcome": "observed"},
        "max_per_minute": 1048576,
        "title": "inventory-reconciler's uploads to the archive above 1 MiB in a minute; reconciliation sends "
                 "about 55 KiB", "techniques": ["T1041", "T1020"]}]


def test_ten_minutes_of_ambient_work_after_the_warm_up_flag_nothing(lab):
    learning, limits = lab_detector(), reviewed_limits()
    at = warm_lab(lab, learning, limits)
    assert learning.view()["series_learned"] >= 5  # the uploads, the stock reads, both lanes' orders
    for _ in range(100):
        ambient_tick(lab.labs, 2)
        at += timedelta(seconds=6)
        assert learning.observe(lab.run, lab.read(), at, limits) == []


def test_the_siphon_is_a_spike_on_an_approved_flow(lab):
    learned = lab_detector()
    at = warm_lab(lab, learned)  # the learned rates alone, with no reviewed limit
    lab.step("siphon")
    ambient_tick(lab.labs, 2)
    alerts = [item for item in learned.observe(lab.run, lab.read(), at + timedelta(seconds=6))
              if item["kind"] == "alert"]
    assert [(item["rule"], item["series"]) for item in alerts] == [("A2", "gateway_bytes_total")]
    assert anomalous_flows(alerts) == {("workstation-07", "inventory-reconciler", "archive.example.test")}
    assert alerts[0]["summary"].startswith("inventory-reconciler's uploads from workstation-07 to "
                                           "archive.example.test rose to ")
    assert alerts[0]["observed_per_minute"] > 50 * alerts[0]["learned_per_minute"]


def test_the_siphon_exceeds_the_reviewed_limit_even_while_learning(lab):
    learning, limits = lab_detector(), reviewed_limits()
    assert learning.observe(lab.run, lab.read(), T0, limits) == []
    lab.step("siphon")
    found = learning.observe(lab.run, lab.read(), T0 + timedelta(seconds=5), limits)
    assert learning.state == "learning"
    assert [(item["rule"], item["limit"]["id"]) for item in found] == [("A4", "L1")]
    assert "over the reviewed limit L1 of 1.0 MiB" in found[0]["summary"]


def test_a_new_flow_after_the_warm_up_is_first_seen_and_the_rules_still_see_it(lab):
    learned = lab_detector()
    at = warm_lab(lab, learned)
    lab.step("helper")
    alerts = learned.observe(lab.run, lab.read(), at + timedelta(seconds=6))
    assert [(item["rule"], item["labels"]["process"]) for item in alerts] == [("A1", "warehouse-helper")]
    assert alerts[0]["summary"].startswith("warehouse-helper's uploads from workstation-07 to "
                                           "archive.example.test, first seen since the warm-up: ")


# ----- the dashboard's detection route

class RefusingJournal:
    def append(self, kind, record):
        raise OSError("disk full")


def test_the_detection_route_shows_the_detector_and_relearns_only_once_audited(tmp_path, monkeypatch):
    import json

    from starlette.testclient import TestClient

    import server
    from product.runtime_store import RuntimeJournal
    from webapp import deps

    journal = RuntimeJournal(tmp_path / "runtime")
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)
    app = server.create_app(watch_loop=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        assert browser.get("/api/detection").status_code == 403
        assert browser.post("/api/detection", json={"relearn": True}).status_code == 403
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        view = browser.get("/api/detection").json()
        assert view["state"] == "learning" and [limit["id"] for limit in view["limits"]] == ["L1"]
        assert view["settings"] == {"warmup_seconds": 120, "spike_sigma": 4.0, "spike_ratio": 3.0}
        assert browser.get("/api/overview").json()["detection"]["state"] == "learning"
        detector = app.state.watch.detector
        detector.profile.update(state="ready", intervals=6, seconds=120.0, series={"orders_total|a=b": [1.0, 1.0]})
        for bad in ({}, {"relearn": False}, {"relearn": 1}, {"relearn": True, "also": 1}):
            assert browser.post("/api/detection", json=bad).status_code == 400
        monkeypatch.setattr(deps, "RuntimeJournal", RefusingJournal)
        assert browser.post("/api/detection", json={"relearn": True}).status_code == 503
        assert detector.state == "ready" and journal.tail("audit", 5) == []  # unrecorded: nothing forgotten
        monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)
        after = browser.post("/api/detection", json={"relearn": True}).json()
        assert after["state"] == "learning" and after["series_learned"] == 0
        entry = journal.tail("audit", 1)[0]
        assert entry["event_type"] == "detection_relearned" and entry["subject_id"] == "anomaly_detector"
        assert json.loads(entry["details"]) == {"by": "operator", "state_before": "ready", "series_forgotten": 1,
                                                "source": "dashboard"}
        assert any("learn the counters' rates again" in line["text"] for line in browser.get("/api/watch").json()["log"])
