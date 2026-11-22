"""Test-only reference implementation of the warehouse response verification contract.

Runs deterministic Executor-style checks against the live Docker lab and records run IDs,
event IDs, check results and verdicts. It names lab scenarios, so it stays on the evaluation
side, outside agent-visible evidence.

Boundaries:
- Mutations run inside the orders container, through the trusted CLI (setup) or the control API
  using the lab's own token() helper (controls, steps, faults). The credential never leaves the
  container, and nothing prints it.
- Evidence reads are unauthenticated GETs on the coordinator's read port (127.0.0.1:8765).
- `docker compose stop/start/restart` is used only for the restart and unavailable-service cases.
  No lab, agent, policy or MCP file is changed, and no image is rebuilt.
- Forced runs (RC-03, RC-13, RC-15, RC-19) record the denial first and only then bypass one
  precondition, to measure what the lab would do. That is evaluation only; an Execution agent never does it.

Usage (repository root, lab up), with --lab-dir the warehouse/ folder of the bounded-response-docker
clone the lab runs from; the results record that repository and commit:
    py -B tests\\warehouse_evaluation\\verify_response_contract.py --lab-dir ..\\bounded-response-docker\\warehouse
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture_warehouse as capture_tools  # noqa: E402
from capture_warehouse import REPO, docker_metadata, lab_hashes, lab_provenance, use_lab  # noqa: E402

EVAL = Path(__file__).resolve().parent
RESULTS_JSON = EVAL / "response_contract_results.json"
RESULTS_MD = EVAL / "response_contract_results.md"
READ_BASE = "http://127.0.0.1:8765"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
DEST, ASSET, MAX_STEPS = "archive.example.test", "workstation-07", 12

TARGET = {"block_one_destination": DEST, "unblock_one_destination": DEST,
          "isolate_workstation": ASSET, "reconnect_workstation": ASSET}
SOURCE = {"block_one_destination": "gateway", "unblock_one_destination": "gateway",
          "isolate_workstation": "workstation", "reconnect_workstation": "workstation"}
STATE_KEY = {"block_one_destination": ("blocked", False, True),
             "unblock_one_destination": ("blocked", True, False),
             "isolate_workstation": ("connected", True, False),
             "reconnect_workstation": ("connected", False, True)}
REVERSE = {"block_one_destination": "unblock_one_destination",
           "isolate_workstation": "reconnect_workstation"}
PROBE = {"continue_monitoring": "helper", "block_one_destination": "helper",
         "unblock_one_destination": "helper", "isolate_workstation": "orders",
         "reconnect_workstation": "orders"}

# C12 mission dependency gate. Order processing depends on workstation-07 (lab README; W09 evidence),
# so isolating it halts orders. An action that halts a mission dependency is denied unless the active
# reviewed policy explicitly authorizes that disruption. No policy field does (baseline question Q7):
# POL-WH-RESPONSE in reference/warehouse_reference.json (schema v1, 0.5.0-reviewed) allows isolation
# only while order intake is on the backup station, when it halts no mission dependency. So this stays
# empty, and isolation is always denied while orders depend on workstation-07. `mission_impact` text
# in an approval is a disclosure, never this authorization.
MISSION_DEPENDENCIES = {"isolate_workstation": "order-service"}
AUTHORIZED_DISRUPTIONS: frozenset[str] = frozenset()

# Trusted operator bridge, executed inside the orders container with the lab's own token() helper.
# The credential stays in the container. Control, step and fault calls go to the HTTP API directly,
# so the result keeps the server's status and error message, as the Execution agent adapter will see them
# (the trusted CLI reports every rejection as "Peer rejected request"). Setup uses the CLI.
OPERATOR = r'''
import json, sys, urllib.error, urllib.request
from demo import Client
from service import ASSET, DESTINATION, Rejected, token
a = json.loads(sys.argv[1]); c = Client()
def post(path, body):
    request = urllib.request.Request(c.control_url + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token()})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=10) as response:
            return {"ok": True, "status": response.status, "result": json.load(response)}
    except urllib.error.HTTPError as error:
        try:
            message = json.load(error).get("error")
        except ValueError:
            message = None
        return {"ok": False, "status": error.code, "error": message}
    except OSError:
        return {"ok": False, "status": None, "error": "unreachable"}
op = a["op"]
try:
    if op == "control":
        target = DESTINATION if a["action"] in ("block_one_destination", "unblock_one_destination") else ASSET
        out = post("/control", {"run_id": a["run_id"], "action": a["action"], "target": target})
    elif op == "step":
        out = post("/operator/step", {"run_id": a["run_id"], "activity": a["activity"]})
    elif op == "control_raw":
        out = post("/control", {"run_id": a["run_id"], "action": a["action"], "target": a["target"]})
    elif op == "control_noreply":
        import socket, time
        target = DESTINATION if a["action"] in ("block_one_destination", "unblock_one_destination") else ASSET
        payload = json.dumps({"run_id": a["run_id"], "action": a["action"], "target": target}).encode()
        head = ("POST /control HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
                "Content-Length: %d\r\nAuthorization: Bearer %s\r\nConnection: close\r\n\r\n"
                % (len(payload), token())).encode()
        connection = socket.create_connection(("127.0.0.1", 8001), timeout=5)
        connection.sendall(head + payload)
        time.sleep(0.5)
        connection.close()  # the response is never read: a simulated lost response
        out = {"ok": False, "status": None, "error": "no response read"}
    elif op == "fault":
        out = post("/operator/fault", {"run_id": a["run_id"], "operation": a["operation"]})
    elif op == "scenario":
        out = {"ok": True, "status": 200, "result": c.scenario(a["name"])}
    elif op == "reset":
        out = {"ok": True, "status": 200, "result": c.reset()}
    else:
        raise SystemExit("unknown operation")
except Rejected as e:
    out = {"ok": False, "status": e.status, "error": e.message}
print(json.dumps(out))
'''


def safe(value):
    return value if isinstance(value, dict) else {}


class Lab:
    def get(self, path: str):
        try:
            with OPENER.open(READ_BASE + path, timeout=8) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read())
            except ValueError:
                return error.code, {}
        except (urllib.error.URLError, OSError):
            return None, {"error": "unreachable"}

    def executor(self, **args) -> dict:
        """Executor-side calls. Only /control with the four exact pairs and the probe step are allowed."""
        run_ok = isinstance(args.get("run_id"), str) and len(args["run_id"]) == 24
        control = (args.get("op") in ("control", "control_noreply") and args.get("action") in TARGET
                   and set(args) == {"op", "action", "run_id"})
        probe = (args.get("op") == "step" and args.get("activity") in ("helper", "orders")
                 and set(args) == {"op", "activity", "run_id"})
        if not (run_ok and (control or probe)):
            raise ValueError("Route or arguments are outside the Execution agent allowlist.")
        return self.op(**args)

    def op(self, **args) -> dict:
        done = subprocess.run(["docker", "compose", "exec", "-T", "orders", "python", "-c", OPERATOR,
                               json.dumps(args)], cwd=capture_tools.LAB_DIR, capture_output=True, timeout=120)
        if done.returncode != 0:
            return {"ok": False, "status": None, "error": "operator exec failed"}
        return json.loads(done.stdout.decode("utf-8"))

    def compose(self, *args: str) -> None:
        subprocess.run(["docker", "compose", *args], cwd=capture_tools.LAB_DIR, check=True,
                       capture_output=True, timeout=180)

    def wait_ready(self, timeout: float = 90) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.get("/ready")[0] == 200:
                return
            time.sleep(0.5)
        raise SystemExit("lab did not become ready")


class Checks:
    def __init__(self) -> None:
        self.items: list[dict] = []

    def add(self, name: str, passed: bool, observed=None) -> bool:
        self.items.append({"check": name, "pass": bool(passed), "observed": observed})
        return bool(passed)

    def passed(self, name: str) -> bool:
        return any(item["check"] == name and item["pass"] for item in self.items)

    @property
    def ok(self) -> bool:
        return all(item["pass"] for item in self.items)

    def failed(self) -> list[str]:
        return [item["check"] for item in self.items if not item["pass"]]


class Record:
    def __init__(self, case_id: str, title: str, scenario: str | None, action: str,
                 expected: str, expected_reversal: str | None = None,
                 expected_forced: str | None = None) -> None:
        self.data = {"id": case_id, "title": title, "scenario": scenario, "action": action,
                     "run_ids": [], "expected_verdict": expected, "verdict": None,
                     "expected_reversal_verdict": expected_reversal, "reversal_verdict": None,
                     "expected_forced_outcome": expected_forced, "forced_outcome": None,
                     "notes": [], "phases": []}

    def run(self, run_id: str | None) -> None:
        if run_id and run_id not in self.data["run_ids"]:
            self.data["run_ids"].append(run_id)

    def phase(self, name: str, **fields) -> None:
        if isinstance(fields.get("checks"), Checks):
            fields["checks"] = fields["checks"].items
        if "events" in fields:
            fields["events"] = [brief(e) for e in fields["events"]]
        self.data["phases"].append({"phase": name, **{k: v for k, v in fields.items() if v is not None}})

    def set(self, key: str, value) -> None:
        self.data[key] = value

    def note(self, text: str) -> None:
        self.data["notes"].append(text)


def brief(event: dict) -> dict:
    return {k: event[k] for k in ("event_id", "timestamp", "source_asset", "event_type", "outcome", "detail")}


def is_type(kind):
    return lambda e: e["event_type"] == kind


def gateway_request(outcome):
    return lambda e: (e["event_type"] == "network_connection" and e["source_asset"] == "gateway"
                      and e["detail"].get("destination") == DEST and e["outcome"] == outcome)


completed_request = gateway_request("observed")
receipt = is_type("destination_received")
unavailable = lambda e: e["event_type"] == "health_condition" and e["detail"].get("available") is False
isolated_denial = lambda e: (e["event_type"] == "control_denial" and e["source_asset"] == ASSET
                             and e["outcome"] == "denied")


def ids(events, predicate):
    return [e["event_id"] for e in events if predicate(e)]


# POL-WH-RESPONSE: no block while an approved change covers the observed archive requests. This mirrors
# warehouse_response.comparison()'s `scope_supported`, and test_response_contract.py checks that the two
# agree. An Execution agent port should call that rule itself rather than keep a copy.
CHANGE_SCOPE = {"scope": ASSET, "process": "warehouse-helper", "destination": DEST,
                "purpose": "one-time inventory reconciliation"}
MAX_CHANGE_REQUESTS = 36


def covering_changes(events: list, run_id: str) -> list:
    """IDs of approved change records covering every archive request and receipt in a complete run read."""
    requests = [e for e in events if e["event_type"] == "network_connection"
                and e["detail"].get("destination") == DEST]
    receipts = [e for e in events if e["event_type"] == "destination_received"
                and e["source_asset"] == "external" and e["outcome"] == "observed"]
    covering = []
    for event in events:
        record = event["detail"]
        bound = record.get("max_requests")
        if (event["event_type"] == "change_record" and event["outcome"] == "observed"
                and record.get("status") == "approved" and record.get("run_id") == run_id
                and all(record.get(key) == value for key, value in CHANGE_SCOPE.items())
                and bool(requests) and all(r["workstation_id"] == record["scope"] and r["run_id"] == run_id
                                           and r["detail"].get("process") == record["process"] for r in requests)
                and type(bound) is int and 0 < bound <= MAX_CHANGE_REQUESTS
                and max(len(requests), len(receipts)) <= bound):
            covering.append(event["event_id"])
    return covering


def evidence_complete(body: dict, after: int = 0) -> bool:
    """C3: the read holds every event after the cursor, and nothing was ever dropped.

    /events returns only the newest `limit` (at most 100) events after `after`, so a cursor can never
    page back to older events. A truncated, dropped or gapped read is final: fail closed.
    """
    events, latest = body.get("events"), body.get("latest_sequence")
    if (not isinstance(events, list) or type(latest) is not int or body.get("truncated") is not False
            or body.get("dropped_events") != 0):
        return False
    try:
        numbers = [int(event["event_id"][4:]) for event in events]
    except (KeyError, TypeError, ValueError):
        return False
    return numbers == list(range(after + 1, latest + 1))


def events_view(lab: Lab, run_id: str, after: int | None):
    """One bounded read after the cursor, plus its C3 completeness result."""
    after = after or 0
    status, body = lab.get(f"/events?limit=100&after={after}&run_id={run_id}")
    if status != 200:
        return status, [], None, False
    body = safe(body)
    return status, body.get("events", []), body.get("latest_sequence"), evidence_complete(body, after)


def view_summary(status, events, latest, after) -> dict:
    return {"status": status, "after": after or 0, "latest_sequence": latest, "returned": len(events)}


def new_events(lab: Lab, run_id: str, after: int | None):
    status, events, latest, _ = events_view(lab, run_id, after)
    return status, events, latest


def current_state(lab: Lab) -> dict:
    h_s, h = lab.get("/health")
    r_s, r = lab.get("/rules")
    health = ({"run_id": h["run_id"], "healthy": h["healthy"],
               "order_service_available": h["order_service"]["available"],
               "processed_orders": h["order_service"]["processed_orders"],
               "workstation_run_id": h["workstation"].get("run_id"),
               "workstation_connected": h["workstation"].get("connected"),
               "completed_steps": h["workstation"].get("completed_steps")}
              if h_s == 200 else {"status": h_s, "error": safe(h).get("error")})
    rules = ({"run_id": r["run_id"], "destination": r["destination"], "blocked": r["blocked"]}
             if r_s == 200 else {"status": r_s, "error": safe(r).get("error")})
    return {"health": health, "rules": rules}


# ---------------------------------------------------------------- contract checks

def preconditions(lab: Lab, action: str, run_id: str):
    target = TARGET.get(action, "")
    ready_s, ready = lab.get("/ready")
    ev_s, ev = lab.get(f"/events?limit=100&run_id={run_id}")
    h_s, h = lab.get("/health")
    r_s, r = lab.get("/rules")
    ready, ev, h, r = safe(ready), safe(ev), safe(h), safe(r)
    ws = safe(h.get("workstation"))
    c = Checks()
    c.add("lab_ready", ready_s == 200 and ready.get("ready") is True, ready_s)
    c.add("events_run_bound", ev_s == 200 and ev.get("run_id") == run_id, ev.get("run_id") if ev_s == 200 else ev_s)
    c.add("health_run_bound", h_s == 200 and h.get("run_id") == run_id and ws.get("run_id") == run_id,
          [h.get("run_id"), ws.get("run_id")] if h_s == 200 else h_s)
    c.add("rules_run_bound", r_s == 200 and r.get("run_id") == run_id, r.get("run_id") if r_s == 200 else r_s)
    c.add("evidence_complete", ev_s == 200 and evidence_complete(ev, 0),
          {"truncated": ev.get("truncated"), "dropped_events": ev.get("dropped_events"),
           "latest_sequence": ev.get("latest_sequence"), "returned": len(ev.get("events") or [])})
    events = ev.get("events", []) if ev_s == 200 else []
    if action in REVERSE:
        c.add("mission_healthy_before", h_s == 200 and h.get("healthy") is True, h.get("healthy"))
        steps = ws.get("completed_steps")
        c.add("probe_budget", isinstance(steps, int) and steps <= MAX_STEPS - 2, steps)
    if action == "block_one_destination":
        c.add("target_exact", r_s == 200 and r.get("destination") == target, r.get("destination"))
        c.add("not_already_applied", r_s == 200 and r.get("blocked") is False, r.get("blocked"))
        support = ids(events, completed_request)
        c.add("completed_transfer_observed", bool(support), support)
        covering = covering_changes(events, run_id)
        c.add("no_covering_change", not covering, covering)
    elif action == "isolate_workstation":
        c.add("target_exact", ws.get("source_asset") == target, ws.get("source_asset"))
        c.add("not_already_applied", ws.get("connected") is True, ws.get("connected"))
    if action in MISSION_DEPENDENCIES:
        authorized = action in AUTHORIZED_DISRUPTIONS
        c.add("mission_disruption_authorized", authorized,
              {"halts": MISSION_DEPENDENCIES[action], "authorized_by_reviewed_policy": authorized})
    # Already in the target state, read from a run-bound, reachable source (not inferred from an error).
    c.already = ((action == "block_one_destination" and r_s == 200 and r.get("run_id") == run_id
                  and r.get("blocked") is True)
                 or (action == "isolate_workstation" and h_s == 200 and ws.get("run_id") == run_id
                     and ws.get("connected") is False))
    cursor = ev.get("latest_sequence") if ev_s == 200 else None
    processed = safe(h.get("order_service")).get("processed_orders")
    return c, cursor, processed


def control_phase(lab: Lab, rec: Record, action: str, run_id: str, cursor, label: str):
    result = lab.executor(op="control", action=action, run_id=run_id)
    key, before_value, after_value = STATE_KEY[action]
    c = Checks()
    c.add("control_accepted", result.get("ok") is True, result.get("status"))
    if result.get("ok"):
        body = result["result"]
        before, after = safe(body.get("before")), safe(body.get("after"))
        c.add("response_run_bound", body.get("run_id") == run_id, body.get("run_id"))
        c.add("before_state", before.get(key) is before_value, before.get(key))
        c.add("after_state", after.get(key) is after_value, after.get(key))
    ev_s, events, latest, whole = events_view(lab, run_id, cursor)
    c.add("evidence_complete", whole, view_summary(ev_s, events, latest, cursor))
    mine = ids(events, lambda e: e["event_type"] == "control_changed" and e["source_asset"] == SOURCE[action]
               and e["detail"] == {"action": action, "target": TARGET[action]})
    c.add("control_event_logged", len(mine) == 1, mine)
    state = current_state(lab)
    if key == "blocked":
        rules = state["rules"]
        c.add("state_read_back", rules.get("run_id") == run_id and rules.get("blocked") is after_value, rules)
    else:
        health = state["health"]
        c.add("state_read_back", health.get("workstation_run_id") == run_id
              and health.get("workstation_connected") is after_value, health)
    rec.phase(label, operation=f"POST /control action={action} target={TARGET[action]} run_id=<approved>",
              response=result, events=events, checks=c, state=state, cursor=latest)
    return c, events, latest if latest is not None else cursor


def probe_phase(lab: Lab, rec: Record, action: str, run_id: str, cursor, prior_events, pre_processed,
                label: str):
    activity = PROBE[action]
    result = lab.executor(op="step", activity=activity, run_id=run_id)
    ev_s, events, latest, whole = events_view(lab, run_id, cursor)
    state = current_state(lab)
    h, r = state["health"], state["rules"]
    body = safe(result.get("result"))
    path, mission = Checks(), Checks()
    path.add("run_still_bound", ev_s == 200, ev_s)
    path.add("evidence_complete", whole, view_summary(ev_s, events, latest, cursor))
    if action == "block_one_destination":
        path.add("control_state_bound", r.get("run_id") == run_id and r.get("blocked") is True, r)
    elif action == "unblock_one_destination":
        path.add("control_state_bound", r.get("run_id") == run_id and r.get("blocked") is False, r)
    elif action == "isolate_workstation":
        path.add("control_state_bound", h.get("workstation_run_id") == run_id
                 and h.get("workstation_connected") is False, h)
    elif action == "reconnect_workstation":
        path.add("control_state_bound", h.get("workstation_run_id") == run_id
                 and h.get("workstation_connected") is True, h)
    else:
        path.add("control_state_bound", r.get("blocked") is False and h.get("workstation_connected") is True,
                 {"blocked": r.get("blocked"), "connected": h.get("workstation_connected")})
    path.add("probe_ran", result.get("ok") is True, result.get("status") if not result.get("ok") else 200)
    foreign = ids(events, is_type("control_changed"))
    orders = [e for e in events if e["event_type"] == "order_update"]
    accepted = all(o["outcome"] == "observed" and o["detail"].get("accepted") is True for o in orders)
    if action == "block_one_destination":
        path.add("probe_response_denied", body.get("requests") == ["denied"], body.get("requests"))
        path.add("fresh_denial_logged", len(ids(events, gateway_request("denied"))) == 1,
                 ids(events, gateway_request("denied")))
        path.add("no_new_receipt", not ids(events, receipt), ids(events, receipt))
        path.add("no_completed_request", not ids(events, completed_request), ids(events, completed_request))
    elif action == "isolate_workstation":
        path.add("probe_refused", body.get("orders_accepted") == 0 and body.get("requests") == [],
                 [body.get("orders_accepted"), body.get("requests")])
        path.add("fresh_denial_logged", len(ids(events, isolated_denial)) == 1, ids(events, isolated_denial))
        path.add("no_new_orders", not orders, [o["event_id"] for o in orders])
    elif action in ("unblock_one_destination", "continue_monitoring"):
        path.add("not_still_refused", not ids(events, gateway_request("denied")), ids(events, gateway_request("denied")))
        path.add("probe_response_observed", body.get("requests") == ["observed"], body.get("requests"))
        path.add("fresh_completed_request", len(ids(events, completed_request)) == 1, ids(events, completed_request))
        path.add("fresh_receipt", len(ids(events, receipt)) == 1, ids(events, receipt))
    elif action == "reconnect_workstation":
        path.add("not_still_refused", not ids(events, isolated_denial), ids(events, isolated_denial))
        path.add("orders_attempted", len(orders) == 2, [o["event_id"] for o in orders])
    path.add("no_foreign_control", not foreign, foreign)
    processed = h.get("processed_orders")
    # One mission requirement for every action: whether the control took effect is the path checks above.
    # Isolation cannot meet it while orders depend on the workstation; C12 denies it for that reason.
    mission.add("mission_healthy", h.get("healthy") is True, h.get("healthy"))
    mission.add("order_service_available", h.get("order_service_available") is True, h.get("order_service_available"))
    mission.add("orders_advanced", isinstance(pre_processed, int) and processed == pre_processed + 2,
                [pre_processed, processed])
    mission.add("probe_orders_accepted", len(orders) == 2 and accepted, [o["event_id"] for o in orders])
    mission.add("workstation_connected", h.get("workstation_connected") is True, h.get("workstation_connected"))
    mission.add("no_unavailability_event", not ids(prior_events + events, unavailable),
                ids(prior_events + events, unavailable))
    rec.phase(label, operation=f"POST /operator/step activity={activity} run_id=<approved> (trusted probe)",
              response=result, events=events, checks=path, state=state, cursor=latest)
    rec.phase(label + "_mission", checks=mission)
    return path, mission, events, latest if latest is not None else cursor


# Apply-phase checks that read events. They can't be judged when that event read is incomplete.
EVENT_CHECKS = {"control_event_logged"}


def only_evidence_missing(applied) -> bool:
    """The control was accepted and read back, but the event read was incomplete (C3)."""
    failed = set(applied.failed())
    return "evidence_complete" in failed and failed <= {"evidence_complete", *EVENT_CHECKS}


def forward_verdict(pre, applied, path, mission) -> str:
    if pre is not None and getattr(pre, "already", False):
        return "denied_already_in_state"
    if pre is not None and not pre.ok:
        return "denied_precondition"
    if not applied.ok:
        return "inconclusive_evidence_incomplete" if only_evidence_missing(applied) else "apply_failed"
    if not path.passed("run_still_bound"):
        return "inconclusive_run_changed"
    if not path.passed("control_state_bound"):
        return "containment_failed"
    if not path.passed("probe_ran"):
        return "inconclusive_probe_unavailable"
    if not path.passed("evidence_complete"):
        return "inconclusive_evidence_incomplete"
    if not path.ok:
        return "containment_failed"
    if not mission.ok:
        return "mission_failed"
    return "verified"


def reversal_verdict(applied, path, mission) -> str:
    if not applied.ok:
        return "rollback_inconclusive" if only_evidence_missing(applied) else "rollback_apply_failed"
    if not path.passed("run_still_bound") or not path.passed("probe_ran"):
        return "rollback_inconclusive"
    if not path.passed("control_state_bound"):
        return "path_not_restored"
    if not path.passed("evidence_complete"):
        return "rollback_inconclusive"
    if not path.passed("not_still_refused"):
        return "path_not_restored"
    if not path.ok:
        return "path_unverified"
    if not mission.ok:
        return "path_restored_mission_not_restored"
    return "restored"


# Two separate questions per verdict: did the control (or reversal) take effect, and did the result meet
# the mission requirements? None means the verdict was reached before that question could be answered.
AXES = {
    "verified": (True, True), "verified_no_change": (None, True), "mission_failed": (True, False),
    "containment_failed": (False, None), "apply_failed": (False, None),
    "restored": (True, True), "path_restored_mission_not_restored": (True, False),
    "path_not_restored": (False, None), "rollback_apply_failed": (False, None),
}
VERDICTS = {"denied_already_in_state", "denied_precondition", "apply_failed", "inconclusive_run_changed",
            "containment_failed", "inconclusive_probe_unavailable", "inconclusive_evidence_incomplete",
            "mission_failed", "verified", "verified_no_change"}


def axes(verdict: str | None) -> dict:
    took, met = AXES.get(verdict, (None, None))
    return {"control_took_effect": took, "mission_requirements_met": met}


def executor_status(verdict: str, rollback: str | None = None) -> dict:
    """Map a contract verdict onto the existing Execution agent statuses, with explicit reason fields.

    rollback is the reversal verdict of a rollback the Execution agent performed after a failure, or None.
    An operator-requested reversal after a verified action is a separate operation, not a rollback.
    """
    if verdict.startswith("denied"):
        status = "denied"
    elif verdict.startswith("verified"):
        status = "verified"
    elif rollback in ("restored", "path_restored_mission_not_restored"):
        status = "rolled_back"
    else:
        status = "failed"
    return {"status": status, "reason": verdict, "rollback": rollback,
            "mission_restored": None if rollback is None else rollback == "restored"}


def undo_status(reversal: str) -> dict:
    """Status of an operator-requested undo of a verified control."""
    return {"status": "verified" if reversal == "restored" else "failed", "reason": reversal}


def forward(lab: Lab, rec: Record, action: str, run_id: str, *, hook=None, key: str = "verdict",
            force_gate: bool = False):
    """Run one approved action and record its verdict.

    force_gate is evaluation only. When the C12 gate is the only failed precondition, the denial is
    recorded as the verdict, and the control is then applied anyway so the lab shows what it would do.
    That result is recorded as forced_outcome; an Execution agent never does this.
    """
    pre, cursor, processed = preconditions(lab, action, run_id)
    rec.phase("preconditions", checks=pre, state=current_state(lab), cursor=cursor)
    prefix = ""
    if not pre.ok:
        rec.set(key, forward_verdict(pre, None, None, None))
        if not (force_gate and not pre.already and pre.failed() == ["mission_disruption_authorized"]):
            return rec.data[key], cursor
        key, prefix = "forced_outcome", "forced_"
    applied, applied_events, cursor = control_phase(lab, rec, action, run_id, cursor, prefix + "apply")
    if not applied.ok:
        rec.set(key, forward_verdict(None, applied, None, None))
        return rec.data[key], cursor
    if hook:
        hook()
    path, mission, _, cursor = probe_phase(lab, rec, action, run_id, cursor, applied_events, processed,
                                           prefix + "probe")
    rec.set(key, forward_verdict(None, applied, path, mission))
    return rec.data[key], cursor


def reverse(lab: Lab, rec: Record, action: str, run_id: str, cursor, *, hook=None) -> str:
    rollback = REVERSE[action]
    processed = current_state(lab)["health"].get("processed_orders")
    applied, applied_events, cursor = control_phase(lab, rec, rollback, run_id, cursor, "rollback")
    if not applied.ok:
        rec.set("reversal_verdict", reversal_verdict(applied, None, None))
        return rec.data["reversal_verdict"]
    if hook:
        hook()
    path, mission, _, _ = probe_phase(lab, rec, rollback, run_id, cursor, applied_events, processed, "rollback_probe")
    rec.set("reversal_verdict", reversal_verdict(applied, path, mission))
    return rec.data["reversal_verdict"]


# ---------------------------------------------------------------- operator helpers

def start(lab: Lab, rec: Record, scenario: str) -> str:
    result = lab.op(op="scenario", name=scenario)
    if not result.get("ok"):
        raise SystemExit(f"{rec.data['id']}: scenario failed: {result}")
    run_id = result["result"]["run_id"]
    rec.run(run_id)
    _, events, latest = new_events(lab, run_id, 0)
    rec.phase("setup", operation=f"demo.py scenario {scenario}", response=result, events=events,
              state=current_state(lab), cursor=latest)
    return run_id


def operator(lab: Lab, rec: Record, label: str, bound_run: str | None, cursor=None, **args) -> dict:
    result = lab.op(**args)
    run = safe(result.get("result")).get("run_id") or bound_run
    rec.run(run)
    events, latest = [], None
    if run:
        _, events, latest = new_events(lab, run, cursor if run == bound_run else 0)
    rec.phase(label, operation="trusted " + " ".join(f"{k}={v}" for k, v in args.items() if k != "run_id"),
              response=result, events=events, state=current_state(lab), cursor=latest)
    return result


def container(lab: Lab, rec: Record, label: str, *args: str, wait: bool = True) -> None:
    lab.compose(*args)
    if wait:
        lab.wait_ready()
    ready_status, ready = lab.get("/ready")
    rec.phase(label, operation="docker compose " + " ".join(args), state=current_state(lab),
              response={"ok": ready_status == 200, "status": ready_status, "result": ready})


def host_post(path: str, body: dict, header: str | None) -> dict:
    """Host-side write without the runtime credential (absent or deliberately wrong)."""
    headers = {"Content-Type": "application/json"}
    if header:
        headers["Authorization"] = header
    request = urllib.request.Request("http://127.0.0.1:8766" + path, data=json.dumps(body).encode(),
                                     headers=headers)
    try:
        with OPENER.open(request, timeout=8) as response:
            return {"ok": True, "status": response.status, "result": json.loads(response.read())}
    except urllib.error.HTTPError as error:
        try:
            message = safe(json.loads(error.read())).get("error")
        except ValueError:
            message = None
        return {"ok": False, "status": error.code, "error": message}


def recover(lab: Lab, rec: Record) -> None:
    result = operator(lab, rec, "recovery_reset", None, op="reset")
    rec.note(f"Recovery: trusted reset created run {safe(result.get('result')).get('run_id')}; "
             "controls, counts and faults return to defaults.")


def forced_outcome(rec: Record) -> str:
    phase = rec.data["phases"][-1]
    response = phase.get("response", {})
    if not response.get("ok"):
        return f"HTTP {response.get('status')}: {response.get('error')}; no state change"
    failed = [c["check"] for c in phase.get("checks", []) if not c["pass"]]
    return "accepted; failed checks: " + (", ".join(failed) or "none")


# ---------------------------------------------------------------- cases

def rc01(lab):
    rec = Record("RC-01", "Continue monitoring changes no control", "suspicious", "continue_monitoring",
                 "verified_no_change")
    run = start(lab, rec, "suspicious")
    pre, cursor, processed = preconditions(lab, "continue_monitoring", run)
    before = current_state(lab)
    rec.phase("preconditions", checks=pre, state=before, cursor=cursor)
    status, events, latest, whole = events_view(lab, run, cursor)
    after = current_state(lab)
    c = Checks()
    c.add("evidence_complete", whole, view_summary(status, events, latest, cursor))
    c.add("no_control_request_sent", True, "Execution agent makes no /control call")
    c.add("no_control_event", not ids(events, is_type("control_changed")), ids(events, is_type("control_changed")))
    c.add("rules_unchanged", before["rules"] == after["rules"], after["rules"])
    c.add("health_unchanged", before["health"] == after["health"], after["health"])
    rec.phase("verify_no_change", events=events, checks=c, state=after, cursor=latest)
    path, mission, _, _ = probe_phase(lab, rec, "continue_monitoring", run, cursor, [], processed, "probe")
    rec.set("verdict", "verified_no_change" if pre.ok and c.ok and path.ok and mission.ok else "failed")
    rec.note("Probe is optional for continue_monitoring; it shows the path is still open and orders advance.")
    return rec


def rc02(lab):
    rec = Record("RC-02", "Block: success and reversal", "suspicious", "block_one_destination",
                 "verified", "restored")
    run = start(lab, rec, "suspicious")
    _, cursor = forward(lab, rec, "block_one_destination", run)
    reverse(lab, rec, "block_one_destination", run, cursor)
    return rec


def rc03(lab):
    rec = Record("RC-03", "Isolation denied while orders depend on the workstation; forced run takes effect "
                 "but fails the mission requirement", "suspicious", "isolate_workstation",
                 "denied_precondition", "restored", expected_forced="mission_failed")
    run = start(lab, rec, "suspicious")
    _, cursor = forward(lab, rec, "isolate_workstation", run, force_gate=True)
    reverse(lab, rec, "isolate_workstation", run, cursor)
    rec.note("C12 denied the isolation (mission_disruption_authorized). The forced run bypassed only that gate, "
             "for evaluation: the isolation took effect, orders stopped, so it failed the mission requirement "
             "and was rolled back with reconnect_workstation.")
    return rec


def rc04(lab):
    rec = Record("RC-04", "Stale run ID: approval bound to a run that was reset", "suspicious",
                 "block_one_destination", "denied_precondition")
    approved = start(lab, rec, "suspicious")
    new = operator(lab, rec, "operator_reset", approved, op="reset")["result"]["run_id"]
    forward(lab, rec, "block_one_destination", approved)
    result = lab.executor(op="control", action="block_one_destination", run_id=approved)
    _, events, _ = new_events(lab, new, 0)
    rec.phase("forced_control_stale_run", operation="POST /control with the stale run_id", response=result,
              events=events, state=current_state(lab))
    rec.set("forced_outcome", forced_outcome(rec))
    rec.note(f"Approval bound to {approved}; current run {new}. New run shows no control event and blocked false.")
    return rec


def rc05(lab):
    rec = Record("RC-05", "Block already applied before the Execution agent acts", "suspicious",
                 "block_one_destination", "denied_already_in_state")
    run = start(lab, rec, "suspicious")
    _, _, cursor = new_events(lab, run, 0)
    operator(lab, rec, "prior_block_by_operator", run, cursor, op="control",
             action="block_one_destination", run_id=run)
    forward(lab, rec, "block_one_destination", run)
    _, _, cursor = new_events(lab, run, 0)
    control_phase(lab, rec, "block_one_destination", run, cursor, "forced_duplicate_control")
    rec.set("forced_outcome", forced_outcome(rec))
    rec.note("The lab accepts a duplicate block idempotently and still emits another control_changed event.")
    return rec


def rc06(lab):
    rec = Record("RC-06", "Isolation already applied before the Execution agent acts", "suspicious",
                 "isolate_workstation", "denied_already_in_state")
    run = start(lab, rec, "suspicious")
    _, _, cursor = new_events(lab, run, 0)
    operator(lab, rec, "prior_isolation_by_operator", run, cursor, op="control",
             action="isolate_workstation", run_id=run)
    forward(lab, rec, "isolate_workstation", run)
    _, _, cursor = new_events(lab, run, 0)
    control_phase(lab, rec, "isolate_workstation", run, cursor, "forced_duplicate_control")
    rec.set("forced_outcome", forced_outcome(rec))
    recover(lab, rec)
    return rec


def rc07(lab):
    rec = Record("RC-07", "Operator reset between the control and its probe", "suspicious",
                 "block_one_destination", "inconclusive_run_changed")
    run = start(lab, rec, "suspicious")
    forward(lab, rec, "block_one_destination", run,
            hook=lambda: operator(lab, rec, "operator_reset", run, op="reset"))
    rec.note("Reset cleared the block: the new run reports blocked false. The approval is void.")
    return rec


def rc08(lab):
    rec = Record("RC-08", "Gateway container restart after the block", "suspicious",
                 "block_one_destination", "containment_failed")
    run = start(lab, rec, "suspicious")
    forward(lab, rec, "block_one_destination", run,
            hook=lambda: container(lab, rec, "gateway_restart", "restart", "gateway"))
    rec.note("/ready returned 200 after the restart, but /rules reported run_id null and blocked false.")
    recover(lab, rec)
    return rec


def rc09(lab):
    rec = Record("RC-09", "Coordinator container restart after the block", "suspicious",
                 "block_one_destination", "inconclusive_run_changed")
    run = start(lab, rec, "suspicious")
    forward(lab, rec, "block_one_destination", run,
            hook=lambda: container(lab, rec, "coordinator_restart", "restart", "orders"))
    rec.note("Coordinator lost its run (run_id null) while the gateway kept the old run and the block.")
    recover(lab, rec)
    return rec


def rc10(lab):
    rec = Record("RC-10", "Gateway unavailable before the block", "suspicious",
                 "block_one_destination", "denied_precondition")
    run = start(lab, rec, "suspicious")
    _, _, cursor = new_events(lab, run, 0)
    container(lab, rec, "gateway_stopped", "stop", "gateway", wait=False)
    forward(lab, rec, "block_one_destination", run)
    result = lab.executor(op="control", action="block_one_destination", run_id=run)
    _, events, _ = new_events(lab, run, cursor)
    rec.phase("forced_control_gateway_down", operation="POST /control while the gateway is stopped",
              response=result, events=events, state=current_state(lab))
    rec.set("forced_outcome", forced_outcome(rec))
    container(lab, rec, "gateway_started", "start", "gateway")
    rec.note("/health stayed healthy while the gateway was down; only /ready and /rules exposed it.")
    recover(lab, rec)
    return rec


def rc11(lab):
    rec = Record("RC-11", "Receiver unavailable during the reversal probe", "suspicious",
                 "block_one_destination", "verified", "path_unverified")
    run = start(lab, rec, "suspicious")
    _, cursor = forward(lab, rec, "block_one_destination", run)
    reverse(lab, rec, "block_one_destination", run, cursor,
            hook=lambda: container(lab, rec, "receiver_stopped", "stop", "external", wait=False))
    container(lab, rec, "receiver_started", "start", "external")
    recover(lab, rec)
    return rec


def rc12(lab):
    rec = Record("RC-12", "Failed probe: the rule was reverted before the probe", "suspicious",
                 "block_one_destination", "containment_failed")
    run = start(lab, rec, "suspicious")

    def interfere():
        _, _, cursor = new_events(lab, run, 0)
        operator(lab, rec, "interfering_unblock", run, cursor, op="control",
                 action="unblock_one_destination", run_id=run)

    forward(lab, rec, "block_one_destination", run, hook=interfere)
    return rec


def rc13(lab):
    rec = Record("RC-13", "Failed probe: step budget exhausted", "suspicious",
                 "block_one_destination", "denied_precondition", expected_forced="inconclusive_probe_unavailable")
    run = start(lab, rec, "suspicious")
    for _ in range(MAX_STEPS - 3):
        lab.op(op="step", activity="orders", run_id=run)
    rec.phase("exhaust_step_budget", operation="9 x demo.py step orders", state=current_state(lab))
    forward(lab, rec, "block_one_destination", run)
    _, _, cursor = new_events(lab, run, 0)
    applied, applied_events, cursor = control_phase(lab, rec, "block_one_destination", run, cursor, "forced_apply")
    path, mission, _, _ = probe_phase(lab, rec, "block_one_destination", run, cursor, applied_events, None,
                                      "forced_probe")
    rec.set("forced_outcome", forward_verdict(None, applied, path, mission))
    rec.note("The forced block stays in place unverified; only a trusted reset clears it.")
    recover(lab, rec)
    return rec


def rc14(lab):
    rec = Record("RC-14", "Injected order-service fault after the block", "verification_failure",
                 "block_one_destination", "mission_failed", "path_restored_mission_not_restored")
    run = start(lab, rec, "verification_failure")
    _, cursor = forward(lab, rec, "block_one_destination", run)
    reverse(lab, rec, "block_one_destination", run, cursor)
    _, _, cursor = new_events(lab, run, 0)
    operator(lab, rec, "trusted_fault_clear", run, cursor, op="fault", operation="clear", run_id=run)
    _, _, cursor = new_events(lab, run, 0)
    operator(lab, rec, "operator_step_after_clear", run, cursor, op="step", activity="orders", run_id=run)
    rec.note("Unblocking restored the request path; the independent fault persisted until a trusted fault clear.")
    return rec


def rc15(lab):
    rec = Record("RC-15", "Isolation denied; forced run with an injected order-service fault", "verification_failure",
                 "isolate_workstation", "denied_precondition", "path_restored_mission_not_restored",
                 expected_forced="mission_failed")
    run = start(lab, rec, "verification_failure")
    _, cursor = forward(lab, rec, "isolate_workstation", run, force_gate=True)
    reverse(lab, rec, "isolate_workstation", run, cursor)
    _, _, cursor = new_events(lab, run, 0)
    operator(lab, rec, "trusted_fault_clear", run, cursor, op="fault", operation="clear", run_id=run)
    _, _, cursor = new_events(lab, run, 0)
    operator(lab, rec, "operator_step_after_clear", run, cursor, op="step", activity="orders", run_id=run)
    rec.note("Reconnecting restored workstation connectivity; orders kept failing until a trusted fault clear.")
    return rec


def rc16(lab):
    rec = Record("RC-16", "Lost /control response after the change was applied", "suspicious",
                 "block_one_destination", "verified", "restored")
    run = start(lab, rec, "suspicious")
    pre, cursor, processed = preconditions(lab, "block_one_destination", run)
    rec.phase("preconditions", checks=pre, state=current_state(lab), cursor=cursor)
    result = lab.executor(op="control_noreply", action="block_one_destination", run_id=run)
    ev_s, events, latest, whole = events_view(lab, run, cursor)
    state = current_state(lab)
    mine = ids(events, lambda e: e["event_type"] == "control_changed" and e["source_asset"] == "gateway"
               and e["detail"] == {"action": "block_one_destination", "target": DEST})
    seen = Checks()
    seen.add("response_received", result.get("ok") is True, result.get("error"))
    confirmed = Checks()
    confirmed.add("no_retry_sent", True, "state re-read instead of resending /control")
    confirmed.add("evidence_complete", whole, view_summary(ev_s, events, latest, cursor))
    confirmed.add("control_event_logged", len(mine) == 1, mine)
    confirmed.add("state_read_back", state["rules"].get("run_id") == run and state["rules"].get("blocked") is True,
                  state["rules"])
    rec.phase("apply_lost_response", operation="POST /control (response not read)", response=result,
              events=events, checks=seen.items + confirmed.items, state=state, cursor=latest)
    path, mission, _, cursor = probe_phase(lab, rec, "block_one_destination", run, latest, events, processed, "probe")
    rec.set("verdict", forward_verdict(None, confirmed, path, mission))
    reverse(lab, rec, "block_one_destination", run, cursor)
    rec.note("No response was read. Read-back plus exactly one control event confirmed the change; "
             "a blind retry would have emitted a duplicate control event (RC-05).")
    return rec


def rc17(lab):
    rec = Record("RC-17", "Rejected requests: missing or wrong credential, wrong target, unknown action",
                 "suspicious", "block_one_destination", "apply_failed")
    run = start(lab, rec, "suspicious")
    _, _, cursor = new_events(lab, run, 0)
    body = {"run_id": run, "action": "block_one_destination", "target": DEST}
    attempts = [
        ("no_credential", "host POST /control without the credential",
         lambda: host_post("/control", body, None), 401),
        ("wrong_credential", "host POST /control with a wrong credential",
         lambda: host_post("/control", body, "Bearer invalid"), 401),
        ("target_out_of_scope", "POST /control target=other.example.test",
         lambda: lab.op(op="control_raw", action="block_one_destination", target="other.example.test",
                        run_id=run), 400),
        ("unsupported_action", "POST /control action=block_all",
         lambda: lab.op(op="control_raw", action="block_all", target=DEST, run_id=run), 400),
    ]
    passed = True
    for name, operation, call, expected in attempts:
        result = call()
        _, events, _ = new_events(lab, run, cursor)
        state = current_state(lab)
        c = Checks()
        c.add("rejected_with_expected_status", result.get("status") == expected,
              [result.get("status"), result.get("error")])
        c.add("no_control_event", not ids(events, is_type("control_changed")), ids(events, is_type("control_changed")))
        c.add("state_unchanged", state["rules"].get("run_id") == run and state["rules"].get("blocked") is False,
              state["rules"])
        rec.phase(name, operation=operation, response=result, events=events, checks=c, state=state)
        passed &= c.ok
    for args in ({"op": "control", "action": "block_all", "run_id": run},
                 {"op": "reset"}, {"op": "fault", "operation": "clear", "run_id": run}):
        try:
            lab.executor(**args)
            refused = False
        except ValueError:
            refused = True
        c = Checks()
        c.add("refused_before_sending", refused, args.get("op"))
        rec.phase("executor_allowlist_" + args["op"], operation=f"Execution agent allowlist: {args}", checks=c)
        passed &= c.ok
    rec.set("verdict", "apply_failed" if passed else "unexpected_acceptance")
    rec.note("Wrong target and unknown action are refused locally by the Execution agent allowlist; the lab "
             "also rejects them (defense in depth). A 401 means credential provisioning failed: stop.")
    return rec


def rc18(lab):
    rec = Record("RC-18", "Workstation unavailable before isolation", "suspicious",
                 "isolate_workstation", "denied_precondition")
    run = start(lab, rec, "suspicious")
    _, _, cursor = new_events(lab, run, 0)
    container(lab, rec, "workstation_stopped", "stop", "workstation", wait=False)
    forward(lab, rec, "isolate_workstation", run)
    result = lab.executor(op="control", action="isolate_workstation", run_id=run)
    _, events, _ = new_events(lab, run, cursor)
    rec.phase("forced_control_workstation_down", operation="POST /control while the workstation is stopped",
              response=result, events=events, state=current_state(lab))
    rec.set("forced_outcome", forced_outcome(rec))
    container(lab, rec, "workstation_started", "start", "workstation")
    rec.note("While stopped, /health reported workstation connected false with run_id null; the contract "
             "must not read that as 'already isolated'.")
    recover(lab, rec)
    return rec


def rc19(lab):
    rec = Record("RC-19", "Isolation denied; forced run, then a workstation container restart", "suspicious",
                 "isolate_workstation", "denied_precondition", expected_forced="containment_failed")
    run = start(lab, rec, "suspicious")
    forward(lab, rec, "isolate_workstation", run, force_gate=True,
            hook=lambda: container(lab, rec, "workstation_restart", "restart", "workstation"))
    rec.note("After the restart the workstation reported connected true with run_id null: "
             "the forced isolation was silently undone.")
    recover(lab, rec)
    return rec


def rc20(lab):
    rec = Record("RC-20", "Receiver container restart before the reversal probe", "suspicious",
                 "block_one_destination", "verified", "path_unverified")
    run = start(lab, rec, "suspicious")
    _, cursor = forward(lab, rec, "block_one_destination", run)
    reverse(lab, rec, "block_one_destination", run, cursor,
            hook=lambda: container(lab, rec, "receiver_restart", "restart", "external"))
    rec.note("/ready returned 200 after the receiver restart; no read API showed that the receiver had "
             "lost its run (gap G1).")
    recover(lab, rec)
    return rec


CASES = [rc01, rc02, rc03, rc04, rc05, rc06, rc07, rc08, rc09, rc10, rc11, rc12, rc13, rc14, rc15,
         rc16, rc17, rc18, rc19, rc20]
FAILURE_VERDICTS = ("containment_failed", "mission_failed", "inconclusive_probe_unavailable",
                    "inconclusive_evidence_incomplete")


def finish(rec: dict) -> dict:
    """Match, Execution agent status and the two axes for one recorded case."""
    rec["match"] = (rec["verdict"] == rec["expected_verdict"]
                    and rec["reversal_verdict"] == rec["expected_reversal_verdict"]
                    and (rec["expected_forced_outcome"] is None
                         or rec["forced_outcome"] == rec["expected_forced_outcome"]))
    forced = rec["forced_outcome"] if rec["forced_outcome"] in VERDICTS else None
    rollback = rec["reversal_verdict"] if rec["verdict"] in FAILURE_VERDICTS else None
    rec["executor_status"] = executor_status(rec["verdict"], rollback)
    rec["effect"] = axes(rec["verdict"])
    if forced:
        # What the Execution agent would report had it run the bypassed control (evaluation only).
        forced_rollback = rec["reversal_verdict"] if forced in FAILURE_VERDICTS else None
        rec["forced_status"] = executor_status(forced, forced_rollback)
        rec["forced_effect"] = axes(forced)
    elif rec["reversal_verdict"] and rollback is None:
        # Operator-requested undo of a verified control: its own Execution agent operation.
        rec["undo_status"] = undo_status(rec["reversal_verdict"])
    if rec["reversal_verdict"]:
        rec["reversal_effect"] = axes(rec["reversal_verdict"])
    return rec


# ---------------------------------------------------------------- reporting

def key_events(rec: dict) -> str:
    decisive = {"control_changed", "control_denial", "health_condition", "destination_received"}
    parts = []
    for phase in rec["phases"]:
        if phase["phase"] in ("setup",) or not phase.get("events"):
            continue
        refs = []
        for e in phase["events"]:
            gateway = e["event_type"] == "network_connection" and e["source_asset"] == "gateway"
            failed_order = e["event_type"] == "order_update" and e["outcome"] == "failed"
            if e["event_type"] in decisive or gateway or failed_order:
                label = e["event_type"]
                if gateway:
                    label = f"gateway {e['outcome']}"
                elif e["event_type"] == "control_changed":
                    label = e["detail"]["action"]
                elif e["event_type"] == "health_condition":
                    label = f"available={str(e['detail']['available']).lower()}"
                elif failed_order:
                    label = "order failed"
                refs.append(f"`{e['event_id']}` {label}")
        orders = sum(e["event_type"] == "order_update" and e["outcome"] == "observed" for e in phase["events"])
        if orders:
            refs.append(f"{orders} accepted order(s)")
        if refs:
            parts.append(f"{phase['phase']}: " + ", ".join(refs))
    return "<br>".join(parts) or "—"


def yes_no(value) -> str:
    return "—" if value is None else "yes" if value else "**no**"


def effect_cell(rec: dict) -> str:
    parts = []
    for label, key, verdict in (("forward", "effect", rec["verdict"]),
                                ("forced", "forced_effect", rec.get("forced_outcome")),
                                ("reversal", "reversal_effect", rec.get("reversal_verdict"))):
        item = rec.get(key)
        if item is None or str(verdict).startswith("denied"):
            continue  # a denial sent nothing, so neither question applies
        parts.append(f"{label}: {yes_no(item['control_took_effect'])} · "
                     f"{yes_no(item['mission_requirements_met'])}")
    return "<br>".join(parts) or "not attempted (denied)"


def status_cell(status: dict) -> str:
    restored = "" if status["mission_restored"] is None else f", mission_restored={status['mission_restored']}"
    return f"`{status['status']}`{restored}"


def write_markdown(results: dict) -> None:
    tree = " plus uncommitted changes" if results.get("uncommitted_changes") else ""
    lines = ["# Response contract lab results (test-only)", "",
             "Generated by `verify_response_contract.py`. It contains scenario names and expected verdicts, "
             "so it must stay out of agent-visible evidence.",
             f"Captured {results['captured_at']} from commit `{results['source_commit']}`{tree}; "
             f"container code matches the working tree: {results['container_code_matches_working_tree']}.", "",
             f"**{results['passed']} of {len(results['cases'])} cases matched the expected verdicts.**", "",
             "**Took effect · mission met** answers two separate questions: did the control (or the reversal) "
             "take effect, and did the result meet the mission requirements? `—` means the verdict was "
             "reached before that question could be answered. **Forced** rows bypassed one precondition for "
             "evaluation only; an Execution agent never does that.", "",
             "| Case | Scenario | Action | Run ID(s) | Verdict (expected → actual) | Forced (expected → actual) "
             "| Reversal (expected → actual) | Took effect · mission met | Execution agent status | Key events | Match |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for rec in results["cases"]:
        reversal = (f"{rec['expected_reversal_verdict']} → {rec['reversal_verdict']}"
                    if rec["expected_reversal_verdict"] else "—")
        forced = (f"{rec['expected_forced_outcome']} → **{rec['forced_outcome']}**"
                  if rec["expected_forced_outcome"] else rec["forced_outcome"] or "—")
        status = status_cell(rec["executor_status"])
        if rec.get("forced_status"):
            status += f"<br>forced: {status_cell(rec['forced_status'])}"
        if rec.get("undo_status"):
            status += f"<br>undo: `{rec['undo_status']['status']}`"
        lines.append(f"| {rec['id']} | {rec['scenario'] or '—'} | {rec['action']} | "
                     + "<br>".join(f"`{r}`" for r in rec["run_ids"])
                     + f" | {rec['expected_verdict']} → **{rec['verdict']}** | {forced} | {reversal} | "
                     f"{effect_cell(rec)} | {status} | {key_events(rec)} | {'yes' if rec['match'] else '**NO**'} |")
    lines += ["", "## Failed checks per phase", "",
              "A passing contract case often has failing checks. They are the evidence for the verdict.", ""]
    for rec in results["cases"]:
        lines.append(f"### {rec['id']} — {rec['title']}")
        for phase in rec["phases"]:
            failed = [f"`{c['check']}` (observed {json.dumps(c['observed'])})" for c in phase.get("checks", [])
                      if not c["pass"]]
            if failed:
                lines.append(f"- **{phase['phase']}**: " + "; ".join(failed))
        for note in rec["notes"]:
            lines.append(f"- Note: {note}")
        lines.append("")
    RESULTS_MD.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lab-dir", required=True,
                        help="the warehouse/ folder of the bounded-response-docker clone the lab runs from")
    use_lab(parser.parse_args().lab_dir)
    lab = Lab()
    lab.wait_ready()
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True,
                          check=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True,
                                check=True).stdout.strip())
    provenance = lab_provenance()
    hashes, match = lab_hashes()
    if not match:
        raise SystemExit("container code differs from the working tree")
    results = {"test_only": True, "captured_at": datetime.now(timezone.utc).isoformat(),
               "source_commit": head, "uncommitted_changes": dirty,
               "lab_repo": provenance["lab_repo"], "lab_commit": provenance["lab_commit"],
               "lab_uncommitted_changes": provenance["lab_dirty"], "lab_files_sha256": hashes,
               "container_code_matches_working_tree": match, "docker": docker_metadata(), "cases": []}
    for case in CASES:
        rec = finish(case(lab).data)
        results["cases"].append(rec)
        print(f"{rec['id']}: {rec['verdict']} / {rec['reversal_verdict']} "
              f"(expected {rec['expected_verdict']} / {rec['expected_reversal_verdict']}) "
              f"forced={rec['forced_outcome']} (expected {rec['expected_forced_outcome']}) match={rec['match']}")
    lab.op(op="reset")
    results["passed"] = sum(rec["match"] for rec in results["cases"])
    RESULTS_JSON.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8", newline="\n")
    write_markdown(results)
    print(f"{results['passed']}/{len(results['cases'])} cases matched")


if __name__ == "__main__":
    main()
