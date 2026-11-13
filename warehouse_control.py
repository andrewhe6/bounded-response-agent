"""Trusted, fixed warehouse transport. Never export the container credential."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

from integration_settings import WarehouseSettings, load_warehouse_settings
from warehouse_adapter import NoRedirect

DESTINATION = "archive.example.test"
BLOCK = "block_one_destination"
UNBLOCK = "unblock_one_destination"
# The lab's Compose project. The transport runs only from a lab_dir whose
# compose.yaml declares it, so `docker compose exec` reaches that lab.
COMPOSE_PROJECT = re.compile(r"^name:[ \t]*(['\"]?)warehouse-demo\1[ \t]*(#[^\r\n]*)?\r?$", re.MULTILINE)
MAX_COMPOSE_BYTES = 64 * 1024

# Constant program, not a command template. The only variable argv are validated
# operation and approval-bound run ID. No demo.Client current-run fallback.
CONTROL_PROGRAM = r'''
import json, re, sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, HTTPRedirectHandler, build_opener
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
def main():
    run, operation = sys.argv[1:]
    if not re.fullmatch(r"[a-f0-9]{24}", run):
        return {"status": None}
    if operation in ("block_one_destination", "unblock_one_destination"):
        path = "/control"
        body = {"run_id": run, "action": operation, "target": "archive.example.test"}
    elif operation == "probe":
        path = "/operator/step"
        body = {"run_id": run, "activity": "helper"}
    else:
        return {"status": None}
    request = Request("http://127.0.0.1:8001" + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + Path("/state/control-token").read_text().strip()})
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=8) as response:
            if response.status != 200:
                return {"status": response.status, "error": "control_rejected"}
            raw = response.read(4097)
            result = json.loads(raw) if len(raw) <= 4096 else None
        return {"status": 200, "result": result}
    except HTTPError as error:
        # Classify by the contract v2 error code only. Never print an arbitrary response/error.
        reasons = {"run_stale": "stale_run", "step_budget_exhausted": "budget_exhausted",
            "peer_rejected": "peer_rejected", "peer_unavailable": "peer_unavailable",
            "unavailable": "peer_unavailable", "unauthorized": "unauthorized",
            "target_out_of_scope": "invalid_scope", "unsupported_action": "invalid_scope"}
        try:
            raw = error.read(4097)
            body = json.loads(raw) if len(raw) <= 4096 else {}
            if type(body) is not dict or type(body.get("code")) is not str:
                body = {}
        except Exception:
            body = {}
        return {"status": error.code, "error": reasons.get(body.get("code"), "control_rejected")}
try:
    result = main()
except Exception:
    result = {"status": None}
# Only schema-checked, non-secret fields can leave this process: contract v2 key sets.
def rule(value):
    return (type(value) is dict and set(value) == {"run_id", "destination", "blocked"}
        and value["run_id"] == sys.argv[1] and value["destination"] == "archive.example.test"
        and type(value["blocked"]) is bool)
def sequence(value):
    return (type(value) is dict and set(value) == {"after", "last"}
        and all(type(value[k]) is int for k in value) and 0 <= value["after"] <= value["last"])
body = result.get("result")
if result.get("status") == 200:
    valid = type(body) is dict and body.get("run_id") == sys.argv[1]
    if sys.argv[2] == "probe":
        valid = (valid and set(body) == {"run_id", "orders_accepted", "requests", "event_sequence"}
            and type(body["orders_accepted"]) is int and 0 <= body["orders_accepted"] <= 2
            and body["requests"] in (["observed"], ["denied"], ["failed"], [])
            and sequence(body["event_sequence"]))
    else:
        valid = (valid and set(body) == {"run_id", "before", "after", "event_sequence"}
            and rule(body["before"]) and rule(body["after"]) and sequence(body["event_sequence"]))
    if not valid:
        result = {"status": None}
print(json.dumps(result))
'''

PROBE_KEYS = {"run_id", "orders_accepted", "requests", "event_sequence"}
CONTROL_KEYS = {"run_id", "before", "after", "event_sequence"}
RULE_KEYS = {"run_id", "destination", "blocked"}


def valid_sequence(value) -> bool:
    """Contract v2 event_sequence: the events with after < sequence <= last."""
    return (type(value) is dict and set(value) == {"after", "last"}
            and all(type(value[key]) is int for key in value) and 0 <= value["after"] <= value["last"])


def valid_reply(operation: str, body, run_id: str) -> bool:
    """The host-side copy of the in-container check: exact contract v2 key sets."""
    if type(body) is not dict or body.get("run_id") != run_id:
        return False
    if operation == "probe":
        return (set(body) == PROBE_KEYS and type(body["orders_accepted"]) is int
                and 0 <= body["orders_accepted"] <= 2
                and body["requests"] in (["observed"], ["denied"], ["failed"], [])
                and valid_sequence(body["event_sequence"]))
    return (set(body) == CONTROL_KEYS and valid_sequence(body["event_sequence"])
            and all(type(body[key]) is dict and set(body[key]) == RULE_KEYS
                    and body[key]["run_id"] == run_id and body[key]["destination"] == DESTINATION
                    and type(body[key]["blocked"]) is bool for key in ("before", "after")))


def valid_run(run_id):
    if type(run_id) is not str or not re.fullmatch(r"[a-f0-9]{24}", run_id):
        raise ValueError("Invalid approval-bound warehouse run.")


def compose_dir(settings: WarehouseSettings) -> Path:
    """The configured lab folder, only if its compose.yaml declares the lab's project."""
    if settings.lab_dir is None:
        raise ValueError("lab_dir_unset")
    try:
        with (settings.lab_dir / "compose.yaml").open("rb") as source:
            raw = source.read(MAX_COMPOSE_BYTES + 1)
        text = raw.decode("utf-8")
    except (OSError, UnicodeError):
        raise ValueError("lab_dir_invalid") from None
    if len(raw) > MAX_COMPOSE_BYTES or not COMPOSE_PROJECT.search(text):
        raise ValueError("lab_dir_invalid")
    return settings.lab_dir


class WarehouseControl:
    def __init__(self, settings: WarehouseSettings | None = None) -> None:
        # None: read the private settings at use, so a fixed file is picked up.
        self.settings = settings

    def _settings(self) -> WarehouseSettings:
        return self.settings or load_warehouse_settings()

    def writable(self) -> bool:
        """Whether a write could be sent at all; checked before a grant is spent."""
        try:
            compose_dir(self._settings())
            return True
        except ValueError:
            return False

    def read(self, route: str, run_id: str) -> dict:
        valid_run(run_id)
        if route not in {"ready", "events", "health", "rules"}:
            raise ValueError("Unsupported warehouse read.")
        path = (f"/events?limit=100&after=0&run_id={run_id}" if route == "events" else "/" + route)
        try:
            base = self._settings().read_url
        except ValueError:
            raise ValueError("read_unavailable") from None
        try:
            with build_opener(ProxyHandler({}), NoRedirect()).open(base + path, timeout=2) as response:
                raw = response.read(64 * 1024 + 1)
            result = json.loads(raw) if len(raw) <= 64 * 1024 else None
            if type(result) is not dict:
                raise ValueError
            return result
        except HTTPError as error:
            if error.code == 409:
                raise ValueError("run_changed") from None
            raise ValueError("read_unavailable") from None
        except (OSError, ValueError, RecursionError):
            raise ValueError("read_unavailable") from None

    def write(self, operation: str, run_id: str) -> dict:
        valid_run(run_id)
        if operation not in {BLOCK, UNBLOCK, "probe"}:
            raise ValueError("Unsupported warehouse operation.")
        try:
            # Nothing is sent without a lab_dir that declares the lab's project.
            cwd = compose_dir(self._settings())
        except ValueError:
            return {"status": None}
        try:
            completed = subprocess.run(
                ["docker", "compose", "exec", "-T", "orders", "python", "-c",
                 CONTROL_PROGRAM, run_id, operation], cwd=cwd, shell=False,
                capture_output=True, text=True, timeout=20, check=False)
            if completed.returncode or len(completed.stdout) > 4096:
                return {"status": None}
            result = json.loads(completed.stdout)
            # Do not relay stderr, exceptions or arbitrary subprocess output.
            if (type(result) is not dict or type(result.get("status")) not in {int, type(None)}
                    or (result.get("status") is not None and not 100 <= result["status"] <= 599)):
                return {"status": None}
            if result.get("status") != 200:
                reason = result.get("error")
                allowed = {"stale_run", "budget_exhausted", "peer_rejected", "peer_unavailable",
                           "unauthorized", "invalid_scope", "control_rejected"}
                return {"status": result.get("status"),
                        "error": reason if type(reason) is str and reason in allowed else "response_unavailable"}
            # Validate again at the host boundary; arbitrary stdout is never a trace.
            body = result["result"]
            return {"status": 200, "result": body} if valid_reply(operation, body, run_id) else {"status": None}
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
            return {"status": None}
