"""The warehouse lab's side of the automatic watch: its scan, its rules, its echo and its wording.

The watch loop itself is generic (product/watch.py). This module gives it what only the warehouse
knows: `Scanner` reads `/ready`, `/health`, `/controls`, `/components` and the event tail through
the read-only adapter; `classify` matches an event against the review rules (R1-R6, I1), three of
which compare it with the reviewed baseline's approved processes, flows and inventory reads;
`contained` and `own_controls` recognize attempts the agent's own verified control already stopped;
`read_problem` names what stops a scan and its fix; and `Wording` holds the watch's sentences about
the lab. A flag means "worth an analysis", never proof of intent.

`Watch` here is the generic watch bound to the warehouse connector, with the signature the tests
and the MVP used (a lab `reader`, a `baseline` callable).
"""

from __future__ import annotations

import re
from typing import Any, Callable
from urllib.error import HTTPError

from integrations.warehouse import actions
from integrations.warehouse.adapter import (events_path, read_docker, read_run_events, validate_components,
                                           validate_controls, validate_metrics)
from integrations.warehouse.impact import EFFECTS, BaselineView, closes
from product import watch as generic
# The generic loop's names, re-exported for the warehouse's callers and tests.
from product.watch import (AUTO_MINUTES, AUTO_ROUNDS, BLOCKED, DASHBOARD_TIMEOUT, FINISHED, LOG_LIMIT,  # noqa: F401
                           RETRY_REFUSED, SCAN_SECONDS, STALE, UNDO_QUIET, CallLedger, now_utc, run_forever)
from product.watch import text as _text

LAB_DOWN = {"unreachable", "no_run", "between_runs", "incompatible", "settings", "invalid", "retrying"}
UNHEALTHY = ("the lab is unhealthy: orders are not being processed, and the agent has nothing more it may "
             "propose; "
             "recover it in the lab (`demo.py fault clear`, or `demo.py reset` for a fresh run)")


# The watch's review rules (M3b). Every flag names its rule, in the log, the incident and the
# evidence view. The reviewed baseline's approved processes, flows and inventory reads (reference
# 0.6.0) decide R1-R3; the others need no baseline.
RULES = {
    "R1": "a process outside the baseline, with unknown approval, or as an unexpected account",
    "R2": "an upload on a flow the baseline doesn't approve",
    "R3": "an inventory read beyond the baseline's readers or bound",
    "R4": "a control refused or denied activity",
    "R5": "a control changed outside the agent",
    "R6": "the order service unavailable",
    "I1": "an approved change recorded",
}


def reviewed_baseline() -> dict[str, Any] | None:
    """The reviewed baseline record the rules read, or None when the reference is unavailable."""
    from product.reference_store import ReferenceStore
    from integrations.warehouse.decision import BASELINE_ID

    result = ReferenceStore().lookup("baselines", BASELINE_ID)
    return result["record"] if result.get("status") == "ok" else None


def classify(event: dict[str, Any], baseline: BaselineView | dict[str, Any] | None = None
             ) -> tuple[str, str, str] | None:
    """The review rule an event matches, as (rule ID, kind, summary), or None.

    `alert` events are worth an analysis; `info` events are context. The rules compare modeled
    telemetry with the reviewed baseline: a match is never proof of malicious intent. The summary
    is plain language; the log adds the rule and the event ID after it.
    """
    view = baseline if isinstance(baseline, BaselineView) else BaselineView(baseline)
    kind, detail, source = event["event_type"], event["detail"], event["source_asset"]
    if kind == "process_start":
        process, account = detail.get("process"), detail.get("account")
        why = ("its approval is unknown" if detail.get("approved_status") == "unknown" else
               "the baseline doesn't list it" if not view.approved(source, process) else
               "the baseline doesn't expect that account"
               if account is not None and account != view.account(source, process) else None)
        if why is None:
            return None
        named = f" as {_text(account)}" if account is not None else ""
        return "R1", "alert", f"new process {_text(process)} started on {_text(source)}{named}; {why}"
    if kind == "network_connection" and source == "gateway":
        process, destination = detail.get("process"), detail.get("destination")
        outcome = {"observed": "went through", "denied": "was denied at the gateway"}.get(event["outcome"], "failed")
        if (event.get("workstation_id"), process, destination) not in view.flows:
            return "R2", "alert", (f"{_text(process)}'s upload to {_text(destination)} {outcome}; the baseline "
                                   "doesn't approve that path")
        if event["outcome"] != "observed":
            return "R4", "alert", f"approved upload by {_text(process)} to {_text(destination)} {outcome}"
        return None
    if kind == "db_query":
        rows = detail.get("rows")
        if (detail.get("process") in view.readers and detail.get("table") == view.table
                and detail.get("query") != "bulk_export" and type(rows) is int and rows <= view.max_rows):
            return None
        return "R3", "alert", (f"{_text(detail.get('process'))} as {_text(detail.get('account'))} read "
                               f"{_text(rows)} rows of {_text(detail.get('table'))} ({_text(detail.get('query'))}); "
                               "the baseline doesn't allow that read")
    if kind == "control_denial":
        return "R4", "alert", f"{_text(source)} refused an activity: {_text(detail.get('reason'))}"
    if kind == "control_changed":
        return "R5", "alert", (f"a control changed outside the agent: {actions.label(detail.get('action'))} "
                               f"({_text(detail.get('target'), 80)})")
    if kind == "health_condition" and detail.get("available") is False:
        return "R6", "alert", "the order service reports it is unavailable"
    if kind == "change_record" and detail.get("status") == "approved":
        return "I1", "info", (f"approved change {_text(detail.get('change_id'))} recorded for "
                              f"{_text(detail.get('process'))}: {_text(detail.get('purpose'), 80)}")
    return None


# The controls whose effect shows up as a stopped attempt: an upload the gateway denied, or an
# activity the workstation refused. Their reversals and effects come from the registries.
ECHO_CONTROLS = ("restrict_network_flow", "block_one_destination", "disable_account", "isolate_workstation")
# The two that act at the gateway, and the refusal each of the other two makes the workstation log.
GATEWAY_CONTROLS = ("restrict_network_flow", "block_one_destination")
REFUSALS = {"account disabled": ("disable_account",), "workstation isolated": ("isolate_workstation",)}


def _in_effect(action: str, controls: dict[str, Any]) -> bool:
    """Whether /controls shows this forward control applied now."""
    part, field, value = EFFECTS[action]
    return controls[part][field] == value


def applied_controls(controls: dict[str, Any]) -> list[str]:
    """The registered forward controls /controls shows applied now, least disruptive first."""
    return [entry.name for entry in actions.FORWARD if entry.name in EFFECTS and _in_effect(entry.name, controls)]


def _sequence(event_id: str) -> int:
    return int(event_id[4:])


def own_controls(agent: dict[str, dict[str, str]], scan: dict[str, Any],
                 names: tuple[str, ...] = ECHO_CONTROLS) -> dict[str, int]:
    """The agent's verified controls still in effect, each with its own control event's sequence.

    `agent` maps a forward action to the run and the agent's own control event. A control counts
    only if /controls shows it applied now, the event tail still shows everything since the
    agent's control event, and no later `control_changed` touched the same control (an operator
    could have undone it and applied it again from the lab CLI). `names` limits the answer; by
    default, to the controls that can stop an attempt.
    """
    events, active = scan["events"], {}
    first = _sequence(events[0]["event_id"]) if events else scan["latest_sequence"] + 1
    for action, record in agent.items():
        if (action not in names or record.get("run_id") != scan["run_id"]
                or not _in_effect(action, scan["controls"])):
            continue
        mark = _sequence(record["control_event_id"])
        pair = (action, actions.REGISTRY[action].reversal)
        if first > mark + 1 or any(
                e["event_type"] == "control_changed" and _sequence(e["event_id"]) > mark
                and e["detail"].get("action") in pair for e in events):
            continue
        active[action] = mark
    return active


def _origin(event: dict[str, Any]) -> tuple[Any, Any]:
    """The host and process an attempt's event belongs to: a gateway upload, a process start or
    an inventory read (lab contract 3.0.0)."""
    detail = event["detail"]
    if event["event_type"] == "network_connection":
        return event.get("workstation_id"), detail.get("process")
    if event["event_type"] == "db_query":
        return detail.get("host"), detail.get("process")
    return event["source_asset"], detail.get("process")


def _stopped_by(event: dict[str, Any], active: dict[str, int], view: BaselineView) -> str | None:
    """The agent control that stopped this attempt after the control was applied, or None.

    Only uploads on flows the reviewed baseline doesn't approve count, and only when the control's
    scope covers the flow (M3d): a block that also denies an approved upload is a disruption worth
    an analysis, not a contained attack. Without the baseline no upload counts, so the watch fails
    toward an analysis.
    """
    kind, detail = event["event_type"], event["detail"]
    if event["outcome"] != "denied":
        return None
    if kind == "network_connection" and event["source_asset"] == "gateway":
        host, process, destination = event.get("workstation_id"), detail.get("process"), detail.get("destination")
        if not view.flows or (host, process, destination) in view.flows:
            return None
        flow = {"host": host, "process": process, "account": None, "destination": destination}
        candidates = tuple(name for name in GATEWAY_CONTROLS if closes(name, flow))
    elif kind == "control_denial":
        candidates = REFUSALS.get(detail.get("reason"), ())
    else:
        return None
    sequence = _sequence(event["event_id"])
    return next((name for name in candidates if name in active and sequence > active[name]), None)


def contained(flagged: list[dict[str, Any]], active: dict[str, int],
              baseline: BaselineView | dict[str, Any] | None = None) -> list[str] | None:
    """The agent controls that stopped every flagged attempt, or None if any flag needs an analysis.

    A denied upload on a flow the baseline doesn't approve, or a refused activity, counts when one
    of the agent's own active controls was applied before it and explains it. The start of the
    same process on the same host, and its inventory read, count too, but only when the same batch
    holds an upload of theirs such a control denied, and they came after that control. Anything
    else (a completed upload, a denied approved upload, a control changed outside the agent, an
    unhealthy mission) needs an analysis.
    """
    if not flagged or not active or any(item["event"] is None for item in flagged):
        return None
    view = baseline if isinstance(baseline, BaselineView) else BaselineView(baseline)
    stopped = {item["id"]: _stopped_by(item["event"], active, view) for item in flagged}
    # Each host and process with an upload an agent control denied in this batch, and the
    # earliest such control's event.
    denied: dict[tuple[Any, Any], int] = {}
    for item in flagged:
        control = stopped[item["id"]]
        if control and item["event"]["event_type"] == "network_connection":
            origin = _origin(item["event"])
            denied[origin] = min(denied.get(origin, active[control]), active[control])
    for item in flagged:
        event = item["event"]
        if stopped[item["id"]]:
            continue
        origin = _origin(event)
        if (event["event_type"] in ("process_start", "db_query") and origin in denied
                and _sequence(event["event_id"]) > denied[origin]):
            continue
        return None
    return sorted({control for control in stopped.values() if control})


LAB_DIR_HINT = "from the lab's warehouse folder"
PROBLEMS = {
    "unreachable": ("The lab isn't answering at read_url. Start Docker Desktop, then run "
                    f"`docker compose up -d --wait` {LAB_DIR_HINT}."),
    "no_run": ("The lab is up but has no active run, as after a restart. Run `demo.py reset`, a scenario, "
               "or any `demo.py attack` (it starts a run itself)."),
    "between_runs": "The lab is between runs or mid-reset; retrying.",
    "invalid": "The lab's reads are malformed; retrying. If this persists, rebuild the lab at its pinned tag.",
}
# Kinds that can clear up on their own: reported only after two failed scans in a row.
TRANSIENT = {"unreachable", "between_runs", "invalid"}


class LabProblem(ValueError):
    """Why a scan failed, as a kind the dashboard shows and a message that says how to fix it."""

    def __init__(self, kind: str, message: str | None = None) -> None:
        super().__init__(message or PROBLEMS[kind])
        self.kind = kind


def read_problem(error: Exception) -> LabProblem:
    """Classify a failed read. The adapter wraps the original error as its cause."""
    if isinstance(error, LabProblem):
        return error
    if str(error).startswith("Warehouse settings invalid"):
        return LabProblem("settings", f"{str(error)[:200]} Fix ~/.bounded-response-conf/integrations.toml.")
    cause = error.__cause__ or error
    if isinstance(cause, HTTPError):
        return LabProblem("between_runs" if cause.code == 409 else "invalid")
    if isinstance(cause, OSError):  # refused, reset, timed out, no route
        return LabProblem("unreachable")
    return LabProblem("invalid")


def check_ready(ready: Any) -> str:
    """The run the lab's coordinator and every peer agree on, or the problem that stops the scan."""
    if type(ready) is not dict or ready.get("ready") is not True:
        raise LabProblem("invalid")
    version = ready.get("contract_version")
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version) if type(version) is str else None
    if not match or int(match[1]) != 3:
        raise LabProblem("incompatible", f"The lab reports contract {str(version)[:20]}, but this agent needs "
                         "3.0 or a later 3.x. Clone the lab at the README's pinned tag and rebuild it "
                         "(`docker compose up -d --build --wait`).")
    run = ready.get("run_id")
    peers = ready.get("peers")
    if run is None or type(peers) is not dict or any(peer != run for peer in peers.values()):
        raise LabProblem("no_run")
    return run


class Scanner:
    """The event cursor: which run and sequence the watch has already looked at."""

    def __init__(self) -> None:
        self.run_id: str | None = None
        self.sequence = 0

    def scan(self, reader: Callable[[str], dict]) -> dict[str, Any]:
        try:
            ready_run = check_ready(reader("/ready"))
            health = reader("/health")
            data = read_run_events(lambda after: reader(events_path(after)))
            run_id = data["run_id"]
            if (type(health) is not dict or health.get("run_id") != run_id or run_id != ready_run
                    or type(health.get("healthy")) is not bool or type(health.get("order_service")) is not dict
                    or type(health.get("telemetry")) is not dict):
                raise LabProblem("between_runs")
            controls = reader("/controls")
            if type(controls) is dict and controls.get("run_id") != run_id:
                raise LabProblem("between_runs")
            controls = validate_controls(controls, run_id)
        except (ValueError, OSError, KeyError, TypeError) as error:
            raise read_problem(error) from None
        try:
            # The business traffic (lab contract 3.0): shown on the dashboard, never analyzed. A
            # missing or malformed read leaves it out and the scan stands.
            components = validate_components(reader("/components"), run_id)
        except (ValueError, OSError, KeyError, TypeError):
            components = None
        try:
            # Every service's labeled counters, ambient and step work alike (lab contract 3.1): what
            # the anomaly detector reads. A missing or malformed read leaves them out; the scan stands.
            metrics = validate_metrics(reader("/metrics"), run_id)
        except (ValueError, OSError, KeyError, TypeError):
            metrics = None
        changed = run_id != self.run_id or data["latest_sequence"] < self.sequence
        start = 0 if changed else self.sequence
        events = data["events"]
        new = [e for e in events if _sequence(e["event_id"]) > start]
        first = _sequence(events[0]["event_id"]) if events else data["latest_sequence"] + 1
        gap = first > start + 1 and data["latest_sequence"] > start
        self.run_id, self.sequence = run_id, data["latest_sequence"]
        # The whole run is readable: what Decision needs before any containment (complete_run_history).
        # Each forward control's latest change in the readable history: the event that applied it,
        # or None once its reversal came later. A failed order service: its latest failure event.
        changes: dict[str, str | None] = {}
        down = None
        for event in events:
            action = event["detail"].get("action")
            if event["event_type"] == "control_changed" and type(action) is str:
                entry = actions.REGISTRY.get(action)
                if actions.forward(action) is not None:
                    changes[action] = event["event_id"]
                elif entry is not None and entry.reverses:
                    changes[entry.reverses] = None
            elif event["event_type"] == "health_condition" and event["detail"].get("available") is False:
                down = event["event_id"]
        available = health["order_service"].get("available") is not False
        complete = (not data["truncated"] and data["dropped_events"] == 0
                    and health["telemetry"].get("dropped_events") == 0 and len(events) == data["latest_sequence"])
        return {"run_id": run_id, "run_changed": changed, "latest_sequence": data["latest_sequence"],
                "healthy": health["healthy"], "orders": health["order_service"].get("processed_orders"),
                "new": new, "gap": gap, "events": events, "controls": controls, "complete": complete,
                "control_events": changes, "service_down_event": None if available else down,
                "components": components, "metrics": metrics}


class Wording:
    """The generic watch's sentences about the warehouse lab (product.watch reads `connector.wording`)."""

    system = "lab"
    unhealthy = UNHEALTHY
    unhealthy_status = "The lab is unhealthy: orders are not being processed."
    mission_unhealthy = "lab /health reports the mission unhealthy"
    mission_healthy = "lab /health reports the mission healthy again"
    tail_gap = "some events left the lab's 100-event tail before this scan"
    repair_running = "Restarting the order service and verifying it"
    repair_offer = "restarting the order service"
    repair_needed = "the order service has failed: the agent proposes restarting it, for your approval"
    repair_goal = "restart the order service"
    repair_what = "the restart of the failed order service"
    repair_refused = "the order service stays down"

    @staticmethod
    def health(scan: dict[str, Any]) -> str:
        return f"lab {'healthy' if scan['healthy'] else 'UNHEALTHY'}"

    @classmethod
    def status_line(cls, scan: dict[str, Any], labels: list[str]) -> str:
        return f"{cls.health(scan)} · {_text(scan['orders'])} orders · controls: {', '.join(labels) or 'none'}"

    @staticmethod
    def mission_stopped(reverses: str) -> str:
        return f"orders stopped while {reverses} is in effect: the agent proposes its undo, for your approval"


def business_count(scan: dict[str, Any]) -> int | None:
    """The order service's accepted ambient orders, from the scan's `/components`, or None."""
    try:
        value = scan["components"]["components"]["order-service"]["accepted"]
    except (KeyError, TypeError):
        return None
    return value if type(value) is int else None


class Watch(generic.Watch):
    """The generic watch over the warehouse connector, built as the MVP built it: a lab `reader`
    and a `baseline` callable, both optional."""

    def __init__(self, *, reader: Callable[[str], dict] | None = None,
                 baseline: Callable[[], dict[str, Any] | None] | None = None, **options: Any) -> None:
        from integrations.warehouse.connector import WarehouseConnector

        super().__init__(connector=WarehouseConnector(), reader=reader or read_docker,
                         baseline=baseline or reviewed_baseline, **options)
