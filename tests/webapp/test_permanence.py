"""DASH-12: which changes have no undo, which undo the system no longer allows, and the terminal's folded scans. Display
only: nothing here reaches a tier, a check or a grant."""

from __future__ import annotations

from integrations.warehouse import actions as warehouse_actions
from bounded_agent.terminal import Folded
from webapp import permanence


def test_a_change_with_no_reversal_is_permanent_and_nothing_else_is():
    catalog = warehouse_actions
    assert permanence.permanent(catalog, "restart_order_service") is True  # a repair: no reversal
    assert permanence.permanent(catalog, "restrict_network_flow") is False  # it has an undo
    assert permanence.permanent(catalog, "allow_network_flow") is False  # an undo itself
    assert permanence.permanent(catalog, "continue_monitoring") is False  # changes nothing
    assert permanence.permanent(catalog, "no_such_action") is False and permanence.permanent(catalog, None) is False
    assert permanence.permanent_actions(catalog) == ["restart_order_service"]
    assert permanence.permanent_actions(object()) == []


def test_an_undo_is_lost_only_when_the_system_moved_on():
    lost = permanence.undo_lost({"undo": {"status": "denied", "reason": "denied_foreign_control"}})
    assert lost == "the control was changed outside Bounded Response since"
    for undo in ({"status": "restored", "reason": "denied_foreign_control"}, {"status": "denied", "reason": "denied_grant"},
                 {"status": "denied", "reason": "denied_ended"}, {"status": "approved"}):
        assert permanence.undo_lost({"undo": undo}) is None
    assert permanence.undo_lost({"undo": None}) is None and permanence.undo_lost({}) is None


def scan(seq, second, base="lab healthy", kind="scan", incident=None):
    entry = {"seq": seq, "time": f"2026-12-03T10:00:{second:02d}+00:00", "kind": kind, "text": f"{base} · 0 new events",
             "tick": {"base": base, "new": 0, "flagged": 0}}
    return {**entry, "incident": incident} if incident else entry


def test_follow_prints_a_stretch_of_scans_once_and_its_length_when_it_ends():
    fold = Folded()
    assert fold.add([scan(1, 0), scan(2, 2)]) == ["10:00:00  lab healthy · 0 new events"]
    assert fold.add([scan(3, 44)]) == []
    flag = {"seq": 4, "time": "2026-12-03T10:00:45+00:00", "kind": "alert", "text": "flagged: an upload",
            "incident": "INC-0000ABCD"}
    assert fold.add([flag, scan(5, 46)]) == ["10:00:44  ... 3 checks, 44 s", "10:00:45  INC-0000ABCD  flagged: an upload",
                                             "10:00:46  lab healthy · 0 new events"]
    # a stretch of one scan says nothing more when it ends
    assert fold.add([scan(6, 48, base="lab healthy · controls: Block")]) == ["10:00:48  lab healthy · controls: Block · 0 new events"]


def test_follow_keeps_one_wait_through_the_flags_that_come_during_it():
    fold = Folded()
    wait = [scan(1, 0, base="Your turn: approve", kind="wait", incident="INC-0000ABCD")]
    assert fold.add(wait) == ["10:00:00  INC-0000ABCD  Your turn: approve · 0 new events"]
    flag = {"seq": 2, "time": "2026-12-03T10:00:01+00:00", "kind": "alert", "text": "flagged: more", "incident": "INC-0000ABCD"}
    assert fold.add([flag, scan(3, 2, base="Your turn: approve", kind="wait", incident="INC-0000ABCD")]) == [
        "10:00:01  INC-0000ABCD  flagged: more"]
    assert fold.add([scan(4, 30)]) == ["10:00:02  ... 2 checks, 2 s", "10:00:30  lab healthy · 0 new events"]


def test_an_incident_is_permanent_only_once_it_applied_a_change_with_no_undo():
    catalog = warehouse_actions
    assert permanence.applied(catalog, {"changes": ["restrict_network_flow", "restart_order_service"]}) is True
    assert permanence.applied(catalog, {"changes": ["restrict_network_flow"]}) is False
    assert permanence.applied(catalog, {"action": "restart_order_service"}) is False  # proposed is not applied
