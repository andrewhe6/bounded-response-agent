"""Detections tagged with techniques (section T, T2): reviewed lists, carried by flags, and never authority."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from dashboard import tick
from integrations.contract.detection import Detection, counters
from integrations.contract.manifest import load
from product import decision_history, techniques
from product.detection.anomaly import AnomalyDetector, SeriesRule
from product.detection.rules import STANDARD_RULES, RulePack
from product.reference_store import _detection_rules, _metric_limits
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture

REPO = Path(__file__).resolve().parents[2]
SUMMARY = {"id": "R1", "kind": "alert", "title": "a refused sign-in", "match": {"event_type": "login"},
           "summary": "a sign-in"}


def test_a_rule_lists_vetted_techniques_or_an_explicit_none():
    pack = RulePack([{**SUMMARY, "techniques": ["T1110.001"]}, {**SUMMARY, "id": "R2", "techniques": []},
                     {**SUMMARY, "id": "R3"}, {"standard": "repeated_failed_logins"}], {}, lambda event: {}, ())
    assert pack.techniques == {"R1": ("T1110.001",), "R2": (), "R3": None, "S1": ("T1110",)}
    assert STANDARD_RULES["repeated_failed_logins"]["techniques"] == ["T1110"]
    for bad in (["T9999"], ["brute force"], "T1110", ["T1110"] * 2):
        with pytest.raises(ValueError):
            RulePack([{**SUMMARY, "techniques": bad}], {}, lambda event: {}, ())
        assert not _detection_rules([{**SUMMARY, "techniques": bad}])
    assert _detection_rules([{**SUMMARY, "techniques": ["T1110.001"]}])


def test_a_series_and_a_limit_list_theirs_and_an_alert_carries_them():
    scope, _, _ = counters({"scope": {"logins": {"new": False, "spike_floor": 1, "drop_floor": None,
                                                 "techniques": ["T1110"]}}})
    assert scope["logins"].techniques == ("T1110",)
    with pytest.raises(ValueError):
        counters({"scope": {"logins": {"new": False, "spike_floor": 1, "drop_floor": None, "techniques": ["X"]}}})
    limit = {"id": "L1", "series": "logins", "labels": {}, "max_per_minute": 5, "title": "too many",
             "techniques": ["T1110.003"]}
    assert _metric_limits([limit]) and not _metric_limits([{**limit, "techniques": ["T0"]}])
    detector = AnomalyDetector(scope={"logins": SeriesRule(spike_floor=1.0, techniques=("T1110",))}, ignore={},
                               describe=lambda name, labels: (name, "attempts"))
    start = datetime(2026, 11, 24, tzinfo=timezone.utc)
    detector.observe("run-1", {"series": [{"name": "logins", "labels": {}, "value": 0}]}, start, [limit])
    found = detector.observe("run-1", {"series": [{"name": "logins", "labels": {}, "value": 60}]},
                             start + timedelta(seconds=10), [limit])
    assert [(item["rule"], item["techniques"]) for item in found] == [("A4", ["T1110.003"])]


def test_every_shipped_rule_series_and_limit_is_reviewed_and_the_coverage_page_is_current():
    for system in ("warehouse", "portal", "signin"):
        manifest = load(system)
        reference = json.loads(manifest.reference_path.read_text(encoding="utf-8"))
        baseline = next(item for item in reference["baselines"] if item["id"] == manifest.data["reference"]["baseline_id"])
        assert techniques.coverage(Detection(manifest.data, str).techniques(baseline))["unreviewed"] == [], system
    spec = importlib.util.spec_from_file_location("coverage_page", REPO / "dev" / "coverage.py")
    page = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(page)
    warehouse = techniques.coverage(page.warehouse()[0])
    assert warehouse["unreviewed"] == [] and "T1041" in warehouse["seen"]
    done = subprocess.run([sys.executable, str(REPO / "dev" / "coverage.py"), "--check"], capture_output=True, text=True,
                          timeout=120, cwd=REPO)
    assert done.returncode == 0, done.stdout + done.stderr


def test_observed_techniques_name_what_tags_them():
    found = {"rules": {"S1": ("T1110",), "R1": ()}, "series": {}, "limits": {}}
    seen = techniques.observed([("sgn-1", "S1"), ("sgn-2", "S1"), ("sgn-3", "R1")],
                               [{"anomaly_id": "ANOM-000000000001", "rule": "A4", "limit": {"id": "L1"},
                                 "techniques": ["T1110", "bogus"]}], found)
    assert seen == [{"id": "T1110", "name": "Brute Force", "from": ["S1", "L1"], "event_ids": ["sgn-1", "sgn-2"],
                     "anomaly_ids": ["ANOM-000000000001"]}]
    assert techniques.tag_map(object(), None) == techniques.EMPTY_TAGS


def test_a_flag_its_incident_its_evidence_and_its_record_carry_the_tags_and_nothing_else_changes(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6, user="dana")
    overview = analyze(s)
    lines = [item["text"] for item in s.browser.get("/api/overview").json()["log"] if item["kind"] == "alert"]
    assert any("(consistent with T1110) · S1, sgn-" in line for line in lines), lines
    rows = [row for row in s.browser.get("/api/evidence").json()["events"] if row["rule"] == "S1"]
    assert rows and all(row["techniques"] == ["T1110"] for row in rows)
    incident = s.app.state.incidents.current
    assert incident["refs"]["techniques"] == ["T1110"]
    record = s.app.state.store.decision(overview["response"]["proposal"]["proposal_id"])
    assert record["techniques"] == ["T1110"] and "techniques" in decision_history.EXPORTED
    # The rate limit ran as it always did: a tag changes no action, tier or grant.
    assert overview["response"]["proposal"]["action"] == "rate_limit_logins"
