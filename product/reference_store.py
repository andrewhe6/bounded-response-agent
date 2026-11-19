"""Bounded, read-only access to operator-reviewed synthetic reference data."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any


# The reviewed warehouse reference: assets, baseline, behavior guides, policy and dependencies.
REFERENCE_PATH = Path(__file__).parents[1] / "reference" / "warehouse_reference.json"
MAX_REFERENCE_BYTES = 64 * 1024
COLLECTIONS = {"assets": "ASSET", "baselines": "BASE", "behavior_guides": "BEH",
               "response_policies": "POL"}
# A document may omit an optional collection.
OPTIONAL_COLLECTIONS = {"mission_dependencies": "DEP"}
TOP_KEYS = {"schema_version", "dataset_id", "version", "synthetic", "reviewed_on",
            "organization", *COLLECTIONS}
RECORD_KEYS = {
    "assets": ({"id", "kind", "name"}, {"role", "purpose", "requires"}),
    # Reference 0.6.0 adds the baseline's approved processes, flows and inventory reads, and 0.7.0
    # its detection rules (decision D16).
    "baselines": ({"id", "scope", "workflow", "known_destination", "limitations"},
                  {"usual_report_count", "expected_orders_per_step", "processes", "approved_flows", "inventory_reads",
                   "detection_rules", "metric_limits"}),
    "behavior_guides": ({"id", "title", "signals", "benign_explanations", "additional_evidence", "conclusion_limit"}, set()),
    # Reference 0.6.0 adds the policy's bounded-autonomy limits.
    "response_policies": ({"id", "title", "allowed_actions", "approval_required_for", "constraints", "limitations"},
                          {"autonomy"}),
    # A function the mission or the business needs, what it depends on, and its backup.
    "mission_dependencies": ({"id", "function", "criticality", "depends_on"}, {"backup", "description"}),
}
# One user, and at least one workstation and business service; other kinds may repeat (0.6.0).
REQUIRED_ASSET_KINDS = {"user", "workstation", "business_service"}
OPTIONAL_ASSET_KINDS = {"service_account", "external_destination", "backup_system", "database"}
CRITICALITIES = {"mission", "business"}
# A baseline's processes and approved flows: records of exactly these fields.
PROCESS_FIELDS, FLOW_FIELDS = ("host", "process", "account", "approval"), ("host", "process", "destination")
APPROVALS = {"approved", "unknown"}
# A policy's bounded autonomy: which approval-required actions may run under a policy grant, and
# its limits as (lowest, highest). This build runs at most one autonomous execution at a time.
AUTONOMY_LIMITS = {"max_in_flight": (1, 1), "max_per_window": (1, 10), "window_seconds": (60, 86400),
                   "cooldown_seconds": (0, 3600)}
AUTONOMY_KEYS = {"eligible_actions", "review_due", *AUTONOMY_LIMITS}


def _strings(value: Any, *, maximum: int = 12) -> bool:
    return (type(value) is list and len(value) <= maximum
            and all(type(item) is str and 0 < len(item) <= 240 for item in value))


def _rows(value: Any, fields: tuple[str, ...], identity: tuple[str, ...]) -> bool:
    """A list of 1-24 records with exactly these string fields (1-80 characters), unique by `identity`."""
    if (type(value) is not list or not 1 <= len(value) <= 24
            or any(type(row) is not dict or set(row) != set(fields)
                   or any(type(row[key]) is not str or not 0 < len(row[key]) <= 80 for key in fields)
                   for row in value)):
        return False
    keys = [tuple(row[key] for key in identity) for row in value]
    return len(keys) == len(set(keys))


def _inventory_reads(value: Any) -> bool:
    return (type(value) is dict and set(value) == {"table", "readers", "max_rows"}
            and type(value["table"]) is str and 0 < len(value["table"]) <= 80
            and _strings(value["readers"]) and value["readers"] != []
            and type(value["max_rows"]) is int and 1 <= value["max_rows"] <= 1_000_000)


# A detection rule's shape (product/detection/rules.py checks it against its connector's checks).
RULE_KEYS, RULE_OPTIONAL_KEYS = {"id", "kind", "title", "match", "summary"}, {"check"}


def _detection_rules(value: Any) -> bool:
    """1-24 rule records of the right shape: an ID like R2, a kind, a title and a summary of at most 240
    characters, an optional check name, and a match of 1-6 dotted fields with simple values."""
    def simple(item: Any) -> bool:
        return (type(item) is str and 0 < len(item) <= 80) or type(item) in (bool, int)

    if type(value) is not list or not 1 <= len(value) <= 24:
        return False
    for rule in value:
        if (type(rule) is not dict or not RULE_KEYS <= set(rule) or set(rule) - RULE_KEYS - RULE_OPTIONAL_KEYS
                or type(rule["id"]) is not str or not re.fullmatch(r"[A-Z][0-9]{1,2}", rule["id"])
                or rule["kind"] not in {"alert", "info"}
                or any(type(rule[key]) is not str or not 0 < len(rule[key]) <= 240 for key in ("title", "summary"))
                or ("check" in rule and (type(rule["check"]) is not str
                                         or not re.fullmatch(r"[a-z_]{1,40}", rule["check"])))
                or type(rule["match"]) is not dict or not 1 <= len(rule["match"]) <= 6):
            return False
        for path, expected in rule["match"].items():
            values = expected if type(expected) is list else [expected]
            if (not re.fullmatch(r"[a-z_]{1,40}(\.[a-z_]{1,40})?", path) or not 1 <= len(values) <= 8
                    or not all(simple(item) for item in values)):
                return False
    return True


def _metric_limits(value: Any) -> bool:
    """1-12 reviewed hard limits on a counter series over a minute (A4, N5c): an ID like L1, a series
    name, label values to match, a maximum, and a title of at most 240 characters."""
    if type(value) is not list or not 1 <= len(value) <= 12:
        return False
    ids = []
    for limit in value:
        if (type(limit) is not dict or set(limit) != {"id", "series", "labels", "max_per_minute", "title"}
                or type(limit["id"]) is not str or not re.fullmatch(r"L[0-9]{1,2}", limit["id"])
                or type(limit["series"]) is not str or not re.fullmatch(r"[a-z_]{1,60}", limit["series"])
                or type(limit["labels"]) is not dict or len(limit["labels"]) > 6
                or any(type(key) is not str or not re.fullmatch(r"[a-z_]{1,40}", key)
                       or type(item) is not str or not 0 < len(item) <= 80 for key, item in limit["labels"].items())
                or type(limit["max_per_minute"]) is not int or not 0 <= limit["max_per_minute"] <= 10**12
                or type(limit["title"]) is not str or not 0 < len(limit["title"]) <= 240):
            return False
        ids.append(limit["id"])
    return len(ids) == len(set(ids))


def _autonomy(value: Any) -> bool:
    if (type(value) is not dict or set(value) != AUTONOMY_KEYS
            or not _strings(value["eligible_actions"], maximum=4)
            or len(set(value["eligible_actions"])) != len(value["eligible_actions"])
            or any(type(value[key]) is not int or not low <= value[key] <= high
                   for key, (low, high) in AUTONOMY_LIMITS.items())
            or type(value["review_due"]) is not str or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value["review_due"])):
        return False
    try:
        date.fromisoformat(value["review_due"])
    except ValueError:
        return False
    return True


def _validate(data: Any) -> None:
    if type(data) is not dict or not TOP_KEYS <= set(data) or set(data) - TOP_KEYS - set(OPTIONAL_COLLECTIONS):
        raise ValueError("Reference document has an unknown or incomplete schema.")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1 or data["synthetic"] is not True:
        raise ValueError("Reference document must use schema version 1 and synthetic data.")
    for key in ("dataset_id", "version", "reviewed_on", "organization"):
        if type(data[key]) is not str or not 0 < len(data[key]) <= 120:
            raise ValueError(f"Invalid reference metadata: {key}.")
    seen: set[str] = set()
    present = {**COLLECTIONS, **{name: prefix for name, prefix in OPTIONAL_COLLECTIONS.items() if name in data}}
    for collection, prefix in present.items():
        records = data[collection]
        if type(records) is not list or not 1 <= len(records) <= 50:
            raise ValueError(f"Invalid reference collection: {collection}.")
        required, optional = RECORD_KEYS[collection]
        for record in records:
            if type(record) is not dict or not required <= set(record) or set(record) - required - optional:
                raise ValueError(f"Invalid reference record in {collection}.")
            if collection == "baselines" and len(set(record) & {"usual_report_count", "expected_orders_per_step"}) != 1:
                raise ValueError("Baseline needs exactly one workflow count.")
            identifier = record["id"]
            if type(identifier) is not str or not re.fullmatch(prefix + r"-[A-Z0-9-]{1,40}", identifier) or identifier in seen:
                raise ValueError("Invalid or duplicate reference ID.")
            seen.add(identifier)
            for key, value in record.items():
                if key == "id":
                    continue
                if key in {"workflow", "limitations", "signals", "benign_explanations",
                           "additional_evidence", "allowed_actions", "approval_required_for",
                           "constraints", "requires", "depends_on"}:
                    # A policy's action lists name every registered action, and its constraints
                    # every rule, with room to grow.
                    if not _strings(value, maximum=20 if key in {"allowed_actions", "approval_required_for",
                                                                 "constraints"} else 12):
                        raise ValueError(f"Invalid reference field: {key}.")
                elif key == "processes":
                    if (not _rows(value, PROCESS_FIELDS, ("host", "process"))
                            or any(row["approval"] not in APPROVALS for row in value)):
                        raise ValueError("Invalid baseline processes.")
                elif key == "approved_flows":
                    if not _rows(value, FLOW_FIELDS, FLOW_FIELDS):
                        raise ValueError("Invalid baseline flows.")
                elif key == "inventory_reads":
                    if not _inventory_reads(value):
                        raise ValueError("Invalid baseline inventory reads.")
                elif key == "autonomy":
                    if not _autonomy(value):
                        raise ValueError("Invalid policy autonomy.")
                elif key == "detection_rules":
                    if not _detection_rules(value):
                        raise ValueError("Invalid baseline detection rules.")
                elif key == "metric_limits":
                    if not _metric_limits(value):
                        raise ValueError("Invalid baseline metric limits.")
                elif key in {"usual_report_count", "expected_orders_per_step"}:
                    if type(value) is not int or not 1 <= value <= 1000:
                        raise ValueError("Invalid usual report count.")
                elif key == "known_destination":
                    if (type(value) is not dict or set(value) != {"name", "address"}
                            or any(type(v) is not str or not 0 < len(v) <= 120 for v in value.values())):
                        raise ValueError("Invalid known destination.")
                elif type(value) is not str or not 0 < len(value) <= 240:
                    raise ValueError(f"Invalid reference field: {key}.")
    asset_ids = {record["id"] for record in data["assets"]}
    kinds = [record["kind"] for record in data["assets"]]
    names = [record["name"] for record in data["assets"]]
    if (not REQUIRED_ASSET_KINDS <= set(kinds) or set(kinds) - REQUIRED_ASSET_KINDS - OPTIONAL_ASSET_KINDS
            or kinds.count("user") != 1 or len(names) != len(set(names))):
        raise ValueError("Reference assets need one user, a workstation and a service, known kinds and unique names.")
    backups = {record["id"] for record in data["assets"] if record["kind"] == "backup_system"}
    for record in data.get("mission_dependencies", []):
        if (record["criticality"] not in CRITICALITIES or not record["depends_on"]
                or any(ref not in asset_ids for ref in record["depends_on"])
                or ("backup" in record and record["backup"] not in backups)):
            raise ValueError("Mission dependency does not identify its assets, backup or criticality.")
    if any(record["scope"] not in asset_ids for record in data["baselines"]):
        raise ValueError("Baseline scope does not identify an asset.")
    if any(any(ref not in asset_ids for ref in record.get("requires", [])) for record in data["assets"]):
        raise ValueError("Asset dependency does not identify an asset.")
    if any(not set(record["approval_required_for"]) <= set(record["allowed_actions"])
           for record in data["response_policies"]):
        raise ValueError("Policy approval action is not allowed.")
    # Autonomy can only lift the per-action approval of an action that otherwise needs one.
    if any(not set(record["autonomy"]["eligible_actions"]) <= set(record["approval_required_for"])
           for record in data["response_policies"] if "autonomy" in record):
        raise ValueError("Policy autonomy covers an action outside its approval list.")


class ReferenceStore:
    def __init__(self, path: Path = REFERENCE_PATH) -> None:
        self.path = Path(path)

    def _load(self) -> tuple[dict[str, Any], str]:
        try:
            with self.path.open("rb") as source:
                raw = source.read(MAX_REFERENCE_BYTES + 1)
            if len(raw) > MAX_REFERENCE_BYTES:
                raise ValueError("Reference document exceeds size limit.")
            data = json.loads(raw.decode("utf-8"))
            _validate(data)
            return data, hashlib.sha256(raw).hexdigest()
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
            raise ValueError(f"Reference data unavailable or invalid: {error}") from error

    def catalog(self) -> dict[str, Any]:
        try:
            data, digest = self._load()
        except ValueError as error:
            return {"status": "unavailable", "limitations": [str(error)]}
        return {"status": "ok", "synthetic": True, "dataset_id": data["dataset_id"],
                "version": data["version"], "reviewed_on": data["reviewed_on"],
                "sha256": digest, "ids": {name: [item["id"] for item in data[name]]
                                         for name in (*COLLECTIONS, *OPTIONAL_COLLECTIONS) if name in data},
                "limitations": []}

    def lookup(self, collection: str, identifier: str) -> dict[str, Any]:
        if (collection not in COLLECTIONS and collection not in OPTIONAL_COLLECTIONS
                or type(identifier) is not str or len(identifier) > 48):
            return {"status": "invalid_request", "limitations": ["Invalid reference lookup."]}
        try:
            data, digest = self._load()
        except ValueError as error:
            return {"status": "unavailable", "limitations": [str(error)]}
        record = next((item for item in data.get(collection, []) if item["id"] == identifier), None)
        if record is None:
            return {"status": "not_found", "identifier": identifier,
                    "limitations": ["No matching reviewed reference was found."]}
        return {"status": "ok", "synthetic": True, "version": data["version"],
                "sha256": digest, "record": record, "limitations": []}
