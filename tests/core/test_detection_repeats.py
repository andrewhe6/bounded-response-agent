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
    assert set(STANDARD_RULES) == {"repeated_failed_logins", "success_after_failures", "one_account_many_addresses",
                                   "repeated_refused_requests"}


def test_a_draft_proposes_the_standard_rule_for_a_system_that_reports_sign_ins():
    """attach's draft (Q7e) for a system that reports `login`: the standard rule first, and one refused
    sign-in only noted; a reviewed baseline may carry the same pack."""
    detection = drafting.starter_detection("signin", {"event_types": ["control_changed", "login", "upload"],
                                                      "counters": []})
    assert detection["rules"][:3] == [STANDARD, {"standard": "success_after_failures"},
                                      {"standard": "one_account_many_addresses"}]  # T7: S2 and S3 read login too
    kinds = {rule["match"]["event_type"]: rule["kind"] for rule in detection["rules"][3:]}
    assert kinds == {"login": "info", "upload": "alert"} and detection["labels"]["S1"].startswith("Repeated failed")
    assert detection["labels"]["S2"].startswith("A sign-in that succeeded") and "S4" not in detection["labels"]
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


# ----- T7: S2, S3 and S4 -----

def request(n: int, seconds: float, client: str = "198.51.100.9", outcome: str = "failed") -> dict:
    return {"event_id": f"web-{n:06d}", "sequence": n, "timestamp": (START + timedelta(seconds=seconds)).isoformat(),
            "event_type": "http_request", "source_asset": "web", "outcome": outcome,
            "detail": {"client": client, "user": None, "method": "GET", "path": f"/admin/{n}", "status": 404}}


def test_s2_flags_a_sign_in_that_succeeds_after_repeated_failures_of_the_same_account_or_address():
    rules = pack(STANDARD, {"standard": "success_after_failures"})
    flags = [rules.classify(login(n, n * 30, user="dana"), {}) for n in range(1, 4)]  # three failures, under S1's
    assert flags == [None, None, None]
    found = rules.classify(login(4, 120, user="dana", outcome="allowed"), {})
    assert found[:2] == ("S2", "alert") and "after 3 failed sign-ins within 600 seconds" in found[2]
    # The same account from another address counts too; a success with no failures before it doesn't.
    assert rules.classify(login(5, 130, address="203.0.113.5", user="dana", outcome="allowed"), {})[0] == "S2"
    assert rules.classify(login(6, 140, address="203.0.113.6", user="erin", outcome="allowed"), {}) is None
    # Judged again (a capture is), it fires again; failures older than ten minutes don't count.
    assert rules.classify(login(4, 120, user="dana", outcome="allowed"), {})[0] == "S2"
    later = pack({"standard": "success_after_failures"})
    for n in range(1, 4):
        later.classify(login(n, n), {})
    assert later.classify(login(9, 700, outcome="allowed"), {}) is None


def test_s3_flags_one_account_tried_from_many_addresses_which_s1_cant_see():
    rules = pack(STANDARD, {"standard": "one_account_many_addresses"})
    flags = [rules.classify(login(n, n * 10, address=f"198.51.100.{20 + n}", user="carol"), {}) for n in range(1, 5)]
    assert [flag and flag[0] for flag in flags] == [None, None, None, "S3"]
    assert "failed sign-ins as carol from 4 addresses within 300 seconds" in flags[3][2]
    # The same address again and again is S1's, never S3's: it counts addresses, not attempts.
    same = pack({"standard": "one_account_many_addresses"})
    assert all(same.classify(login(n, n), {}) is None for n in range(1, 10))


def test_s4_flags_one_clients_repeated_refused_or_failed_requests():
    rules = pack({"standard": "repeated_refused_requests"})
    flags = [rules.classify(request(n, n), {}) for n in range(1, 21)]
    assert flags[:19] == [None] * 19 and flags[19][:2] == ("S4", "alert")
    assert "20 refused or failed requests from 198.51.100.9 within 60 seconds on web, the latest GET /admin/20" in flags[19][2]
    assert STANDARD_RULES["repeated_refused_requests"]["techniques"] == ["T1595.003", "T1190", "T1110"]
    detection = drafting.starter_detection("shop", {"event_types": ["http_request"], "counters": []})
    assert detection["rules"][0] == {"standard": "repeated_refused_requests"} and detection["rules"][1]["kind"] == "info"


def test_a_distinct_count_or_an_after_is_bounded_reviewed_data():
    base = {"id": "R1", "kind": "alert", "title": "t", "match": {"event_type": "login"}, "summary": "x"}
    for bad in ({**base, "threshold": {"count": 3, "seconds": 10, "by": "detail.user", "distinct": "Detail"}},
                {**base, "after": {"count": 1, "seconds": 10, "match": {"outcome": "denied"}, "by": ["detail.user"]}},
                {**base, "after": {"count": 3, "seconds": 10, "match": {"event_type": "x"}, "by": ["detail.user"]}},
                {**base, "after": {"count": 3, "seconds": 10, "match": {"outcome": "denied"}, "by": []}},
                {**base, "summary": "{preceded_count}"},
                {**base, "threshold": {"count": 3, "seconds": 10, "by": "detail.user"},
                 "after": {"count": 3, "seconds": 10, "match": {"outcome": "denied"}, "by": ["detail.user"]}}):
        with pytest.raises(ValueError):
            pack(bad)
    assert _detection_rules([{**base, "after": {"count": 3, "seconds": 10, "match": {"outcome": "denied"},
                                                 "by": ["detail.user"]}}])
