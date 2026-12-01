"""The dashboard's server-held state: stage states, locks, the grant authority and execution records.

Nothing here is sent to the browser as is; the routes return copies of the stage states, and a
grant never leaves the server.
"""

from __future__ import annotations

import asyncio
import secrets
from typing import Any

from product.approvals import approvals
from product.incidents import IncidentLog
from product.integration import served_system
from product.operations import Lease, OperationLog, lease_name
from webapp import deps

# What a saved execution record holds (State.persist_controls).
ANSWERED_SETTING = "answered"  # the store's setting that keeps them (Z5f)
EXECUTION_KEYS = ("proposal_id", "run_id", "action", "target", "reversal", "control_event_id")


class State:
    """The state every stage of one dashboard app shares; the other modules' classes add behavior."""

    def __init__(self, app: Any, port: int, watch_loop: bool, connector: Any, mcp: Any) -> None:
        self.app, self.port, self.watch_loop = app, port, watch_loop
        # The connected system (D15): everything this app does with it goes through the connector.
        self.connector, self.mcp = connector, mcp
        app.state.connector = connector
        # Durable state (M1c). Without a usable database the app still runs, with nothing persisted.
        # A runtime folder serves one connector's instance (O2b): another connector's refuses to start.
        self.store = deps.open_store()
        if not self.store.bind_connector(served_system(connector)):
            raise ValueError(self.store.problem)
        app.state.store = self.store
        # Each episode of flagged activity or restore need, with its timeline (M1d).
        self.incidents = IncidentLog(self.store)
        app.state.incidents = self.incidents
        self.incidents.closing.append(lambda incident: self.expire_with_incident(incident))  # FIX-9
        # FIX-7: what each proposal answered, by (action, target): the rules and techniques of the flags it covered.
        self.covered: dict[tuple[str, str], dict[str, set[str]]] = {}
        # N7: one instance writes, under a lease in the store; every write is journaled before it is
        # sent, and what a stopped server left unsettled is reconciled before anything new runs.
        # O2b: the lease is named for the system, and its lock keeps a second instance for the same
        # system out, whatever its runtime folder.
        system = connector.system_key()
        self.lease = Lease(self.store if self.store.available else None, name=lease_name(connector.id, system),
                           lock=deps.system_lock(connector.id, system))
        self.operations = OperationLog(self.store if self.store.available else None, self.lease)
        self.lease.hold()
        self.reconcile_pending = bool(self.operations.unsettled())
        self.grants = deps.grant_authority(connector)
        self.grant: str | None = None
        self.proposal_evidence = None  # the capture the waiting proposal is bound to
        self.analysis_evidence = None  # the capture the current analysis's Investigation read (Q16)
        self.inbox: list[dict[str, Any]] = []  # Q12: requests parked to wait for the operator
        self.approval_hold: dict[str, Any] | None = None  # an approval being sent again goes first (Inbox)
        self.plan_progress: dict[str, Any] | None = None  # Q13: an approved plan's next step, if any
        self.analysis_anomalies: list[dict[str, Any]] = []  # frozen into the running analysis (N5c)
        self.analysis_carried: dict[str, Any] = {}  # and what was carried over from earlier in the run (D48)
        # Z5f: verified controls whose follow-up found their unit contained; a new run starts without any.
        kept = self.store.get_setting(ANSWERED_SETTING, [])
        self.answered: list[dict[str, Any]] = [item for item in kept if type(item) is dict] if type(kept) is list else []
        self.review_lock = asyncio.Lock()
        self.stage_start_lock = asyncio.Lock()
        self.token = secrets.token_urlsafe(32)
        # Q20a (D39): the per-run local API token the terminal and the hub send, in a file in the
        # runtime folder for this user alone (server.py writes it at start and removes it at stop).
        # The grant never leaves the server, whoever answers.
        self.api_token = secrets.token_urlsafe(32)
        app.state.api_token = self.api_token
        self.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.allowed_origins = {f"http://{host}" for host in self.allowed_hosts}
        app.state.grants = self.grants
        app.state.dashboard_token = self.token
        self.investigation_state: dict[str, Any] = {"status": "idle",
                                              "message": "The watch starts the Investigation agent when something is flagged.",
                                              "trace": [], "report": None, "api_rounds": 0,
                                              "model_tool_calls": 0, "model": None}
        app.state.investigation_state = self.investigation_state
        self.response_state: dict[str, Any] = {"status": "idle", "message": "Run the Investigation agent before the Response agent.",
                                               "trace": [], "proposal": None, "operator_choice": None,
                                               "approval_request": None,
                                               "api_rounds": 0, "model_tool_calls": 0, "model": None}
        app.state.response_state = self.response_state
        self.executor_state: dict[str, Any] = {"status": "idle", "message": "Approve a Response proposal first.",
                                               "trace": [], "result": None}
        app.state.executor_state = self.executor_state
        # Restoring the system (P2.6, extended): the operator-approved undo of a control in effect, or the
        # repair of a failed service. `source` is the first thing that could be
        # restored, for the dashboard's request button; `candidates` lists them all, most urgent first.
        self.rollback_state: dict[str, Any] = {"status": "idle", "message": "Nothing to undo or repair.",
                                               "available": False, "proposal": None, "result": None,
                                               "source": None, "candidates": []}
        app.state.rollback_state = self.rollback_state
        # Bounded Response's verified controls still in effect, oldest first: an undo reverses the newest.
        # Server-held; never sent to the browser as is.
        self.executions: list[dict[str, Any]] = []
        self.control_runs = {"execution": 0, "rollback": 0}  # system writes started; the watch skips their probes
        # Controls this instance applied and verified, by forward action: the run and Bounded Response's own control
        # event. A restored rollback removes one. The watch uses them to recognize attempts they stopped.
        self.agent_controls: dict[str, dict[str, Any]] = {}  # a targeted one's also names each target's event
        app.state.analysis_budget = None  # the current analysis's model budget (investigation.RunBudget)
        # The most recently finished execution or rollback. A new analysis clears the Outcome panel but not
        # this, so the watch logs every outcome and knows when the one that just ended failed the mission.
        self.finished: dict[str, Any] = {"last": None}
        # C7b: the approved control runs through its MCP control tool. The server holds the grant and
        # the approved context; the tool's handler runs the Execution agent only for that exact match.
        self.held: dict[str, Any] = {"execution": None, "rollback": None, "repair": None}
        self.restore_controls()

    def record_finished(self, stage: str, state: dict[str, Any], count: int) -> None:
        self.finished["last"] = {"id": f"{'execution' if stage == 'executor' else 'rollback'}-{count}",
                                 "status": state["status"], "message": state.get("message", ""),
                                 "mission_failed": (state.get("result") or {}).get("mission_requirements_met") is False,
                                 # What the log calls it: a repair shares the rollback stage.
                                 "label": "repair" if (state.get("proposal") or {}).get("kind") == "repair" else stage}
        self.watch.record_outcome(stage, self.finished["last"])

    def analysis_running(self) -> bool:
        task = getattr(self.app.state, "analysis_task", None)
        return task is not None and not task.done()

    def clear_response(self, message: str) -> None:
        self.grant = None
        self.grants.clear()
        approvals.clear()
        self.executor_state.update({"status": "idle", "message": "Approve a Response proposal first.",
                                    "trace": [], "result": None})
        self.response_state.update({"status": "idle", "message": message, "trace": [],
                                    "retryable": False, "stale_reason": None, "stale_awaiting": False,
                                    "proposal": None, "operator_choice": None, "approval_request": None,
                                    "autonomy": None, "api_rounds": 0, "model_tool_calls": 0, "model": None})

    def restore_controls(self) -> None:
        """After a restart, Bounded Response's own verified controls and execution stack, as last saved (M1e).

        They count again only once the watch's next scan shows them on the same run and still in
        effect (the connector's own_controls and restore_candidates check that). A restored
        execution keeps no reference store; its undo is checked against the current reviewed one.
        """
        controls, executions = self.store.load_controls()
        for name, record in controls.items():
            targets = record.get("targets", {}) if type(record) is dict else None
            if (type(targets) is dict and set(record) - {"targets"} == {"run_id", "control_event_id"}
                    and all(type(value) is str for value in (record["run_id"], record["control_event_id"]))
                    and all(type(key) is str and type(value) is str for key, value in targets.items())):
                self.agent_controls[name] = record
        self.executions.extend({**{key: record[key] for key in EXECUTION_KEYS}, "references": None}
                               for record in executions
                               if type(record) is dict and set(EXECUTION_KEYS) <= set(record))

    def persist_controls(self) -> None:
        """Save Bounded Response's verified controls and execution stack; never a grant or a reference store."""
        self.store.save_controls(self.agent_controls,
                                 [{key: record[key] for key in EXECUTION_KEYS} for record in self.executions])

    def incident(self, kind: str, text: str, **fields: Any) -> None:
        """Record one step on the open incident (see incidents.IncidentLog.record).

        Recording describes what happened; a failure to record never stops the step itself.
        """
        try:
            self.incidents.record(kind, text, **fields)
        except Exception:
            pass

    def close_incident(self, outcome: str, text: str, **fields: Any) -> None:
        try:
            self.incidents.close(outcome, text, **fields)
        except Exception:
            pass
