"""Append-only local JSONL records for a future Monitor/Decision workflow."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


RUNTIME_DIR = Path(__file__).with_name("runtime")
MAX_RECORD_BYTES = 8192
SCHEMAS = {
    "reports": ({"report_id", "created_at", "run_id", "window_minutes", "window_start",
                 "window_end", "reference_version", "reference_sha256", "model",
                 "assessment", "risk_level", "confidence", "observations", "hypotheses",
                 "missing_evidence", "event_ids", "reference_ids", "decision_review",
                 "limitations"}, "RPT"),
    "audit": ({"audit_id", "created_at", "event_type", "subject_id", "details"}, "AUD"),
}


class RuntimeJournal:
    def __init__(self, directory: Path = RUNTIME_DIR) -> None:
        self.directory = Path(directory)

    def append(self, kind: str, record: dict[str, Any]) -> None:
        """Called by trusted application code only; this is not an MCP tool."""
        if kind not in SCHEMAS:
            raise ValueError("Unknown journal kind.")
        fields, prefix = SCHEMAS[kind]
        optional = {"mode", "event_sequence", "warehouse_evidence_digest"} if kind == "reports" else set()
        if type(record) is not dict or not fields <= set(record) or set(record) - fields - optional:
            raise ValueError("Invalid journal record fields.")
        identifier = record["report_id" if kind == "reports" else "audit_id"]
        if type(identifier) is not str or not re.fullmatch(prefix + r"-[A-Z0-9-]{1,40}", identifier):
            raise ValueError("Invalid journal identifier.")
        for key, value in record.items():
            if key in {"event_ids", "reference_ids", "observations", "hypotheses",
                       "missing_evidence", "limitations"}:
                if (type(value) is not list or len(value) > 20 or
                        any(type(item) is not str or len(item) > 300 for item in value)):
                    raise ValueError(f"Invalid journal field: {key}.")
            elif key == "window_minutes":
                if type(value) is not int or not 1 <= value <= 60:
                    raise ValueError("Invalid journal window.")
            elif key == "decision_review":
                if type(value) is not bool:
                    raise ValueError("Invalid journal review flag.")
            elif type(value) is not str or len(value) > 500:
                raise ValueError(f"Invalid journal field: {key}.")
        encoded = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > MAX_RECORD_BYTES:
            raise ValueError("Journal record exceeds size limit.")
        self.directory.mkdir(parents=True, exist_ok=True)
        with (self.directory / f"{kind}.jsonl").open("ab") as destination:
            destination.write(encoded + b"\n")
