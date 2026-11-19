"""Trusted, fixed warehouse transport. Never export the container credential."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

from integrations.warehouse.settings import WarehouseSettings, load_warehouse_settings
from integrations.warehouse.adapter import NoRedirect

DESTINATION = "archive.example.test"
BLOCK = "block_one_destination"
UNBLOCK = "unblock_one_destination"
# The lab's Compose project. The transport runs only from a lab_dir whose
# compose.yaml declares it, so `docker compose exec` reaches that lab.
COMPOSE_PROJECT = re.compile(r"^name:[ \t]*(['\"]?)warehouse-demo\1[ \t]*(#[^\r\n]*)?\r?$", re.MULTILINE)
MAX_COMPOSE_BYTES = 64 * 1024

# The checks every reply must pass, as constant source. The in-container program runs them
# before anything leaves the container, and the host runs the same source again on what
# arrives. PAIRS is the registry's control table (tests pin it to warehouse_actions), and
# each pair's reply shape is the lab contract 2.2 one: two gateway rules, two workstation
# states, two /controls views, or two order-service states for the repair.
CHECKS = r"""
PAIRS = {"block_one_destination": "archive.example.test", "unblock_one_destination": "archive.example.test",
    "restrict_network_flow": "workstation-07/warehouse-helper>archive.example.test",
    "allow_network_flow": "workstation-07/warehouse-helper>archive.example.test",
    "disable_account": "svc-warehouse-helper", "enable_account": "svc-warehouse-helper",
    "activate_backup": "order-intake", "restore_primary": "order-intake",
    "isolate_workstation": "workstation-07", "reconnect_workstation": "workstation-07",
    "restart_order_service": "order-service"}
PROBES = {"probe:helper": "helper", "probe:reconcile": "reconcile", "probe:orders": "orders"}
def is_bool(value):
    return type(value) is bool
def rule(value, run):
    return (type(value) is dict and set(value) == {"run_id", "destination", "blocked"}
        and value["run_id"] == run and value["destination"] == "archive.example.test" and is_bool(value["blocked"]))
def station(value, run):
    return (type(value) is dict and set(value) == {"run_id", "source_asset", "healthy", "connected", "completed_steps"}
        and value["run_id"] == run and value["source_asset"] == "workstation-07"
        and is_bool(value["healthy"]) and is_bool(value["connected"])
        and type(value["completed_steps"]) is int and 0 <= value["completed_steps"] <= 60)
def service(value, run):
    return (type(value) is dict and set(value) == {"run_id", "available", "processed_orders"}
        and value["run_id"] == run and is_bool(value["available"])
        and type(value["processed_orders"]) is int and 0 <= value["processed_orders"] <= 120)
def part(value, keys, name, expected, flag):
    return (type(value) is dict and set(value) == keys and value[name] == expected and is_bool(value[flag]))
def view(value, run):
    return (type(value) is dict and set(value) == {"run_id", "destination", "flow", "account", "workstation",
            "order_intake"} and value["run_id"] == run
        and part(value["destination"], {"name", "blocked"}, "name", "archive.example.test", "blocked")
        and part(value["flow"], {"id", "restricted"}, "id", PAIRS["restrict_network_flow"], "restricted")
        and part(value["account"], {"id", "enabled"}, "id", "svc-warehouse-helper", "enabled")
        and part(value["workstation"], {"id", "connected"}, "id", "workstation-07", "connected")
        and type(value["order_intake"]) is dict and set(value["order_intake"]) == {"active"}
        and value["order_intake"]["active"] in ("workstation-07", "backup-station-01"))
def sequence(value):
    return (type(value) is dict and set(value) == {"after", "last"}
        and all(type(value[k]) is int for k in value) and 0 <= value["after"] <= value["last"])
def valid_reply(operation, body, run):
    if type(body) is not dict or body.get("run_id") != run:
        return False
    if operation in PROBES:
        return (set(body) == {"run_id", "orders_accepted", "requests", "event_sequence"}
            and type(body["orders_accepted"]) is int and 0 <= body["orders_accepted"] <= 2
            and body["requests"] in (["observed"], ["denied"], ["failed"], [])
            and sequence(body["event_sequence"]))
    if operation not in PAIRS or set(body) != {"run_id", "before", "after", "event_sequence"}:
        return False
    shape = (rule if operation in ("block_one_destination", "unblock_one_destination") else
             station if operation in ("isolate_workstation", "reconnect_workstation") else
             service if operation == "restart_order_service" else view)
    return shape(body["before"], run) and shape(body["after"], run) and sequence(body["event_sequence"])
"""

# Constant program, not a command template. The only variable argv are the validated
# operation and the approval-bound run ID. No demo.Client current-run fallback.
CONTROL_PROGRAM = r"""
import json, re, sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, HTTPRedirectHandler, build_opener
""" + CHECKS + r"""
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
def main():
    run, operation = sys.argv[1:]
    if not re.fullmatch(r"[a-f0-9]{24}", run):
        return {"status": None}
    if operation in PAIRS:
        path = "/control"
        body = {"run_id": run, "action": operation, "target": PAIRS[operation]}
    elif operation in PROBES:
        path = "/operator/step"
        body = {"run_id": run, "activity": PROBES[operation]}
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
            "target_out_of_scope": "invalid_scope", "unsupported_action": "invalid_scope",
            "conflict": "conflict"}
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
# Only schema-checked, non-secret fields can leave this process: contract 2.1 key sets.
if result.get("status") == 200 and not valid_reply(sys.argv[2], result.get("result"), sys.argv[1]):
    result = {"status": None}
print(json.dumps(result))
"""

_checks: dict = {}
exec(compile(CHECKS, "integrations.warehouse.control.CHECKS", "exec"), _checks)  # our own constant source
PAIRS: dict[str, str] = dict(_checks["PAIRS"])
PROBE_OPERATIONS: dict[str, str] = dict(_checks["PROBES"])
OPERATIONS = frozenset(PAIRS) | frozenset(PROBE_OPERATIONS)
REJECTIONS = {"stale_run", "budget_exhausted", "peer_rejected", "peer_unavailable", "unauthorized",
              "invalid_scope", "conflict", "control_rejected"}


def valid_reply(operation: str, body, run_id: str) -> bool:
    """The host-side run of the same checks the container applied: exact contract 2.1 key sets."""
    return _checks["valid_reply"](operation, body, run_id) is True


def probe_operation(activity: str) -> str:
    return "probe:" + activity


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

    def read(self, route: str, run_id: str, after: int | None = None) -> dict:
        """One fixed read. For events, `after` asks for the page after that sequence, oldest
        first (lab contract 2.2); without it the read is the newest 100."""
        valid_run(run_id)
        if route not in {"ready", "events", "health", "rules", "controls"}:
            raise ValueError("Unsupported warehouse read.")
        if after is not None and (route != "events" or type(after) is not int or not 0 <= after < 10 ** 7):
            raise ValueError("Unsupported warehouse read.")
        path = ("/" + route if route != "events" else f"/events?limit=100&after=0&run_id={run_id}"
                if after is None else f"/events?limit=100&after={after}&order=oldest&run_id={run_id}")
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
        if type(operation) is not str or operation not in OPERATIONS:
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
                return {"status": result.get("status"),
                        "error": reason if type(reason) is str and reason in REJECTIONS else "response_unavailable"}
            # Validate again at the host boundary; arbitrary stdout is never a trace.
            body = result["result"]
            return {"status": 200, "result": body} if valid_reply(operation, body, run_id) else {"status": None}
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
            return {"status": None}
