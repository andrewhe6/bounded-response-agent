"""Bounded, read-only access to operator-reviewed synthetic reference data."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any


REFERENCE_PATH = Path(__file__).with_name("reference") / "reference_data.json"
MAX_REFERENCE_BYTES = 64 * 1024
COLLECTIONS = {"assets": "ASSET", "baselines": "BASE", "behavior_guides": "BEH",
               "response_policies": "POL"}
TOP_KEYS = {"schema_version", "dataset_id", "version", "synthetic", "reviewed_on",
            "organization", *COLLECTIONS}
RECORD_KEYS = {
    "assets": ({"id", "kind", "name"}, {"role", "purpose", "requires"}),
    "baselines": ({"id", "scope", "workflow", "known_destination", "limitations"}, {"usual_report_count", "expected_orders_per_step"}),
    "behavior_guides": ({"id", "title", "signals", "benign_explanations", "additional_evidence", "conclusion_limit"}, set()),
    "response_policies": ({"id", "title", "allowed_actions", "approval_required_for", "constraints", "limitations"}, set()),
}


def _strings(value: Any, *, maximum: int = 12) -> bool:
    return (type(value) is list and len(value) <= maximum
            and all(type(item) is str and 0 < len(item) <= 240 for item in value))


def _validate(data: Any) -> None:
    if type(data) is not dict or set(data) != TOP_KEYS:
        raise ValueError("Reference document has an unknown or incomplete schema.")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1 or data["synthetic"] is not True:
        raise ValueError("Reference document must use schema version 1 and synthetic data.")
    for key in ("dataset_id", "version", "reviewed_on", "organization"):
        if type(data[key]) is not str or not 0 < len(data[key]) <= 120:
            raise ValueError(f"Invalid reference metadata: {key}.")
    seen: set[str] = set()
    for collection, prefix in COLLECTIONS.items():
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
                           "constraints", "requires"}:
                    if not _strings(value):
                        raise ValueError(f"Invalid reference field: {key}.")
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
    if (set(kinds) != {"user", "workstation", "business_service"}
            or len(kinds) != len(set(kinds))):
        raise ValueError("Reference assets must include unique user, workstation, and service kinds.")
    if any(record["scope"] not in asset_ids for record in data["baselines"]):
        raise ValueError("Baseline scope does not identify an asset.")
    if any(any(ref not in asset_ids for ref in record.get("requires", [])) for record in data["assets"]):
        raise ValueError("Asset dependency does not identify an asset.")
    if any(not set(record["approval_required_for"]) <= set(record["allowed_actions"])
           for record in data["response_policies"]):
        raise ValueError("Policy approval action is not allowed.")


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
                                         for name in COLLECTIONS}, "limitations": []}

    def lookup(self, collection: str, identifier: str) -> dict[str, Any]:
        if collection not in COLLECTIONS or type(identifier) is not str or len(identifier) > 48:
            return {"status": "invalid_request", "limitations": ["Invalid reference lookup."]}
        try:
            data, digest = self._load()
        except ValueError as error:
            return {"status": "unavailable", "limitations": [str(error)]}
        record = next((item for item in data[collection] if item["id"] == identifier), None)
        if record is None:
            return {"status": "not_found", "identifier": identifier,
                    "limitations": ["No matching reviewed reference was found."]}
        return {"status": "ok", "synthetic": True, "version": data["version"],
                "sha256": digest, "record": record, "limitations": []}

    def context(self) -> dict[str, Any]:
        """Return the narrow static context used by the existing environment tool."""
        try:
            data, digest = self._load()
        except ValueError as error:
            return {"status": "unavailable", "limitations": [str(error)]}
        assets = {item["kind"]: item for item in data["assets"]}
        baseline = next((item for item in data["baselines"]
                         if item["id"] == "BASE-REPORT-01"), None)
        if baseline is None or baseline["scope"] != assets["workstation"]["id"]:
            return {"status": "unavailable", "limitations": [
                "Reporting workstation baseline is missing or mismatched."]}
        service_requirements = assets["business_service"].get("requires", [])
        return {"status": "ok", "organization": data["organization"],
                "user": {"id": assets["user"]["name"], "role": assets["user"]["role"]},
                "workstation": {"id": assets["workstation"]["name"],
                                "purpose": assets["workstation"]["purpose"]},
                "business_service": {"id": assets["business_service"]["name"],
                                     "purpose": assets["business_service"]["purpose"],
                                     "requires_account": assets["user"]["id"] in service_requirements,
                                     "requires_workstation": assets["workstation"]["id"] in service_requirements},
                "known_workflow": baseline["workflow"],
                "known_destination": baseline["known_destination"],
                "reference_version": data["version"], "reference_sha256": digest,
                "limitations": baseline["limitations"]}
