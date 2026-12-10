"""The command and hub share the fixed SMTP test; browser input never chooses a recipient."""

import pytest

from starlette.testclient import TestClient

from bounded_agent import cli, hub, systems
from product import notifications, paths


def test_command_and_hub_use_private_settings(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(paths.ENV, str(tmp_path))
    systems.save(systems.Attached("sample", "url", "http://127.0.0.1:9000", "http://127.0.0.1:9000", port=8001))
    calls = []

    def send(system, port):
        calls.append((system, port))
        return notifications.Delivery("accepted", "SMTP accepted the test message; delivery is not confirmed.")

    monkeypatch.setattr(notifications, "send_test", send)
    assert cli.main(["notify", "test", "sample"]) == 0
    assert "not confirmed" in capsys.readouterr().out
    the_hub = hub.Hub(8100)
    with TestClient(hub.create_app(the_hub), base_url="http://127.0.0.1:8100") as client:
        assert client.post("/api/notify/test", json={"system": "sample"}).status_code == 403
        client.headers["X-Hub-Token"] = the_hub.token
        assert client.post("/api/notify/test", json={"system": "sample"}).status_code == 200
        assert client.post("/api/notify/test", json={"system": "sample", "recipients": ["x@example.com"]}).status_code == 400
        assert client.post("/api/notify/test", json={"system": "missing"}).status_code == 409
        assert 'Send test email' in client.get('/static/hub.js').text
    assert calls == [("sample", 8001), ("sample", 8001)]
    assert hub.ROLES["/api/notify/test"] == "admin"


def test_bad_config_is_not_echoed(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(paths.ENV, str(tmp_path))
    systems.save(systems.Attached("sample", "url", "http://127.0.0.1:9000", "http://127.0.0.1:9000", port=8001))

    def fail(*args):
        raise ValueError("synthetic-password")

    monkeypatch.setattr(notifications, "send_test", fail)
    assert cli.main(["notify", "test", "sample"]) == 1
    assert "synthetic-password" not in capsys.readouterr().out


def test_manual_reports_use_shared_format_without_writes(tmp_path, monkeypatch):
    from bounded_agent import history
    monkeypatch.setenv(paths.ENV, str(tmp_path))
    systems.save(systems.Attached("sample", "url", "http://127.0.0.1:9000", "http://127.0.0.1:9000", port=8001))
    monkeypatch.setattr(notifications, "load_settings", lambda _: object())
    queries, sent = [], []

    def read(path, query, values):
        queries.append(query)
        return [(values[0], "flag:private@example.com", 3)]

    monkeypatch.setattr(history, "_read", read)
    monkeypatch.setattr(notifications, "send_summary", lambda *args: sent.append(args) or
                        notifications.Delivery("accepted", "Accepted"))
    for cadence in ("daily", "weekly", "monthly"):
        assert cli.main(["notify", "report", "sample", cadence]) == 0
    assert len(sent) == 3
    assert all(args[1].startswith("TEST:") and "flags: 3" in args[2] for args in sent)
    assert all("private@example.com" not in args[2] for args in sent)
    assert len({args[3] for args in sent}) == 3
    assert all(query.startswith("SELECT") for query in queries)
    assert cli.main(["notify", "report", "sample"]) == 1
    assert cli.main(["notify", "test", "sample", "daily"]) == 1


def test_manual_report_unreadable_store_sends_nothing(tmp_path, monkeypatch):
    from bounded_agent import history
    monkeypatch.setenv(paths.ENV, str(tmp_path))
    systems.save(systems.Attached("sample", "url", "http://127.0.0.1:9000", "http://127.0.0.1:9000", port=8001))
    monkeypatch.setattr(notifications, "load_settings", lambda _: object())

    def fail(*args):
        raise history.Unreadable("unavailable")

    monkeypatch.setattr(history, "_read", fail)
    monkeypatch.setattr(notifications, "send_summary", lambda *args: pytest.fail("must not send"))
    assert cli.main(["notify", "report", "sample", "daily"]) == 1


def test_current_day_report_reads_today_and_labels_incomplete(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from bounded_agent import history
    monkeypatch.setenv(paths.ENV, str(tmp_path))
    systems.save(systems.Attached("sample", "url", "http://127.0.0.1:9000", "http://127.0.0.1:9000", port=8001))
    monkeypatch.setattr(notifications, "load_settings", lambda _: object())
    sent, bounds = [], []

    def read(path, query, values):
        bounds.append(values)
        return [(values[0], "ended:approved", 3)]

    monkeypatch.setattr(history, "_read", read)
    monkeypatch.setattr(notifications, "send_summary", lambda *args: sent.append(args) or
                        notifications.Delivery("accepted", "Accepted"))
    before = datetime.now(timezone.utc).date()
    assert cli.main(["notify", "report", "sample", "daily", "--current"]) == 0
    after = datetime.now(timezone.utc).date()
    assert bounds[0] in [(d.isoformat(), (d + timedelta(days=1)).isoformat()) for d in (before, after)]
    assert "current-day" in sent[0][1]
    assert "Incomplete period" in sent[0][2] and "ended:approved: 3" in sent[0][2]
    assert "end exclusive" not in sent[0][2]
    assert cli.main(["notify", "report", "sample", "weekly", "--current"]) == 1
    assert cli.main(["notify", "status", "sample", "--current"]) == 1
    assert len(sent) == 1
