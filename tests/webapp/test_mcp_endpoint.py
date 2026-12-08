"""The MCP endpoint needs the local API token (Z3): without it, it answers no capture, audit entry or request.

The agents and the Execution agent call MCP in process and never use this route.
"""

from __future__ import annotations

import pytest

from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from dashboard import tick

LIST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
HEADERS = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}


def call(s, body=LIST, **headers):
    """One MCP request without the page's token, which the fixture's browser sends by default."""
    s.browser.headers.pop("X-Dashboard-Token", None)
    return s.browser.post("/mcp", json=body, headers={**HEADERS, **headers})


def tool(name, **arguments):
    return {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": arguments}}


@pytest.mark.parametrize("header", ["Authorization", "X-Dashboard-Token"])
def test_the_local_api_token_opens_it(s, header):
    token = s.app.state.api_token
    reply = call(s, **{header: f"Bearer {token}" if header == "Authorization" else token})
    assert reply.status_code == 200, reply.text
    assert "get_audit_log" in {item["name"] for item in reply.json()["result"]["tools"]}


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer "}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic wrong"},
    {"X-Dashboard-Token": "wrong"}, {"X-Dashboard-Token": ""}, {"Authorization": "Bearer caf\xe9"},
])
def test_without_the_token_nothing_is_answered(s, headers):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    analyze(s)  # there is a capture, a report and an audit entry to read
    s.browser.headers.pop("X-Dashboard-Token", None)
    for body in (LIST, tool("get_audit_log", limit=5), tool("request_operator_approval", proposal_id="DEC-ABCDEF")):
        reply = s.browser.post("/mcp", json=body, headers={**HEADERS, **{k: v.encode("latin-1") for k, v in headers.items()}})
        assert reply.status_code == 403 and "result" not in reply.json(), reply.text
    assert s.browser.get("/mcp", headers=HEADERS).status_code == 403
    assert s.browser.delete("/mcp", headers=HEADERS).status_code == 403


@pytest.mark.parametrize("source", [None, "dashboard", "terminal", "hub"])
def test_a_token_that_isnt_ascii_is_refused_never_an_error(s, source):
    """FINAL-08: tokens are compared as bytes, so a header that isn't ASCII is a wrong token like any other."""
    s.browser.headers.pop("X-Dashboard-Token", None)
    headers = {"X-Dashboard-Token": "caf\xe9".encode("latin-1"), **({"X-Bounded-Source": source} if source else {})}
    for path in ("/api/overview", "/api/health"):
        assert s.browser.get(path, headers=headers).status_code == 403, path
    assert s.browser.post("/api/watch", json={"enabled": False}, headers=headers).status_code == 403


def test_the_pages_token_doesnt_open_it(s):
    """Any local program can load the page, so its token is no proof of this user."""
    assert call(s, **{"X-Dashboard-Token": s.app.state.dashboard_token}).status_code == 403
    assert call(s, Authorization=f"Bearer {s.app.state.dashboard_token}").status_code == 403


@pytest.mark.parametrize("headers", [{"Host": "example.test:8000"}, {"Host": "127.0.0.1:9"},
                                     {"Origin": "http://example.test"}, {"Origin": "null"}])
def test_another_host_or_origin_is_refused_with_the_token(s, headers):
    assert call(s, Authorization=f"Bearer {s.app.state.api_token}", **headers).status_code == 403


def test_a_loopback_origin_passes(s):
    reply = call(s, Authorization=f"Bearer {s.app.state.api_token}", Origin="http://127.0.0.1:8000")
    assert reply.status_code == 200, reply.text


def test_every_route_that_answers_evidence_or_an_audit_entry_needs_a_token(s):
    """The done-when: the page, its modules and `/api/agent` (a version and a name) are all that need none."""
    s.browser.headers.pop("X-Dashboard-Token", None)
    open_routes = {"/", "/favicon.ico", "/static/{path:path}", "/api/agent"}
    for route in s.app.router.routes:
        if route.path in open_routes:
            continue
        path = route.path.replace("{incident_id}", "INC-0000")
        for method in sorted((route.methods or {"GET", "POST"}) - {"HEAD", "OPTIONS"}):
            reply = s.browser.request(method, path, headers=HEADERS, json={} if method == "POST" else None)
            assert reply.status_code == 403, (method, route.path, reply.status_code)
