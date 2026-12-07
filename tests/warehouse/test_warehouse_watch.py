"""The automatic watch: deterministic scans, settling, budget and resync, with no model calls."""

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from integrations.warehouse import watch as watch_module
from product import watch as watch_core
from product.watch import CallLedger
from warehouse_reads import DockerReads, LAB_PEERS, RUN
from integrations.warehouse.watch import BaselineView, Scanner, Watch, classify, reviewed_baseline

T0 = datetime(2026, 11, 13, 20, 0, tzinfo=timezone.utc)


def event(number, event_type, detail, source="workstation-07", outcome="observed", run=RUN):
    return {"event_id": f"evt-{number:06d}", "run_id": run, "timestamp": T0.isoformat(), "source_asset": source,
            "workstation_id": "workstation-07", "user_id": "warehouse-operator", "command": event_type,
            "event_type": event_type, "detail": detail, "outcome": outcome}


def helper_step(reads):
    """What one lab `attack exfil` adds: a helper process, its upload and the receipt."""
    start = reads.events["latest_sequence"]
    added = [event(start + 1, "process_start", {"process": "warehouse-helper", "approved_status": "unknown",
                                                "modeled": True}),
             event(start + 2, "network_connection", {"process": "warehouse-helper",
                   "destination": "archive.example.test", "connection": "completed"}, source="gateway"),
             event(start + 3, "destination_received", {"request_number": 1}, source="external")]
    reads.events["events"] += added
    reads.events["latest_sequence"] += len(added)
    reads.health["telemetry"]["retained_events"] = reads.events["latest_sequence"]


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


class Server:
    """The stage snapshot and analysis starter the real server supplies."""

    def __init__(self):
        self.analysis_running = False
        self.started = 0
        self.accept = True
        self.generation = 0
        self.investigation = {"status": "idle", "message": "", "risk_level": None, "api_rounds": 0}
        self.response = {"status": "idle", "message": "", "action": None, "target": None,
                         "proposal_id": None, "api_rounds": 0}
        self.executor = {"status": "idle", "message": "", "id": None}
        self.rollback = {"status": "idle", "message": "", "id": None}
        self.agent_controls = {}
        self.mission_failed = False
        self.undo_requests = 0
        self.undo_refusal = None
        self.proposed = []

    def stages(self):
        return deepcopy({"analysis_running": self.analysis_running, "generation": self.generation,
                         "investigation": self.investigation, "response": self.response,
                         "executor": self.executor, "rollback": self.rollback,
                         "agent_controls": self.agent_controls, "mission_failed": self.mission_failed})

    async def start(self):
        if not self.accept:
            return False
        self.started += 1
        self.analysis_running = True
        return True

    def finish(self, action="restrict_network_flow", investigation_rounds=1, response_rounds=1):
        self.analysis_running = False
        self.investigation.update(status="completed", risk_level="needs_review", api_rounds=investigation_rounds)
        self.response.update(status="completed", action=action, target="t", proposal_id="DEC-ABC",
                             api_rounds=response_rounds, awaiting=action != "continue_monitoring",
                             expires_at=(T0 + timedelta(minutes=15)).isoformat())

    async def propose_undo(self, key):
        self.undo_requests += 1
        self.proposed.append(key)
        if self.undo_refusal is None:
            candidate = next(item for item in self.rollback["candidates"] if item["key"] == key)
            self.rollback.update(status="proposed", action=candidate["action"], kind=candidate["kind"])
        return self.undo_refusal

    def candidate(self, key, kind="rollback", origin="agent", action="allow_network_flow",
                  reverses="restrict_network_flow"):
        """One thing the server says could be restored (see server.restore_candidates)."""
        self.rollback.setdefault("candidates", []).append(
            {"key": key, "kind": kind, "origin": origin, "action": action, "reverses": reverses})

    def verified(self, action="restrict_network_flow"):
        """The operator approved the proposal and the Execution agent verified it."""
        self.generation += 1
        self.response.update(status="reviewed", awaiting=False)
        self.executor.update(status="verified", message="Exact control verified.", id=f"exec-{self.generation}")
        self.rollback.update(status="available")
        self.candidate("evt-000008", reverses=action)


def make(kind="normal"):
    reads, server, clock = DockerReads(kind), Server(), Clock()
    watch = Watch(stages=server.stages, start_analysis=server.start, propose_undo=server.propose_undo,
                  reader=reads, clock=clock)
    watch.seen()
    return reads, server, clock, watch


def tick(watch, clock, seconds=5):
    clock.now += timedelta(seconds=seconds)
    watch.seen()
    asyncio.run(watch.tick())


def texts(watch, kind=None):
    return [entry["text"] for entry in watch.log if kind is None or entry["kind"] == kind]


BASELINE = BaselineView(reviewed_baseline())


def rule(item, baseline=BASELINE):
    match = classify(item, baseline)
    return match and match[:2]


def test_rules_flag_review_signals_not_routine_work():
    assert classify(event(1, "order_update", {"order_id": "o", "accepted": True}, source="order-service"),
                    BASELINE) is None
    assert classify(event(2, "network_connection", {"destination": "order-service", "process": "fulfillment-client",
                                                    "connection": "completed"}), BASELINE) is None
    assert classify(event(3, "process_start", {"process": "inventory-reconciler", "approved_status": "approved"}),
                    BASELINE) is None
    rule_id, kind, text = classify(event(4, "process_start", {"process": "warehouse-helper",
                                                              "approved_status": "unknown"}), BASELINE)
    assert (rule_id, kind) == ("R1", "alert") and "approval is unknown" in text and text.startswith("new process warehouse-helper")
    rule_id, kind, text = classify(event(5, "network_connection", {
        "process": "warehouse-helper", "destination": "archive.example.test", "connection": "denied"},
        "gateway", "denied"), BASELINE)
    assert (rule_id, kind) == ("R2", "alert") and "denied at the gateway" in text
    assert rule(event(6, "control_denial", {"reason": "account disabled"}, outcome="denied")) == ("R4", "alert")
    assert rule(event(7, "control_changed", {"action": "block_one_destination",
                                             "target": "archive.example.test"}, "gateway")) == ("R5", "alert")
    assert rule(event(8, "health_condition", {"available": False}, "order-service")) == ("R6", "alert")
    assert rule(event(9, "change_record", {"status": "approved", "change_id": "CHG-1",
                                           "process": "warehouse-helper", "purpose": "p"})) == ("I1", "info")
    long = classify(event(10, "process_start", {"process": "x" * 500, "approved_status": "unknown"}), BASELINE)[2]
    assert len(long) < 200


def test_the_baseline_decides_processes_flows_and_reads():
    # M3b: the reviewed baseline's approved processes, flows and inventory reads (reference 0.6.0).
    reconcile = {"process": "inventory-reconciler", "destination": "archive.example.test", "connection": "completed"}
    assert rule(event(1, "network_connection", reconcile, "gateway")) is None  # an approved flow
    assert rule(event(2, "network_connection", {**reconcile, "connection": "denied"}, "gateway", "denied")) == (
        "R4", "alert")  # a control denied approved work
    for process, destination in (("warehouse-helper", "drop.example.test"), ("archive-sync", "archive.example.test"),
                                 ("inventory-reconciler", "drop.example.test")):
        assert rule(event(3, "network_connection", {"process": process, "destination": destination,
                                                    "connection": "completed"}, "gateway")) == ("R2", "alert")
    assert rule(event(4, "process_start", {"process": "inventory-reconciler", "approved_status": "approved",
                                           "account": "svc-reconciler", "modeled": True})) is None
    _, _, text = classify(event(5, "process_start", {"process": "inventory-reconciler", "approved_status": "approved",
                                                     "account": "svc-archive-sync", "modeled": True}), BASELINE)
    assert "as svc-archive-sync" in text and "doesn't expect" in text
    _, _, text = classify(event(6, "process_start", {"process": "archive-sync", "approved_status": "unknown",
                                                     "account": "svc-archive-sync", "modeled": True}), BASELINE)
    assert "archive-sync" in text and "approval is unknown" in text
    export = {"process": "archive-sync", "account": "svc-archive-sync", "host": "workstation-07", "table": "stock",
              "rows": 1200, "query": "bulk_export"}
    assert rule(event(7, "db_query", export, "inventory")) == ("R3", "alert")
    read = {**export, "process": "inventory-reconciler", "account": "svc-reconciler", "rows": 40, "query": "read"}
    assert rule(event(8, "db_query", read, "inventory")) is None
    assert rule(event(9, "db_query", {**read, "rows": 101}, "inventory")) == ("R3", "alert")
    # Without a baseline nothing is approved: every process, upload and read is worth a review.
    assert rule(event(10, "network_connection", reconcile, "gateway"), None) == ("R2", "alert")
    assert rule(event(11, "process_start", {"process": "inventory-reconciler", "approved_status": "approved"}),
                None) == ("R1", "alert")
    assert set(watch_module.RULES) == {"R1", "R2", "R3", "R4", "R5", "R6", "I1"}


def test_scanner_reads_only_new_events_and_resets_on_a_new_run():
    reads, scanner = DockerReads("normal"), Scanner()
    first = scanner.scan(reads)
    assert first["run_changed"] and [e["event_id"] for e in first["new"]] == ["evt-000001"]
    assert scanner.scan(reads)["new"] == [] and not scanner.scan(reads)["run_changed"]
    helper_step(reads)
    scan = scanner.scan(reads)
    assert [e["event_id"] for e in scan["new"]] == ["evt-000002", "evt-000003", "evt-000004"]
    assert scan["complete"] is True and scan["controls"]["flow"]["restricted"] is False
    # Read-only, fixed routes; /components (business traffic, lab 3.0) is shown, never analyzed.
    assert set(reads.paths) == {"/ready", "/health", "/events?limit=100&after=0", "/controls", "/components", "/metrics"}
    assert scan["components"]["components"]["order-service"] == {"accepted": 0, "failed": 0}
    reads.components["components"]["mystery"] = {}  # malformed business traffic: left out, the scan stands
    assert scanner.scan(reads)["components"] is None
    del reads.components["components"]["mystery"]
    reads.events["truncated"] = True
    assert scanner.scan(reads)["complete"] is False  # the run no longer fits the readable tail
    other = DockerReads("normal")
    for item in (other.events, other.health, other.ready, other.controls):
        item["run_id"] = "b" * 24
    other.ready["peers"] = {peer: "b" * 24 for peer in other.ready["peers"]}
    other.events["events"][0]["run_id"] = "b" * 24
    other.health["workstation"]["run_id"] = "b" * 24
    again = scanner.scan(other)
    assert again["run_changed"] and len(again["new"]) == 1
    other.health["run_id"] = RUN
    with pytest.raises(ValueError):
        scanner.scan(other)


def denied_attempt(reads, *, restricted=True):
    """A later `attack exfil` after Bounded Response's flow restriction: the start and its denied upload."""
    start = reads.events["latest_sequence"]
    added = [event(start + 1, "process_start", {"process": "warehouse-helper", "approved_status": "unknown",
                                                "modeled": True}),
             event(start + 2, "network_connection", {"process": "warehouse-helper",
                   "destination": "archive.example.test", "connection": "denied"}, "gateway", "denied")]
    reads.events["events"] += added
    reads.events["latest_sequence"] += len(added)
    reads.health["telemetry"]["retained_events"] = reads.events["latest_sequence"]
    reads.controls["flow"]["restricted"] = restricted


def agent_restriction(reads, mark=1):
    """Bounded Response's own verified restriction: its control event, as the server reports it."""
    return {"restrict_network_flow": {"run_id": RUN, "control_event_id": f"evt-{mark:06d}"}}


def test_an_attempt_the_agents_own_control_stopped_needs_no_analysis():
    reads, server, clock, watch = make()
    tick(watch, clock)
    server.agent_controls = agent_restriction(reads)
    denied_attempt(reads)
    tick(watch, clock)
    assert len(texts(watch, "alert")) == 2 and watch.status == "settling"
    tick(watch, clock)
    assert server.started == 0 and watch.pending == [] and watch.status == "watching"
    assert "stopped by Bounded Response's own verified restrict_network_flow" in texts(watch, "agent")[-1]
    assert "0 model calls" in texts(watch, "agent")[-1]


@pytest.mark.parametrize("case", ["not_the_agents", "not_in_effect", "outside_change", "other_run",
                                  "completed_upload", "unhealthy"])
def test_anything_the_agents_control_does_not_explain_is_analyzed(case):
    reads, server, clock, watch = make()
    tick(watch, clock)
    server.agent_controls = {} if case == "not_the_agents" else agent_restriction(reads)
    if case == "other_run":
        server.agent_controls["restrict_network_flow"]["run_id"] = "b" * 24
    if case == "outside_change":  # an operator undid and reapplied the restriction from the lab CLI
        sequence = reads.events["latest_sequence"] + 1
        reads.events["events"].append(event(sequence, "control_changed", {
            "action": "allow_network_flow", "target": "workstation-07/warehouse-helper>archive.example.test"},
            "gateway"))
        reads.events["latest_sequence"] = sequence
    denied_attempt(reads, restricted=case != "not_in_effect")
    if case == "completed_upload":
        helper_step(reads)
    if case == "unhealthy":
        reads.health["healthy"] = False
    tick(watch, clock)
    tick(watch, clock)
    if case == "unhealthy":  # held while the mission is down: no control is eligible then
        assert server.started == 0 and watch.status == "unhealthy" and watch.pending
        reads.health["healthy"] = True
        tick(watch, clock)  # healthy again: the held attempts were the restriction's echo after all
        assert server.started == 0 and "stopped by Bounded Response's own" in texts(watch, "agent")[-1]
        return
    assert server.started == 1 and not any("stopped by" in text for text in texts(watch, "agent"))


def test_containment_rules_cover_each_control_that_stops_an_attempt():
    from integrations.warehouse.watch import contained, own_controls

    def flagged(*events):
        return [{"id": e["event_id"], "event": e} for e in events]
    start = event(5, "process_start", {"process": "warehouse-helper", "approved_status": "unknown"})
    helper = event(6, "network_connection", {"process": "warehouse-helper", "destination": "archive.example.test",
                                             "connection": "denied"}, "gateway", "denied")
    reconciler = event(7, "network_connection", {"process": "inventory-reconciler",
                       "destination": "archive.example.test", "connection": "denied"}, "gateway", "denied")
    disabled = event(8, "control_denial", {"reason": "account disabled"}, outcome="denied")
    isolated = event(9, "control_denial", {"reason": "workstation isolated"}, outcome="denied")
    baseline = reviewed_baseline()

    def echo(items, active):
        return contained(items, active, baseline)
    # Each active control maps to the sequence of Bounded Response's own control event (here evt-000004).
    assert echo(flagged(start, helper), {"restrict_network_flow": 4}) == ["restrict_network_flow"]
    assert echo(flagged(start, helper), {"block_one_destination": 4}) == ["block_one_destination"]
    # The approved reconciler's denied upload is a disruption to analyze, even under Bounded Response's block.
    assert echo(flagged(start, helper, reconciler), {"block_one_destination": 4}) is None
    assert echo(flagged(reconciler), {"restrict_network_flow": 4}) is None
    assert echo(flagged(start), {"restrict_network_flow": 4}) is None       # a start alone is analyzed
    assert echo(flagged(disabled), {"disable_account": 4}) == ["disable_account"]
    assert echo(flagged(isolated), {"isolate_workstation": 4}) == ["isolate_workstation"]
    assert echo(flagged(isolated), {"disable_account": 4}) is None
    assert echo(flagged(start, helper) + [{"id": "health-9", "event": None}], {"restrict_network_flow": 4}) is None
    assert echo([], {"restrict_network_flow": 4}) is None
    # An attempt from before Bounded Response applied its control isn't the control's doing.
    assert echo(flagged(start, helper), {"restrict_network_flow": 6}) is None
    assert echo(flagged(start, helper), {"restrict_network_flow": 5}) is None  # the start predates it
    # Without the reviewed baseline no denied upload is known to be unapproved: analyze it.
    assert contained(flagged(start, helper), {"restrict_network_flow": 4}) is None
    assert contained(flagged(disabled), {"disable_account": 4}) == ["disable_account"]
    controls = DockerReads().controls
    controls.update(flow={**controls["flow"], "restricted": True}, account={**controls["account"], "enabled": False})
    scan = {"run_id": RUN, "latest_sequence": 9, "controls": controls,
            "events": [event(number, "order_update", {}) for number in range(1, 10)]}
    agent = {"restrict_network_flow": {"run_id": RUN, "control_event_id": "evt-000003"},
             "disable_account": {"run_id": RUN, "control_event_id": "evt-000004"},
             "activate_backup": {"run_id": RUN, "control_event_id": "evt-000002"}}
    assert own_controls(agent, scan) == {"restrict_network_flow": 3, "disable_account": 4}
    # An operator re-enabled the account (and could have disabled it again) from the lab CLI.
    foreign = event(10, "control_changed", {"action": "enable_account", "target": "svc-warehouse-helper"})
    assert own_controls(agent, {**scan, "latest_sequence": 10, "events": scan["events"] + [foreign]}) == {
        "restrict_network_flow": 3}
    scan["events"] = scan["events"][5:]  # the tail no longer reaches back to Bounded Response's control events
    assert own_controls(agent, scan) == {}


def test_containment_echoes_follow_each_flow_and_the_controls_scope():
    from integrations.warehouse.watch import contained

    def flagged(*events):
        return [{"id": e["event_id"], "event": e} for e in events]

    def echo(items, active):
        return contained(items, active, reviewed_baseline())
    # The stager (lab 3.0.0) under Bounded Response's block: its start, its stock export and its two
    # denied archive uploads are all one stopped attempt.
    start = event(5, "process_start", {"process": "archive-sync", "approved_status": "unknown",
                                       "account": "svc-archive-sync", "modeled": True})
    export = event(6, "db_query", {"process": "archive-sync", "account": "svc-archive-sync", "host": "workstation-07",
                                   "table": "stock", "rows": 480, "query": "bulk_export"}, "inventory")
    uploads = [event(number, "network_connection", {"process": "archive-sync", "destination": "archive.example.test",
                                                    "connection": "denied"}, "gateway", "denied") for number in (7, 8)]
    assert echo(flagged(start, export, *uploads), {"block_one_destination": 4}) == ["block_one_destination"]
    # The flow restriction covers only the helper's archive flow: it can't explain these denials.
    assert echo(flagged(start, export, *uploads), {"restrict_network_flow": 4}) is None
    # An export with no denied upload of its own stays worth an analysis.
    assert echo(flagged(export), {"block_one_destination": 4}) is None
    other = event(9, "process_start", {"process": "update-agent", "approved_status": "unknown",
                                       "account": "svc-update", "modeled": True})
    assert echo(flagged(start, export, *uploads, other), {"block_one_destination": 4}) is None
    # The drop upload (lab 3.0.0) under Bounded Response's account disable never starts: a refusal.
    drop_refused = event(10, "control_denial", {"reason": "account disabled"}, outcome="denied")
    assert echo(flagged(drop_refused), {"disable_account": 4}) == ["disable_account"]
    # A completed drop upload under Bounded Response's block is open activity, not an echo.
    drop = event(11, "network_connection", {"process": "warehouse-helper", "destination": "drop.example.test",
                                            "connection": "completed"}, "gateway")
    assert echo(flagged(drop), {"block_one_destination": 4}) is None


def test_flagged_activity_is_analyzed_once_after_it_settles():
    reads, server, clock, watch = make()
    tick(watch, clock)
    assert watch.status == "watching" and server.started == 0
    helper_step(reads)
    tick(watch, clock)
    assert watch.status == "settling" and server.started == 0  # new events this tick: wait one quiet scan
    assert len(texts(watch, "alert")) == 2 and watch.last_scan["alerts"] == 2
    tick(watch, clock)
    assert server.started == 1 and watch.status == "analyzing" and watch.pending == []
    tick(watch, clock)
    assert server.started == 1  # still running: nothing new starts
    server.finish()
    tick(watch, clock)
    assert "proposes to restrict the helper's archive flow" in texts(watch, "alert")[-1]
    assert "awaiting your approval" in texts(watch, "alert")[-1]
    assert watch.ledger.used(clock.now) == 2 and server.started == 1
    tick(watch, clock)
    assert server.started == 1 and watch.status == "watching"


def test_monitoring_outcome_and_failures_are_logged():
    reads, server, clock, watch = make()
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    server.finish(action="continue_monitoring")
    tick(watch, clock)
    assert "keep monitoring, no action needed" in texts(watch, "agent")[-1]
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    server.analysis_running = False
    server.investigation.update(status="api_round_limit_reached", message="The Investigation reached its model-round limit.",
                          api_rounds=2)
    tick(watch, clock)
    assert "the Investigation agent stopped (api_round_limit_reached)" in texts(watch, "agent")[-1]


def test_calls_below_the_hourly_cap_hold_nothing_back():
    reads, server, clock, watch = make()
    watch.ledger.record(clock.now, 40)  # far more than the old cap of 10, below FIX-7's 60
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    assert server.started == 1 and watch.status == "analyzing" and texts(watch, "warn") == []
    assert watch.view()["model_calls"] == {"used": 40, "cap": 60, "window_minutes": 60}


def test_the_ledger_keeps_the_last_hour():
    ledger = CallLedger()
    ledger.record(T0, 4)
    ledger.record(T0 + timedelta(minutes=30), 4)
    assert ledger.used(T0 + timedelta(minutes=31)) == 8
    assert ledger.used(T0 + timedelta(hours=1)) == 4
    ledger.record(T0, 0)
    assert len(ledger.entries) == 1


def test_the_executors_own_probe_events_are_skipped():
    reads, server, clock, watch = make()
    tick(watch, clock)
    server.generation += 1  # an approved execution ran between two scans ...
    helper_step(reads)      # ... and its helper probe produced these events
    server.executor.update(status="verified", message="Exact block verified.", id="exec-1")
    tick(watch, clock)
    assert texts(watch, "alert") == [] and server.started == 0
    assert "executor: verified" in texts(watch, "agent")[-1]
    assert "probe events were not scanned" in texts(watch, "info")[-1]
    server.executor["status"] = "running"
    tick(watch, clock)
    assert watch.status == "waiting"
    server.executor["status"] = "verified"
    helper_step(reads)
    tick(watch, clock)
    assert texts(watch, "alert") == []  # skipped again after the running state
    helper_step(reads)
    tick(watch, clock)
    assert len(texts(watch, "alert")) == 2  # later activity is the operator's again


@pytest.mark.parametrize("reported", [True, False])
def test_an_unhealthy_mission_the_executor_reported_is_not_analyzed(reported):
    reads, server, clock, watch = make()
    tick(watch, clock)
    server.generation += 1  # an approved execution ran; the lab's armed fault failed the mission
    server.executor.update(status="rolled_back", id="exec-1",
                           message="Path restored, mission not restored. Trusted operator recovery required.")
    server.mission_failed = reported  # what the outcome that just finished said
    reads.health["healthy"] = False
    tick(watch, clock)
    tick(watch, clock)
    assert server.started == 0  # nothing is analyzed while the mission is down
    assert watch.status == "unhealthy" and watch.view()["activity"]["kind"] == "down"
    assert any("as the Execution agent reported" in text for text in texts(watch, "agent")) is reported
    assert ("lab /health reports the mission unhealthy" in texts(watch, "alert")) is not reported


def test_closed_off_unreachable_and_manual_analysis():
    reads, server, clock, watch = make()
    clock.now += timedelta(seconds=30)  # the dashboard stopped polling: the scan goes on (N8)
    asyncio.run(watch.tick())
    assert watch.status == "watching" and reads.paths
    reads.paths.clear()
    scanned = len(texts(watch, "scan"))
    watch.set_enabled(False)
    tick(watch, clock)
    assert watch.status == "off" and reads.paths == [] and "watch switched off" in texts(watch)
    assert len(texts(watch, "scan")) == scanned  # nothing scanned while off
    watch.set_enabled(True)

    def down(path):
        raise OSError("private diagnostic")
    watch.reader = down
    tick(watch, clock)
    tick(watch, clock)
    assert texts(watch, "scan")[scanned:] == ["Lab read failed. Retrying on the next scan.",
                                              "lab read failed (unreachable)"]
    assert watch.status == "unreachable" and sum("isn't answering" in t for t in texts(watch, "warn")) == 1
    assert "docker compose up -d --wait" in watch.message
    assert "private diagnostic" not in str(watch.view())
    watch.reader = reads
    tick(watch, clock)
    assert watch.status == "watching" and "lab ready again" in texts(watch, "info")
    helper_step(reads)
    tick(watch, clock)
    server.analysis_running = True  # the operator clicked Analyze
    tick(watch, clock)
    assert watch.pending == [] and server.started == 0 and "manual analysis" in texts(watch, "agent")[-1]
    server.analysis_running = False
    tick(watch, clock)
    assert server.started == 0


def test_a_busy_server_defers_the_analysis():
    reads, server, clock, watch = make()
    server.accept = False
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    assert server.started == 0 and watch.status == "settling" and watch.pending
    server.accept = True
    tick(watch, clock)
    assert server.started == 1


def test_an_unhealthy_mission_is_an_alert_once():
    reads, server, clock, watch = make()
    tick(watch, clock)
    reads.health["healthy"] = False
    tick(watch, clock)
    tick(watch, clock)
    assert texts(watch, "alert") == ["lab /health reports the mission unhealthy"]
    assert server.started == 0 and watch.pending == []  # the failure itself is never sent for analysis
    reads.health["healthy"] = True
    tick(watch, clock)
    assert "healthy again" in texts(watch, "info")[-1] and server.started == 0


def test_the_log_is_bounded_and_the_loop_survives_a_failed_tick(monkeypatch):
    _, _, clock, watch = make()
    for number in range(watch_core.LOG_LIMIT + 50):
        watch.note("info", f"line {number}")
    assert len(watch.log) == watch_core.LOG_LIMIT
    calls = []

    async def failing():
        calls.append(1)
        raise RuntimeError("private diagnostic")
    monkeypatch.setattr(watch, "tick", failing)

    async def run():
        task = asyncio.create_task(watch_core.run_forever(watch, interval=0.01))
        await asyncio.sleep(0.05)
        task.cancel()
    asyncio.run(run())
    assert len(calls) >= 2 and "scan failed; retrying" in texts(watch, "warn")
    assert "private diagnostic" not in str(watch.view())


def test_a_refused_analysis_is_logged_once_and_the_flags_stay():
    reads, server, clock, watch = make()

    async def refuse():
        return "Investigation configuration unavailable (FileNotFoundError)."
    watch.start_analysis = refuse
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    tick(watch, clock)
    assert watch.status == "blocked" and watch.pending
    assert sum("refused" in text for text in texts(watch, "warn")) == 1


def test_a_refused_analysis_is_retried_after_a_pause_not_on_every_scan():
    reads, server, clock, watch = make()
    attempts = []

    async def refuse_then_start():
        attempts.append(clock.now)
        if len(attempts) == 1:
            return "the warehouse evidence could not be captured; the flagged activity is kept"
        return await server.start()
    watch.start_analysis = refuse_then_start
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)  # flagged: settling
    tick(watch, clock)  # settled: refused, and the flags stay
    assert len(attempts) == 1 and watch.status == "blocked" and watch.pending
    for _ in range(5):  # the next 25 seconds: no new attempt
        tick(watch, clock)
    assert len(attempts) == 1 and watch.status == "blocked" and "30 seconds" in watch.message
    tick(watch, clock)  # 30 seconds after the refusal
    assert len(attempts) == 2 and watch.status == "analyzing" and watch.pending == []
    assert watch.retry_at is None and watch.refusal is None


def test_a_lab_without_an_active_run_says_how_to_start_one():
    # A fresh boot, or any container restart: the lab answers, with run_id null everywhere.
    reads, server, clock, watch = make()
    reads.ready.update(run_id=None, peers=dict.fromkeys(LAB_PEERS))
    reads.events.update(run_id=None, events=[], latest_sequence=0)
    tick(watch, clock)
    assert watch.status == "no_run" and "demo.py attack" in watch.message  # stable: reported at once
    assert sum("no active run" in t for t in texts(watch, "warn")) == 1
    tick(watch, clock)
    assert sum("no active run" in t for t in texts(watch, "warn")) == 1
    fresh = DockerReads("suspicious")
    watch.reader = fresh
    tick(watch, clock)
    assert watch.status == "settling" and "lab ready again" in texts(watch, "info")


def test_a_peer_on_another_run_is_no_run():
    reads, server, clock, watch = make()
    reads.ready["peers"]["gateway"] = None  # the gateway restarted
    tick(watch, clock)
    assert watch.status == "no_run"


@pytest.mark.parametrize("version", ["2.2.0", "2.1.0", "1.0.1", "4.0.0", None, "two"])
def test_an_older_or_unknown_lab_version_is_named(version):
    reads, server, clock, watch = make()
    reads.ready["contract_version"] = version
    tick(watch, clock)
    assert watch.status == "incompatible" and "3.0 or a later 3.x" in watch.message
    assert server.started == 0


def test_a_single_failed_read_is_retried_before_it_is_reported():
    reads, server, clock, watch = make()
    tick(watch, clock)
    real, calls = watch.reader, []

    def flaky(path):
        calls.append(path)
        if len(calls) == 1:
            raise OSError("connection reset")
        return real(path)
    watch.reader = flaky
    tick(watch, clock)
    assert watch.status == "retrying" and texts(watch, "warn") == []
    tick(watch, clock)
    assert watch.status == "watching" and texts(watch, "warn") == []


def test_read_failures_are_classified_by_their_cause():
    from urllib.error import HTTPError, URLError
    from integrations.warehouse.watch import LabProblem, read_problem

    def wrapped(cause):
        try:
            raise ValueError("Warehouse read unavailable or malformed on http://127.0.0.1:8765.") from cause
        except ValueError as error:
            return error
    assert read_problem(wrapped(URLError(ConnectionRefusedError()))).kind == "unreachable"
    assert read_problem(wrapped(TimeoutError())).kind == "unreachable"
    assert read_problem(wrapped(HTTPError("u", 409, "stale", {}, None))).kind == "between_runs"
    assert read_problem(wrapped(HTTPError("u", 500, "err", {}, None))).kind == "invalid"
    assert read_problem(wrapped(ValueError("bad json"))).kind == "invalid"
    settings = read_problem(ValueError("Warehouse settings invalid: [warehouse] has unknown keys."))
    assert settings.kind == "settings" and "integrations.toml" in str(settings)
    problem = LabProblem("no_run")
    assert read_problem(problem) is problem


def test_capture_names_a_lab_without_a_run():
    from integrations.warehouse.adapter import validate_events
    with pytest.raises(ValueError, match="no active run"):
        validate_events({"run_id": None, "events": [], "latest_sequence": 0, "dropped_events": 0,
                         "truncated": False, "retention_limit": 256})


def test_every_scan_is_logged_once():
    reads, _, clock, watch = make()
    for _ in range(3):
        tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    assert [entry["kind"] for entry in list(watch.log)[-3:]] == ["scan", "alert", "alert"]
    reads.health["healthy"] = False
    tick(watch, clock)
    scans = [entry for entry in watch.view()["log"] if entry["kind"] == "scan"]
    assert [entry["text"] for entry in scans] == [
        "lab healthy · 1 orders · controls: none · 1 new event",
        "lab healthy · 1 orders · controls: none · 0 new events",
        "lab healthy · 1 orders · controls: none · 0 new events",
        "lab healthy · 1 orders · controls: none · 3 new events, 2 flagged",
    ]
    assert [entry["time"] for entry in scans] == [
        (T0 + timedelta(seconds=seconds)).isoformat() for seconds in (5, 10, 15, 20)
    ]
    # The fifth tick ran its health check while flagged activity was settling, and says so.
    assert texts(watch, "busy") == ["2 flagged event(s): the analysis starts when the activity settles · lab UNHEALTHY"]
    assert watch.log[-2]["time"] == (T0 + timedelta(seconds=25)).isoformat()


@pytest.mark.parametrize("stage, activity", [("executor", "the Execution agent"), ("rollback", "rollback")])
def test_skipped_scan_names_the_active_stage(stage, activity):
    reads, server, clock, watch = make()
    getattr(server, stage)["status"] = "running"
    tick(watch, clock)
    assert texts(watch, "scan") == [] and len(texts(watch, "busy")) == 1
    assert texts(watch, "busy")[0].endswith("; scans wait")
    assert ("undo" in texts(watch, "busy")[0]) is (stage == "rollback")
    assert reads.paths == [] and watch.status == "waiting"
    assert watch.view()["activity"]["kind"] == "busy"


def test_unexpected_read_failure_is_logged_without_exception_details():
    reads, _, clock, watch = make()

    def down(path):
        raise RuntimeError("private diagnostic")

    watch.reader = down
    tick(watch, clock)
    assert texts(watch, "scan") == ["Lab read failed. Retrying on the next scan."]
    assert watch.status == "retrying" and watch.last_scan is None
    assert "private diagnostic" not in str(watch.view())

    watch.reader = reads
    tick(watch, clock)
    assert len(texts(watch, "scan")) == 2 and watch.status == "watching"


def test_loop_counts_scan_time_towards_the_interval(monkeypatch):
    _, _, _, watch = make()
    elapsed = 0
    starts, delays = [], []

    async def scan():
        nonlocal elapsed
        starts.append(elapsed)
        elapsed += 1 if len(starts) == 1 else 7

    async def sleep(delay):
        nonlocal elapsed
        delays.append(delay)
        elapsed += delay
        if len(delays) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(watch, "tick", scan)
    monkeypatch.setattr(watch_core, "monotonic", lambda: elapsed)
    monkeypatch.setattr(asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(watch_core.run_forever(watch))
    assert starts == [0, 2] and delays == [1, 0]  # the 2-second interval (Q10c)


def test_every_tick_names_what_the_agent_is_doing():
    reads, server, clock, watch = make()
    assert watch.view()["activity"] == {"kind": "scan", "text": "Starting the first health check"}
    tick(watch, clock)
    assert watch.view()["activity"] == {"kind": "scan",
                                        "text": "Watching: a health check every 2 seconds, all quiet"}
    helper_step(reads)
    tick(watch, clock)  # flagged
    tick(watch, clock)  # settled: the analysis starts
    assert texts(watch, "busy") == ["2 flagged event(s): the analysis starts when the activity settles · lab healthy"]
    assert watch.view()["activity"] == {"kind": "busy", "text": "the Investigation agent is reading the evidence"}
    server.investigation["status"], server.response["status"] = "completed", "running"
    tick(watch, clock)
    assert texts(watch, "busy")[-1] == "the Response agent is choosing an option · lab healthy"
    server.finish()
    tick(watch, clock)
    tick(watch, clock)
    proposal = "Your turn: approve or reject the proposal to restrict the helper's archive flow"
    assert texts(watch, "wait") == [f"{proposal} · lab healthy"] * 2
    assert watch.view()["activity"] == {"kind": "wait", "text": proposal,
                                        "expires_at": (T0 + timedelta(minutes=15)).isoformat()}
    # One line per tick says what Bounded Response was doing, so the log moves at least every five seconds.
    beats = [entry["time"] for entry in watch.log if entry["kind"] in {"scan", "busy", "wait"}]
    assert beats == [(T0 + timedelta(seconds=5 * n)).isoformat() for n in range(1, 7)]
    reads.controls["flow"]["restricted"] = True
    server.response["awaiting"] = False
    tick(watch, clock)
    assert texts(watch, "scan")[-1].endswith("controls: restrict the helper's archive flow · 0 new events")
    # The lab shows the restriction, but this instance never applied it: an outside control.
    assert watch.last_scan["applied"] == watch.last_scan["outside"] == ["restrict_network_flow"]
    server.agent_controls = agent_restriction(reads)
    tick(watch, clock)
    assert watch.last_scan["applied"] == ["restrict_network_flow"] and watch.last_scan["outside"] == []


def test_the_activity_names_a_lab_that_cannot_be_read_and_a_watch_that_is_off():
    reads, server, clock, watch = make()

    def down(path):
        raise OSError("private diagnostic")
    watch.reader = down
    tick(watch, clock)
    tick(watch, clock)
    activity = watch.view()["activity"]
    assert activity["kind"] == "down" and "isn't answering" in activity["text"]
    watch.reader = reads
    tick(watch, clock)
    assert watch.view()["activity"]["kind"] == "scan" and texts(watch, "scan")[-1].startswith("lab healthy")
    watch.set_enabled(False)
    assert watch.view()["activity"] == {"kind": "off", "text": "The watch is off"}


def verified_restriction(reads, server, clock, watch):
    """An attack, its proposal, the operator's approval and the verified control."""
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    server.finish()
    tick(watch, clock)
    server.verified()
    reads.controls["flow"]["restricted"] = True
    tick(watch, clock)  # past the Execution agent's own probes: the quiet period starts here


def test_the_undo_is_proposed_once_after_a_quiet_period():
    reads, server, clock, watch = make()
    verified_restriction(reads, server, clock, watch)
    for _ in range(5):
        tick(watch, clock)
    assert server.undo_requests == 0  # 25 quiet seconds: not yet
    tick(watch, clock)
    assert server.undo_requests == 1
    assert texts(watch, "agent")[-1] == ("nothing flagged for 30 seconds since \"restrict the helper's archive flow\" "
                                         "was verified: Bounded Response proposes its undo, for your approval")
    undo = "Your turn: approve or reject the proposal to lift the flow restriction"
    assert watch.view()["activity"]["text"] == undo
    tick(watch, clock)
    assert texts(watch, "wait")[-1] == f"{undo} · lab healthy"
    server.rollback["status"] = "rejected"  # the operator keeps the control: Bounded Response doesn't ask again
    for _ in range(12):
        tick(watch, clock)
    assert server.undo_requests == 1 and server.started == 1


def test_flagged_activity_restarts_the_quiet_period_and_a_pending_proposal_holds_the_undo():
    reads, server, clock, watch = make()
    verified_restriction(reads, server, clock, watch)
    for _ in range(4):
        tick(watch, clock)
    server.agent_controls = agent_restriction(reads, mark=reads.events["latest_sequence"])
    denied_attempt(reads)  # the helper tries again and Bounded Response's restriction stops it
    tick(watch, clock)
    tick(watch, clock)
    assert "stopped by Bounded Response's own verified restrict_network_flow" in texts(watch, "agent")[-1]
    for _ in range(4):
        tick(watch, clock)
    assert server.undo_requests == 0  # 25 seconds since the attempt
    server.response["awaiting"] = True  # another proposal waits: one decision at a time
    tick(watch, clock)
    assert server.undo_requests == 0
    server.response["awaiting"] = False
    tick(watch, clock)
    assert server.undo_requests == 1


def test_an_undo_that_cannot_be_proposed_is_said_once():
    reads, server, clock, watch = make()
    server.undo_refusal = "Rollback unavailable: denied_foreign_control."
    verified_restriction(reads, server, clock, watch)
    for _ in range(10):
        tick(watch, clock)
    assert server.undo_requests == 1
    assert texts(watch, "warn") == ["the undo of \"restrict the helper's archive flow\" can't be proposed: "
                                    "Rollback unavailable: denied_foreign_control."]


def test_the_quiet_period_waits_for_a_follow_up_and_a_side_effect_has_its_undo_proposed_by_the_watch():
    """FIX-17: one owner for an undo's proposal. Found in the demo's rehearsals: the follow-up proposed a side effect's
    undo itself, was refused as busy while its own analysis ran, and the quiet period proposed it two seconds later."""
    reads, server, clock, watch = make()
    verified_restriction(reads, server, clock, watch)
    server.analysis_running = True  # the control's follow-up runs
    for _ in range(8):
        tick(watch, clock)
    assert server.undo_requests == 0  # 40 quiet seconds, and still nothing offered
    server.analysis_running = False
    server.rollback["candidates"][0]["due"] = True  # the follow-up found a side effect
    tick(watch, clock, seconds=2)
    assert server.proposed == ["evt-000008"]
    assert texts(watch, "agent")[-1] == ("the follow-up found a side effect of \"restrict the helper's archive flow\": "
                                         "Bounded Response proposes its undo, for your approval")
    assert texts(watch, "warn") == []  # neither said the other's proposal was a refusal


def test_a_side_effects_undo_goes_without_the_quiet_period_even_once_offered():
    reads, server, clock, watch = make()
    verified_restriction(reads, server, clock, watch)
    server.rollback["candidates"][0]["due"] = True
    tick(watch, clock)  # 5 quiet seconds: a side effect's undo doesn't wait for 30
    assert server.undo_requests == 1
    server.rollback["status"] = "rejected"  # the operator kept it; a later side effect calls for it again
    tick(watch, clock)
    assert server.undo_requests == 2  # the server clears `due` once proposed; this fake keeps it


def test_without_an_undo_hook_nothing_is_proposed():
    reads, server, clock, watch = make()
    watch.propose_undo = None
    verified_restriction(reads, server, clock, watch)
    for _ in range(10):
        tick(watch, clock)
    assert server.undo_requests == 0


def failing(server, stage, status, **fields):
    """The analysis in flight ends: its Investigation or its Response stopped like this."""
    server.analysis_running = False
    server.investigation.update(status="completed", api_rounds=1)
    getattr(server, stage).update(**{"message": "The model did not answer.", "retryable": True, "api_rounds": 1,
                                     **fields, "status": status})


@pytest.mark.parametrize("stage", ["investigation", "response"])
def test_a_model_that_cant_be_reached_keeps_the_flags_and_is_tried_again_after_a_growing_pause(stage):
    """Z1b (D46): 30 seconds, then 1, 2, 4, 8 and 15 minutes, until the flags leave the evidence window."""
    reads, server, clock, watch = make()
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    flagged = [item["id"] for item in watch.analyzed]
    assert server.started == 1 and flagged and watch.pending == []
    pauses, began = [], clock.now
    while clock.now - began < timedelta(minutes=70):
        failing(server, stage, "model_unavailable")
        tick(watch, clock)
        failed_at, started = clock.now, server.started
        if watch.gave_up:
            break
        assert [item["id"] for item in watch.pending] == flagged  # the flags themselves, not a stand-in
        view = watch.retry_view()
        assert view["why"] == "the model can't be reached" and view["kept"] == len(flagged)
        assert watch.status == "blocked" and watch.message.endswith(f"(try {view['tries'] + 1}).")
        assert watch.activity(server.stages())["text"].startswith("The model can't be reached")
        while server.started == started and not watch.gave_up:
            tick(watch, clock)
        if watch.gave_up:
            break
        pauses.append(round((clock.now - failed_at).total_seconds()))
    assert pauses == [30, 60, 120, 240, 480, 900, 900]
    assert watch.gave_up["why"] == "they left the evidence window while the model couldn't be reached"
    assert watch.pending == [] and watch.retry_view() is None and watch.status == "watching"
    assert sum("doesn't try them again by itself" in text for text in texts(watch, "warn")) == 1
    started = server.started
    server.analysis_running = False
    helper_step(reads)  # new activity is analyzed at once, and the pauses start over
    for _ in range(3):
        tick(watch, clock)
    assert server.started == started + 1 and watch.gave_up is None and watch.tries == 0


def test_new_flags_join_the_kept_ones_and_a_model_that_answers_again_resets_the_pause():
    reads, server, clock, watch = make()
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    failing(server, "investigation", "model_unavailable")
    tick(watch, clock)
    kept = len(watch.pending)
    helper_step(reads)
    tick(watch, clock)
    assert len(watch.pending) == 2 * kept and server.started == 1 and watch.tries == 1
    while server.started == 1:
        tick(watch, clock)
    server.finish(action="continue_monitoring")
    tick(watch, clock)
    assert watch.tries == 0 and watch.retry_view() is None and watch.pending == []


def test_kept_flags_survive_a_restart():
    reads, server, clock, watch = make()
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    failing(server, "investigation", "model_unavailable")
    tick(watch, clock)
    again = Watch(stages=server.stages, start_analysis=server.start, propose_undo=server.propose_undo,
                  reader=reads, clock=clock, store=SimpleNamespace(
                      load_cursor=lambda: {"run_id": RUN, "sequence": reads.events["latest_sequence"],
                                           "pending": [*watch.pending, {"id": "old", "event": None}]},
                      load_offered=lambda run: set(), calls_since=lambda at: [], load_profile=lambda key: None))
    assert [item["id"] for item in again.pending] == [*(item["id"] for item in watch.pending), "old"]
    assert all(item["at"] for item in again.pending)


@pytest.mark.parametrize("status", ["model_output_invalid", "model_refused", "budget_exhausted"])
def test_a_model_that_answers_badly_is_tried_once_more_and_then_a_line_says_so(status):
    reads, server, clock, watch = make()
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    assert server.started == 1

    failing(server, "investigation", status, message="The model's report was rejected.", retryable=False)
    tick(watch, clock)
    assert texts(watch, "warn")[-1] == "the analysis did not finish; Bounded Response tries it once more in 30 seconds"
    assert watch.status == "blocked" and server.started == 1
    for _ in range(5):
        tick(watch, clock)
    assert server.started == 1  # still within the pause
    tick(watch, clock)
    assert server.started == 2 and texts(watch, "agent")[-1].startswith("automatic analysis started again")
    failing(server, "investigation", status, message="The model's report was rejected.", retryable=False)
    for _ in range(10):
        tick(watch, clock)
    assert server.started == 2 and watch.pending == []  # a retry is never retried
    assert sum("tries it once more" in text for text in texts(watch, "warn")) == 1
    assert watch.gave_up["why"] == "The model's report was rejected" and watch.gave_up["count"] > 0
    assert sum("got no analysis" in text for text in texts(watch, "warn")) == 1


def test_a_stage_that_gave_a_final_answer_is_not_retried():
    reads, server, clock, watch = make()
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    failing(server, "response", "model_output_invalid", retryable=False,
            message="Response proposal rejected. Trusted code found no eligible option to propose instead.")
    for _ in range(10):
        tick(watch, clock)
    assert server.started == 1 and watch.pending == []
    assert [text for text in texts(watch, "warn") if "got no proposal" in text and "no eligible option" in text]


@pytest.mark.parametrize("status", ["denied", "recommended"])
def test_a_proposal_the_gate_answered_is_an_answer(status):
    reads, server, clock, watch = make()
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    failing(server, "response", status, retryable=False, message="The policy gate answered it.")
    for _ in range(10):
        tick(watch, clock)
    assert server.started == 1 and watch.gave_up is None and texts(watch, "warn") == []


@pytest.mark.parametrize("reason, analyzed", [("evidence_changed", True), ("expired", False)])
def test_a_proposal_that_lapsed_is_analyzed_again_only_if_the_lab_changed(reason, analyzed):
    reads, server, clock, watch = make()
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    server.finish()
    tick(watch, clock)
    server.response.update(status="stale_evidence", action=None, proposal_id=None, awaiting=False,
                           stale_reason=reason)
    for _ in range(3):
        tick(watch, clock)
    assert server.started == (2 if analyzed else 1)
    if analyzed:
        assert "DEC-ABC" in texts(watch, "warn")[-1] and "analyzes the run again" in texts(watch, "warn")[-1]
    else:
        assert texts(watch, "info")[-1] == "DEC-ABC expired without a decision; monitoring continues"
    assert sum("DEC-ABC" in text for text in texts(watch, "warn") + texts(watch, "info")) == 1


def test_an_unhealthy_lab_is_named_as_the_operators_to_recover():
    reads, server, clock, watch = make()
    tick(watch, clock)
    server.generation += 1  # Bounded Response's control failed the mission; the Execution agent undid it and said so
    server.executor.update(status="rolled_back", id="exec-1", message="Path restored, mission not restored.")
    server.mission_failed = True
    reads.health["healthy"] = False
    tick(watch, clock)
    tick(watch, clock)
    activity = watch.view()["activity"]
    assert activity["kind"] == "down" and "demo.py fault clear" in activity["text"]
    assert texts(watch, "down")[-1] == "lab UNHEALTHY · 1 orders · controls: none · 0 new events"
    assert server.started == 0  # nothing an analysis could restore
    reads.health["healthy"] = True
    tick(watch, clock)
    tick(watch, clock)
    assert watch.view()["activity"]["kind"] == "scan" and texts(watch, "scan")[-1].startswith("lab healthy")


def test_a_backup_the_agent_activated_is_not_called_an_outside_control():
    reads, server, clock, watch = make()
    tick(watch, clock)
    reads.controls["order_intake"]["active"] = "backup-station-01"
    tick(watch, clock)
    assert watch.last_scan["applied"] == watch.last_scan["outside"] == ["activate_backup"]
    server.agent_controls = {"activate_backup": {"run_id": RUN, "control_event_id": "evt-000001"}}
    tick(watch, clock)
    assert watch.last_scan["applied"] == ["activate_backup"] and watch.last_scan["outside"] == []


def failed_service(reads, server):
    """The order service fails: /health and the event that says so, and the server's repair option."""
    sequence = reads.events["latest_sequence"] + 1
    reads.events["events"].append(event(sequence, "health_condition", {"available": False}, "order-service"))
    reads.events["latest_sequence"] = sequence
    reads.health["telemetry"]["retained_events"] = sequence
    reads.health["healthy"] = False
    reads.health["order_service"]["available"] = False
    server.candidate(f"evt-{sequence:06d}", kind="repair", action="restart_order_service", reverses=None)
    return f"evt-{sequence:06d}"


def test_a_failed_order_service_gets_a_repair_proposal_at_once_and_flags_wait():
    reads, server, clock, watch = make()
    tick(watch, clock)
    helper_step(reads)
    key = failed_service(reads, server)
    tick(watch, clock)
    assert watch.last_scan["service_down_event"] == key
    assert server.proposed == [key] and server.started == 0  # no quiet period, and no analysis
    assert texts(watch, "agent")[-1] == "the order service has failed: Bounded Response proposes restarting it, for your approval"
    assert watch.view()["activity"] == {"kind": "wait", "text": "Your turn: approve or reject the proposal to "
                                        "restart the order service", "expires_at": None}
    for _ in range(3):
        tick(watch, clock)
    assert server.proposed == [key] and server.started == 0 and len(watch.pending) == 2
    # The repair ran: the lab is healthy again, and the held flags are analyzed now.
    server.generation += 1
    server.rollback.update(status="restored", candidates=[])
    reads.health["healthy"] = True
    reads.health["order_service"]["available"] = True
    tick(watch, clock)
    tick(watch, clock)
    assert watch.last_scan["service_down_event"] is None and server.started == 1


def test_a_rejected_repair_is_not_proposed_again_and_the_lab_is_named_down():
    reads, server, clock, watch = make()
    tick(watch, clock)
    failed_service(reads, server)
    tick(watch, clock)
    server.rollback["status"] = "rejected"
    for _ in range(4):
        tick(watch, clock)
    assert server.undo_requests == 1
    activity = watch.view()["activity"]
    assert activity["kind"] == "down" and "nothing more it may propose" in activity["text"]


def test_an_outside_control_is_found_and_its_undo_offered_after_the_quiet_period():
    reads, server, clock, watch = make()
    tick(watch, clock)
    sequence = reads.events["latest_sequence"] + 1
    reads.events["events"].append(event(sequence, "control_changed", {
        "action": "block_one_destination", "target": "archive.example.test"}, "gateway"))
    reads.events["latest_sequence"] = sequence
    reads.health["telemetry"]["retained_events"] = sequence
    reads.controls["destination"]["blocked"] = True
    tick(watch, clock)
    key = f"evt-{sequence:06d}"
    assert watch.last_scan["outside"] == ["block_one_destination"]
    assert watch.last_scan["outside_events"] == {"block_one_destination": key}
    server.candidate(key, origin="outside", action="unblock_one_destination", reverses="block_one_destination")
    watch.pending.clear()  # the outside change was flagged; here its analysis isn't the point
    for _ in range(5):
        tick(watch, clock)
    assert server.proposed == []  # 25 quiet seconds
    tick(watch, clock)
    assert server.proposed == [key]
    assert texts(watch, "agent")[-1] == ("\"block archive.example.test\" was applied outside Bounded Response, and nothing has "
                                         "been flagged for 30 seconds: Bounded Response proposes lifting it, for your approval")
    # Undone from the lab CLI later: no event applies it any more.
    sequence += 1
    reads.events["events"].append(event(sequence, "control_changed", {
        "action": "unblock_one_destination", "target": "archive.example.test"}, "gateway"))
    reads.events["latest_sequence"] = sequence
    reads.controls["destination"]["blocked"] = False
    tick(watch, clock)
    assert watch.last_scan["outside_events"] == {}


def test_a_control_that_broke_the_mission_gets_its_undo_at_once():
    reads, server, clock, watch = make()
    tick(watch, clock)
    reads.health["healthy"] = False  # e.g. the workstation isolated with order intake still on it
    server.candidate("evt-000009", origin="outside", action="reconnect_workstation", reverses="isolate_workstation")
    tick(watch, clock)
    assert server.proposed == ["evt-000009"]
    assert texts(watch, "agent")[-1] == ("orders stopped while \"isolate workstation-07\" is in effect: Bounded Response "
                                         "proposes its undo, for your approval")


def test_restore_keys_are_forgotten_on_a_new_run():
    reads, server, clock, watch = make()
    tick(watch, clock)
    failed_service(reads, server)
    tick(watch, clock)
    assert watch.offered == {"evt-000002"}
    other = DockerReads("normal")
    for item in (other.events, other.health, other.ready, other.controls):
        item["run_id"] = "b" * 24
    other.ready["peers"] = {peer: "b" * 24 for peer in other.ready["peers"]}
    other.events["events"][0]["run_id"] = "b" * 24
    other.health["workstation"]["run_id"] = "b" * 24
    watch.reader = other
    server.rollback.update(status="idle", candidates=[])
    tick(watch, clock)
    assert watch.offered == set()



def test_a_spent_hours_model_budget_holds_analyses_and_says_so():
    """FIX-7 (D64): found live, nothing bounded an instance's model calls. Once the last hour's calls reach
    `[watch] model_calls_per_hour` (60), the flags are kept and nothing is analyzed or followed up until it frees."""
    reads, server, clock, watch = make()
    watch.ledger.record(clock.now, 60)
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    assert server.started == 0 and watch.status == "budget" and watch.pending
    assert any("this hour's model budget is spent (60 of 60 calls)" in line for line in texts(watch, "warn"))
    clock.now += timedelta(hours=1, seconds=1)  # the hour rolls over
    tick(watch, clock)
    tick(watch, clock)
    assert server.started == 1


def test_a_spent_days_model_budget_holds_analyses_until_00_utc_and_says_so():
    """FINAL-02 (D85): once today's model budget is spent, the flags are kept and no analysis starts until 00:00 UTC;
    the status, the log and the activity line say so, with when it frees and the settings that raise it."""
    reads, server, clock, watch = make()
    day = Clock()  # the day's own clock, a minute before 00:00 UTC, so the flags stay in the window
    day.now = datetime(2026, 11, 13, 23, 59, tzinfo=timezone.utc)
    watch.day_budget.clock = day
    watch.day_budget.known()
    watch.day_budget.calls = watch.day_budget.call_limit
    tick(watch, clock)
    helper_step(reads)
    tick(watch, clock)
    tick(watch, clock)
    assert server.started == 0 and watch.status == "day_budget" and watch.pending
    words = ("today's model budget is spent (100 of 100 calls, 0 of 1,000,000 tokens) until 00:00 UTC; [watch] "
             "model_calls_per_day and model_tokens_per_day raise it")
    assert texts(watch, "warn")[-1] == (f"{words}: flags are kept until they leave the window, and no analysis starts; a "
                                        "follow-up is decided by the Detection agent's check alone")
    assert watch.message == f"T{words[1:]}. {len(watch.pending)} flagged event(s) wait."
    assert watch.activity(server.stages())["text"] == watch.message
    tick(watch, clock)  # said once, not at each scan
    assert sum(line.startswith("today's model budget is spent") for line in texts(watch, "warn")) == 1
    day.now += timedelta(minutes=1)  # 00:00 UTC: a new day
    tick(watch, clock)
    tick(watch, clock)
    assert server.started == 1
