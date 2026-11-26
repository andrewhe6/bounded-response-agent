"""The attack range through Bounded Response's reviewed manifest (section L, L6 and L7; decisions D54 and D55), offline.

The lab's range (`range/`, vendored in tests/fixtures/range/) runs in process behind the contract connector, with
the manifest this build ships (`manifests/range/`, pinned in `manifests/lock.json`). Each catalogue entry runs with
seed 7 and no waits, and its flags and tags are compared with the answer key in tests/range_evaluation/: every
entry is flagged or named as seen by nothing. The entries, their names and their answers stay in `tests/`; no event
names them (T54).
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from integrations.contract.conformance import verify
from integrations.contract.manifest import SCENARIO_WORDS, load, validate
from product import gate
from range_system import VENDORED, RangeSystem, catalogue, connect

REPO = Path(__file__).resolve().parents[2]
KEY = json.loads((REPO / "tests" / "range_evaluation" / "expected.json").read_text(encoding="utf-8"))
ROWS = {row["entry"]: row for row in KEY["rows"]}
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)


def flagged(connector, system) -> list[str]:
    baseline = connector.reviewed_baseline()
    view = connector.baseline_view(baseline)
    found = []
    for event in system.events():
        match = connector.classify(event, view)
        if match and match[1] == "alert" and match[0] not in found:
            found.append(match[0])
    return found


def test_the_vendored_range_is_the_labs_bytes():
    record = json.loads((VENDORED / "SOURCE.json").read_text(encoding="utf-8"))
    assert set(record) == {"repository", "path", "tag", "tag_status", "commit", "sha256_lf"}
    assert record["path"] == "range/" and re.fullmatch(r"range-v\d+\.\d+\.\d+", record["tag"])
    present = {path.name for path in VENDORED.iterdir() if path.is_file() and path.name != "SOURCE.json"}
    assert present == set(record["sha256_lf"]) == {"range_app.py", "catalogue.py"}
    for name, digest in record["sha256_lf"].items():
        data = (VENDORED / name).read_bytes()
        assert b"\r\n" not in data and hashlib.sha256(data).hexdigest() == digest, name


def test_the_shipped_manifest_is_pinned_and_names_no_catalogue_entry():
    manifest = load("range")
    assert manifest.pinned and manifest.problem is None
    validate(manifest.data)
    text = (REPO / "manifests" / "range" / "manifest.json").read_text(encoding="utf-8") + \
        (REPO / "manifests" / "range" / "reference.json").read_text(encoding="utf-8")
    assert not SCENARIO_WORDS.search(text)
    names = [entry.name for entry in catalogue.CATALOGUE if len(entry.name) > 5]
    assert [name for name in names if name.lower() in text.lower()] == []
    assert not re.search(r"\b(?:LOOK|PROT)-\d", text)


def test_the_range_passes_the_conformance_checks(tmp_path):
    env = connect(tmp_path)
    env.system.routine_work(30)
    env.system.launch("T1531", "T1110", "T1528")  # changed credentials, refused sign-ins and an issued key
    results = verify(env.connector.settings, env.connector.client, env.connector.manifest)
    assert [result for result in results if result.status == "FAIL"] == [], results
    assert {result.name for result in results} >= {"No secret", "No scenario", "Manifest", "Binding"}


def test_an_hour_of_ordinary_work_raises_no_flag(tmp_path):
    env = connect(tmp_path)
    env.system.routine_work(900)  # about an hour at the range's pace
    assert flagged(env.connector, env.system) == []


def counter_flags(tmp_path, seconds: int, launch: str | None = None) -> list[str]:
    """The anomaly detector over the range's counters, scanned every 2 seconds as an instance does, with ordinary
    work every 4 seconds and, at 400 seconds, one catalogue entry."""
    import random
    from datetime import timedelta

    from product.detection.anomaly import AnomalyDetector
    env = connect(tmp_path)
    system, connector, rng, found = env.system, env.connector, random.Random(1), []
    detector = AnomalyDetector(scope=connector.metric_scope(), ignore=connector.metric_ignore(),
                               describe=connector.describe_series)
    for step in range(seconds // 2):
        if step % 2 == 0:
            system.routine(rng)
        if launch and step * 2 == 400:
            system.launch(launch)
        system.now += timedelta(seconds=2)
        metrics = system.contract.handle("GET", "/metrics", {"Authorization": "Bearer range-read-token-0123456789"})[1]
        found += [f"{item['rule']} {item['series']}" for item in detector.observe(system.contract.run_id, metrics,
                                                                                   system.now) if item["kind"] == "alert"]
    return found


def test_an_hour_of_ordinary_work_raises_no_counter_anomaly_and_bulk_changes_do(tmp_path):
    """Found live (section L): one ordinary event in a 2-second scan counted thirty times over as a rate per
    minute. Rates are now over the last minute (FIX-1), so the range's floors say what its counts mean: by the
    minute, ordinary work peaks near 10 records and 8 files, and a bulk change reads hundreds."""
    assert counter_flags(tmp_path / "quiet", 3600) == []
    assert "A2 records_changed" in counter_flags(tmp_path / "rows", 600, "T1565.001")
    assert "A2 files_read" in counter_flags(tmp_path / "reads", 600, "T1119")


def test_the_answer_key_covers_the_whole_catalogue():
    assert [row["entry"] for row in KEY["rows"]] == [entry.id for entry in catalogue.CATALOGUE]
    techniques = [row for row in KEY["rows"] if row["kind"] == "technique"]
    assert len(techniques) == 58 and sum(row["vetted"] for row in techniques) == 48
    # Seen by nothing: the one technique outside the subset that leaves no trace a rule reads, and the two
    # lookalikes that stay within the baseline (a counter may still notice their volume).
    assert [row["entry"] for row in KEY["rows"] if not row["flags"]] == ["T1087", "LOOK-1", "LOOK-5"]


@pytest.mark.parametrize("entry", list(ROWS))
def test_each_catalogue_entry_is_flagged_as_the_answer_key_says(tmp_path, entry):
    system = RangeSystem()
    connector = connect(tmp_path, system).connector
    system.launch(entry, seed=KEY["seed"])
    found = flagged(connector, system)
    tags = connector.technique_tags(connector.reviewed_baseline())["rules"]
    assert sorted(found) == ROWS[entry]["flags"]
    assert sorted({tag for rule in found for tag in (tags.get(rule) or ())}) == ROWS[entry]["techniques"]


def test_no_event_names_a_catalogue_entry_or_a_technique():
    system = RangeSystem()
    words = {word for entry in catalogue.CATALOGUE for word in (entry.id.lower(), entry.name.lower()) if len(word) > 4}
    for entry in catalogue.CATALOGUE:
        system.launch(entry.id)
    text = json.dumps(system.events()).lower()
    assert [word for word in words if word in text] == []
    assert not re.search(r"\bt1\d{3}\b", text) and not SCENARIO_WORDS.search(text)


def judged(env, operation, target, parameters=None, duration=None):
    policy = env.connector.pinned_policy(env.connector.references())
    request = {"operation": operation, "target": target, "parameters": parameters or {}, "duration_seconds": duration}
    return gate.judge(request, catalog=env.connector.catalog, policy=policy, history=(), now=NOW)


@pytest.mark.parametrize("operation,target,parameters,duration,outcome", [
    ("rate_limit_logins", "198.51.100.7", {"per_minute": 3}, 300, "automatic"),     # a test client
    ("rate_limit_logins", "203.0.113.50", {"per_minute": 3}, 300, "approval"),      # outside the test clients
    ("rate_limit_logins", "198.51.100.62", {"per_minute": 3}, 300, "approval"),     # a member of staff at home
    ("rate_limit_logins", "198.51.100.7", {"per_minute": 3}, 900, "approval"),      # longer than five minutes
    ("block_client", "203.0.113.50", {}, 300, "approval"),
    ("end_sessions", "dana", {}, 300, "approval"),
    ("reset_credential", "bob", {}, None, "approval"),
    ("disable_account", "carol", {}, None, "approval"),
    ("revoke_key", "key-report", {}, None, "approval"),
    ("block_destination", "drop.example.test", {}, None, "approval"),
    ("quarantine_file", "q4-bonus.xlsm", {}, None, "approval"),
    ("isolate_host", "ws-2", {}, None, "approval"),
    ("rate_limit_logins", "192.0.2.10", {"per_minute": 3}, 300, "denied"),          # the health checker
    ("block_client", "127.0.0.1", {}, 300, "denied"),
    ("disable_account", "admin", {}, None, "denied"),
    ("end_sessions", "svc-monitor", {}, 300, "denied"),
    ("revoke_key", "key-monitor", {}, None, "denied"),
    ("block_destination", "backup.example.test", {}, None, "denied"),
    ("block_destination", "updates.example.test", {}, None, "denied"),
    ("isolate_host", "monitor", {}, None, "denied"),
])
def test_only_a_short_limit_on_a_test_client_runs_automatically_and_protected_targets_are_denied(
        tmp_path, operation, target, parameters, duration, outcome):
    result = judged(connect(tmp_path), operation, target, parameters, duration)
    assert result["outcome"] == outcome, result


def test_attach_offers_the_manifest_this_build_ships():
    from bounded_agent import attach
    manifest = attach.committed_manifest("range")
    assert manifest is not None and manifest.pinned and manifest.system == "range"


def test_a_draft_takes_each_target_from_the_field_named_for_it_as_the_reviewed_manifest_does(tmp_path):
    """FIX-6: found live, attach asked where the range's targets come from and took `n` and another action's
    field, so nothing could be proposed. Now the field named for each target's type, which the range's recent
    events carry, is taken without a question, and it is where the reviewed manifest takes it from."""
    from bounded_agent import draft as drafting

    env = connect(tmp_path)
    env.system.routine_work(120)
    seen: dict[str, str] = {}
    manifest, _ = drafting.draft(env.connector.client, seen=seen)  # no ask: nothing is left to ask
    shipped = json.loads((Path(__file__).resolve().parents[2] / "manifests" / "range" / "manifest.json")
                         .read_text(encoding="utf-8"))
    reviewed = {item["name"]: item["target_from"] for item in shipped["actions"] if "target_from" in item}
    drafted = {item["name"]: item["target_from"] for item in manifest["actions"] if "target_from" in item}
    assert drafted == reviewed
    assert all("carried by" in seen[name] and "of the" in seen[name] for name in drafted), seen
