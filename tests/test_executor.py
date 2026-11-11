"""Synthetic Executor authority, state changes, and failure recovery."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from decision import snapshot_digest
from environment import ITEnvironment
from executor import ExecutorAuthority
from reference_store import ReferenceStore


class Journal:
    def __init__(self, fail_on: str | None = None) -> None:
        self.records: list[str] = []
        self.fail_on = fail_on

    def append(self, kind, record) -> None:
        assert kind == "audit"
        self.records.append(record["event_type"])
        if record["event_type"] == self.fail_on:
            raise OSError("synthetic audit failure")


def proposal(sandbox: ITEnvironment, references: ReferenceStore, action: str, target: str) -> dict:
    now = datetime.now(timezone.utc)
    return {"proposal_id": "DEC-TEST", "run_id": sandbox.run_id,
            "expires_at": (now + timedelta(minutes=15)).isoformat(),
            "evidence_digest": snapshot_digest(sandbox.snapshot()),
            "policy_sha256": references.catalog()["sha256"],
            "action": action, "target": target, "mission_impact": "Reviewed synthetic reporting impact."}


def setup(action: str, target: str, scenario: str = "unusual", fail_on: str | None = None):
    references = ReferenceStore()
    sandbox = ITEnvironment(references)
    sandbox.run(f"scenario {scenario}")
    journal = Journal(fail_on)
    authority = ExecutorAuthority(sandbox, references, journal)
    selected = proposal(sandbox, references, action, target)
    return sandbox, authority, journal, selected


def test_destination_block_requires_one_matching_grant_and_changes_only_target() -> None:
    sandbox, authority, journal, selected = setup("block_one_destination", "archive.example.test")
    before = sandbox.snapshot()["state"]
    assert authority.execute("unknown", "DEC-TEST", selected["action"], selected["target"])["status"] == "denied"
    grant = authority.issue(selected)
    assert authority.execute(grant, "DEC-TEST", "block_one_destination", "reports.partner.test")["status"] == "denied"
    assert sandbox.snapshot()["state"] == before
    grant = authority.issue(selected)
    result = authority.execute(grant, "DEC-TEST", selected["action"], selected["target"])
    assert result["status"] == "verified"
    assert result["after"]["blocked_destinations"] == ["archive.example.test"]
    assert all(result["after"][key] == value for key, value in before.items() if key != "blocked_destinations")
    assert authority.execute(grant, "DEC-TEST", selected["action"], selected["target"])["status"] == "denied"
    sandbox.run("report open")
    sandbox.run("report export")
    assert "blocked" in sandbox.run("sync archive")["lines"][0]
    assert journal.records == ["execution_started", "execution_verified"]


def test_isolation_and_reset_restore_synthetic_workstation() -> None:
    sandbox, authority, _, selected = setup("isolate_workstation", "workstation-07")
    grant = authority.issue(selected)
    result = authority.execute(grant, "DEC-TEST", selected["action"], selected["target"])
    assert result["status"] == "verified"
    assert result["after"]["workstation_connected"] is False
    assert result["after"]["reporting_app_available"] is False
    assert "isolated" in sandbox.run("report open")["lines"][0]
    sandbox.reset()
    assert sandbox.snapshot()["state"]["workstation_connected"] is True


def test_continued_monitoring_has_no_control_effect() -> None:
    sandbox, authority, journal, selected = setup("continue_monitoring", "", "normal")
    before = sandbox.snapshot()
    result = authority.execute(authority.issue(selected), "DEC-TEST", "continue_monitoring", "")
    assert result["status"] == "verified"
    assert sandbox.snapshot() == before
    assert journal.records == ["execution_started", "execution_verified"]


def test_changed_evidence_or_expired_proposal_cannot_execute() -> None:
    sandbox, authority, _, selected = setup("block_one_destination", "archive.example.test")
    grant = authority.issue(selected)
    sandbox.run("whoami")
    assert authority.execute(grant, "DEC-TEST", selected["action"], selected["target"])["status"] == "denied"
    assert not sandbox.snapshot()["state"]["blocked_destinations"]
    selected = proposal(sandbox, sandbox.references, "block_one_destination", "archive.example.test")
    selected["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    assert authority.execute(authority.issue(selected), "DEC-TEST", selected["action"], selected["target"])["status"] == "denied"


def test_failed_audit_after_change_rolls_back_owned_control() -> None:
    sandbox, authority, journal, selected = setup("isolate_workstation", "workstation-07",
                                                   fail_on="execution_verified")
    before = sandbox.snapshot()["state"]
    result = authority.execute(authority.issue(selected), "DEC-TEST", selected["action"], selected["target"])
    assert result["status"] == "rolled_back"
    assert sandbox.snapshot()["state"] == before
    assert journal.records == ["execution_started", "execution_verified", "execution_rolled_back"]


def test_failed_audit_before_change_does_not_touch_controls() -> None:
    sandbox, authority, journal, selected = setup("block_one_destination", "archive.example.test",
                                                   fail_on="execution_started")
    before = sandbox.snapshot()["state"]
    result = authority.execute(authority.issue(selected), "DEC-TEST", selected["action"], selected["target"])
    assert result["status"] == "failed"
    assert sandbox.snapshot()["state"] == before
    assert journal.records == ["execution_started", "execution_failed"]


def test_missing_policy_refuses_execution() -> None:
    sandbox, authority, _, selected = setup("isolate_workstation", "workstation-07")
    before = sandbox.snapshot()["state"]
    authority.references = type("MissingPolicy", (), {
        "catalog": lambda self: sandbox.references.catalog(),
        "lookup": lambda self, _category, _identifier: {"status": "unavailable"}})()
    result = authority.execute(authority.issue(selected), "DEC-TEST", selected["action"], selected["target"])
    assert result["status"] == "denied"
    assert sandbox.snapshot()["state"] == before


def test_denied_attempt_cannot_support_destination_block() -> None:
    sandbox, authority, _, selected = setup("block_one_destination", "archive.example.test",
                                             scenario="denied_attempt")
    result = authority.execute(authority.issue(selected), "DEC-TEST", selected["action"], selected["target"])
    assert result["status"] == "denied"
    assert sandbox.snapshot()["state"]["blocked_destinations"] == []
