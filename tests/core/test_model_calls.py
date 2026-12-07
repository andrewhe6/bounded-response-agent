"""Fewer model calls: decision 0002's per-analysis budget (P2.4d) and a Response that needs no model
when Investigation finds nothing to review. Offline: fake models, the vendored reads, no key."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from product import response
from product import investigation
import server
from product.response import ResponseRunner, run_live_response
from product.investigation import RUN_BUDGET, InvestigationRunner, RunBudget
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from product.runtime_store import RuntimeJournal
from fakes import FakeModel, final, settings
from fakes import final_report
from warehouse_reads import DockerReads, model_for
from warehouse_selection import capture, selection
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence
from pathlib import Path
from webapp import deps
from integrations.warehouse import deps as warehouse_deps


def used(input_tokens, output_tokens):
    return SimpleNamespace(usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens))


def test_run_budget_reserves_then_records_what_the_api_reports():
    budget = RunBudget()
    assert budget.reserve(4000)  # the first call reserves 20,000 tokens
    budget.record(used(30_000, 1_000))
    assert budget.view() == {"calls": 1, "call_limit": 8, "tokens": 31_000, "token_limit": 150_000,
                             "accounting_gaps": 0, "cached_tokens": 0}
    budget.record(None)  # a failed call, or one without usage data: 25,000 tokens and a gap
    assert budget.tokens == 56_000 and budget.gaps == 1 and budget.last_input is None
    # The next reservation: max_output_tokens plus the previous input, or 20,000 if unknown.
    budget.tokens = 150_000 - 24_000
    assert not budget.reserve(4_001) and budget.reserve(4_000)


def test_run_budget_stops_at_eight_calls():
    budget = RunBudget()
    for _ in range(8):
        assert budget.reserve(300)
        budget.record(used(100, 10))
    assert not budget.reserve(300) and budget.calls == 8


class DayClock:
    def __init__(self, now="2026-12-07T23:00:00+00:00"):
        from datetime import datetime
        self.now = datetime.fromisoformat(now)

    def __call__(self):
        return self.now


def test_the_day_budget_holds_every_call_of_every_analysis_until_00_utc():
    """FINAL-02 (D85): every call of every analysis is reserved against the system's budget for the UTC day as well
    as its own; once the day's is spent, no call is made until 00:00 UTC, whatever an analysis has left."""
    from datetime import timedelta
    from product.model_calls import DAY, RUN, DayBudget, day_line
    clock = DayClock()
    day = DayBudget(calls=3, tokens=100_000, clock=clock)
    first, second = RunBudget(day=day), RunBudget(day=day)
    assert first.reserve(4000) and second.reserve(4000)  # two analyses, each holding its first call's 20,000
    assert day.held_calls == 2 and day.held_tokens == 40_000 and not day.spent()
    first.record(used(30_000, 1_000))
    second.record(used(10_000, 500))
    assert (day.calls, day.tokens, day.held_calls, day.held_tokens) == (2, 41_500, 0, 0)
    assert first.reserve(4000)  # held: the third and last call of the day
    assert day.spent() and not second.reserve(300) and second.refused == DAY and second.calls == 1
    assert second.message("the run's own words") == (
        "Today's model budget is spent (2 of 3 calls, 41,500 of 100,000 tokens) until 00:00 UTC, so it stopped before "
        "its next model call; [watch] model_calls_per_day and model_tokens_per_day raise it.")
    assert second.spent_words() == "today's model budget was spent"
    first.record(None)  # a call without usage data counts 25,000 tokens, as decision 0002 says, for the day too
    assert (day.calls, day.tokens) == (3, 66_500)
    view = day.view()
    assert view == {"day": "2026-12-07", "known": True, "calls": 3, "call_limit": 3, "tokens": 66_500,
                    "token_limit": 100_000, "spent": True, "frees_at": "2026-12-08T00:00:00+00:00",
                    "settings": "[watch] model_calls_per_day and model_tokens_per_day"}
    assert day_line(view) == ("today (UTC): 3 of 3 calls and 66,500 of 100,000 tokens; spent until 00:00 UTC, and "
                              "[watch] model_calls_per_day and model_tokens_per_day raise it")
    # An analysis's own cap still says so as before.
    own = RunBudget(calls=1, day=DayBudget(clock=clock))
    assert own.reserve(300) and not own.reserve(300) and own.refused == RUN
    assert own.message("the run's own words") == "the run's own words"
    assert own.spent_words() == "the analysis's model budget was spent"
    clock.now += timedelta(hours=1)  # 00:00 UTC: a new day starts from nothing
    assert not day.spent() and second.reserve(300) and (day.day.isoformat(), day.held_calls) == ("2026-12-08", 1)
    assert day_line(day.view()) == "today (UTC): 0 of 3 calls and 0 of 100,000 tokens"
    # Tokens too: with too few left for a run's first call, the day is spent.
    tight = DayBudget(calls=100, tokens=100_000, clock=clock)
    tight.tokens, tight.day = 80_001, clock.now.date()
    assert tight.spent() and not RunBudget(day=tight).reserve(300)


def test_the_day_starts_from_the_stores_counts_and_refuses_while_they_cant_be_read():
    """FINAL-02: a restart keeps the day's spend, from USE-6's counts in the store; counts that can't be read refuse
    every call until they can, and say so."""
    from product.model_calls import DayBudget, day_line
    counted = {"2026-12-07": {"model:calls": 99, "model:tokens": 120_000, "flag:R1": 4}}
    store = SimpleNamespace(daily=lambda since: {day: counts for day, counts in counted.items() if day >= since})
    day = DayBudget(store=store, clock=DayClock())
    assert not day.spent() and day.reserve(20_000) and not day.reserve(20_000)  # the 100th call, then no more
    assert (day.calls, day.tokens) == (99, 120_000)
    broken = DayBudget(store=SimpleNamespace(daily=lambda since: None), clock=DayClock())
    refused = RunBudget(day=broken)
    assert broken.spent() and not broken.reserve(20_000) and not refused.reserve(300) and refused.calls == 0
    assert refused.message("own") == ("Today's model use can't be read from the store, so it stopped before its next "
                                      "model call.")
    assert broken.words() == "today's model use can't be read from the store, so no model is called until it can"
    assert broken.view()["known"] is False and broken.view()["calls"] is None
    assert day_line(broken.view()) == ("today (UTC): the model use can't be read from the store, so no model is "
                                       "called until it can")
    failing = DayBudget(store=SimpleNamespace(daily=lambda since: 1 / 0), clock=DayClock())
    assert failing.spent()  # an error reading them is the same
    broken.store = store  # readable again
    assert not broken.spent() and broken.calls == 99
    assert day_line(None) is None


def test_investigation_stops_at_the_budget_without_calling_the_model():
    async def check():
        evidence = await WarehouseEvidence(DockerReads("suspicious")).capture(5)
        # The first report cites a record it never opened: its one correction would need a second call.
        bad = final_report(event_ids=["evt-000003"], reference_ids=["BASE-REPORT-01"])
        model = FakeModel(bad, final_report(event_ids=["evt-000003"], reference_ids=["BASE-WH-ORDERS"]))
        spent = RunBudget(calls=1)
        token = RUN_BUDGET.set(spent)
        try:
            result = await InvestigationRunner(model, evidence, settings()).run(run_id=evidence.run_id)
        finally:
            RUN_BUDGET.reset(token)
        assert result["status"] == "budget_exhausted" and result["retryable"] is False
        assert "8 calls and 150,000 tokens" in result["message"] and result["report"] is None
        assert len(model.requests) == 1 and spent.calls == 1 and spent.gaps == 1
        assert result["trace"][-1]["stage"] == "budget_exhausted"
    asyncio.run(check())


def test_response_shares_the_analysis_budget():
    async def check():
        report, client = await capture(DockerReads("suspicious"))
        model = FakeModel(final(selection("block_one_destination")))
        spent = RunBudget()
        spent.calls = 8  # Investigation spent the run's calls
        token = RUN_BUDGET.set(spent)
        try:
            result = await ResponseRunner(model, client, settings()).run(report=report, evidence_digest=client.digest())
        finally:
            RUN_BUDGET.reset(token)
        assert result["status"] == "budget_exhausted" and model.requests == [] and result["proposal"] is None
    asyncio.run(check())


def test_each_agent_stops_at_the_days_budget_and_says_so():
    """FINAL-02 (D85): a call the day's budget refuses stops an agent as its own cap would, before its model: the
    Investigation agent with no report, the Response agent with no reply of its own; each result and step names the
    day's budget."""
    from product import steps
    from product.model_calls import DayBudget

    async def check():
        clock = DayClock()
        spent = DayBudget(calls=10, clock=clock)
        spent.day, spent.calls = clock.now.date(), 10
        evidence = await WarehouseEvidence(DockerReads("suspicious")).capture(5)
        model = FakeModel(final_report(event_ids=["evt-000003"], reference_ids=["BASE-WH-ORDERS"]))
        token = RUN_BUDGET.set(RunBudget(day=spent))
        try:
            result = await InvestigationRunner(model, evidence, settings()).run(run_id=evidence.run_id)
        finally:
            RUN_BUDGET.reset(token)
        assert result["status"] == "budget_exhausted" and result["report"] is None and model.requests == []
        assert result["message"].startswith("Today's model budget is spent (10 of 10 calls, 0 of 1,000,000 tokens) "
                                            "until 00:00 UTC")
        assert result["trace"][-1]["stage"] == "budget_exhausted" and result["trace"][-1]["budget"] == "day"
        assert steps.trace_words("investigation", result["trace"][-1]) == ["today's model budget was spent"]
        report, client = await capture(DockerReads("suspicious"))
        model = FakeModel(final(selection("block_one_destination")))
        token = RUN_BUDGET.set(RunBudget(day=spent))
        try:
            answered = await ResponseRunner(model, client, settings()).run(report=report,
                                                                          evidence_digest=client.digest())
        finally:
            RUN_BUDGET.reset(token)
        assert answered["status"] == "budget_exhausted" and model.requests == []
        assert answered["message"].startswith("Today's model budget is spent")
    asyncio.run(check())


def test_only_a_routine_report_may_skip_the_response_model():
    base = {"mode": "warehouse", "risk_level": "routine", "response_review": False}
    assert response.model_free(base, "warehouse")
    assert not response.model_free({**base, "risk_level": "insufficient_evidence"}, "warehouse")  # a limitation
    assert not response.model_free({**base, "risk_level": "needs_review", "response_review": True}, "warehouse")
    assert not response.model_free({**base, "mode": "reporting"}, "warehouse")  # another connector's report
    assert not response.model_free(base, None)


def test_a_routine_report_the_checks_dispute_still_gets_the_model():
    # Investigation (perhaps misled by event text) calls a completed, uncovered helper upload routine;
    # the application's checks find control that would stop it, so trusted code doesn't decide.
    async def check():
        report, client = await capture(DockerReads("suspicious"))
        assert report["risk_level"] == "routine" and response.model_free(report, "warehouse")
        result = await ResponseRunner(None, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "needs_model" and result["proposal"] is None
        assert {"restrict_network_flow", "block_one_destination"} <= set(result["trace"][-1]["contested"])
    asyncio.run(check())


@pytest.mark.parametrize("kind", ["normal", "benign"])
def test_a_routine_report_gets_monitoring_from_trusted_code(kind):
    async def check():
        report, client = await capture(DockerReads(kind))
        assert report["response_review"] is False  # the fake Investigation reports routine activity
        result = await ResponseRunner(None, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "completed" and result["api_rounds"] == 0, result
        p = result["proposal"]
        assert p["action"] == "continue_monitoring" and p["target"] == "" and p["approval_required"] is False
        assert p["selected_by"] == "application" and "model was not called" in p["reason"]
        assert [a["action"] for a in p["alternatives"]] == [
            "restrict_network_flow", "block_one_destination", "disable_account", "activate_backup",
            "isolate_workstation"]
        assert len(p["observed_comparison"]["candidates"]) == 6 + 4  # OPT-1: and the core's four options
        assert p["category"] == "observe"
        # SKILL-3: trusted code's own monitoring carries the structured fields too, the text written from them.
        assert p["rationale"]["stops_event_ids"] == [] and p["rationale"]["leaves_open"] == ""
        assert "model was not called" in p["rationale"]["why_this_option"]
        assert [item["action"] for item in p["other_options"]] == [item["action"] for item in p["alternatives"]]
        assert all(item["would_stop"] and item["why_not"] for item in p["other_options"])
        assert p["uncertainties"] == [item["question"] for item in p["open_questions"]]
        assert {"POL-WH-RESPONSE", "BASE-WH-ORDERS"} <= set(p["reference_ids"])
        stages = [entry["stage"] for entry in result["trace"]]
        assert "model_skipped" in stages and "model_request" not in stages
    asyncio.run(check())


def test_a_report_that_needs_review_still_needs_the_model():
    async def check():
        reads = DockerReads("suspicious")
        evidence = await WarehouseEvidence(reads).capture(5)
        report = (await InvestigationRunner(model_for(risk_level="needs_review", response_review=True), evidence,
                                      settings()).run(run_id=evidence.run_id))["report"]
        client = await WarehouseResponseEvidence(reads).capture(5, end=report["window_end"])
        result = await ResponseRunner(None, client, settings()).run(report=report, evidence_digest=client.digest())
        assert result["status"] == "unavailable" and result["proposal"] is None
    asyncio.run(check())


def test_run_live_response_reads_no_key_for_a_routine_report(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("no key or model client for a routine report")
    monkeypatch.setattr(response, "load_settings", settings)
    monkeypatch.setattr(response, "load_api_key", refuse)
    monkeypatch.setattr(response, "AsyncOpenAI", refuse)

    async def check():
        report, client = await capture(DockerReads("normal"))
        result = await run_live_response(client, report, client.digest())
        assert result["status"] == "completed" and result["proposal"]["selected_by"] == "application"
    asyncio.run(check())


class Gateway:
    """A stand-in for the model client `run_live_response` creates; `replies` are its responses."""
    replies: list = []

    def __init__(self, **_kwargs):
        self.responses = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def create(self, **_request):
        if not Gateway.replies:
            raise AssertionError("an unexpected Response model call")
        return Gateway.replies.pop(0)


@pytest.fixture
def dashboard(monkeypatch, tmp_path):
    """The dashboard with the real Response entry point: Investigation's fake report decides the path."""
    reads = DockerReads("benign")
    reference = tmp_path / "warehouse.json"
    reference.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(reference)
    journal = RuntimeJournal(tmp_path / "runtime")
    reports = {"model": model_for()}
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", lambda: WarehouseEvidence(reads, refs))
    monkeypatch.setattr(warehouse_deps, "WarehouseResponseEvidence", lambda: WarehouseResponseEvidence(reads, refs))
    monkeypatch.setattr(deps, "load_settings", settings)
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)
    monkeypatch.setattr(response, "load_settings", settings)
    monkeypatch.setattr(response, "load_api_key", lambda *_: pytest.fail("the Response model was called"))

    async def fake_investigation(client, run_id, minutes, progress):
        return await InvestigationRunner(reports["model"], client, investigation.capped(settings()), progress).run(
            run_id=run_id, minutes=minutes)
    monkeypatch.setattr(deps, "run_live_investigation", fake_investigation)
    monkeypatch.setattr(deps, "run_live_response", run_live_response)
    monkeypatch.setattr(response, "AsyncOpenAI", Gateway)
    Gateway.replies = []
    app = server.create_app(watch_loop=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
        browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
        yield browser, app, journal, reports, reads


def analyze(browser, app):
    assert browser.post("/api/analysis/start", json={"minutes": 60, "mode": "warehouse"}).status_code == 202
    browser.portal.call(lambda: app.state.analysis_task)
    return browser.get("/api/response").json()


def test_routine_analysis_spends_only_investigations_calls_and_stays_overridable(dashboard):
    browser, app, journal, _, _ = dashboard
    state = analyze(browser, app)
    usage = browser.get("/api/investigation").json()["usage"]
    assert usage["calls"] == 1 and state["api_rounds"] == 0  # Investigation's one call; no Response call
    p = state["proposal"]
    assert state["status"] == "completed" and p["action"] == "continue_monitoring" and p["selected_by"] == "application"
    assert state["approval_request"] is None  # nothing to approve
    records = [json.loads(line) for line in (journal.directory / "audit.jsonl").read_text().splitlines()]
    assert records[-1]["event_type"] == "response_proposed" and "selected_by=application" in records[-1]["details"]
    # The operator disagrees: an eligible alternative can still be chosen and approved.
    chosen = browser.post("/api/response/choose", json={"proposal_id": p["proposal_id"],
        "action": "activate_backup", "target": "order-intake"})
    assert chosen.status_code == 200, chosen.text
    operator = chosen.json()["proposal"]
    assert operator["selected_by"] == "operator" and operator["replaces_proposal_id"] == p["proposal_id"]
    assert operator["replaces_selected_by"] == "application" and "model_proposal_id" not in operator
    assert "instead of the proposed continue_monitoring" in operator["reason"]
    # The audit names what was replaced without crediting a model that was never called.
    details = json.loads([json.loads(line) for line in
                          (journal.directory / "audit.jsonl").read_text().splitlines()][-1]["details"])
    assert details["replaced_selected_by"] == "application" and "model_action" not in details
    exact = {k: operator[k] for k in ("proposal_id", "action", "target")}
    assert browser.post("/api/response/review", json={**exact, "choice": "approve"}).status_code == 200
    assert browser.get("/api/executor").json()["status"] == "ready"


def test_a_disputed_routine_report_gets_responses_own_review(dashboard, monkeypatch):
    browser, app, _, _, reads = dashboard
    suspicious = DockerReads("suspicious")
    reads.events, reads.health = suspicious.events, suspicious.health
    monkeypatch.setattr(response, "load_api_key", lambda *_: "offline-key")
    Gateway.replies = [final(selection("restrict_network_flow"))]
    state = analyze(browser, app)
    assert browser.get("/api/investigation").json()["report"]["risk_level"] == "routine"
    assert state["status"] == "completed" and state["api_rounds"] == 1 and Gateway.replies == []
    assert state["proposal"]["action"] == "restrict_network_flow" and "selected_by" not in state["proposal"]
    assert browser.get("/api/investigation").json()["usage"]["calls"] == 2


def test_a_failed_capture_shows_no_model_use(dashboard, monkeypatch):
    browser, app, _, _, _ = dashboard
    analyze(browser, app)
    assert browser.get("/api/investigation").json()["usage"]["calls"] == 1

    class FailingCapture:
        async def capture(self, minutes):
            raise ValueError("Warehouse evidence changed while capturing; rerun Investigation.")
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", FailingCapture)
    assert browser.post("/api/analysis/start", json={"minutes": 60, "mode": "warehouse"}).status_code == 202
    investigation_view = browser.get("/api/investigation").json()
    assert investigation_view["status"] == "unavailable" and investigation_view["usage"] is None


def test_the_analysis_budget_is_shared_by_investigation_and_response(dashboard, monkeypatch):
    browser, app, _, reports, _ = dashboard
    reports["model"] = model_for(risk_level="needs_review", response_review=True)
    monkeypatch.setattr(response, "load_api_key", lambda *_: "offline-key")
    monkeypatch.setattr(investigation, "RunBudget", lambda **options: RunBudget(calls=1, **options))
    state = analyze(browser, app)
    assert browser.get("/api/investigation").json()["status"] == "completed"
    assert state["status"] == "budget_exhausted" and state["proposal"] is None
    assert "No proposal" not in state["message"]  # not a transient failure: no retry advice
    assert browser.get("/api/investigation").json()["usage"]["calls"] == 1


def test_a_spent_day_refuses_a_persons_asks_too_and_every_place_says_so(dashboard):
    """FINAL-02 (D85): each call counts for the system's day, in the store as well; with the day's budget spent, a
    person's Analyze now and map are refused too, saying when it frees and what raises it, and the overview's reasons,
    the Model use tab and the trends all show it."""
    browser, app, _, _, _ = dashboard
    analyze(browser, app)  # Investigation's one call
    day = app.state.watch.day_budget
    today = browser.get("/api/model-use").json()["today"]
    assert (day.calls, today["calls"], today["call_limit"], today["spent"]) == (1, 1, 100, False)
    assert app.state.dashboard.store.daily(today["day"])[today["day"]]["model:calls"] == 1  # a restart keeps it
    trends = browser.get("/api/trends?days=1").json()["model"]
    assert trends["daily_budget"] == {"calls": 100, "tokens": 1_000_000} and trends["calls"] == [1]
    day.calls = day.call_limit
    refused = browser.post("/api/analysis/start", json={"minutes": 60, "mode": "warehouse"})
    assert refused.status_code == 409 and refused.json()["error"].startswith(
        "Today's model budget is spent (100 of 100 calls")
    assert refused.json()["error"].endswith("until 00:00 UTC; [watch] model_calls_per_day and model_tokens_per_day "
                                            "raise it.")
    mapped = browser.post("/api/map/start", json={"map": True})
    assert mapped.status_code == 409 and mapped.json()["error"] == refused.json()["error"]
    overview = browser.get("/api/overview").json()
    assert overview["budgets"]["day"]["spent"] is True
    (reason,) = [item for item in overview["readiness"]["blockers"] if item["key"] == "day_budget"]
    assert reason["stops"] == "analyzing" and "no model is called until 00:00 UTC" in reason["words"]
    today = browser.get("/api/model-use").json()["today"]
    assert today["spent"] is True and today["frees_at"].endswith("T00:00:00+00:00")


def test_the_tokens_the_prompt_cache_served_are_counted():
    """SPEED-3b: a reply's usage may say how many input tokens the provider's prompt cache served."""
    budget = RunBudget()
    assert budget.reserve(4000)
    budget.record(SimpleNamespace(usage=SimpleNamespace(input_tokens=30_000, output_tokens=1_000,
                                                        input_tokens_details=SimpleNamespace(cached_tokens=24_576))))
    budget.record(SimpleNamespace(usage=SimpleNamespace(input_tokens=100, output_tokens=10,
                                                        input_tokens_details=SimpleNamespace(cached_tokens=500))))
    assert budget.view()["cached_tokens"] == 24_576 and budget.tokens == 31_110  # more than its input: not counted
