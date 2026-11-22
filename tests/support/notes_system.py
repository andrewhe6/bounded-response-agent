"""A small synthetic system built on contract_kit, for tests (O13a, O5): a notes service.

Staff read notes through an API with API keys; an export job uploads a nightly export to
`export.example.test`. It has one action of each shape Bounded Response compares: a flow restriction, a
key revocation, a destination block, a read-only switch (each with its reversal) and a repair.
Everything is in memory; nothing here touches a real system.
"""

from __future__ import annotations

from contract_kit.system import Action, ContractSystem, Health, Probe, Refused

READ_TOKEN = "notes-read-token-0123456789"
CONTROL_TOKEN = "notes-control-token-9876543210"
FLOW = "exporter/export-helper>export.example.test"  # a helper the baseline never approved
DESTINATION = "export.example.test"
KEYS = ("key-staff", "key-ops")


class NotesSystem:
    """The notes service and its contract side."""

    def __init__(self, *, retained_events: int = 1024, read_token: str | None = READ_TOKEN) -> None:
        self.restricted = self.blocked = self.read_only = False
        self.revoked: set[str] = set()
        self.exporter_up, self.api_up, self.reads = True, True, 0
        self.contract = ContractSystem(
            system="notes", event_prefix="nts", deployment_id="notes-dep-0001", business_unit="reads",
            health=self.health, control_token=CONTROL_TOKEN, read_token=read_token, retained_events=retained_events,
            functions=[{"id": "note-reading", "label": "Note reading"}, {"id": "export", "label": "Nightly export"}],
            counters=[{"series": "bytes_out", "labels": ["source", "destination", "outcome"], "unit": "bytes"},
                      {"series": "reads", "labels": ["key", "outcome"], "unit": "notes"}],
            event_types=["key_use", "note_read", "export_upload", "health_condition"])
        add = self.contract.add_action
        add(Action("restrict_export_flow", "restrict_flow", FLOW, "Deny the export helper's uploads.", 1,
                   lambda on: setattr(self, "restricted", on), lambda: self.restricted, "allow_export_flow"))
        add(Action("revoke_key", "revoke_credential", "key-ops", "Revoke the ops API key.", 2,
                   self._revoke, lambda: "key-ops" in self.revoked, "restore_key"))
        add(Action("block_export_destination", "block_destination", DESTINATION, "Block every upload to it.", 3,
                   lambda on: setattr(self, "blocked", on), lambda: self.blocked, "unblock_export_destination"))
        add(Action("set_read_only", "degrade", "notes-api", "Refuse every write and export.", 5,
                   lambda on: setattr(self, "read_only", on), lambda: self.read_only, "set_read_write"))
        add(Action("restart_exporter", "repair", "exporter", "Restart the export job's worker.", 1, self._restart))
        self.contract.add_probe(Probe("export", "Run the export once.", lambda: self.export(1024, probe=True)))
        self.contract.add_probe(Probe("helper_export", "Run the export helper once.",
                                      lambda: self.export(1024, probe=True, process="export-helper")))
        self.contract.add_probe(Probe("key_read", "Read one note with the ops key.", lambda: self.read("key-ops")))
        self.reset()

    def _revoke(self, on: bool) -> None:
        (self.revoked.add if on else self.revoked.discard)("key-ops")

    def _restart(self, on: bool) -> None:
        if self.exporter_up:
            raise Refused("not_failed")
        self.exporter_up = True

    def reset(self) -> str:
        self.restricted = self.blocked = self.read_only = False
        self.revoked.clear()
        self.exporter_up, self.api_up, self.reads = True, True, 0
        return self.contract.new_run()

    def health(self) -> Health:
        return Health(healthy=self.api_up, requirement="Staff can read notes through the API.",
                      services={"notes-api": self.api_up, "exporter": self.exporter_up}, business_count=self.reads)

    # ----- activity -----

    def read(self, key: str, note: str = "note-0001") -> str:
        outcome = "denied" if key in self.revoked else "allowed"
        self.contract.record("key_use", "notes-api", outcome, key=key, operation="read")
        if outcome == "allowed":
            self.reads += 1
            self.contract.record("note_read", "notes-api", "allowed", key=key, note=note)
        self.contract.count("reads", 1, key=key, outcome=outcome)
        return outcome

    def export(self, size: int, *, probe: bool = False, process: str = "export-job",
               destination: str = DESTINATION, account: str = "svc-export") -> str:
        if not self.exporter_up:
            return "failed"
        flow_denied = self.restricted and process == "export-helper" and destination == DESTINATION
        key_denied = account in self.revoked
        outcome = ("denied" if (flow_denied or key_denied or (self.blocked and destination == DESTINATION)
                                or self.read_only) else "allowed")
        self.contract.record("export_upload", "exporter", outcome, process=process, account=account,
                             destination=destination, bytes=size if outcome == "allowed" else 0, probe=probe)
        self.contract.count("bytes_out", size if outcome == "allowed" else 0, source="exporter",
                            destination=destination, outcome=outcome)
        return outcome

    def crash_exporter(self) -> None:
        self.exporter_up = False
        self.contract.record("health_condition", "exporter", "failed", service="exporter", available=False)
