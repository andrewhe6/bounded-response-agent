"""Bounded, read-only access to operator-reviewed synthetic reference data (O3c).

A reviewed reference is one JSON document: assets, baselines, behavior guides, response policies
and, optionally, mission dependencies, each record with an ID of its collection's prefix. This
module checks the envelope every connector's reference shares (the metadata, the collections, the
IDs) and the parts the core itself reads: each response policy (the allowed actions, which need an
approval, and its bounded-autonomy limits), a baseline's detection rules and metric limits, and the
mission dependencies. The connector checks its own records (`records`, a callable that raises
ValueError), so the core names no system. The document's digest binds every capture to it.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Callable

from product import option_kinds
from product.decision_history import valid_policy as valid_history
from product.detection.rules import standard
from product.techniques import tags as technique_tags

MAX_REFERENCE_BYTES = 64 * 1024
COLLECTIONS = {"assets": "ASSET", "baselines": "BASE", "behavior_guides": "BEH",
               "response_policies": "POL"}
# A document may omit an optional collection.
OPTIONAL_COLLECTIONS = {"mission_dependencies": "DEP"}
TOP_KEYS = {"schema_version", "dataset_id", "version", "synthetic", "reviewed_on",
            "organization", *COLLECTIONS}
# The records the core reads, as (required keys, optional keys). The other collections' records
# are their connector's to check.
CORE_RECORD_KEYS = {
    # Reference 0.6.0 adds the policy's bounded-autonomy limits, and revision 9 (Q11) its gate limits.
    "response_policies": ({"id", "title", "allowed_actions", "approval_required_for", "constraints", "limitations"},
                          {"autonomy", "limits", "history", "observe_limits"}),  # OPT-1: the core's own options
    # A function the mission or the business needs, what it depends on, and its backup.
    "mission_dependencies": ({"id", "function", "criticality", "depends_on"}, {"backup", "description"}),
}
CRITICALITIES = {"mission", "business"}
# A policy's bounded autonomy: which approval-required actions may run under a policy grant, and
# its limits as (lowest, highest). This build runs at most one autonomous execution at a time.
AUTONOMY_LIMITS = {"max_in_flight": (1, 1), "max_per_window": (1, 10), "window_seconds": (60, 86400),
                   "cooldown_seconds": (0, 3600)}
AUTONOMY_KEYS = {"eligible_actions", "review_due", *AUTONOMY_LIMITS}
# D73 (SPEED-5): the reviewed rules whose flag may contain first, before any analysis; optional, off when absent.
CONTAIN_FIRST = "contain_first_rules"
# A detection rule's shape (product/detection/rules.py checks it against its connector's checks).
RULE_KEYS, RULE_OPTIONAL_KEYS = {"id", "kind", "title", "match", "summary"}, {"check", "threshold", "techniques",
                                                                                  "after", "except"}

RecordCheck = Callable[[dict[str, Any]], None]


def strings(value: Any, *, maximum: int = 12) -> bool:
    """A list of at most `maximum` non-empty strings of at most 240 characters."""
    return (type(value) is list and len(value) <= maximum
            and all(type(item) is str and 0 < len(item) <= 240 for item in value))


def _detection_rules(value: Any) -> bool:
    """1-24 rule records of the right shape: an ID like R2, a kind, a title and a summary of at most 240
    characters, an optional check name and threshold, and a match of 1-6 dotted fields with simple
    values, and its vetted techniques (D50); or a standard rule's name (Q10b). The rule pack checks a
    threshold's bounds."""
    def simple(item: Any) -> bool:
        return (type(item) is str and 0 < len(item) <= 80) or type(item) in (bool, int)

    if type(value) is not list or not 1 <= len(value) <= 24:
        return False
    for rule in value:
        try:
            rule = standard(rule)
        except ValueError:
            return False
        if (type(rule) is not dict or not RULE_KEYS <= set(rule) or set(rule) - RULE_KEYS - RULE_OPTIONAL_KEYS
                or ("threshold" in rule and type(rule["threshold"]) is not dict)
                or ("after" in rule and type(rule["after"]) is not dict)
                or type(rule["id"]) is not str or not re.fullmatch(r"[A-Z][0-9]{1,2}", rule["id"])
                or rule["kind"] not in {"alert", "info"}
                or any(type(rule[key]) is not str or not 0 < len(rule[key]) <= 240 for key in ("title", "summary"))
                or ("check" in rule and (type(rule["check"]) is not str
                                         or not re.fullmatch(r"[a-z_]{1,40}", rule["check"])))
                or type(rule["match"]) is not dict or not 1 <= len(rule["match"]) <= 6):
            return False
        try:
            if "techniques" in rule:
                technique_tags(rule["techniques"], where=f"Rule {rule['id']}")
        except ValueError:
            return False
        exceptions = rule.get("except")  # USE-5 (D76): the exact matches the reviewed baseline expects
        if exceptions is not None and (
                type(exceptions) is not list or not 1 <= len(exceptions) <= 20
                or not all(type(item) is dict and 1 <= len(item) <= 8
                           and all(type(path) is str and re.fullmatch(r"[a-z_]{1,40}(\.[a-z_]{1,40})?", path)
                                   and simple(item[path]) for path in item) for item in exceptions)):
            return False
        for path, expected in rule["match"].items():
            values = expected if type(expected) is list else [expected]
            if (not re.fullmatch(r"[a-z_]{1,40}(\.[a-z_]{1,40})?", path) or not 1 <= len(values) <= 8
                    or not all(simple(item) for item in values)):
                return False
    return True


def _limit_tags(limit: dict[str, Any]) -> bool:
    try:
        return "techniques" not in limit or technique_tags(limit["techniques"], where="A limit") is not None
    except ValueError:
        return False


def _metric_limits(value: Any) -> bool:
    """1-12 reviewed hard limits on a counter series over a minute (A4, N5c): an ID like L1, a series
    name, label values to match, a maximum, and a title of at most 240 characters; and, optionally
    (section T, D50), the ATT&CK techniques an alert on it is consistent with."""
    if type(value) is not list or not 1 <= len(value) <= 12:
        return False
    ids = []
    for limit in value:
        if (type(limit) is not dict or not _limit_tags(limit)
                or set(limit) - {"techniques"} != {"id", "series", "labels", "max_per_minute", "title"}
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
    if (type(value) is not dict or not AUTONOMY_KEYS <= set(value) <= {*AUTONOMY_KEYS, CONTAIN_FIRST}
            or (CONTAIN_FIRST in value and (not strings(value[CONTAIN_FIRST], maximum=8) or any(
                not re.fullmatch(r"[A-Z][0-9]{1,2}", rule) for rule in value[CONTAIN_FIRST])
                or len(set(value[CONTAIN_FIRST])) != len(value[CONTAIN_FIRST])))
            or not strings(value["eligible_actions"], maximum=4)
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


def _core_record(collection: str, record: dict[str, Any]) -> None:
    """The fields of the records the core reads, and a baseline's rules and limits."""
    if collection in CORE_RECORD_KEYS:
        required, optional = CORE_RECORD_KEYS[collection]
        if not required <= set(record) or set(record) - required - optional:
            raise ValueError(f"Invalid reference record in {collection}.")
    if collection == "response_policies":
        for key, most in (("allowed_actions", 40), ("approval_required_for", 40), ("constraints", 20)):
            # A policy's action lists name every registered action, and its constraints every rule.
            if not strings(record[key], maximum=most):
                raise ValueError(f"Invalid reference field: {key}.")
        if not strings(record["limitations"]):
            raise ValueError("Invalid reference field: limitations.")
        if type(record["title"]) is not str or not 0 < len(record["title"]) <= 240:
            raise ValueError("Invalid reference field: title.")
        if "autonomy" in record and not _autonomy(record["autonomy"]):
            raise ValueError("Invalid policy autonomy.")
        if not option_kinds.policy_ok(record):  # OPT-1: the core's options, each within the widest limits
            raise ValueError("Invalid policy observe_limits.")
        from product.gate import valid_limits  # the gate reads them (Q11)
        if "limits" in record and not valid_limits(record["limits"]):
            raise ValueError("Invalid policy limits.")
        # U3 (D49): how long a rejection, a failure or an undo counts, and what counts (all of it).
        if "history" in record and not valid_history(record["history"]):
            raise ValueError("Invalid policy history.")
    elif collection == "mission_dependencies":
        if (any(type(record[key]) is not str or not 0 < len(record[key]) <= 240
                for key in ("function", *(k for k in ("backup", "description") if k in record)))
                or record["criticality"] not in CRITICALITIES or not strings(record["depends_on"])
                or not record["depends_on"]):
            raise ValueError("Mission dependency does not identify its assets, backup or criticality.")
    elif collection == "baselines":
        if "detection_rules" in record and not _detection_rules(record["detection_rules"]):
            raise ValueError("Invalid baseline detection rules.")
        if "metric_limits" in record and not _metric_limits(record["metric_limits"]):
            raise ValueError("Invalid baseline metric limits.")


def validate_envelope(data: Any) -> None:
    """The envelope every reviewed reference shares, and the records the core reads."""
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
        for record in records:
            if type(record) is not dict or "id" not in record:
                raise ValueError(f"Invalid reference record in {collection}.")
            identifier = record["id"]
            if (type(identifier) is not str or not re.fullmatch(prefix + r"-[A-Z0-9-]{1,40}", identifier)
                    or identifier in seen):
                raise ValueError("Invalid or duplicate reference ID.")
            seen.add(identifier)
            _core_record(collection, record)
    asset_ids = {record["id"] for record in data["assets"]}
    for record in data.get("mission_dependencies", []):
        if (any(ref not in asset_ids for ref in record["depends_on"])
                or ("backup" in record and record["backup"] not in asset_ids)):
            raise ValueError("Mission dependency does not identify its assets, backup or criticality.")
    if any(not set(record["approval_required_for"]) <= set(record["allowed_actions"])
           for record in data["response_policies"]):
        raise ValueError("Policy approval action is not allowed.")
    # Autonomy can only lift the per-action approval of an action that otherwise needs one.
    if any(not set(record["autonomy"]["eligible_actions"]) <= set(record["approval_required_for"])
           for record in data["response_policies"] if "autonomy" in record):
        raise ValueError("Policy autonomy covers an action outside its approval list.")


class ReferenceStore:
    """One reviewed reference document, read and checked at each use (the envelope, then the
    connector's `records` check), and its digest."""

    def __init__(self, path: Path, records: RecordCheck | None = None) -> None:
        self.path = Path(path)
        self.records = records

    def _load(self) -> tuple[dict[str, Any], str]:
        try:
            with self.path.open("rb") as source:
                raw = source.read(MAX_REFERENCE_BYTES + 1)
            if len(raw) > MAX_REFERENCE_BYTES:
                raise ValueError("Reference document exceeds size limit.")
            data = json.loads(raw.decode("utf-8"))
            validate_envelope(data)
            if self.records is not None:
                self.records(data)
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
