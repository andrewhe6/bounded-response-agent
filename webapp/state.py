"""The dashboard's server-held state: stage states, locks, the grant authority and execution records.

Nothing here is sent to the browser as is; the routes return copies of the stage states, and a
grant never leaves the server.
"""

from __future__ import annotations

import asyncio
import secrets
from collections import deque
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta, timezone
from time import monotonic
from typing import TYPE_CHECKING, Any, Iterator

from product import steps as agent_steps
from product import timing
from product.approvals import ApprovalRequests, approvals
from product.incidents import IncidentLog
from product.integration import served_system
from product.operations import Lease, OperationLog, lease_name
from webapp import deps

if TYPE_CHECKING:
    from datetime import datetime

    from starlette.requests import Request

    from product.notify import Notifier
    from product.watch import Watch

# What a saved execution record holds (State.persist_controls).
ANSWERED_SETTING = "answered"  # the store's setting that keeps them (Z5f)
EXECUTION_KEYS = ("proposal_id", "run_id", "action", "target", "reversal", "control_event_id")


def wall_now() -> datetime:
    """The wall clock, which a request's lifetime is counted in (a test may stand in for it)."""
    return datetime.now(timezone.utc)


class Slot:
    """One analysis's own state (SPEED-4): its Investigation and Response states, its captures, its incident and its
    budget. The page's analysis is the primary slot; an analysis that runs beside it, for another incident, has a
    slot of its own, which every stage it runs reads through SLOT."""

    def __init__(self, investigation_state: dict[str, Any], response_state: dict[str, Any], *, side: bool = False) -> None:
        self.investigation_state, self.response_state, self.side = investigation_state, response_state, side
        self.proposal_evidence: Any = None
        self.analysis_evidence: Any = None
        self.analysis_incident: str | None = None
        self.response_ready: dict[str, Any] | None = None
        self.at_boundary = False
        self.analysis_anomalies: list[dict[str, Any]] = []
        self.analysis_carried: dict[str, Any] = {}
        self.response_task: Any = None
        self.budget: Any = None
        self.task: Any = None
        self.flags: list[dict[str, Any]] = []
        self.desk: ApprovalRequests | None = ApprovalRequests() if side else None  # its own approval request


# SPEED-4: the slot of the analysis this task belongs to; None outside any (a route, the watch): the primary slot.
SLOT: ContextVar[Slot | None] = ContextVar("analysis_slot", default=None)


def _in_slot(name: str) -> Any:
    def read(self: Any) -> Any:
        return getattr(SLOT.get() or self.primary, name)

    def write(self: Any, value: Any) -> None:
        setattr(SLOT.get() or self.primary, name, value)
    return property(read, write)


class State:
    """The state every stage of one dashboard app shares; the other modules' classes add behavior.

    Each stage inherits it, and the dashboard composes them all. What one stage reads from another is declared
    here for the type checker only (CODE-1): the attributes a stage sets when it starts, and, at the end, the
    methods another stage or the dashboard defines, which the type checker holds to the same signatures.
    """

    watch: Watch  # WatchWiring
    autonomy_mode: str  # AutonomyWiring: the mode in force, the operator's capped by the standing (D78)
    chosen_mode: str  # AutonomyWiring: the operator's switch
    paused: bool  # Pause
    last_follow_up: dict[str, Any] | None  # FollowUp
    undo_due: set[str]  # FollowUp (FIX-17)
    # SPEED-4: what one analysis holds, its own in a slot (the page's is the primary one)
    investigation_state = _in_slot("investigation_state")
    response_state = _in_slot("response_state")
    proposal_evidence = _in_slot("proposal_evidence")  # the capture the waiting proposal is bound to
    analysis_evidence = _in_slot("analysis_evidence")  # the capture the analysis's Investigation read (Q16)
    analysis_incident = _in_slot("analysis_incident")  # SPEED-1: the incident the analysis's times go to
    response_ready = _in_slot("response_ready")  # SPEED-3c: Response's input, worked out early
    at_boundary = _in_slot("at_boundary")  # SPEED-4: the analysis holds between its stages while an approval goes
    analysis_anomalies = _in_slot("analysis_anomalies")  # frozen into the analysis (N5c)
    analysis_carried = _in_slot("analysis_carried")  # and what was carried over from earlier in the run (D48)

    def __init__(self, app: Any, port: int, watch_loop: bool, connector: Any, mcp: Any) -> None:
        self.app, self.port, self.watch_loop = app, port, watch_loop
        self.primary = Slot({"status": "idle",
                             "message": "The watch starts the Investigation agent when something is flagged.",
                             "trace": [], "report": None, "api_rounds": 0, "model_tool_calls": 0, "model": None},
                            {"status": "idle", "message": "Run the Investigation agent before the Response agent.",
                             "trace": [], "proposal": None, "operator_choice": None, "approval_request": None,
                             "api_rounds": 0, "model_tool_calls": 0, "model": None})
        self.side_slots: dict[str, Slot] = {}  # SPEED-4: analyses beside the primary one, by incident
        # The connected system (D15): everything this app does with it goes through the connector.
        self.connector, self.mcp = connector, mcp
        app.state.connector = connector
        # Durable state (M1c). Without a usable database the app still runs, with nothing persisted.
        # A runtime folder serves one connector's instance (O2b): another connector's refuses to start.
        self.store = deps.open_store()
        if getattr(self.store, "newer", False):  # RUN-2: a newer version's store is left as it is, and said why
            raise ValueError(self.store.problem)
        if not self.store.bind_connector(served_system(connector)):
            raise ValueError(self.store.problem)
        self.store.limits = deps.storage_settings()  # RUN-1: what it keeps, pruned now and as records are saved
        self.store.prune()
        app.state.store = self.store
        # Each episode of flagged activity or restore need, with its timeline (M1d).
        self.incidents = IncidentLog(self.store)
        app.state.incidents = self.incidents
        self.incidents.closing.append(lambda incident: self.expire_with_incident(incident))  # FIX-9
        # FIX-7: what each proposal answered, by (action, target): the rules and techniques of the flags it covered,
        # and the units its analysis weighed (FIX-13).
        self.covered: dict[tuple[str, str], dict[str, set[str]]] = {}
        # FIX-13 (D75): the flags that joined each waiting request, by (action, target), analyzed again if it is
        # rejected or expires; and the options rejected for such requests, for the analysis that covers them again.
        self.joined: dict[tuple[Any, Any], list[dict[str, Any]]] = {}
        self.reraise_rejections: list[dict[str, Any]] = []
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
        self.deciding: dict[str, dict[str, Any]] = {}  # D69 (DASH-3): incident -> what decides it, since when
        self.inbox: list[dict[str, Any]] = []  # Q12: requests parked to wait for the operator
        self.queued_answers: list[dict[str, Any]] = []  # DASH-11: answers that run as soon as the step that runs ends
        self.renewing: dict[str, dict[str, Any]] = {}     # DASH-11: requests read again after their approval
        self.answer_notes: deque[dict[str, Any]] = deque(maxlen=5)  # what came of a queued answer that couldn't run
        self.plan_progress: dict[str, Any] | None = None  # Q13: an approved plan's next step, if any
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
        app.state.investigation_state = self.primary.investigation_state
        app.state.response_state = self.primary.response_state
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

    def slot(self) -> Slot:
        """The analysis this code runs for (SPEED-4): a side analysis's slot, or the primary one."""
        return SLOT.get() or self.primary

    def side_running(self) -> list[Slot]:
        """SPEED-4: the analyses running beside the primary one."""
        return [slot for slot in self.side_slots.values() if slot.task is not None and not slot.task.done()]

    def clear_response(self, message: str) -> None:
        approvals.clear()  # this analysis's own request (SPEED-4: one beside the page's has its own)
        running = self.executor_state["status"] == "running" or self.rollback_state["status"] == "running"
        if not self.slot().side and not running:  # the grants and the Execution agent are the server's, one at a time
            self.grant = None
            self.grants.clear()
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

    def incident_changed(self, action: Any) -> None:
        """DASH-12: a change applied on the open incident (incidents.IncidentLog.changed); never stops the step."""
        try:
            self.incidents.changed(action)
        except Exception:
            pass

    def time_stage(self, stage: str, began: Any, ended: Any = None, note: str = "",
                   incident_id: str | None = None) -> None:
        """SPEED-1: one stage's span on the analysis's incident (product/timing.py); never stops the stage."""
        try:
            self.incidents.time(stage, began, ended, note=note,
                                incident_id=incident_id or getattr(self, "analysis_incident", None))
        except Exception:
            pass

    def step(self, agent: str, text: str, incident_id: str | None = None) -> None:
        """DASH-2 (D70): one agent step on the analysis's incident (or the open one); never stops the stage."""
        try:
            self.incidents.step(agent, text, incident_id=incident_id or getattr(self, "analysis_incident", None)
                                or self.incidents.current_id())
        except Exception:
            pass

    def trace_steps(self, agent: str, entry: dict[str, Any]) -> None:
        for words in agent_steps.trace_words(agent, entry):
            self.step(agent, words)

    @contextmanager
    def deciding_incident(self, incident_id: str | None, what: str) -> Iterator[None]:
        """D69 (DASH-3): while `what` decides `incident_id` (a Response agent round, a correction or a re-think,
        trusted code's answer, the gate), none of that incident's requests can be answered, and their lifetimes
        don't run: on the way out each waiting request of it gets the time back."""
        if not incident_id or incident_id in self.deciding:
            yield
            return
        self.deciding[incident_id] = {"what": what, "since": monotonic(), "wall": wall_now()}
        try:
            yield
        finally:
            began = self.deciding.pop(incident_id)
            # RUN-5: a lifetime is wall-clock time, and a computer that slept while the Response agent decided may
            # count none of it on the monotonic clock: the request gets back the longer of the two, never less
            held = max(monotonic() - began["since"], (wall_now() - began["wall"]).total_seconds(), 0.0)
            for proposal in self.proposals_of(incident_id):
                try:
                    proposal["expires_at"] = (datetime.fromisoformat(proposal["expires_at"])
                                              + timedelta(seconds=held)).isoformat()
                except (KeyError, TypeError, ValueError):
                    pass

    def proposals_of(self, incident_id: str) -> list[dict[str, Any]]:
        """The waiting proposals of one incident: the inbox's and the card's."""
        found = [entry["proposal"] for entry in getattr(self, "inbox", []) if entry["proposal"].get("incident_id") == incident_id]
        card = self.response_state.get("proposal")
        if card and card.get("incident_id") == incident_id and card not in found:
            found.append(card)
        return found

    def deciding_for(self, proposal: dict[str, Any] | None) -> str | None:
        """D69: what still decides this request's incident, or None when it can be answered."""
        found = self.deciding.get((proposal or {}).get("incident_id") or "")
        return found["what"] if found else None

    def refuse_deciding(self, proposal: dict[str, Any] | None) -> Any:
        """D69: the answer a route gives while its request's incident is being decided, or None."""
        what = self.deciding_for(proposal)
        if what is None:
            return None
        from starlette.responses import JSONResponse
        return JSONResponse({"error": f"{what} is still deciding this incident: answer it once it is done.",
                             "deciding": what}, status_code=409)

    def time_trace(self, agent: str, entry: dict[str, Any]) -> None:
        """SPEED-1: a model round, a tool call or a correction, from an agent's trace entry as it arrives."""
        now, seconds = timing.now_utc(), entry.get("seconds")
        took = (now - timedelta(seconds=float(seconds))
                if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) and seconds >= 0 else None)
        if entry.get("stage") == "model_reply" and took is not None:
            self.time_stage(f"{agent}_round", took, now, f"round {entry.get('round')}")
        elif entry.get("stage") == "tool_result" and took is not None:
            self.time_stage(f"{agent}_tool", took, now, str(entry.get("tool") or ""))
        elif entry.get("stage") in {"report_rejected", "proposal_rejected"} and entry.get("retrying"):
            self.time_stage("correction", now, None, f"{agent}: {entry.get('reason') or ''}")

    def close_incident(self, outcome: str, text: str, **fields: Any) -> None:
        try:
            self.incidents.close(outcome, text, **fields)
        except Exception:
            pass

    if TYPE_CHECKING:
        # Notify (FINAL-03)
        notifier: Notifier
        def notify(self, kind: str, words: str, *, incident_id: Any = None, key: Any = None) -> None: ...
        def notify_request(self, proposal: dict[str, Any]) -> None: ...
        def notify_undo(self, undo: dict[str, Any]) -> None: ...
        def notify_execution(self, proposal: dict[str, Any], status: str, automatic: bool) -> None: ...
        def notify_restore(self, kind: str, undo: dict[str, Any], status: str) -> None: ...
        def check_records(self, *, now: float | None = None) -> None: ...
        def report_due(self, *, now: float | None = None, today: date | None = None) -> None: ...
        def end_notify(self) -> None: ...
        # Health (FINAL-04)
        def start_health(self) -> None: ...
        def end_health(self) -> None: ...
        # Forward (FINAL-06)
        def forward_due(self) -> None: ...
        def forward_view(self) -> dict[str, Any]: ...
        def end_forward(self) -> None: ...
        # Mapping, Overview
        def system_name(self) -> str: ...
        def records_view(self) -> dict[str, Any]: ...
        def incident_report(self, incident_id: str) -> dict[str, Any] | None: ...
        # AutonomyWiring (D78)
        def standing(self) -> Any: ...
        # Analysis
        def reviewed_map(self) -> dict[str, Any] | None: ...
        def flow_review(self, evidence: Any) -> Any: ...
        def carried(self) -> dict[str, Any]: ...
        def takes_carried(self, capture: Any) -> dict[str, Any]: ...
        async def proposal_is_current(self) -> bool: ...
        def stale_reason(self, proposal: dict[str, Any] | None) -> str: ...
        def note_response_outcome(self) -> None: ...
        async def request_approval(self) -> None: ...
        async def launch_investigation(self, minutes: int, settings, *, auto: bool = False, decide: bool = True) -> Any: ...
        async def begin_response(self) -> Any: ...
        # Review
        async def review_decision(self, data: dict[str, Any], *, source: str = "dashboard") -> Any: ...
        def can_rethink(self) -> bool: ...
        def rethink_refusal(self, budget: Any, report: dict[str, Any] | None) -> str | None: ...
        def answer_rejection(self, proposal: dict[str, Any], reason: str | None = None) -> None: ...
        # Execution
        async def reconcile_operations(self) -> None: ...
        def operations_view(self) -> dict[str, Any]: ...
        async def call_control_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]: ...
        def start_execution(self, proposal: dict[str, Any], *, authorized_by: str = "operator") -> None: ...
        # Restore
        def restore_candidates(self) -> list[dict[str, Any]]: ...
        def undo_incident(self, undo: dict[str, Any] | None) -> AbstractContextManager[None]: ...
        def sync_restore(self) -> None: ...
        async def propose_rollback(self, proposed_by: str, key: str | None = None, *,
                                   cleanup: bool = False) -> tuple[int, str | None]: ...
        # WatchWiring
        def start_watch_loop(self) -> None: ...
        def watch_stages(self) -> dict[str, Any]: ...
        def detection_view(self) -> dict[str, Any]: ...
        # AutonomyWiring
        def write_refusal(self) -> str | None: ...
        def autonomy_view(self) -> dict[str, Any]: ...
        def pending_response(self) -> dict[str, Any] | None: ...
        def check_authority(self) -> None: ...
        def revoke_authority(self, reason: str) -> list[str]: ...
        def note_request(self, proposal: dict[str, Any], state: str, **fields: Any) -> None: ...
        def judge_now(self, proposal: dict[str, Any], evidence: Any = None) -> dict[str, Any]: ...
        def judge_request(self, proposal: dict[str, Any]) -> dict[str, Any]: ...
        def judge_proposal(self) -> bool: ...
        def plan_view(self) -> dict[str, Any] | None: ...
        async def try_autonomy(self, contain_rule: str | None = None) -> bool: ...
        # Mapping
        def run_graph(self) -> dict[str, Any] | None: ...
        def flowmap_view(self) -> dict[str, Any]: ...
        def mapping_running(self) -> bool: ...
        def map_at_start(self) -> bool: ...
        # Overview
        def mark_stale(self, proposal: dict[str, Any]) -> None: ...
        # Inbox
        def approval_held(self) -> bool: ...
        async def watch_contain(self, flags: list[dict[str, Any]]) -> bool: ...
        async def watch_start_side(self, flags: list[dict[str, Any]]) -> bool: ...
        def sweep_side(self) -> None: ...
        def side_view(self) -> list[dict[str, Any]]: ...
        async def run_analysis_worker(self, run_id: str, minutes: int, evidence: Any) -> None: ...
        def waiting_now(self) -> bool: ...
        def queue_answer(self, kind: str, key: str, choice: str, body: dict[str, Any], source: str,
                         what: str) -> Any: ...
        def answer_busy(self, kind: str, choice: str = "approve") -> bool: ...
        def answering_view(self) -> list[dict[str, Any]]: ...
        def renewing_view(self) -> list[dict[str, Any]]: ...
        def drop_answers(self) -> int: ...
        async def drain_answers(self) -> None: ...
        def renew(self, proposal: dict[str, Any], why: str) -> None: ...
        def take_renewal(self, proposal: dict[str, Any]) -> bool: ...
        async def answer_inbox(self, data: dict[str, Any], source: str) -> Any: ...
        async def answer_card(self, data: dict[str, Any], source: str) -> Any: ...
        async def answer_rollback(self, data: dict[str, Any], source: str) -> Any: ...
        def rollback_busy(self) -> bool: ...
        def analysis_between(self) -> bool: ...
        def park_waiting(self) -> None: ...
        def expire_after_restart(self) -> None: ...
        def remember_answered(self) -> None: ...
        def joins_answered(self, pending: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str]]: ...
        def already_held(self) -> bool: ...
        def keep_waiting_id(self) -> None: ...
        def joins_the_page_request(self) -> bool: ...
        def expire_with_incident(self, incident: dict[str, Any]) -> int: ...
        def reraise_joined(self, proposal: dict[str, Any], state: str, reason: str | None = None) -> None: ...
        def take_reraise_rejections(self) -> list[dict[str, Any]]: ...
        def joined_view(self, proposal: dict[str, Any] | None) -> dict[str, Any] | None: ...
        def clear_inbox(self, reason: str) -> int: ...
        def inbox_view(self) -> dict[str, Any]: ...
        # FollowUp
        def schedule_follow_up(self, kind: str, action: str, target: str, values: dict[str, Any],
                               result: dict[str, Any]) -> None: ...
        def drop_follow_ups(self, why: str) -> None: ...
        async def watch_follow_up(self, now: datetime) -> bool | str: ...
        def flagged_elsewhere(self, entry: dict[str, Any], item: dict[str, Any]) -> bool: ...
        async def decide_follow_up(self, entry: dict[str, Any], report: dict[str, Any] | None, alone: str | None = None
                                   ) -> bool: ...
        # DecisionHistory
        def record_decision(self, proposal: dict[str, Any], evidence: Any = None) -> bool: ...
        def history_request(self, proposal: dict[str, Any], state: str, fields: dict[str, Any]) -> None: ...
        def history_automatic(self, proposal: dict[str, Any], result: dict[str, Any]) -> None: ...
        def history_follow_up(self, entry: dict[str, Any], finding: str, flagged: list[str]) -> None: ...
        def history_outcome(self, proposal: dict[str, Any], status: str, result: dict[str, Any]) -> None: ...
        def history_reconciled(self, operation: dict[str, Any], verdict: str) -> None: ...
        def history_undo_approved(self, rollback: dict[str, Any], source: str) -> None: ...
        def history_undo_outcome(self, rollback: dict[str, Any], status: str, reason: Any = None) -> None: ...
        def history_check(self, proposal: dict[str, Any], policy: Any) -> dict[str, Any]: ...
        def precedents_reader(self, session: Any, evidence: Any) -> Any: ...
        @staticmethod
        def past_lines(proposal: dict[str, Any] | None) -> list[str]: ...
        def history_view(self) -> dict[str, Any]: ...
        def history_row(self, item: dict[str, Any], now: datetime) -> dict[str, Any]: ...
        # Everyday (the USE area)
        def expected_view(self, *, fresh: bool = False) -> dict[str, Any]: ...
        def flagged_in_window(self) -> list[tuple[dict[str, Any], str]]: ...
        def count_trend(self, key: str, amount: int = 1) -> None: ...
        def count_model_use(self, calls: int, tokens: int) -> None: ...
        def count_time(self, name: str, seconds: Any) -> None: ...
        def trend_request(self, proposal: dict[str, Any], state: str) -> None: ...
        # Observe (OPT-5)
        def observe_unavailable(self) -> dict[str, str]: ...
        def take_observe(self, proposal: dict[str, Any], chosen_by: str = ...) -> bool: ...
        def observe_window(self, minutes: int) -> int: ...
        def observe_deeper(self) -> None: ...
        def choose_observe(self, request: Request, proposal: dict[str, Any], candidate: dict[str, Any] | None,
                           data: dict[str, Any]) -> Any: ...
        # Dashboard
        def authorized(self, request: Request, *, require_token: bool = True) -> bool: ...
        @staticmethod
        def source_of(request: Request) -> str: ...
        def where(self, request: Request) -> str: ...
        async def read_body(self, request: Request, limit: int = 512) -> Any: ...


# Each stage's base (CODE-1): State for the type checker, which then holds every stage to what it reads of the
# others; at run time a plain class, which the dashboard composes with State.
if TYPE_CHECKING:
    Stage = State
else:
    Stage = object
