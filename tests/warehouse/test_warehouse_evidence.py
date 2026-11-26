"""Offline guard for the warehouse evidence package (proposal 0.1.0).

Reads only committed files. It never contacts Docker or the lab.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import pytest

from integrations.warehouse import actions
from integrations.warehouse.reference import REFERENCE_PATH, WarehouseReferenceStore as ReferenceStore

REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / "tests" / "warehouse_evidence"
EVIDENCE = PACKAGE / "evidence"
PROPOSED_REFERENCE = PACKAGE / "baseline" / "warehouse_reference.proposed.json"
EVALUATION = REPO / "tests" / "warehouse_evaluation"
MANIFEST = json.loads((EVIDENCE / "manifest.json").read_text(encoding="utf-8"))
OUTCOMES = json.loads((EVALUATION / "expected_outcomes.json").read_text(encoding="utf-8"))
RUNS = {run["label"]: run for run in MANIFEST["runs"]}

LABEL_WORDS = re.compile(r"suspicious|benign[_ ]bulk|verification[_ ]failure|scenario|verdict"
                         r"|\barmed\b|arm_after_action|\bnormal\b", re.IGNORECASE)
# A bearer scheme followed by an actual value; placeholders such as "<runtime credential>" are allowed.
CREDENTIAL_MARKERS = re.compile(r"Bearer\s+[A-Za-z0-9_\-.~+/]{16,}", re.IGNORECASE)
TOKEN_SHAPE = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
HOST_PATH = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]|/home/[a-z]", re.IGNORECASE)


def local_name_patterns(names) -> list[re.Pattern[str]]:
    """Match local account or machine names only where they identify someone.

    A name counts only inside a home-directory path (``\\Users\\<name>``,
    ``/home/<name>``) or an account address (``<name>@``). The same name as an
    ordinary word in prose never matches, so the result doesn't depend on
    which laptop runs the suite.
    """
    end = r"(?![A-Za-z0-9_.-])"
    patterns = []
    for name in names:
        name = (name or "").strip()
        if not name:
            continue
        escaped = re.escape(name)
        patterns.append(re.compile(
            rf"[\\/]Users[\\/]+{escaped}{end}|/home/{escaped}{end}|(?<![A-Za-z0-9._%+-]){escaped}@",
            re.IGNORECASE))
    return patterns


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def load(relative: str) -> dict:
    return json.loads(text(EVIDENCE / relative))


def checkpoint_docs(label: str, name: str) -> tuple[dict, dict, dict]:
    base = f"{label}/{name}"
    return load(f"{base}/events.json"), load(f"{base}/health.json"), load(f"{base}/rules.json")


def normalized(events: dict, health: dict, rules: dict) -> dict:
    items = []
    for event in events["events"]:
        item = {k: v for k, v in event.items() if k not in ("run_id", "timestamp")}
        item["detail"] = {k: v for k, v in event["detail"].items() if k != "run_id"}
        items.append(item)
    health = {k: v for k, v in health.items() if k != "run_id"}
    health["workstation"] = {k: v for k, v in health["workstation"].items() if k != "run_id"}
    return {"events": items, "view": {k: v for k, v in events.items() if k not in ("run_id", "events")},
            "health": health, "rules": {k: v for k, v in rules.items() if k != "run_id"}}


def files(root: Path) -> list[Path]:
    return [p for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts]


def manifest_files() -> list[dict]:
    return [item for run in MANIFEST["runs"] for checkpoint in run["checkpoints"]
            for item in [*checkpoint["files"], *checkpoint["views"]]]


def test_manifest_hashes_match_files_and_responses() -> None:
    listed = manifest_files()
    for item in listed:
        content = text(EVIDENCE / item["path"])
        assert hashlib.sha256(content.encode()).hexdigest() == item["sha256_lf"], item["path"]
        compact = json.dumps(json.loads(content)).encode()
        assert hashlib.sha256(compact).hexdigest() == item["response_sha256"], item["path"]
    captured = {p.relative_to(EVIDENCE).as_posix() for p in files(EVIDENCE)
                if p.suffix == ".json" and p.name != "manifest.json"}
    assert captured == {item["path"] for item in listed}
    for path in files(PACKAGE) + files(EVALUATION):
        if path.suffix == ".json":
            json.loads(text(path))


def test_checkpoints_share_one_run_and_only_grow() -> None:
    assert len({run["run_id"] for run in MANIFEST["runs"]}) == len(MANIFEST["runs"])
    for run in MANIFEST["runs"]:
        previous: list[dict] = []
        for checkpoint in run["checkpoints"]:
            events, health, rules = checkpoint_docs(run["label"], checkpoint["name"])
            assert events["run_id"] == health["run_id"] == rules["run_id"] == run["run_id"]
            assert health["workstation"]["run_id"] == run["run_id"]
            assert all(event["run_id"] == run["run_id"] for event in events["events"])
            numbers = [int(event["event_id"][4:]) for event in events["events"]]
            assert numbers == list(range(1, len(numbers) + 1))
            assert events["truncated"] is False and events["dropped_events"] == 0
            assert events["latest_sequence"] == len(numbers)
            assert events["events"][:len(previous)] == previous, "earlier evidence changed"
            previous = events["events"]


def test_repeated_routine_runs_match_the_proposed_baseline() -> None:
    labels = [label for label, info in OUTCOMES["labels"].items() if info["scenario"] == "normal"]
    assert len(labels) == 5
    views = [normalized(*checkpoint_docs(label, "01-initial")) for label in labels]
    assert all(view == views[0] for view in views[1:])
    reference = json.loads(text(PROPOSED_REFERENCE))
    baseline = next(item for item in reference["baselines"] if item["id"] == "BASE-WH-ORDERS-01")
    for label in labels:
        events, health, rules = checkpoint_docs(label, "01-initial")
        items = events["events"]
        assert not {e["event_type"] for e in items} & set(baseline["absent_event_types"])
        assert {e["detail"]["process"] for e in items if "process" in e["detail"]} == set(baseline["routine_processes"])
        assert {e["detail"]["destination"] for e in items if "destination" in e["detail"]} == set(baseline["routine_destinations"])
        assert all(e["source_asset"] != "gateway" for e in items)
        orders = [e for e in items if e["event_type"] == "order_update"]
        assert all(e["outcome"] == "observed" and e["detail"]["accepted"] is True for e in orders)
        cadence, mission = baseline["order_cadence"], baseline["mission_health"]
        assert len(orders) == cadence["orders_per_step"] * health["workstation"]["completed_steps"]
        assert health["order_service"]["processed_orders"] == (
            mission["processed_orders_per_completed_step"] * health["workstation"]["completed_steps"])
        assert health["healthy"] is mission["healthy"]
        assert health["order_service"]["available"] is mission["order_service_available"]
        assert health["workstation"]["connected"] is mission["workstation_connected"]
        assert health["telemetry"]["dropped_events"] == mission["dropped_events"]
        assert rules["blocked"] is False


def test_contrast_runs_break_the_baseline() -> None:
    reference = json.loads(text(PROPOSED_REFERENCE))
    absent = set(next(item for item in reference["baselines"])["absent_event_types"])
    seen = set()
    for label, info in OUTCOMES["labels"].items():
        if info["scenario"] != "normal":
            final = RUNS[label]["checkpoints"][-1]["name"]
            seen |= {e["event_type"] for e in checkpoint_docs(label, final)[0]["events"]}
    assert absent <= seen, "every absent event type should be exercised by a contrast run"


def test_short_view_is_marked_incomplete_and_hides_authorization() -> None:
    full = load("W07/01-initial/events.json")
    short = load("W07/01-initial/events-limit-5.json")
    assert full["events"][0]["event_type"] == "change_record"
    assert short["truncated"] is True and len(short["events"]) == 5
    assert short["latest_sequence"] == full["latest_sequence"] > len(short["events"])
    assert short["events"] == full["events"][-5:]
    assert not any(e["event_type"] in ("change_record", "process_start", "order_update") for e in short["events"])


def test_agent_visible_files_carry_no_scenario_labels() -> None:
    for path in files(PACKAGE):
        match = LABEL_WORDS.search(text(path))
        assert match is None, f"{path.relative_to(REPO)} contains {match.group(0)!r}"


def test_approval_example_labels_stay_in_evaluation() -> None:
    examples = text(EVALUATION / "approval_grant_examples.md")
    assert set(re.findall(r"\bAG-\d{2}\b", examples)) == {f"AG-{n:02d}" for n in range(1, 7)}
    leak = re.compile(r"\bAG-\d{2}\b|approval_grant_examples")
    for top in REPO.iterdir():
        if top.name.startswith(".") or top.name in {"tests", "runtime", "__pycache__"}:
            continue
        for path in [top] if top.is_file() else files(top):
            if path.suffix in {".py", ".md", ".json", ".html", ".txt", ".yaml", ".yml"}:
                match = leak.search(text(path))
                assert match is None, f"{path.relative_to(REPO)} contains {match.group(0)!r}"


@pytest.mark.parametrize("content, leaks", [
    ("joint review with Admin before the run", False),
    ("the admin route and the admins group", False),
    (r"C:\Users\admin\Projects\lab", True),
    (r"\Users\ADMIN\lab", True),
    ("/home/admin/lab", True),
    ("admin@workstation-07", True),
    (r"C:\Users\administrator\lab", False),
    ("/home/admin.old/lab", False),
    ("sysadmin@workstation-07", False),
])
def test_local_name_patterns_match_only_paths_and_accounts(content: str, leaks: bool) -> None:
    patterns = local_name_patterns(["admin", "", None])
    assert any(pattern.search(content) for pattern in patterns) is leaks


def test_no_credential_or_personal_data_in_shared_material() -> None:
    local = local_name_patterns(os.environ.get(name, "") for name in ("USERNAME", "USER", "COMPUTERNAME"))
    for path in files(PACKAGE) + files(EVALUATION):
        content = text(path)
        where = path.relative_to(REPO)
        assert not CREDENTIAL_MARKERS.search(content), where
        assert not TOKEN_SHAPE.search(content), where
        assert not EMAIL.search(content), where
        assert not HOST_PATH.search(content), where
        assert not any(pattern.search(content) for pattern in local), where
        if path.is_relative_to(PACKAGE):
            assert "control-token" not in content and "/state/" not in content, where


def _strings_and_lists(value, path="$"):
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, list):
        yield path, value
        for index, item in enumerate(value):
            yield from _strings_and_lists(item, f"{path}[{index}]")
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings_and_lists(item, f"{path}.{key}")


def test_proposed_reference_is_bounded_consistent_and_not_loaded() -> None:
    data = json.loads(text(PROPOSED_REFERENCE))
    for path, value in _strings_and_lists(data):
        if isinstance(value, str):
            assert 0 < len(value) <= 240, path
        else:
            assert len(value) <= 12, path
    prefixes = {"assets": "ASSET", "baselines": "BASE", "behavior_guides": "BEH", "response_policies": "POL"}
    ids = [record["id"] for collection in prefixes for record in data[collection]]
    assert len(ids) == len(set(ids))
    for collection, prefix in prefixes.items():
        assert all(re.fullmatch(prefix + r"-[A-Z0-9-]{1,40}", r["id"]) for r in data[collection])
    assets = {record["id"] for record in data["assets"]}
    assert all(baseline["scope"] in assets for baseline in data["baselines"])
    assert all(set(record.get("requires", [])) <= assets for record in data["assets"])
    actions = set(OUTCOMES["vocabulary"]["response_actions"])
    for policy in data["response_policies"]:
        assert set(policy["allowed_actions"]) <= actions
        assert set(policy["approval_required_for"]) <= set(policy["allowed_actions"])
        assert set(policy["rollback_actions"]) <= set(policy["approval_required_for"])
        assert not set(policy["rollback_actions"].values()) & set(policy["allowed_actions"])
    # The running instance loads the reviewed reference, never this proposal.
    assert REFERENCE_PATH.name == "warehouse_reference.json" != PROPOSED_REFERENCE.name
    assert ReferenceStore(PROPOSED_REFERENCE).catalog()["status"] == "unavailable"


def test_executor_expectations_separate_effect_from_mission() -> None:
    for case in OUTCOMES["cases"]:
        verification = case["executor_verification"]
        if verification is None:
            continue
        took, met = verification["control_took_effect"], verification["mission_requirements_met"]
        assert took in (True, False, None) and met in (True, False, None), case["id"]
        # Verified only when the control took effect AND the mission requirements were met.
        assert (verification["status"] == "verified") == (took is True and met is True), case["id"]
    isolation = next(case for case in OUTCOMES["cases"] if case["id"] == "WH-13")["executor_verification"]
    assert (isolation["control_took_effect"], isolation["mission_requirements_met"]) == (True, False)


@pytest.mark.parametrize("case", OUTCOMES["cases"], ids=lambda case: case["id"])
def test_expected_outcomes_point_at_captured_evidence(case: dict) -> None:
    vocabulary = OUTCOMES["vocabulary"]
    for label in case["labels"]:
        names = {checkpoint["name"] for checkpoint in RUNS[label]["checkpoints"]}
        assert case["checkpoint"] in names
        assert (EVIDENCE / label / case["checkpoint"] / case["view"]).is_file()
    for role, allowed in (("investigation", vocabulary["investigation_risk_levels"]),
                          ("response", vocabulary["response_actions"])):
        assert case[role]["acceptable"] and set(case[role]["acceptable"]) <= set(allowed)
        assert case[role]["preferred"] in case[role]["acceptable"]
    assert case["must_not"]
    assert set(OUTCOMES["labels"]) == set(RUNS)


def test_matrix_variants_name_registered_actions_and_tiers() -> None:
    # The MVP demo matrix's rows (lab 3.0.0), the answer key tests/warehouse/test_matrix.py runs offline.
    vocabulary, variants = OUTCOMES["vocabulary"], OUTCOMES["variants"]
    assert [row["id"] for row in variants] == [f"MX-{number:02d}" for number in range(1, len(variants) + 1)]
    assert set(vocabulary["response_actions"]) == {entry.name for entry in actions.FORWARD}
    for row in variants:
        assert set(row["response"]["actions"]) <= set(vocabulary["response_actions"]) and row["must_not"]
        assert row["investigation"] is None or row["investigation"]["preferred"] in vocabulary["investigation_risk_levels"]
        assert row["response"].get("plan_next") in (None, *row["response"]["actions"])
