"""Notifications that only notify (FINAL-03, D60): their settings, what they say, how they are batched, limited,
signed and sent, and that none carries a secret, evidence or anything that answers."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from product import integration_settings, notify, paths
from product.notify import Email, Notifier, NotifySettings, Webhook

KEY = "k" * 32


def private(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "private"
    (folder / "systems" / "signin" / "secrets").mkdir(parents=True)
    monkeypatch.setenv(paths.ENV, str(folder))
    return folder


def write_settings(folder: Path, text: str) -> Path:
    path = folder / "systems" / "signin" / "integrations.toml"
    path.write_text('[contract]\nsystem = "signin"\nread_url = "http://127.0.0.1:8780"\n\n' + text, encoding="utf-8")
    return path


def test_the_notify_table_is_read_strictly_and_every_secret_stays_in_the_private_folder(tmp_path, monkeypatch):
    folder = private(tmp_path, monkeypatch)
    path = write_settings(folder, """
[notify]
batch_seconds = 10
per_hour = 5
events = ["request_waiting", "automatic_action"]

[notify.webhook]
url = "https://hooks.example.com/services/T0/B0/secret-path?token=abc"
key_file = "secrets/notify-webhook.key"

[notify.email]
host = "smtp.example.com"
sender = "bounded@example.com"
recipients = ["ops@example.com"]
user = "bounded"
password_file = "secrets/smtp-password.txt"

[notify.desktop]
""")
    found = integration_settings.load_notify_settings(path)
    assert found.channels() == ["webhook", "email", "desktop"]
    assert found.events == ("request_waiting", "automatic_action") and found.batch_seconds == 10
    assert found.webhook.key_file == (folder / "systems" / "signin" / "secrets" / "notify-webhook.key").resolve()
    assert found.email.port == 587 and found.email.security == "starttls"
    assert integration_settings.connector_table(path).name == "contract"  # the connector still reads its table
    assert integration_settings.load_notify_settings(folder / "missing.toml").channels() == []

    refused = {
        '[notify]\nfrequency = 3\n': "unknown keys",
        '[notify]\nevents = ["test"]\n': "events lists",
        '[notify]\nper_hour = 0\n': "per_hour",
        '[notify.webhook]\nurl = "http://hooks.example.com/x"\nkey_file = "secrets/k"\n': "HTTPS",
        '[notify.webhook]\nurl = "https://user:pw@hooks.example.com/x"\nkey_file = "secrets/k"\n': "credentials",
        f'[notify.webhook]\nurl = "https://hooks.example.com/x"\nkey_file = "{(tmp_path / "k").as_posix()}"\n':
            "private folder",
        '[notify.email]\nhost = "smtp.example.com"\nsecurity = "none"\nsender = "a@b.c"\nrecipients = ["d@e.f"]\n':
            "plain text",
        '[notify.email]\nhost = "smtp.example.com"\nsender = "a@b.c"\nrecipients = ["d@e.f"]\nuser = "x"\n':
            "come together",
        '[notify.email]\nhost = "smtp.example.com"\nsender = "a@b.c"\nrecipients = ["d@e.f, g@h.i"]\n': "one email",
        '[notify.desktop]\non = "yes"\n': "empty table",
    }
    for text, why in refused.items():
        with pytest.raises(ValueError, match=why):
            integration_settings.load_notify_settings(write_settings(folder, text))
        # a bad [notify] table makes the whole file invalid, as a bad [watch] table does
        with pytest.raises(ValueError):
            integration_settings.connector_table(write_settings(folder, text))
    loopback = integration_settings.load_notify_settings(write_settings(folder, """
[notify.webhook]
url = "http://127.0.0.1:9000/hook"
key_file = "secrets/k"

[notify.email]
host = "127.0.0.1"
security = "none"
sender = "a@b.c"
recipients = ["d@e.f"]

[notify.desktop]
on = false
"""))
    assert loopback.channels() == ["webhook", "email"] and loopback.email.port == 25


def recording(settings: NotifySettings | None = None, clock=None):
    sent: list[tuple[str, list, int]] = []
    now = [0.0]

    def send(channel, notes, more):
        sent.append((channel, list(notes), more))
    notifier = Notifier(settings or NotifySettings(desktop=True, batch_seconds=30), "signin", "http://127.0.0.1:8001/",
                        send=send, clock=clock or (lambda: now[0]), version="test")
    return notifier, sent, now


def test_notifications_are_batched_said_once_filtered_and_held_by_the_hours_limit():
    notifier, sent, now = recording(NotifySettings(desktop=True, batch_seconds=30, per_hour=2,
                                                   events=("request_waiting", "disabled")))
    assert notifier.notify("request_waiting", "Rate-limit sign-ins waits (OP-1)", key="OP-1", incident_id="INC-AB12")
    assert not notifier.notify("request_waiting", "again", key="OP-1")  # one request is said once
    assert not notifier.notify("automatic_action", "not listed in events")
    assert notifier.notify("disabled", "The instance was disabled")
    notifier.flush()
    assert sent == []  # its batch isn't due yet
    now[0] = 31
    notifier.flush()
    assert [(channel, [item.kind for item in notes]) for channel, notes, _ in sent] == [
        ("desktop", ["request_waiting", "disabled"])]
    assert sent[0][1][0].incident_id == "INC-AB12"
    for minute in (40, 80, 120):
        notifier.notify("disabled", f"again at {minute}")
        now[0] = minute + 31
        notifier.flush()
    assert len(sent) == 2  # the hour allows two: the rest wait, in one message
    assert notifier.view()["queued"] == 2 and notifier.view()["channels"][0]["sent"] == 2
    now[0] = 3700
    notifier.flush(force=True)
    assert len(sent) == 3 and [item.words for item in sent[2][1]] == ["again at 80", "again at 120"]


def test_a_failing_channel_is_tried_three_times_then_dropped_and_the_view_says_why():
    tries = []

    def failing(channel, notes, more):
        tries.append(len(notes))
        raise ValueError("the webhook answered 500")
    now = [0.0]
    notifier = Notifier(NotifySettings(desktop=True, batch_seconds=5), "signin", None, send=failing, clock=lambda: now[0])
    notifier.notify("stopped", "The instance stopped")
    for moment in (6, 12, 18, 24):
        now[0] = moment
        notifier.flush()
    view = notifier.view()["channels"][0]
    assert tries == [1, 1, 1] and view["failed"] == 3 and view["dropped"] == 1
    assert view["last_error"] == "the webhook answered 500"


def test_what_a_notification_says_names_no_evidence_and_says_it_answers_nothing():
    item = notify.note("request_waiting", "Rate-limit sign-ins waits for a person's approval (OP-ABC123).\n\x07",
                       incident_id="INC-12AB", key="OP-ABC123")
    assert item.words == "Rate-limit sign-ins waits for a person's approval (OP-ABC123)."
    assert notify.ident("198.51.100.7") is None and notify.ident("INC-12AB") == "INC-12AB"
    assert notify.name("rate_limit_logins") == "rate_limit_logins" and notify.name("x; rm -rf /") is None
    body = notify.payload("signin", "http://127.0.0.1:8001/", [item] * 12, 3, "6.0.0")
    assert len(body["notifications"]) == notify.MAX_LISTED and body["more"] == 5
    assert body["link"] == "http://127.0.0.1:8001/" and "answers nothing" in body["note"]
    subject, text = notify.text("signin", "http://127.0.0.1:8001/", [item], 0)
    assert subject == "Bounded Response: signin: A request waits for a person"
    assert "Dashboard: http://127.0.0.1:8001/" in text and notify.ANSWER_NOTE in text
    with pytest.raises(ValueError):
        notify.note("approve_now", "a kind that doesn't exist")


def test_a_webhook_body_is_signed_and_a_receiver_can_check_it():
    body = b'{"system":"signin"}'
    header = notify.sign(KEY.encode(), body, at=1_000_000)
    assert notify.verify(KEY.encode(), body, header, now=1_000_100)
    assert not notify.verify(KEY.encode(), body + b" ", header, now=1_000_100)       # an edited body
    assert not notify.verify(b"another key, sixteen+", body, header, now=1_000_100)  # a forger's key
    assert not notify.verify(KEY.encode(), body, header, now=1_000_000 + 301)        # a replay, later
    assert not notify.verify(KEY.encode(), body, "v1=00", now=1_000_000)
    assert not notify.verify(KEY.encode(), body, "t=1000000,v1=café", now=1_000_000)  # FINAL-08: never an error


class Receiver(BaseHTTPRequestHandler):
    received: list = []
    answer = 204

    def do_POST(self):
        length = int(self.headers["Content-Length"])
        Receiver.received.append((dict(self.headers), self.rfile.read(length)))
        self.send_response(Receiver.answer)
        if Receiver.answer == 302:
            self.send_header("Location", "https://elsewhere.example.com/")
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def receiver():
    server = HTTPServer(("127.0.0.1", 0), Receiver)
    Receiver.received, Receiver.answer = [], 204
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/hook?token=xyz"
    server.shutdown()


def test_the_webhook_sends_signed_json_and_never_follows_a_redirect(tmp_path, receiver):
    key_file = tmp_path / "k"
    key_file.write_text(KEY + "\n", encoding="utf-8")
    settings = NotifySettings(webhook=Webhook(receiver, key_file), batch_seconds=5)
    notifier = Notifier(settings, "signin", "http://127.0.0.1:8001/", version="test")
    notifier.notify("automatic_action", "Rate-limit sign-ins (OP-1) ran automatically: verified.")
    notifier.flush(force=True)
    headers, body = Receiver.received[0]
    assert notify.verify(KEY.encode(), body, headers[notify.SIGNATURE_HEADER])
    sent = json.loads(body)
    assert sent["system"] == "signin" and sent["notifications"][0]["kind"] == "automatic_action"
    assert KEY not in body.decode() and "token=xyz" not in json.dumps(notifier.view())
    assert notifier.view()["channels"][0]["to"].startswith("http://127.0.0.1:")
    Receiver.answer = 302
    assert notifier.test()["failed"] == [{"channel": "webhook", "error": "the webhook answered 302"}]
    key_file.write_text("short\n", encoding="utf-8")
    assert "at least 16" in notifier.test()["failed"][0]["error"]


def test_email_uses_starttls_and_its_password_file(tmp_path, monkeypatch):
    password = tmp_path / "password"
    password.write_text("a mail password, long\n", encoding="utf-8")
    seen = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            seen.update(host=host, port=port, timeout=timeout)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self, context):
            seen["starttls"] = True

        def login(self, user, secret):
            seen["login"] = (user, secret)

        def send_message(self, message):
            seen["message"] = message
    monkeypatch.setattr(notify.smtplib, "SMTP", FakeSMTP)
    channel = Email("smtp.example.com", 587, "starttls", "bounded@example.com", ("ops@example.com",), "bounded", password)
    notifier = Notifier(NotifySettings(email=channel), "signin", "http://127.0.0.1:8001/")
    assert notifier.test()["sent"] == ["email"]
    assert seen["starttls"] and seen["login"] == ("bounded", "a mail password, long")
    message = seen["message"]
    assert message["Subject"] == "Bounded Response: signin: A test notification"
    assert "a mail password" not in message.as_string() and "127.0.0.1:8001" in message.as_string()
    assert "smtp.example.com:587" in notifier.view()["channels"][0]["to"]


def test_the_desktop_command_is_fixed_and_its_words_never_reach_a_shell():
    title, words = "Bounded Response: signin", "a'b\"; Remove-Item -Recurse $HOME <x>"
    command, environment = notify.desktop_command(title, words, "win32")
    assert words not in " ".join(command) and command[-1] == notify.WINDOWS_TOAST
    assert environment["BRA_NOTIFY_TITLE"] == title and environment["BRA_NOTIFY_BODY"] == words
    command, environment = notify.desktop_command(title, words, "linux")
    assert command == ["notify-send", "--app-name=Bounded Response", "--", title, words] and environment is None
    command, _ = notify.desktop_command(title, words, "darwin")
    assert command[-2:] == [title, words] and all(words not in part for part in command[:-1])


def test_with_no_channel_nothing_is_kept_or_sent():
    quiet = notify.off("signin")
    assert not quiet.on() and not quiet.notify("stopped", "The instance stopped")
    assert quiet.test()["sent"] == [] and quiet.view() == {"on": False, "channels": [], "queued": 0,
                                                          "events": list(NotifySettings().events),
                                                          "batch_seconds": 30, "per_hour": 12, "reports": []}
    assert quiet.send_report("daily", "s", "b", "2026-12-09")[0] == "failed"


# ----- the email channel's reports -----

EMAIL = """
[notify.email]
host = "smtp.example.com"
sender = "bounded@example.com"
recipients = ["ops@example.com"]
"""


def test_reports_are_read_strictly_and_only_with_the_email_channel(tmp_path, monkeypatch):
    folder = private(tmp_path, monkeypatch)
    path = write_settings(folder, "[notify]\n" + EMAIL + 'reports = ["monthly", "daily"]\n')
    settings = integration_settings.load_notify_settings(path)
    assert settings.email.reports == ("daily", "monthly")  # in their own order, whatever the file's
    assert Notifier(settings, "signin").report_kinds() == ("daily", "monthly")
    assert Notifier(NotifySettings(desktop=True), "signin").report_kinds() == ()
    for bad in ('["hourly"]', '["daily", "daily"]', '"daily"', '[1]'):
        write_settings(folder, "[notify]\n" + EMAIL + f"reports = {bad}\n")
        with pytest.raises(ValueError, match="reports lists daily, weekly or monthly"):
            integration_settings.load_notify_settings(path)


@pytest.mark.parametrize(("kind", "today", "start", "end"), [
    ("daily", "2026-12-10", "2026-12-09", "2026-12-10"),
    ("daily", "2027-01-01", "2026-12-31", "2027-01-01"),
    ("weekly", "2026-12-10", "2026-11-30", "2026-12-07"),  # a Thursday: the Monday-to-Sunday week before this one
    ("weekly", "2026-12-07", "2026-11-30", "2026-12-07"),  # a Monday: the week that just ended
    ("monthly", "2026-12-10", "2026-11-01", "2026-12-01"),
    ("monthly", "2027-01-01", "2026-12-01", "2027-01-01"),
    ("monthly", "2026-03-15", "2026-02-01", "2026-03-01"),
])
def test_a_reports_period_is_the_latest_complete_one(kind, today, start, end):
    from datetime import date
    assert notify.period(kind, date.fromisoformat(today)) == (date.fromisoformat(start), date.fromisoformat(end))
    with pytest.raises(ValueError):
        notify.period("hourly", date.fromisoformat(today))


def test_a_report_sums_the_counts_and_names_no_rule_target_or_event():
    from datetime import date, datetime, timezone
    from product import trends
    daily = {"2026-11-29": {"flag:failed_logins": 50},  # before the period
             "2026-11-30": {"flag:failed_logins": 3, "flag:bulk_export": 2, "anomaly:requests_per_minute": 1,
                            "ended:approved": 2, "model:calls": 4, "model:tokens": 9000, "time:to_answer:ms": 1200},
             "2026-12-06": {"ended:automatic": 1, "ended:rejected": 1, "flag:failed_logins": 1},
             "2026-12-07": {"flag:failed_logins": 70}}  # after it
    subject, body = notify.report_text("signin", "http://127.0.0.1:8001/", "weekly", daily, date(2026, 11, 30),
                                       date(2026, 12, 7))
    assert subject == "Bounded Response: signin: weekly report, 2026-11-30 to 2026-12-06 (UTC)"
    assert "- Flags raised: 6" in body and "- Anomalies in the counters: 1" in body
    assert "- Requests approved: 2" in body and "- Requests that ran automatically: 1" in body
    assert "- Model calls: 4" in body and "- Model tokens: 9000" in body and "- Requests expired unanswered: 0" in body
    assert "failed_logins" not in body and "bulk_export" not in body and "requests_per_minute" not in body
    assert "doesn't prove that nothing happened" in body and notify.ANSWER_NOTE in body and "127.0.0.1:8001" in body
    assert {name.split(":", 1)[1] for name, _ in notify.REPORT_LINES if name.startswith("ended:")} == set(trends.ENDINGS)
    subject, body = notify.report_text("signin", None, "daily", daily, date(2026, 12, 6), date(2026, 12, 7), test=True,
                                       snapshot=datetime(2026, 12, 6, 15, 30, tzinfo=timezone.utc))
    assert subject.startswith("Test: ") and "2026-12-06 (UTC)" in subject and "- Flags raised: 1" in body
    assert "the day isn't over (at 2026-12-06T15:30:00+00:00)" in body and "asked for by hand" in body


def test_a_report_goes_by_email_counts_against_the_hour_and_the_view_keeps_each_kinds_last():
    mailed: list[tuple[str, str]] = []
    channel = Email("smtp.example.com", 587, "starttls", "bounded@example.com", ("ops@example.com",),
                    reports=("daily",))
    now = [0.0]
    notifier = Notifier(NotifySettings(email=channel, per_hour=2), "signin", None, send=lambda *args: None,
                        mail=lambda subject, body: mailed.append((subject, body)), clock=lambda: now[0])
    assert notifier.send_report("daily", "the subject", "the body", "2026-12-09")[0] == "sent"
    assert mailed == [("the subject", "the body")]
    assert notifier.send_report("daily", "a test", "by hand", "2026-12-10", test=True)[0] == "sent"
    view = notifier.view()
    assert view["reports"][0]["period"] == "2026-12-09" and view["reports"][0]["sent_at"]  # the test isn't kept
    assert view["channels"][0]["sent"] == 2
    status, why = notifier.send_report("daily", "s", "b", "2026-12-10")
    assert status == "held" and "2 messages this hour" in why and len(mailed) == 2  # nothing was tried
    now[0] = 3700

    def refused(subject, body):
        raise ValueError("the mail server refused or can't be reached (SMTPDataError)")
    notifier._mail = refused
    assert notifier.send_report("daily", "s", "b", "2026-12-10") == (
        "failed", "the mail server refused or can't be reached (SMTPDataError)")
    assert notifier.view()["reports"][0]["error"].startswith("the mail server refused")


def test_an_email_has_its_date_and_an_id_that_names_no_computer(monkeypatch):
    seen = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self, context):
            pass

        def send_message(self, message):
            seen["message"] = message
    monkeypatch.setattr(notify.smtplib, "SMTP", FakeSMTP)
    notify.send_email(Email("smtp.example.com", 587, "starttls", "b@example.com", ("ops@example.com",)), "s", "b")
    message = seen["message"]
    assert message["Date"] and message["Message-ID"].endswith("@bounded-response.invalid>")
