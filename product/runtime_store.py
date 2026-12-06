"""Append-only local JSONL records: the reports and the audit trail.

Each line carries the digest of the line before it, and the journal's sealed head says how many there are
(section H, H4: product/chain.py), so an edited, added or removed line shows. `tail` returns the records without
their link; `verify` checks the chain. A journal rotates by size (RUN-1, `[storage]`): the next file's chain begins
where the last one ends, and only the newest rotated files stay."""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

from product import chain, integration_settings, operators, paths
from product.integration_settings import StorageSettings


RUNTIME_DIR = paths.runtime_dir()  # BRA_RUNTIME_DIR, else the clone's runtime/ (O2a)
# A report with its structured facts and explanations (SKILL-2, D66) beside their text; 8 KiB before.
MAX_RECORD_BYTES = 16 * 1024
# An audit entry's JSON details; an approval naming the flow target with every binding needs ~520.
MAX_DETAILS_CHARS = 1000
MEGABYTE = 1024 * 1024  # RUN-1: the unit of `[storage] journal_megabytes`
SCHEMAS = {
    "reports": ({"report_id", "created_at", "run_id", "window_minutes", "window_start",
                 "window_end", "reference_version", "reference_sha256", "model",
                 "assessment", "risk_level", "confidence", "observations", "hypotheses",
                 "missing_evidence", "event_ids", "reference_ids", "response_review",
                 "limitations"}, "RPT"),
    "audit": ({"audit_id", "created_at", "event_type", "subject_id", "details"}, "AUD"),
}


_WRITING = threading.Lock()  # one append (and its rotation) at a time in this process


class RuntimeJournal:
    def __init__(self, directory: Path = RUNTIME_DIR, limits: StorageSettings | None = None) -> None:
        self.directory = Path(directory)
        self.limits = limits  # RUN-1: None reads the [storage] settings in force at each append

    def append(self, kind: str, record: dict[str, Any]) -> None:
        """Called by trusted application code only; this is not an MCP tool."""
        if kind not in SCHEMAS:
            raise ValueError("Unknown journal kind.")
        fields, prefix = SCHEMAS[kind]
        # Q27b: a follow-up's finding; T3 (D50): the techniques the report names and the ones the rules tagged.
        # SKILL-2 (D66): the facts and explanations the text fields were written from; older reports have none.
        optional = ({"mode", "event_sequence", "evidence_digest", "anomaly_ids", "follow_up", "techniques", "techniques_seen",
                     "facts", "explanations"} if kind == "reports" else {"operator"})
        if kind == "audit" and "operator" not in record and operators.label():
            record = {**record, "operator": operators.label()}  # TRUST-1 (D77): who acted, with their role
        if type(record) is not dict or not fields <= set(record) or set(record) - fields - optional:
            raise ValueError("Invalid journal record fields.")
        identifier = record["report_id" if kind == "reports" else "audit_id"]
        if type(identifier) is not str or not re.fullmatch(prefix + r"-[A-Z0-9-]{1,40}", identifier):
            raise ValueError("Invalid journal identifier.")
        for key, value in record.items():
            if key in {"event_ids", "reference_ids", "anomaly_ids", "observations", "hypotheses",
                       "missing_evidence", "limitations"}:
                if (type(value) is not list or len(value) > 20 or
                        any(type(item) is not str or len(item) > 300 for item in value)):
                    raise ValueError(f"Invalid journal field: {key}.")
            elif key == "window_minutes":
                if type(value) is not int or not 1 <= value <= 60:
                    raise ValueError("Invalid journal window.")
            elif key == "response_review":
                if type(value) is not bool:
                    raise ValueError("Invalid journal review flag.")
            elif key == "follow_up":  # Q27b: checked by the report's own validation first
                if type(value) is not dict or len(json.dumps(value)) > 8000:
                    raise ValueError("Invalid journal follow-up.")
            elif key == "techniques":  # T3: checked by the report's own validation first
                if type(value) is not list or len(value) > 4 or any(type(item) is not dict for item in value) \
                        or len(json.dumps(value)) > 3000:
                    raise ValueError("Invalid journal techniques.")
            elif key in {"facts", "explanations"}:  # SKILL-2: checked by the report's own validation first
                if (type(value) is not list or len(value) > 12 or any(type(item) is not dict for item in value)
                        or len(json.dumps(value)) > 8000):
                    raise ValueError(f"Invalid journal field: {key}.")
            elif key == "techniques_seen":
                if type(value) is not list or len(value) > 24 or any(type(item) is not str or len(item) > 12
                                                                     for item in value):
                    raise ValueError("Invalid journal techniques.")
            elif type(value) is not str or len(value) > (MAX_DETAILS_CHARS if key == "details" else 500):
                raise ValueError(f"Invalid journal field: {key}.")
        encoded = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > MAX_RECORD_BYTES:
            raise ValueError("Journal record exceeds size limit.")
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f"{kind}.jsonl"
        limits = self.limits or integration_settings.storage_settings()
        with _WRITING:
            secret = chain.key()
            try:
                full = path.stat().st_size + len(encoded) + 100 > limits.journal_megabytes * MEGABYTE
            except FileNotFoundError:
                full = False
            if full:  # RUN-1: the next file begins where this one ends
                chain.rotate(path, kind, secret, limits.journal_files)
            line = chain.next_line(path, record, kind, secret)  # H4: the record with the digest of the line before
            with path.open("ab") as destination:
                destination.write(line + b"\n")
            chain.commit(path, line, kind, secret)

    def sizes(self) -> dict[str, dict[str, int]]:
        """RUN-1: each journal's bytes and files, the rotated ones with the current one."""
        found = {}
        for kind in SCHEMAS:
            path = self.directory / f"{kind}.jsonl"
            files = [path] if path.exists() else []
            files += [each for _generation, each in chain.rotated_files(path)]
            total = 0
            for each in files:
                try:
                    total += each.stat().st_size
                except OSError:
                    pass
            found[kind] = {"bytes": total, "files": len(files)}
        return found

    def verify(self, kind: str) -> chain.Verdict:
        """Whether the journal's lines are the ones its sealed head chains (H4)."""
        if kind not in SCHEMAS:
            raise ValueError("Unknown journal kind.")
        return chain.verify_journal(self.directory / f"{kind}.jsonl", kind, chain.key(create=False))

    def tail(self, kind: str, limit: int) -> list[dict[str, Any]]:
        """The newest well-formed records, newest first; reads at most the file's last 256 KiB."""
        if kind not in SCHEMAS or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Invalid journal read.")
        path = self.directory / f"{kind}.jsonl"
        fields, _ = SCHEMAS[kind]
        records: list[dict[str, Any]] = []
        # RUN-1: a file that just rotated holds few lines; the newest ones before it are in the rotated files.
        rotated = chain.rotated_files(path)
        for source_path in [path, *(each for _generation, each in reversed(rotated))]:
            try:
                with source_path.open("rb") as source:
                    source.seek(0, 2)
                    size = source.tell()
                    source.seek(max(0, size - 256 * 1024))
                    raw = source.read()
            except FileNotFoundError:
                continue
            lines = raw.split(b"\n")
            if size > 256 * 1024:
                lines = lines[1:]  # the first line may be cut off
            for line in reversed(lines):
                if len(records) == limit:
                    return records
                try:
                    record = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                if type(record) is dict and fields <= set(record) and len(line) <= MAX_RECORD_BYTES + 100:
                    records.append(chain.strip(record))
        return records
