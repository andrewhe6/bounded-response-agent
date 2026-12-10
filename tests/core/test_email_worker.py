"""Calendar boundaries, durable delivery, privacy, and recovery with a synthetic transport."""

import asyncio
from datetime import date, datetime, timedelta, timezone

import pytest

from product import notifications
from product.agent_store import AgentStore
from product.email_worker import EmailWorker, KEY, period

NOW = datetime(2026, 12, 9, tzinfo=timezone.utc)


@pytest.fixture
def worker(monkeypatch):
    settings = notifications.SMTPSettings("smtp.example.com", 587, "starttls", "sender@example.com",
                                         ("one@example.com",), "", "", decisions=True,
                                         reports=("daily", "weekly", "monthly"))
    monkeypatch.setattr(notifications, "load_settings", lambda system: settings)
    sent = []
    monkeypatch.setattr(notifications, "send_summary", lambda *args: sent.append(args) or
                        notifications.Delivery("accepted", "Accepted"))
    waiting = [{"action_id": "OP-123456", "incident_id": "INC-123456",
                "expires_at": (NOW + timedelta(minutes=15)).isoformat(), "target": "private@example.com"}]
    store = AgentStore.in_memory()
    instance = EmailWorker(store, "signin", 8001, lambda: waiting, lambda: True)
    yield instance, sent, waiting
    store.close()


def tick(worker, now=NOW):
    asyncio.run(worker.tick(now))


def test_one_decision_survives_worker_restart_without_duplicate(worker):
    instance, sent, _ = worker
    tick(instance)
    assert len(sent) == 1 and "OP-123456" in sent[0][2]
    assert "private@example.com" not in sent[0][2]
    again = EmailWorker(instance.store, "signin", 8001, instance.waiting, instance.allowed)
    tick(again, NOW + timedelta(minutes=2))
    assert len(sent) == 1


def test_answered_request_cancels_pending_delivery(worker):
    instance, sent, waiting = worker
    instance.store.set_setting(KEY, {"queue": {}, "periods": {}, "last_attempt": NOW.timestamp()})
    tick(instance)
    assert not sent
    waiting.clear()
    tick(instance, NOW + timedelta(minutes=2))
    assert not sent
    assert instance.state()["queue"]["decision:OP-123456"]["status"] == "cancelled"


def test_interrupted_send_is_uncertain_after_restart(worker):
    instance, sent, _ = worker
    instance.store.set_setting(KEY, {"queue": {"decision:OP-123456": {
        "status": "sending", "kind": "decision", "request": "OP-123456", "attempts": 1,
        "created": NOW.timestamp(), "next": 0}}, "periods": {}, "last_attempt": 0})
    tick(instance)
    assert not sent and instance.state()["queue"]["decision:OP-123456"]["status"] == "uncertain"


def test_retry_is_bounded_and_uncertain_delivery_is_never_retried(worker, monkeypatch):
    instance, sent, waiting = worker
    waiting[0]["expires_at"] = (NOW + timedelta(hours=2)).isoformat()
    monkeypatch.setattr(notifications, "send_summary", lambda *args: sent.append(args) or
                        notifications.Delivery("failed", "Connection failed", True))
    for minute in (0, 1, 5, 30, 60):
        tick(instance, NOW + timedelta(minutes=minute))
    assert len(sent) == 3
    assert instance.state()["queue"]["decision:OP-123456"]["status"] == "failed"


@pytest.mark.parametrize("kind,today,start,end", [
    ("daily", date(2027, 1, 1), date(2026, 12, 31), date(2027, 1, 1)),
    ("weekly", date(2026, 12, 14), date(2026, 12, 7), date(2026, 12, 14)),
    ("monthly", date(2028, 3, 1), date(2028, 2, 1), date(2028, 3, 1)),
])
def test_calendar_periods(kind, today, start, end):
    assert period(kind, today) == (start, end)


def test_all_report_cadences_use_completed_periods_and_survive_restart(worker):
    instance, sent, waiting = worker
    waiting.clear()
    tick(instance, datetime(2026, 11, 30, tzinfo=timezone.utc))
    assert not sent
    instance.store.count_day("flag:private@example.com", 3, datetime(2026, 12, 31, tzinfo=timezone.utc))
    instance.store.count_day("model:calls", 2, datetime(2026, 12, 31, tzinfo=timezone.utc))
    later = datetime(2027, 1, 1, tzinfo=timezone.utc)
    for minute in (0, 1, 2, 3):
        tick(instance, later + timedelta(minutes=minute))
    assert len(sent) == 3
    assert {args[1] for args in sent} == {f"Bounded Response: {kind} report" for kind in ("daily", "weekly", "monthly")}
    assert all("private@example.com" not in args[2] for args in sent)
    assert "flags: 3" in sent[0][2]
    tick(instance, later + timedelta(minutes=10))
    assert len(sent) == 3


def test_store_failure_and_missing_lease_send_nothing(worker, monkeypatch):
    instance, sent, _ = worker
    monkeypatch.setattr(instance.store, "set_setting", lambda *args: False)
    tick(instance)
    assert not sent
    instance.allowed = lambda: False
    tick(instance)
    assert not sent


def test_delivery_survives_closing_and_reopening_database(worker, tmp_path):
    instance, sent, _ = worker
    store = AgentStore(tmp_path / "email.sqlite3")
    first = EmailWorker(store, "signin", 8001, instance.waiting, lambda: True)
    tick(first)
    store.close()
    reopened = AgentStore(tmp_path / "email.sqlite3")
    second = EmailWorker(reopened, "signin", 8001, instance.waiting, lambda: True)
    tick(second, NOW + timedelta(minutes=2))
    assert len(sent) == 1
    assert second.state()["queue"]["decision:OP-123456"]["status"] == "accepted"
    reopened.close()


def test_expiry_and_partial_acceptance_do_not_resend(worker, monkeypatch):
    instance, sent, waiting = worker
    waiting[0]["expires_at"] = (NOW - timedelta(seconds=1)).isoformat()
    tick(instance)
    assert not sent
    waiting[0]["expires_at"] = (NOW + timedelta(minutes=15)).isoformat()
    monkeypatch.setattr(notifications, "send_summary", lambda *args: sent.append(args) or
                        notifications.Delivery("partial", "Some recipients refused"))
    tick(instance)
    tick(instance, NOW + timedelta(minutes=2))
    assert len(sent) == 1


def test_transport_uncertainty_is_retained_without_retry(worker, monkeypatch):
    instance, sent, _ = worker
    monkeypatch.setattr(notifications, "send_summary", lambda *args: sent.append(args) or
                        notifications.Delivery("uncertain", "Acceptance unknown"))
    tick(instance)
    tick(instance, NOW + timedelta(minutes=2))
    assert len(sent) == 1
    assert instance.state()["queue"]["decision:OP-123456"]["status"] == "uncertain"


def test_old_settled_records_yield_capacity(worker):
    instance, sent, _ = worker
    queue = {f"old-{i}": {"status": "accepted", "kind": "daily", "created": NOW.timestamp() - 3600,
                           "attempts": 1} for i in range(500)}
    instance.store.set_setting(KEY, {"queue": queue, "periods": {}, "last_attempt": 0})
    tick(instance)
    assert len(sent) == 1 and len(instance.state()["queue"]) < 500
