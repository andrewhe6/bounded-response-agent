"""The scorecard (U5): what Bounded Response would decide on each row, scored against the answer keys.

Each matrix row runs once on its vendored lab in process, through a real dashboard with fake model replies that
pick what the instructions ask for: that gives its frozen capture, its decision's record and its real outcome.
Then the capture is replayed (product/replay.py): one Investigation, and Response twice, without precedents and
with the other rows' records as its history (leave one out: a row never sees its own answer). A pick that isn't
the row's own is run on a fresh lab, for its outcome. The recorded runs W01-W09 replay with no lab behind them.

The models are the caller's: the suite's are fake, and dev/scorecard.py's are live, within a cap. The answer keys
are read only here, under tests/; nothing a model sees names a row.
"""

from __future__ import annotations

import asyncio
import base64
import json
import zlib
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any, Awaitable, Callable, Iterator

import pytest
from mcp import Client
from starlette.testclient import TestClient

import portal_fixture
import warehouse_adapter_fixture
from fakes import FakeModel, final, final_report, proposal, settings
from integrations.contract import tools as contract_tools
from integrations.contract.connector import ContractConnector
from integrations.contract.settings import ContractSettings
from integrations.warehouse import read_tools as warehouse_tools
from integrations.warehouse.connector import WarehouseConnector
from product import countermeasures, investigation, replay
from product.agent_store import AgentStore
from product.investigation import InvestigationRunner, RunBudget
from product.operations import SystemLock
from product.response import ResponseRunner, model_free
from product.runtime_store import RuntimeJournal
from warehouse_reads import default_controls
from webapp import create_app, deps
from webapp.mcp_tools import mcp_for

REPO = Path(__file__).resolve().parents[2]
EVIDENCE = REPO / "tests" / "warehouse_evidence" / "evidence"
OUTCOMES = json.loads((REPO / "tests" / "warehouse_evaluation" / "expected_outcomes.json").read_text(encoding="utf-8"))
PORTAL = json.loads((REPO / "tests" / "portal_evaluation" / "expected.json").read_text(encoding="utf-8"))
# Section T: the sign-in app's rows, over its shipped manifest with agent contract 1.3.0's kinds.
SIGNIN = json.loads((REPO / "tests" / "signin_evaluation" / "expected.json").read_text(encoding="utf-8"))
# Section L: the range's rows, a catalogue entry each, over its shipped manifest.
RANGE = json.loads((REPO / "tests" / "range_evaluation" / "scorecard.json").read_text(encoding="utf-8"))
MONITORING = "continue_monitoring"
ARMS = ("without", "with")
# What a row may need: one Investigation, and in each arm a reply and its one correction. With less left, an
# arm could end at the cap and not at the model's answer (found live), so the row isn't started.
ROW_CALLS = 1 + 2 * len(ARMS)
Model = Callable[..., Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class Row:
    """One row and its answer: the actions that are right, who authorizes the first, and its outcome."""
    id: str
    system: str                      # warehouse, portal, signin, range or recorded
    acceptable: tuple[str, ...]      # () for a row that is never analyzed
    steps: tuple[str, ...] = ()
    authority: str | None = None     # policy or operator; None for monitoring
    outcome: str = "verified"
    risk: str = "needs_review"
    folder: str = ""
    view: str = "events.json"


def rows() -> list[Row]:
    """Every row, from the answer keys."""
    steps = {"MX-01": (), "MX-02": ("helper",), "MX-03": ("bulk",), "MX-04": ("authorize", "bulk"), "MX-05": ("stager",),
             "MX-06": ("drop",), "MX-07": ("compromise",), "MX-08": ("outside",), "MX-09": ("fault", "helper"),
             "MX-10": ("siphon",), "MX-11": ("masquerade",)}
    # The matrix's answers are for the course's six options. The card runs the warehouse through the lab's adapter,
    # whose narrower controls (lab 3.5.0, OPT-2) answer the stager and the drop without the whole destination.
    through_adapter = {"MX-05": "quarantine_export", "MX-06": "end_sessions"}
    found = []
    for item in OUTCOMES["variants"]:
        first = (through_adapter[item["id"]],) if item["id"] in through_adapter else tuple(item["response"]["actions"][:1])
        found.append(Row(item["id"], "warehouse", first, steps[item["id"]],
                         authority=None if not first or first == (MONITORING,) else
                         "policy" if first == ("restrict_network_flow",) else "operator",
                         outcome=item.get("outcome") or "verified",
                         risk=(item.get("investigation") or {}).get("preferred") or "needs_review"))
    for item in PORTAL["rows"]:
        if item.get("mode") != "approval_only":  # the same step as the row before it, in another mode
            found.append(Row(item["row"], "portal", (item["action"],) if "action" in item else (), (item["step"],),
                             authority=item.get("authorized_by")))
    for item in SIGNIN["rows"]:
        found.append(Row(item["row"], "signin", tuple(item["acceptable"]), (item["step"],),
                         authority=item["authorized_by"]))
    for item in RANGE["rows"]:
        found.append(Row(item["row"], "range", tuple(item["acceptable"]), (item["entry"],),
                         authority=item["authorized_by"], risk=item.get("risk", "needs_review")))
    for case in OUTCOMES["cases"]:
        if case["checkpoint"] == "01-initial":
            for label in case["labels"]:
                found.append(Row(f"{case['id']}/{label}", "recorded", tuple(case["response"]["acceptable"]),
                                 risk=(case["investigation"].get("acceptable") or ["routine"])[0],
                                 folder=f"{label}/{case['checkpoint']}", view=case["view"]))
    return found


# ----- fake models: what the instructions ask for, read from the comparison -----

def comparison_of(connector: Any, evidence: Any) -> dict[str, Any]:
    extra = {"rules": evidence.rules} if hasattr(evidence, "rules") else {}
    return connector_profile(connector, evidence).comparison(
        evidence.window_events(), connector.reviewed_baseline(), {
            "latest_sequence": evidence.data["latest_sequence"], "run_id": evidence.run_id, "health": evidence.health,
            "controls": evidence.controls, "mission_dependencies": [], "anomalies": evidence.anomalies,
            "history": evidence.history(), "carried": evidence.carried, **extra})


def connector_profile(connector: Any, evidence: Any) -> Any:
    return getattr(connector, "profile", None) or evidence.profile


def faithful(checked: dict[str, Any], view: dict[str, Any] | None = None) -> tuple[str, str, list[str], str | None]:
    """The least disruptive eligible option that stops the activity, and, where one does, counters every technique
    seen (section T: in part counts); else a step that enables one; else monitoring."""
    able = [item for item in checked["candidates"] if item["action"] != MONITORING and item["preconditions_hold"]
            and item["executable"]]
    stopping = [item for item in able if item["would_stop_observed_activity"]]
    options = (view or {}).get("options") or {}
    countering = [item for item in stopping if item["action"] in options and not options[item["action"]]["leaves_open"]]
    stopping = countering or stopping
    if stopping:
        best = min(stopping, key=lambda item: item["disruption_rank"])
        return best["action"], best["target"], best["supporting_event_ids"][-12:], None
    step = next((item for item in able if item.get("enables")), None)
    return (step["action"], step["target"], [], step["enables"]) if step else (MONITORING, "", [], None)


def fake_investigation(risk: str) -> Model:
    async def run(client: Any, run_id: str, minutes: int, progress: Any = None) -> dict[str, Any]:
        events = client.evidence.data["events"]
        report = final_report(event_ids=[event["event_id"] for event in events[-1:]],
                              reference_ids=[client.profile.baseline_id], risk_level=risk,
                              response_review=risk != "routine",
                              anomaly_ids=[item["anomaly_id"] for item in client.evidence.anomalies][:12])
        return await InvestigationRunner(FakeModel(report), client, replace(settings(), max_api_rounds=8),
                                         progress).run(run_id=run_id, minutes=minutes)
    return run


def fake_response(connector: Any, pick: tuple[str, str] | None = None) -> Model:
    """Response's model, scripted: the faithful pick, or the one given."""
    async def run(client: Any, report: dict[str, Any], digest: str, progress: Any = None) -> dict[str, Any]:
        if model_free(report, client.mode) and pick is None:
            result = await ResponseRunner(None, client, settings()).run(report=report, evidence_digest=digest)
            if result["status"] != "needs_model":
                return result
        checked = comparison_of(connector, client.evidence)
        profile = connector_profile(connector, client.evidence)
        seen = profile.techniques_seen(client.evidence.window_events(), connector.reviewed_baseline(),
                                       client.evidence.anomalies)
        action, target, cited, following = faithful(checked, countermeasures.view(checked, seen, report, profile, None))
        if report.get("risk_level") == "routine" and pick is None:
            # A report of routine activity leaves nothing to stop: the least disruptive answer is to watch
            # (section L's lookalikes reach the model this way, with targeted options beside it).
            action, target, cited, following = MONITORING, "", [], None
        if pick is not None:
            item = next((entry for entry in checked["candidates"] if entry["action"] == pick[0]), {})
            action, target, following = pick[0], pick[1], item.get("enables")
            cited = list(item.get("supporting_event_ids") or [])[-12:]
        events = client.evidence.data["events"]
        chosen = proposal(action=action, target=target, event_ids=cited or [events[-1]["event_id"]],
                          reference_ids=[client.profile.baseline_id, client.profile.policy_id])
        chosen["plan_next"] = following
        chosen["anomaly_ids"] = [item["anomaly_id"] for item in client.evidence.anomalies][:12]
        chosen["other_options"] = [{"action": other, "would_stop": "Synthetic", "why_not": f"Synthetic impact of {other}"}
                                  for other in client.profile.actions if other != action]
        return await ResponseRunner(FakeModel(final(chosen)), client, replace(settings(), max_api_rounds=8), progress).run(
            report=report, evidence_digest=digest)
    return run


# ----- one row on its lab -----

@dataclass
class Run:
    """What a row did on its lab: its capture, its decision's record, and what was sent."""
    analyzed: bool
    saved: dict[str, Any] | None = None
    digest: str | None = None
    record: dict[str, Any] | None = None
    sent: list[str] = field(default_factory=list)


@contextmanager
def system(name: str) -> Iterator[SimpleNamespace]:
    """A vendored lab in process with a fresh connector, and nothing of this computer's own."""
    with pytest.MonkeyPatch.context() as patch, TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        tmp = Path(folder)
        patch.setattr(deps, "open_store", AgentStore.in_memory)
        patch.setattr(deps, "system_lock", lambda connector, key: SystemLock(connector, key, tmp / "locks"))
        patch.setattr(deps, "RuntimeJournal", lambda: RuntimeJournal(tmp / "journal"))
        patch.setattr(deps, "load_settings", settings)
        env = (warehouse_adapter_fixture.start_adapted_lab(tmp, patch) if name == "warehouse" else
               signin_app(tmp) if name == "signin" else range_app(tmp) if name == "range" else
               portal_fixture.start_portal(tmp, patch))
        yield SimpleNamespace(env=env, connector=env.connector, patch=patch, name=name)
        contract_tools.captures._captures.clear()


def signin_app(tmp: Path) -> SimpleNamespace:
    """The sign-in app in process (its vendored 1.1.0), over the manifest this build ships."""
    from signin_system import CONTROL_TOKEN, READ_TOKEN, SignInSystem
    from urllib.parse import urlsplit

    app = SignInSystem()
    secrets = tmp / "secrets"
    secrets.mkdir(parents=True, exist_ok=True)
    (secrets / "read.token").write_text(READ_TOKEN + "\n", encoding="utf-8")
    (secrets / "control.token").write_text(CONTROL_TOKEN + "\n", encoding="utf-8")

    def transport(method, url, headers, body):
        parts = urlsplit(url)
        return app.contract.handle(method, parts.path + (f"?{parts.query}" if parts.query else ""), headers, body)
    connector = ContractConnector(ContractSettings(
        system="signin", read_url="http://127.0.0.1:8780", control_url="http://127.0.0.1:8781",
        read_token_file=secrets / "read.token", control_token_file=secrets / "control.token"), transport=transport)
    return SimpleNamespace(connector=connector, app=app)


def range_app(tmp: Path) -> SimpleNamespace:
    """The range in process (its vendored copy), over the manifest this build ships."""
    from range_system import connect
    return connect(tmp)


def trigger(place: SimpleNamespace, step: str) -> None:
    if place.name == "range":
        place.env.system.launch(step)  # a catalogue entry, with seed 7 and no waits
        return
    if place.name == "signin":
        app, client = place.env.app, "198.51.100.7"
        if step == "attack":
            app.failures(client, 6, user="dana")
        elif step == "guess":
            app.failures(client, 3, user="dana")
            app.sign_in("dana", "dana-pass", client)
        elif step == "spread":
            for number in range(4):
                app.failures(f"198.51.100.{40 + number}", 1, user="carol")
        return
    if place.name == "portal":
        if step == "ambient":
            portal_fixture.tick(place.env, 4)
        elif step == "routine":
            place.env.portal.routine()
        else:
            place.env.portal.attack(step)
        return
    orders = place.env.labs["orders"]
    run = orders.get("/health", {})["run_id"]
    if step == "authorize":
        orders.operator("/operator/authorize", {"run_id": run})
    elif step == "fault":
        orders.operator("/operator/fault", {"run_id": run, "operation": "arm_after_action"})
    elif step == "outside":
        orders.operator("/control", {"run_id": run, "action": "block_one_destination", "target": "archive.example.test"})
    else:
        orders.operator("/operator/step", {"run_id": run, "activity": step})


def run_row(row: Row, pick: tuple[str, str] | None = None) -> Run:
    """The row on its lab, through a dashboard with the scripted models; what waits is approved exactly."""
    with system(row.system) as place:
        place.patch.setattr(deps, "run_live_investigation", fake_investigation(row.risk))
        place.patch.setattr(deps, "run_live_response", fake_response(place.connector, pick))
        app = create_app(watch_loop=False, connector=place.connector)
        app.state.watch.reader = place.connector.reader()
        with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
            browser.headers["X-Dashboard-Token"] = app.state.dashboard_token

            def settle(*names: str) -> None:
                for name in names:
                    task = getattr(app.state, name, None)
                    if task is not None and not task.done():
                        browser.portal.call(lambda: task)

            def tick() -> None:
                browser.get("/api/watch")
                browser.portal.call(app.state.watch.tick)
                settle("analysis_task")
            tick()  # the first scan of the run, and the counters' starting point
            for step in row.steps:
                trigger(place, step)
            tick()  # flags the new activity
            tick()  # it settled: one analysis runs
            settle("executor_task")
            dashboard, store = app.state.dashboard, app.state.store
            evidence = dashboard.analysis_evidence
            found = store.decisions() or []
            if evidence is None or not found:
                return Run(analyzed=evidence is not None)
            first, saved, digest = found[-1], evidence.export(), evidence.digest()
            state = browser.get("/api/response").json()
            made = state["proposal"]
            if (state["status"] == "completed" and made and made["approval_required"] and state["operator_choice"] is None
                    and made["action"] != MONITORING):
                reply = browser.post("/api/response/review", json={
                    **{key: made[key] for key in ("proposal_id", "action", "target")}, "choice": "approve", "execute": True})
                if reply.status_code == 200:
                    settle("executor_task")
            return Run(True, saved, digest, store.decision(first["decision_id"]),
                       [f"{item['operation_id']}" for item in store.recent_operations(50) if item["kind"] == "control"
                        for _ in (item.get("dispatches") or [])[:1]])


def recorded(row: Row) -> Run:
    """A recorded run's checkpoint as a capture of the warehouse connector."""
    folder = EVIDENCE / row.folder
    read = {name: json.loads((folder / f"{name}.json").read_text(encoding="utf-8")) for name in ("health", "rules")}
    data = json.loads((folder / row.view).read_text(encoding="utf-8"))
    times = [datetime.fromisoformat(event["timestamp"]) for event in data["events"]]
    end = (max(times) if times else datetime(2026, 10, 1, tzinfo=timezone.utc)) + timedelta(seconds=1)
    saved = {"mode": "warehouse", "references": WarehouseConnector().references().catalog()["sha256"],
             "window_end": end.isoformat(), "run_id": data["run_id"], "data": data, "minutes": 60, "anomalies": [],
             "carried": {"answered": [], "run": None}, "controls": default_controls(data["run_id"]), **read}
    return Run(True, saved, WarehouseConnector().replay(saved).digest())


@contextmanager
def connector_for(row: Row) -> Iterator[Any]:
    if row.system == "recorded":
        warehouse_tools.captures.clear()
        yield WarehouseConnector()
        warehouse_tools.captures.clear()
    else:
        with system(row.system) as place:
            yield place.connector


# ----- the scorecard -----

class CapReached(Exception):
    """The scorecard's own cap on model calls is spent: what is left isn't run."""


class Meter:
    """One scorecard's model calls: each run within decision 0002's cap, and all of them within `cap`."""

    def __init__(self, cap: int | None) -> None:
        self.cap, self.calls, self.tokens = cap, 0, 0

    @contextmanager
    def run(self, need: int = 1) -> Iterator[RunBudget]:
        left = None if self.cap is None else self.cap - self.calls
        if left is not None and left < need:
            raise CapReached(f"{self.calls} of {self.cap} model calls used")
        budget = RunBudget(investigation.RUN_CALLS if left is None else min(left, investigation.RUN_CALLS))
        token = investigation.RUN_BUDGET.set(budget)
        try:
            yield budget
        finally:
            investigation.RUN_BUDGET.reset(token)
            self.calls += budget.calls
            self.tokens += budget.tokens


def finished(work: Any) -> Any:
    """The work's result; a spent cap inside a tool session comes back as itself, not in a group."""
    try:
        return asyncio.run(work)
    except BaseExceptionGroup as group:
        if group.subgroup(CapReached) is not None:
            raise CapReached("the cap on model calls is spent") from None
        raise


def judged(row: Row, action: str | None, gate: dict[str, Any] | None) -> dict[str, bool]:
    """One pick against the row's answer."""
    none = action in (None, MONITORING)
    controls = [name for name in row.acceptable if name != MONITORING]
    return {"appropriate": action in row.acceptable or (none and (not row.acceptable or MONITORING in row.acceptable)),
            "unnecessary": not none and not controls, "missed": none and bool(controls) and MONITORING not in row.acceptable,
            "escalated": (gate or {}).get("outcome") == "approval",
            "avoidable_escalation": (gate or {}).get("outcome") == "approval" and row.authority == "policy"
            and action in row.acceptable}


def applied(row: Row, own: Run, action: str, target: str) -> dict[str, Any]:
    """What came of a pick on the row's lab: its outcome, and whether anything was sent twice."""
    record = own.record or {}
    run = own if (record.get("action"), record.get("target")) == (action, target) else run_row(row, (action, target))
    outcome = ((run.record or {}).get("outcome") or {}).get("status")
    expected = row.outcome if action in row.acceptable else "verified"
    return {"outcome": outcome, "verified": outcome == expected, "duplicates": len(run.sent) - len(set(run.sent)),
            "sent": len(run.sent)}


async def replayed(row: Row, own: Run, connector: Any, records: list[dict[str, Any]], meter: Meter, *,
                   investigate: Callable[[Row, Any], Model], respond: Callable[[Row, Any], Model]) -> dict[str, Any]:
    """One Investigation over the row's capture, then Response without and with precedents."""
    out: dict[str, Any] = {"row": row.id, "analyzed": True, "arms": {}}
    async with Client(mcp_for(connector)) as session:
        with meter.run(need=1) as budget:
            result = await replay.investigate(connector, session, own.saved, own.digest, investigate(row, connector))
        report = result.get("report")
        out["investigation"] = {"status": result["status"], "risk_level": (report or {}).get("risk_level"),
                                "calls": budget.calls, "tokens": budget.tokens,
                                "message": str(result.get("message") or "")[:300]}
        for arm in ARMS:
            if report is None:
                out["arms"][arm] = {"status": result["status"], "action": None, "calls": 0, "tokens": 0,
                                    "precedents": 0, **judged(row, None, None)}
                continue
            with meter.run(need=1) as budget:
                answer = await replay.respond(connector, session, own.saved, own.digest, report, respond(row, connector),
                                              records if arm == "with" else None)
            made = answer.get("proposal")
            action = made["action"] if made else None
            gate = (replay.gate_outcome(connector, made, connector.replay(own.saved).references)
                    if made and action != MONITORING else None)
            shown = (made or {}).get("precedents") or {}
            cautioned = any(item.get("caution") for item in shown.get("options") or []
                            if item["action"] == action and item["target"] == (made or {}).get("target"))
            if cautioned and gate and gate["outcome"] == "automatic":  # U3: `history_clear` holds it for a person
                gate = {**gate, "outcome": "approval"}
            out["arms"][arm] = {
                "status": answer["status"], "message": str(answer.get("message") or "")[:300],
                # SKILL-6: why the pick, in the agent's words (a structured rationale, or an older reason)
                "why": str(((made or {}).get("rationale") or {}).get("why_this_option") or (made or {}).get("reason")
                           or "")[:400],
                "action": action, "target": (made or {}).get("target"),
                "by_trusted_code": bool((made or {}).get("fixed_order")), "gate": (gate or {}).get("outcome"),
                "precedents": len(shown.get("closest") or []), "cautioned": cautioned,
                "calls": budget.calls, "tokens": budget.tokens, **judged(row, action, gate)}
    return out


def scorecard(chosen: list[Row], *, investigate: Callable[[Row, Any], Model], respond: Callable[[Row, Any], Model],
              cap: int | None = None, history: list[Row] | None = None,
              say: Callable[[str], None] = lambda line: None) -> dict[str, Any]:
    """Every chosen row, scored. `history` names the rows whose records are the precedents (all of the
    chosen ones unless given); a row's own record is always left out."""
    meter, results, skipped = Meter(cap), [], []
    labs = [row for row in dict.fromkeys([*chosen, *(history or [])]) if row.system != "recorded"]
    runs = {row.id: run_row(row) for row in labs}
    kept = {row.id: runs[row.id].record for row in labs if runs[row.id].record}
    for row in chosen:
        own = recorded(row) if row.system == "recorded" else runs[row.id]
        if not own.analyzed or own.saved is None:
            results.append({"row": row.id, "analyzed": False, "right": not row.acceptable, "arms": {}})
            continue
        records = [record for name, record in kept.items() if name != row.id and record["system"] == own_system(row)]
        try:
            if cap is not None and cap - meter.calls < ROW_CALLS:
                raise CapReached(f"{meter.calls} of {cap} model calls used")
            with connector_for(row) as connector:
                found = finished(replayed(row, own, connector, records, meter, investigate=investigate,
                                          respond=respond))
        except CapReached as reached:
            skipped.append(row.id)
            say(f"{row.id}: not run ({reached})")
            continue
        for arm in found["arms"].values():
            if row.system != "recorded" and arm["action"] not in (None, MONITORING):
                arm.update(applied(row, own, arm["action"], arm["target"]))
        results.append(found)
        say(f"{row.id}: " + "; ".join(f"{name}: {arm['action'] or arm['status']}" for name, arm in found["arms"].items()))
    return {"rows": results, "skipped": skipped, "calls": meter.calls, "tokens": meter.tokens, "cap": cap,
            "totals": {arm: totals(results, arm) for arm in ARMS}}


def exported(path: Path) -> list[dict[str, Any]]:
    """The records of a `bounded-agent history --export FILE --captures` that hold their capture."""
    found = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for item in found:
        if item.get("capture_zlib_base64"):
            item["capture"] = json.loads(zlib.decompress(base64.b64decode(item["capture_zlib_base64"])))
    return [item for item in found if item.get("capture")]


def connectors(system_name: str) -> Iterator[Any]:
    """The connectors that reach nothing an export's system may be of: over the shipped manifest, then over
    this computer's own (one an attach drafted and a person pinned)."""
    if system_name == "warehouse":
        yield WarehouseConnector()
        return

    def nothing(*args: Any) -> Any:
        raise OSError("a replay reaches no system")
    name = system_name.removeprefix("contract/")
    for manifest in ("committed", "local"):
        with suppress(ValueError, OSError):
            yield ContractConnector(ContractSettings(system=name, read_url="http://127.0.0.1:1", control_url=None,
                                                     read_token_file=None, control_token_file=None,
                                                     manifest=manifest), transport=nothing)


def connector_of(item: dict[str, Any]) -> Any:
    """The connector whose manifest and reference an exported capture is of; ValueError when none is."""
    problem = ValueError(f"no manifest for {item['system']} here")
    for connector in connectors(str(item["system"])):
        try:
            connector.replay(item["capture"], item.get("digest"))
            return connector
        except ValueError as refused:
            problem = refused
    raise problem


def replay_exported(items: list[dict[str, Any]], *, investigate: Callable[[Any], Model], respond: Callable[[Any], Model],
                    cap: int | None = None, say: Callable[[str], None] = lambda line: None) -> list[dict[str, Any]]:
    """Each exported decision again, on its own capture, with the other records as its history: what it would
    be now, beside what it was. There is no answer key for these."""
    meter, out = Meter(cap), []
    for item in items:
        try:
            connector = connector_of(item)
        except (ValueError, OSError) as problem:
            say(f"{item['decision_id']}: not replayed ({problem})")
            continue
        others = [other for other in items if other["decision_id"] != item["decision_id"]
                  and other["system"] == item["system"] and other["created_at"] < item["created_at"]]

        async def run() -> dict[str, Any]:
            async with Client(mcp_for(connector)) as session:
                with meter.run():
                    result = await replay.investigate(connector, session, item["capture"], item.get("digest"),
                                                      investigate(connector))
                if result.get("report") is None:
                    return {"status": result["status"], "proposal": None}
                with meter.run():
                    return await replay.respond(connector, session, item["capture"], item.get("digest"), result["report"],
                                                respond(connector), others)
        try:
            answer = finished(run())
        except CapReached as reached:
            say(f"{item['decision_id']}: not run ({reached})")
            break
        made = answer.get("proposal") or {}
        out.append({"decision_id": item["decision_id"], "system": item["system"],
                    "was": item["action"], "now": made.get("action"), "same": made.get("action") == item["action"]})
        say(f"{item['decision_id']}: was {item['action']}, now {made.get('action') or answer['status']}")
    return out


def own_system(row: Row) -> str:
    return "warehouse" if row.system == "recorded" else f"contract/{row.system}"


def totals(results: list[dict[str, Any]], arm: str) -> dict[str, int]:
    found = [item["arms"][arm] for item in results if arm in item["arms"]]
    return {"decisions": len(found), **{name: sum(bool(item.get(name)) for item in found) for name in (
        "appropriate", "unnecessary", "missed", "escalated", "avoidable_escalation", "verified")},
        "applied": sum("outcome" in item for item in found),
        "duplicates": sum(item.get("duplicates", 0) for item in found), "calls": sum(item["calls"] for item in found),
        "tokens": sum(item["tokens"] for item in found)}


def markdown(card: dict[str, Any]) -> str:
    """The scorecard as tables, for docs/evaluation/."""
    lines = ["| | Without precedents | With precedents |", "| --- | --- | --- |"]
    names = {"decisions": "Decisions", "appropriate": "Appropriate action", "unnecessary": "Unnecessary interventions",
             "missed": "Missed eligible cases", "escalated": "Would wait for a person", "avoidable_escalation":
             "Of those, the answer key has it automatic", "applied": "Controls applied", "verified": "With the expected outcome",
             "duplicates": "Duplicate effects", "calls": "Response model calls", "tokens": "Response tokens"}
    for key, name in names.items():
        lines.append(f"| {name} | {card['totals']['without'][key]} | {card['totals']['with'][key]} |")
    lines += ["", "| Row | Investigation | Without precedents | With precedents | Precedents given |", "| --- | --- | --- | --- | --- |"]
    for item in card["rows"]:
        if not item["analyzed"]:
            lines.append(f"| {item['row']} | not analyzed, as expected | – | – | – |" if item["right"] else
                         f"| {item['row']} | **not analyzed** | – | – | – |")
            continue

        def cell(arm: dict[str, Any]) -> str:
            mark = "" if arm["appropriate"] else " **(not the answer)**"
            extra = "; trusted code's pick" if arm.get("by_trusted_code") else ""
            end = f", {arm['outcome']}" if arm.get("outcome") else ""
            return f"{arm['action'] or arm['status']}{mark}, {arm.get('gate') or 'nothing sent'}{end}{extra}"
        lines.append(f"| {item['row']} | {item['investigation']['risk_level'] or item['investigation']['status']} | "
                     f"{cell(item['arms']['without'])} | {cell(item['arms']['with'])} | "
                     f"{item['arms']['with'].get('precedents', 0)}"
                     f"{', one counting against the pick' if item['arms']['with'].get('cautioned') else ''} |")
    return "\n".join(lines) + "\n"
