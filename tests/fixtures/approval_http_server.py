"""Isolated GUI/HTTP test server. Mocked LLM only; never reads real credentials.

Run with the project Python and --port for browser verification. This fixture is
not a product mode and must never be used as evidence of a live provider call.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bounded_response import agent, dashboard
from bounded_response.model_output import planning_decision_fields
from bounded_response.planning import ResponsePlanner
from bounded_response.response import ResponseControls
from mcp_server import server
import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--fault", choices=("scope",))
    args = parser.parse_args()
    source = ROOT / "examples" / "response_scenarios.json"
    os.environ[server.SCENARIO_PATH_ENV] = str(source)
    os.environ[server.EVENT_PATH_ENV] = str(ROOT / "tests" / "fixtures" / "security_events.jsonl")
    class Controls(ResponseControls):
        def _apply(self, flow_id: str) -> None:
            super()._apply(flow_id)
            if args.fault == "scope": self.flows["cooling-telemetry"] = False
    server.response_controls = Controls(lambda: source)
    dashboard.live_configuration = lambda: {"configured": True, "model": "synthetic-mocked-model",
        "max_output_tokens": 800, "message": "TEST FIXTURE: mocked provider, no paid API requests."}
    dashboard._live_args = lambda: SimpleNamespace(model="synthetic-mocked-model", api_key_file=None, base_url=None,
        trace_directory=str(ROOT / "runtime" / "traces"), max_tool_calls=8, max_output_tokens=800)
    agent.load_api_key = lambda *a: "synthetic-test-key"
    async def create(**kwargs: Any) -> Any:
        # The real workflow supplies the same source-bound candidate evidence.
        text = json.dumps(kwargs["input"])
        scenario = "cooling-lateral" if "cooling-lateral" in text else "cooling-egress"
        simulation = ResponsePlanner(source).simulate_response(scenario)
        return SimpleNamespace(id="mocked-http-response", status="completed", output=[],
            output_text=json.dumps({**planning_decision_fields(simulation), "explanation": "MOCKED API proposal: use the checked decision; human approval is required."}),
            usage=SimpleNamespace(input_tokens=12, output_tokens=6, total_tokens=18))
    class Model:
        responses = SimpleNamespace(create=create)
        async def close(self) -> None: pass
    agent._create_openai_client = lambda *a: Model()
    app = server.mcp.streamable_http_app(streamable_http_path="/mcp", stateless_http=True, json_response=True, host="127.0.0.1")
    dashboard.add_dashboard(app, host="127.0.0.1", port=args.port, mcp_path="/mcp", open_browser=False,
                            controls=server.response_controls)
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, log_level="info")


if __name__ == "__main__":
    main()
