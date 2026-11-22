"""C6a: request_operator_approval records a pending request and never grants anything."""

import asyncio
import json
from datetime import datetime, timedelta, timezone

from mcp import Client

import server
from integrations.warehouse import control_tools as warehouse_mcp_control
from product.approvals import ApprovalRequests
from product.runtime_store import RuntimeJournal
from warehouse_reviews import audit, propose
from warehouse_reviews import review  # noqa: F401 - a fixture

PROPOSAL = {"proposal_id": "DEC-ABC123", "mode": "warehouse", "action": "block_one_destination",
            "target": "archive.example.test"}


def offered(tmp_path, minutes=10):
    requests = ApprovalRequests()
    expires = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()
    journal = RuntimeJournal(tmp_path)
    requests.offer({**PROPOSAL, "expires_at": expires}, journal)
    return requests, journal


def entries(journal):
    path = journal.directory / "audit.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_a_request_is_recorded_once_and_resolved_by_the_operator(tmp_path):
    requests, journal = offered(tmp_path)
    first = requests.request("DEC-ABC123")
    assert first["status"] == "pending" and first["action"] == "block_one_destination"
    assert first["target"] == "archive.example.test" and first["expires_at"]
    assert requests.request("DEC-ABC123")["status"] == "pending"
    assert [e["event_type"] for e in entries(journal)] == ["warehouse_approval_requested"]
    assert entries(journal)[0]["subject_id"] == "DEC-ABC123"
    requests.resolve("DEC-ABC123", "approve")
    assert requests.status("DEC-ABC123")["status"] == "approved"
    assert requests.request("DEC-ABC123")["status"] == "approved"  # nothing reopens it
    assert len(entries(journal)) == 1
    requests.resolve("DEC-OTHER", "reject")
    assert requests.status("DEC-ABC123")["status"] == "approved"


def test_rejected_expired_unknown_and_cleared(tmp_path):
    requests, journal = offered(tmp_path)
    requests.request("DEC-ABC123")
    requests.resolve("DEC-ABC123", "reject")
    assert requests.status("DEC-ABC123")["status"] == "rejected"
    expired, journal = offered(tmp_path / "expired", minutes=-1)
    assert expired.request("DEC-ABC123")["status"] == "expired" and entries(journal) == []
    assert requests.request("DEC-NOPE")["status"] == "not_found"
    requests.clear()
    assert requests.request("DEC-ABC123")["status"] == "not_found"


def test_unrecordable_request_stays_unrequested(tmp_path):
    requests, _ = offered(tmp_path)
    (tmp_path / "audit.jsonl").mkdir()  # the journal cannot be written
    assert requests.request("DEC-ABC123")["status"] == "unavailable"
    assert requests.status("DEC-ABC123")["status"] == "pending"  # offered, still awaiting a request
    assert requests._current["status"] is None


def test_the_mcp_tool_validates_and_never_returns_a_grant(tmp_path, monkeypatch):
    requests, journal = offered(tmp_path)
    monkeypatch.setattr(warehouse_mcp_control, "approvals", requests)
    async def check():
        async with Client(server.mcp) as session:
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            assert tools["request_operator_approval"].annotations.read_only_hint is False
            assert tools["request_operator_approval"].annotations.destructive_hint is False
            for bad in ({"proposal_id": "x"}, {"proposal_id": "DEC-" + "A" * 60}, {}):
                assert (await session.call_tool("request_operator_approval", bad)).is_error
            return await session.call_tool("request_operator_approval", {"proposal_id": "DEC-ABC123"})
    result = asyncio.run(check()).structured_content
    assert result["status"] == "pending" and set(result) == {
        "status", "proposal_id", "action", "target", "expires_at", "limitations"}
    assert [e["event_type"] for e in entries(journal)] == ["warehouse_approval_requested"]


def test_dashboard_review_resolves_the_request_and_monitoring_requests_nothing(review):
    browser, app, reads, ref, journal = review
    request = propose(review)
    proposal_id = request["proposal_id"]
    async def ask():
        async with Client(server.mcp) as session:
            return (await session.call_tool("request_operator_approval",
                                            {"proposal_id": proposal_id})).structured_content
    assert browser.portal.call(ask)["status"] == "pending"
    assert [e["event_type"] for e in audit(journal)][-1] == "warehouse_approval_requested"
    assert app.state.grants._grants == {}  # a request alone grants nothing
    # Rejecting the block is answered with the less disruptive restriction, then with that
    # restriction once more; each answer is the one current proposal, offered but not yet requested.
    for expected in ("less_disruptive", "resuggested"):
        answer = browser.post("/api/response/review", json={**request, "choice": "reject"}).json()["proposal"]
        assert answer["after_rejection"] == expected and answer["action"] == "restrict_network_flow"
        assert warehouse_mcp_control.approvals.status(request["proposal_id"])["status"] == "not_found"
        assert warehouse_mcp_control.approvals.status(answer["proposal_id"])["status"] == "pending"
        request = {key: answer[key] for key in ("proposal_id", "action", "target")}
    final = browser.post("/api/response/review", json={**request, "choice": "reject"}).json()
    assert final["operator_choice"] == "reject" and final["status"] == "reviewed"
    assert warehouse_mcp_control.approvals.status(request["proposal_id"])["status"] == "rejected"
    assert app.state.grants._grants == {}
