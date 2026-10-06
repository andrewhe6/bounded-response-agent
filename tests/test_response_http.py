"""Real local Streamable HTTP planning/approval/execution with a mocked provider."""

import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pytest


@pytest.mark.parametrize("fault,outcome", [(None, "verified"), ("scope", "rolled_back")])
def test_full_http_operator_workflow_and_reset(fault, outcome):
    root = Path(__file__).resolve().parents[1]
    source = root / "examples" / "response_scenarios.json"
    before = source.read_bytes()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    arguments = [sys.executable, str(root / "tests" / "fixtures" / "approval_http_server.py"), "--port", str(port)]
    if fault: arguments += ["--fault", fault]
    process = subprocess.Popen(arguments, cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 15
        while True:
            try:
                with urlopen(url, timeout=1) as response: html = response.read().decode()
                break
            except (URLError, TimeoutError):
                assert process.poll() is None, "Mock HTTP fixture exited before serving."
                assert time.monotonic() < deadline, "Mock HTTP fixture did not start."
                time.sleep(.05)
        token = re.search(r'"token": "([^"]+)"', html).group(1)
        def call(path, payload=None):
            request = Request(url + path, headers={"X-Dashboard-Token": token, "Content-Type": "application/json"},
                data=json.dumps(payload).encode() if payload is not None else None)
            with urlopen(request, timeout=10) as response: return json.loads(response.read())
        def finished():
            timeout = time.monotonic() + 15
            while True:
                state = call("/api/state")
                if state["job"]["status"] != "running": return state
                assert time.monotonic() < timeout, "HTTP response workflow timed out."
                time.sleep(.05)
        call("/api/run", {"action": "live", "case": "cooling-egress", "confirmed": True})
        proposal = finished()
        assert "mocked provider" in proposal["configuration"]["message"]
        assert proposal["job"]["status"] == "completed" and proposal["job"]["completed_tools"] == 5
        approval = proposal["response"]["approval"]
        assert approval["status"] == "pending"
        payload = {"action": "approve", "approval_id": approval["approval_id"], "job_id": approval["job_id"]}
        call("/api/run", payload)
        actual = finished()
        assert actual["response"]["outcome"]["status"] == outcome
        assert actual["response"]["state"]["cooling_monitoring_available"] is True
        assert actual["response"]["state"]["threat_contained"] is (outcome == "verified")
        assert actual["job"]["api_requests"] == proposal["job"]["api_requests"] == 1  # Mock attempts only.
        assert actual["job"]["completed_tools"] == (7 if outcome == "verified" else 8)
        with pytest.raises(HTTPError) as error: call("/api/run", payload)
        assert error.value.code == 409
        call("/api/run", {"action": "reset"})
        reset = call("/api/state")
        assert reset["job"]["status"] == "idle" and reset["response"]["approval"] is None
        assert reset["response"]["state"]["threat_contained"] is False
        assert source.read_bytes() == before
    finally:
        if process.poll() is None:
            process.terminate()
            try: process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
