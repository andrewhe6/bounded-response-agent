"""USE-5 (D76): a rule's reviewed exceptions, flags marked expected, the suggestions they make, and their chain."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest

from product import agent_store, expected, paths
from product.detection.rules import RulePack
from product.reference_store import _detection_rules

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
RULE = {"id": "R4", "kind": "alert", "title": "an export", "match": {"event_type": "http_request"},
        "summary": "{detail.user} exported {detail.path}"}


def event(number: int, user: str = "reporter", path: str = "/export", address: str = "10.0.0.5") -> dict:
    return {"event_id": f"evt-{number:06d}", "sequence": number, "timestamp": NOW.isoformat(),
            "event_type": "http_request", "source_asset": "portal", "outcome": "allowed",
            "detail": {"user": user, "path": path, "address": address, "rows": 12}}


def pack(*rules):
    return RulePack(list(rules), {}, lambda event: {}, ())


def test_an_exception_in_the_reviewed_baseline_quiets_exactly_what_it_names():
    rules = pack({**RULE, "except": [{"event_type": "http_request", "detail.user": "reporter", "detail.path": "/export"}]})
    assert rules.classify(event(1), None) is None
    assert rules.classify(event(2, user="mallory"), None)[0] == "R4"
    assert rules.classify(event(3, path="/admin/export"), None)[0] == "R4"


def test_a_standard_rule_may_carry_its_exceptions_and_they_never_count_toward_its_threshold():
    entry = {"standard": "repeated_failed_logins", "threshold": {"count": 3, "seconds": 60, "by": "detail.address"},
             "except": [{"detail.address": "192.0.2.10"}]}
    rules = pack(entry)
    login = lambda number, address: {"event_id": f"evt-{number:06d}", "sequence": number, "timestamp": NOW.isoformat(),  # noqa: E731
                                     "event_type": "login", "source_asset": "signin", "outcome": "denied",
                                     "detail": {"user": "dana", "address": address}}
    assert [rules.classify(login(n, "192.0.2.10"), None) for n in range(1, 6)] == [None] * 5
    flagged = [rules.classify(login(n, "198.51.100.7"), None) for n in range(6, 9)]
    assert flagged[:2] == [None, None] and flagged[2] is not None


@pytest.mark.parametrize("bad", [[], {"detail.user": "x"}, [{"detail.user": {"nested": 1}}], [{"bad path!": "x"}],
                                 [{f"detail.f{n}": "x" for n in range(9)}], [{"detail.user": "x"}] * 21])
def test_a_malformed_exception_is_refused(bad):
    with pytest.raises(ValueError):
        pack({**RULE, "except": bad})
    assert not _detection_rules([{**RULE, "except": bad}])


def test_a_reviewed_baseline_with_an_exception_loads():
    """The change a suggestion names is one the reviewed reference accepts, on a rule or a standard rule's entry."""
    assert _detection_rules([{**RULE, "except": [{"event_type": "http_request", "detail.user": "reporter"}]}])
    assert _detection_rules([{"standard": "repeated_failed_logins", "except": [{"detail.address": "192.0.2.10"}]}])


def test_a_mark_keeps_the_fields_that_name_its_flow_and_never_a_secret_or_a_label():
    found = expected.mark({**event(1), "detail": {"user": "reporter", "path": "/export", "token": "x" * 30,
                                                  "address": "password=hunter2", "host": "expected answer host"}},
                          "R4", reason="  the nightly\x07 export ", source="terminal", incident_id="INC-0A1B2C3D", now=NOW)
    assert found["mark_id"].startswith("EXP-") and found["reason"] == "the nightly export" and found["source"] == "terminal"
    assert found["fields"] == {"event_type": "http_request", "source_asset": "portal", "detail.user": "reporter",
                               "detail.path": "/export"}
    with pytest.raises(ValueError):
        expected.clean_reason("   ")


def marked(*events, rule="R4"):
    return [expected.mark(item, rule, reason="normal", source="dashboard", incident_id=None, now=NOW) for item in events]


def test_suggestions_are_exact_and_say_what_they_would_have_left_out():
    marks = marked(event(1), event(2), event(3, user="auditor"))
    flagged = [(event(n), "R4") for n in range(1, 6)] + [(event(9, user="mallory"), "R4"), (event(10), "R9")]
    found = expected.suggestions(marks, flagged, protected={}, window_minutes=60)
    assert [(item["except"].get("detail.user"), len(item["marks"]), item["left_out"]) for item in found] == [
        ("reporter", 2, 5), ("auditor", 1, 0)]
    assert found[0]["change"] == {"rule": "R4", "except": [found[0]["except"]]} and found[0]["refused"] is None


def test_a_suggestion_never_covers_a_protected_target_or_a_whole_rule():
    protected = expected.suggestions(marked(event(1, address="10.0.0.5")), [], window_minutes=60,
                                     protected={"client": ["10.0.0.0/24"], "account": ["admin"]})
    assert protected[0]["refused"] == "it would cover a protected target (10.0.0.5)" and protected[0]["change"] is None
    bare = expected.suggestions(marked({**event(1), "detail": {"rows": 3}}), [], protected={}, window_minutes=60)
    assert bare[0]["refused"].startswith("it names no client, account or flow")


def test_a_rule_whose_flags_are_mostly_marked_is_named():
    assert expected.mostly_expected({"R4": 4, "S2": 10, "R1": 1}, {"R4": 3, "S2": 5, "R1": 1}) == ["R4"]


def test_marks_are_on_the_decision_historys_chain(tmp_path, monkeypatch):
    private = tmp_path / "private"  # a private folder of its own, to seal the chain with its key, as an instance's
    private.mkdir()
    monkeypatch.setenv(paths.ENV, str(private))
    path = tmp_path / "agent.sqlite3"
    store = agent_store.AgentStore(path)
    (first,) = marked(event(1))
    assert store.save_mark(first) and store.marks() == [first]
    assert store.history_check()["status"] == "intact"
    with sqlite3.connect(path) as db:
        db.execute("UPDATE expected_marks SET record = replace(record, 'normal', 'edited')")
    assert store.marks() is None and store.history_check()["status"] == "broken"
    assert agent_store.history_verdict(path).broken
    assert store.reseal_history()["status"] == "intact" and store.marks()[0]["reason"] == "edited"


def test_a_suggestion_is_refused_rather_than_cut_and_lists_the_newest_marks_first():
    many = {**event(1), "detail": {"user": "reporter", "path": "/export", "address": "10.0.0.5", "host": "h1",
                                   "process": "p", "destination": "d", "document": "doc", "table": "t", "method": "GET"}}
    (wide,) = expected.suggestions(marked(many), [], protected={}, window_minutes=60)
    assert wide["refused"].startswith("its flags share 11 fields") and wide["change"] is None
    marks = [expected.mark(event(n), "R4", reason=f"reason {n}", source="dashboard", incident_id=None, now=NOW)
             for n in range(12, 0, -1)]  # newest first, as the store lists them
    (found,) = expected.suggestions(marks, [], protected={}, window_minutes=60)
    assert found["marks"] == [item["mark_id"] for item in marks[:10]] and found["reasons"] == ["reason 12", "reason 11",
                                                                                                "reason 10"]
