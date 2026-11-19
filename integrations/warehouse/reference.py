"""The warehouse's reviewed reference and its own record checks (O3c).

`reference/warehouse_reference.json` holds the lab's reviewed records. The core checks the envelope
every reference shares and the records it reads itself (product/reference_store.py); this module
checks the warehouse's: its assets (one user, a workstation and a business service, of known
kinds), its baselines (the routine workflow, the approved processes, flows and inventory reads,
the order rate or report count), its behavior guides, and that a mission dependency's backup is a
backup system. `WarehouseReferenceStore` is the store with both checks.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from product.reference_store import ReferenceStore, strings

REFERENCE_PATH = Path(__file__).resolve().parents[2] / "reference" / "warehouse_reference.json"
RECORD_KEYS = {
    "assets": ({"id", "kind", "name"}, {"role", "purpose", "requires"}),
    # Reference 0.6.0 adds the baseline's approved processes, flows and inventory reads, and 0.7.0
    # its detection rules (decision D16).
    "baselines": ({"id", "scope", "workflow", "known_destination", "limitations"},
                  {"usual_report_count", "expected_orders_per_step", "processes", "approved_flows", "inventory_reads",
                   "detection_rules", "metric_limits"}),
    "behavior_guides": ({"id", "title", "signals", "benign_explanations", "additional_evidence", "conclusion_limit"},
                        set()),
}
# One user, and at least one workstation and business service; other kinds may repeat (0.6.0).
REQUIRED_ASSET_KINDS = {"user", "workstation", "business_service"}
OPTIONAL_ASSET_KINDS = {"service_account", "external_destination", "backup_system", "database"}
# A baseline's processes and approved flows: records of exactly these fields.
PROCESS_FIELDS, FLOW_FIELDS = ("host", "process", "account", "approval"), ("host", "process", "destination")
APPROVALS = {"approved", "unknown"}
LISTS = {"workflow", "limitations", "signals", "benign_explanations", "additional_evidence", "requires"}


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
            and strings(value["readers"]) and value["readers"] != []
            and type(value["max_rows"]) is int and 1 <= value["max_rows"] <= 1_000_000)


def _field(key: str, value: Any) -> None:
    if key in LISTS:
        if not strings(value):
            raise ValueError(f"Invalid reference field: {key}.")
    elif key == "processes":
        if not _rows(value, PROCESS_FIELDS, ("host", "process")) or any(row["approval"] not in APPROVALS for row in value):
            raise ValueError("Invalid baseline processes.")
    elif key == "approved_flows":
        if not _rows(value, FLOW_FIELDS, FLOW_FIELDS):
            raise ValueError("Invalid baseline flows.")
    elif key == "inventory_reads":
        if not _inventory_reads(value):
            raise ValueError("Invalid baseline inventory reads.")
    elif key in {"usual_report_count", "expected_orders_per_step"}:
        if type(value) is not int or not 1 <= value <= 1000:
            raise ValueError("Invalid usual report count.")
    elif key == "known_destination":
        if (type(value) is not dict or set(value) != {"name", "address"}
                or any(type(v) is not str or not 0 < len(v) <= 120 for v in value.values())):
            raise ValueError("Invalid known destination.")
    elif key in {"detection_rules", "metric_limits"}:
        pass  # the core checks them (product/reference_store.py)
    elif type(value) is not str or not 0 < len(value) <= 240:
        raise ValueError(f"Invalid reference field: {key}.")


def validate_records(data: dict[str, Any]) -> None:
    """The warehouse's records, after the core's envelope check."""
    for collection, (required, optional) in RECORD_KEYS.items():
        for record in data[collection]:
            if not required <= set(record) or set(record) - required - optional:
                raise ValueError(f"Invalid reference record in {collection}.")
            if collection == "baselines" and len(set(record) & {"usual_report_count", "expected_orders_per_step"}) != 1:
                raise ValueError("Baseline needs exactly one workflow count.")
            for key, value in record.items():
                if key != "id":
                    _field(key, value)
    asset_ids = {record["id"] for record in data["assets"]}
    kinds = [record["kind"] for record in data["assets"]]
    names = [record["name"] for record in data["assets"]]
    if (not REQUIRED_ASSET_KINDS <= set(kinds) or set(kinds) - REQUIRED_ASSET_KINDS - OPTIONAL_ASSET_KINDS
            or kinds.count("user") != 1 or len(names) != len(set(names))):
        raise ValueError("Reference assets need one user, a workstation and a service, known kinds and unique names.")
    backups = {record["id"] for record in data["assets"] if record["kind"] == "backup_system"}
    if any("backup" in record and record["backup"] not in backups for record in data.get("mission_dependencies", [])):
        raise ValueError("Mission dependency does not identify its assets, backup or criticality.")
    if any(record["scope"] not in asset_ids for record in data["baselines"]):
        raise ValueError("Baseline scope does not identify an asset.")
    if any(any(ref not in asset_ids for ref in record.get("requires", [])) for record in data["assets"]):
        raise ValueError("Asset dependency does not identify an asset.")


class WarehouseReferenceStore(ReferenceStore):
    """The warehouse's reviewed reference: the core's envelope and the warehouse's records."""

    def __init__(self, path: Path = REFERENCE_PATH) -> None:
        super().__init__(path, validate_records)
