"""A real application proposal creates a notification using synthetic models and SMTP."""

import asyncio

from product import notifications
from product.email_worker import EmailWorker
from signin_dashboard import s  # noqa: F401
from terminal_agent import waiting_disable


def test_waiting_card_emails_once_and_operator_answer_removes_it(s, monkeypatch):
    request = waiting_disable(s)
    dashboard = s.app.state.dashboard
    settings = notifications.SMTPSettings("smtp.example.com", 587, "starttls", "sender@example.com",
                                         ("one@example.com",), "", "", decisions=True)
    sent = []
    monkeypatch.setattr(notifications, "load_settings", lambda system: settings)
    monkeypatch.setattr(notifications, "send_summary", lambda *args: sent.append(args) or
                        notifications.Delivery("accepted", "Accepted"))
    worker = EmailWorker(dashboard.store, "signin", 8001, dashboard.email_waiting, lambda: True)
    asyncio.run(worker.tick())
    assert len(sent) == 1 and request in sent[0][2]
    asyncio.run(worker.tick())
    assert len(sent) == 1
    dashboard.response_state["operator_choice"] = "reject"
    assert not dashboard.email_waiting()
