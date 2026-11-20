"""The Detection agent's repeated-event rules and the common event format (Q10, decision D32).

A rule with a `threshold` counts the matching events of one group within a window and fires once at
the event that reaches the count; the standard rule for repeated failed sign-ins is included by name
and reads a `login` from any source alike; and the watch hands detection every event in the common
format, with its source ID.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from bounded_agent import draft as drafting
from product.detection.rules import STANDARD_RULES, RulePack
from product.events import common
from product.reference_store import _detection_rules

START = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)


def login(n: int, seconds: float, address: str = "198.51.100.7", outcome: str = "denied", user: str | None = "dana",
          source: str = "web") -> dict:
    return {"event_id": f"sgn-{n:06d}", "sequence": n, "timestamp": (START + timedelta(seconds=seconds)).isoformat(),
            "event_type": "login", "source_asset": source, "outcome": outcome,
            "detail": {"user": user, "address": address, "method": "password"}}


def pack(*rules) -> RulePack:
    return RulePack(list(rules), {}, lambda event: {}, ())


STANDARD = {"standard": "repeated_failed_logins"}


def test_repeated_failed_sign_ins_fire_once_at_the_count_within_the_window():
    rules = pack(STANDARD)
    flags = [rules.classify(login(n, n * 5), {}) for n in range(1, 9)]
    assert flags[:4] == [None] * 4 and flags[5:] == [None] * 3  # once per address and window
    rule, kind, summary = flags[4]
    assert (rule, kind) == ("S1", "alert")
    assert summary == "5 failed sign-ins from 198.51.100.7 within 60 seconds on web, the latest as dana"
    # After a quiet window, the same address fires again at the count.
    later = [rules.classify(login(n, 300 + n), {}) for n in range(20, 25)]
    assert later[:4] == [None] * 4 and later[4][0] == "S1"


def test_groups_windows_and_outcomes_are_kept_apart():
    rules = pack(STANDARD)
    # Spread over more than the window: never five within 60 seconds.
    assert [rules.classify(login(n, n * 16), {}) for n in range(1, 10)] == [None] * 9
    # Two addresses, four failures each: neither reaches five.
    mixed = [login(n, 100 + n, address="198.51.100.8" if n % 2 else "198.51.100.9") for n in range(1, 9)]
    assert [rules.classify(event, {}) for event in mixed] == [None] * 8
    # Successful sign-ins don't count; a missing address can't be grouped and is never counted.
    rules = pack(STANDARD)
    assert [rules.classify(login(n, 200 + n, outcome="allowed"), {}) for n in range(1, 7)] == [None] * 6
    unplaced = [{**login(n, 300 + n), "detail": {"user": "x"}} for n in range(10, 16)]
    assert [rules.classify(event, {}) for event in unplaced] == [None] * 6


def test_judging_an_event_twice_counts_nothing_twice_whatever_the_order():
    events = [login(n, n) for n in range(1, 7)]
    rules = pack(STANDARD)
    # The dashboard looks at the newest first; the watch then judges them in order.
    assert [rules.classify(event, {}) for event in reversed(events)] == [None] * 6
    in_order = [rules.classify(event, {}) for event in events]
    assert [flag and flag[0] for flag in in_order] == [None, None, None, None, "S1", None]
    # Judged again, the event that fired fires again and the rest don't.
    assert rules.classify(events[4], {})[0] == "S1" and rules.classify(events[5], {}) is None
    assert rules.classify(events[4], {})[2].startswith("5 failed sign-ins")


def test_a_threshold_rule_below_its_count_lets_the_next_rule_judge_the_event():
    noted = {"id": "N1", "kind": "info", "title": "a refused sign-in", "match": {"event_type": "login", "outcome": "denied"},
             "summary": "refused sign-in from {detail.address}"}
    rules = pack(STANDARD, noted)
    flags = [rules.classify(login(n, n), {}) for n in range(1, 6)]
    assert [flag[0] for flag in flags] == ["N1", "N1", "N1", "N1", "S1"]


def test_the_standard_rule_reads_every_source_alike():
    """The same rule flags a web app's sign-ins and an SSH server's, from their common records."""
    for system, source, user in (("signin", "web", "dana"), ("authlog", "sshd", None)):
        rules = pack(STANDARD)
        records = [common(system, login(n, n, source=source, user=user)) for n in range(1, 6)]
        assert all(record["source_id"] == f"{system}/{source}" for record in records)
        assert [rules.classify(record, {}) for record in records][-1][0] == "S1"


def test_a_threshold_is_reviewed_data_with_bounds():
    custom = {"standard": "repeated_failed_logins", "threshold": {"count": 3, "seconds": 10, "by": "detail.user"}}
    rules = pack(custom)
    assert [flag and flag[0] for flag in (rules.classify(login(n, n, address=f"198.51.100.{n}"), {})
                                          for n in range(1, 4))] == [None, None, "S1"]
    for bad in ({"standard": "no_such_rule"}, {"standard": "repeated_failed_logins", "match": {"event_type": "x"}},
                {**custom, "threshold": {"count": 1, "seconds": 10, "by": "detail.user"}},
                {**custom, "threshold": {"count": 3, "seconds": 0, "by": "detail.user"}},
                {**custom, "threshold": {"count": 3, "seconds": 10, "by": "detail.user.name.x"}},
                {"id": "R1", "kind": "alert", "title": "t", "match": {"event_type": "login"},
                 "summary": "{repeat_count} sign-ins"}):  # repeats are said only by a threshold rule
        with pytest.raises(ValueError):
            pack(bad)
    assert set(STANDARD_RULES) == {"repeated_failed_logins"}


def test_a_draft_proposes_the_standard_rule_for_a_system_that_reports_sign_ins():
    """attach's draft (Q7e) for a system that reports `login`: the standard rule first, and one refused
    sign-in only noted; a reviewed baseline may carry the same pack."""
    detection = drafting.starter_detection("signin", {"event_types": ["control_changed", "login", "upload"],
                                                      "counters": []})
    assert detection["rules"][0] == STANDARD
    kinds = {rule["match"]["event_type"]: rule["kind"] for rule in detection["rules"][1:]}
    assert kinds == {"login": "info", "upload": "alert"} and detection["labels"]["S1"].startswith("Repeated failed")
    assert _detection_rules(detection["rules"])
    rules = pack(*detection["rules"])
    assert [flag[:2] for flag in (rules.classify(login(n, n), {}) for n in range(1, 6))] == [("R1", "info")] * 4 + [
        ("S1", "alert")]  # a system named with an S drafts R rules: the S IDs are the standard rules'
    assert not _detection_rules([{"standard": "no_such_rule"}])
    with pytest.raises(ValueError, match="standard rules"):
        pack({"id": "S1", "kind": "alert", "title": "mine", "match": {"event_type": "login"}, "summary": "x"})


def test_the_common_event_format_names_its_source_and_refuses_what_isnt_one():
    record = common("portal", login(1, 0, source="portal-api"))
    assert record["source_id"] == "portal/portal-api" and record["event_type"] == "login"
    for bad in ({}, {**login(1, 0), "detail": "x"}, {**login(1, 0), "outcome": "suspicious"},
                {**login(1, 0), "source_asset": ""}, {k: v for k, v in login(1, 0).items() if k != "timestamp"}):
        assert common("portal", bad) is None
