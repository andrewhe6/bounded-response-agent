"""USE-6: each day's counts in the store, and the trends they make (product/trends.py)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from product import agent_store, model_calls, trends

TODAY = date(2026, 12, 4)


def test_the_days_counts_add_up_and_the_oldest_go(tmp_path):
    store = agent_store.AgentStore(tmp_path / "agent.sqlite3")
    noon = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
    assert store.count_day("flag:S1", 1, noon) and store.count_day("flag:S1", 2, noon)
    assert store.count_day("model:tokens", 1200, noon - timedelta(days=1))
    assert not store.count_day("flag:S1", 0, noon) and not store.count_day("", 1, noon)
    assert store.daily("2026-12-01") == {"2026-12-03": {"model:tokens": 1200}, "2026-12-04": {"flag:S1": 3}}
    store.count_day("flag:S1", 1, noon + timedelta(days=agent_store.DAILY_DAYS + 1))
    assert "2026-12-04" not in (store.daily("2000-01-01") or {})


def test_the_view_is_per_day_with_totals_averages_and_the_mostly_expected_rules():
    daily = {"2026-12-03": {"flag:S1": 2, "flag:R4": 3, "marked:R4": 2, "ended:approved": 1, "time:to_answer:ms": 30000,
                            "time:to_answer:n": 1, "model:calls": 4, "model:tokens": 9000},
             "2026-12-04": {"flag:S1": 1, "anomaly:requests": 2, "ended:expired": 1, "ended:automatic": 1,
                            "time:to_proposal:ms": 12000, "time:to_proposal:n": 2, "follow_up:activity_stopped": 1,
                            "time:to_answer:ms": 90000, "time:to_answer:n": 1}}
    found = trends.view(daily, today=TODAY, days=3, hourly_cap=60)
    assert found["days"] == ["2026-12-02", "2026-12-03", "2026-12-04"]
    assert found["flags"] == {"R4": [0, 3, 0], "S1": [0, 2, 1]} and found["anomalies"] == {"requests": [0, 0, 2]}
    assert found["ended"]["expired"] == [0, 0, 1] and found["totals"]["ended"]["approved"] == 1
    assert found["times"]["to_answer"] == [None, 30.0, 90.0] and found["totals"]["times"]["to_answer"] == 60.0
    assert found["totals"]["times"]["to_proposal"] == 6.0
    assert found["totals"]["model"] == {"calls": 4, "tokens": 9000} and "60 calls in an hour" in found["model"]["note"]
    assert found["model"]["daily_budget"] is None and "No daily model budget is set" in found["model"]["note"]
    budgeted = trends.view(daily, today=TODAY, days=3, hourly_cap=60, day_budget=(100, 1_000_000))  # FINAL-02
    assert budgeted["model"]["daily_budget"] == {"calls": 100, "tokens": 1_000_000}
    assert budgeted["model"]["note"] == ("Each UTC day's model budget is 100 calls and 1,000,000 tokens, every agent's "
                                         "together; each analysis also has its own cap, and the watch starts none past "
                                         "60 calls in an hour.")
    assert found["mostly_expected"] == ["R4"]
    text = "\n".join(trends.lines(found))
    assert "flags by rule: R4 3, S1 3" in text and "expired unanswered 1" in text
    assert "rule R4: most of its flags are marked expected" in text
    assert "  2026-12-04: 1 flag(s), 2 request(s) ended, 0 model call(s)" in text
    assert trends.days_of(TODAY, 500)[0] == (TODAY - timedelta(days=trends.MAX_DAYS - 1)).isoformat()


def test_a_budget_tells_its_spender_each_call_and_its_tokens():
    spent = []

    class Usage:
        input_tokens, output_tokens = 1000, 200

    class Reply:
        usage = Usage()

    budget = model_calls.RunBudget(on_spend=lambda calls, tokens: spent.append((calls, tokens)))
    budget.record(Reply())
    budget.record(None)  # no usage: counted as the accounting gap's tokens
    assert spent == [(1, 1200), (1, model_calls.UNKNOWN_USAGE)]
    model_calls.RunBudget(on_spend=lambda calls, tokens: 1 / 0).record(Reply())  # a failing count stops nothing
