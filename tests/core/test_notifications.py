"""SMTP stays encrypted, reveals no credentials, and reports only what the server confirmed."""

import smtplib
import ssl

import pytest

from product import notifications as mail, paths


@pytest.fixture
def configured(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV, str(tmp_path))
    folder = tmp_path / "systems" / "sample"
    (folder / "secrets").mkdir(parents=True)
    config = folder / "notifications.toml"
    config.write_text('[smtp]\nenabled = true\nhost = "smtp.example.com"\n'
                      'sender = "sender@example.com"\nrecipients = ["one@example.com", "two@example.com"]\n'
                      'username = "mailer"\n', encoding="utf-8")
    (folder / "secrets" / "smtp_password.txt").write_text("synthetic-password\n", encoding="utf-8")
    return config


@pytest.fixture
def smtp(monkeypatch):
    class Fake:
        def __init__(self):
            self.calls = []
            self.error = None
            self.refused = {}

        def connect(self, *args, **kwargs):
            self.calls.append(("connect", args, kwargs))
            return self

        def ehlo(self):
            self.calls.append("ehlo")

        def starttls(self, **kwargs):
            self.calls.append(("starttls", kwargs))

        def login(self, *args):
            self.calls.append(("login", args))

        def send_message(self, message, **kwargs):
            self.calls.append(("send", message, kwargs))
            if self.error:
                raise self.error
            return self.refused

        def close(self):
            self.calls.append("close")

    fake = Fake()
    monkeypatch.setattr(mail.smtplib, "SMTP", fake.connect)
    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", fake.connect)
    return fake


def test_starttls_precedes_credentials_and_message_contains_no_private_data(configured, smtp):
    result = mail.send_test("sample", 8001)
    assert result.status == "accepted" and "not confirmed" in result.detail
    assert [c[0] if isinstance(c, tuple) else c for c in smtp.calls] == [
        "connect", "ehlo", "starttls", "ehlo", "login", "send", "close"]
    context = smtp.calls[2][1]["context"]
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    _, message, envelope = smtp.calls[-2]
    assert envelope["to_addrs"] == ["one@example.com", "two@example.com"]
    assert "one@example.com" not in message.as_string() and "synthetic-password" not in message.as_string()
    assert "http://127.0.0.1:8001/" in message.get_content()
    assert "synthetic-password" not in repr(mail.load_settings("sample"))


def test_implicit_tls_and_unauthenticated_relay(configured, smtp):
    configured.write_text(configured.read_text().replace('username = "mailer"', 'security = "tls"'))
    assert mail.send_test("sample", 8001).status == "accepted"
    assert smtp.calls[0][1][1] == 465 and smtp.calls[0][2]["context"].check_hostname
    assert not any(isinstance(c, tuple) and c[0] in {"starttls", "login"} for c in smtp.calls)


@pytest.mark.parametrize("exception, status", [
    (TimeoutError("synthetic-password"), "uncertain"),
    (smtplib.SMTPServerDisconnected("private response"), "uncertain"),
    (smtplib.SMTPDataError(550, b"private response"), "failed"),
    (smtplib.SMTPRecipientsRefused({"one@example.com": (550, b"private response")}), "failed"),
])
def test_submission_failures_are_not_retried_or_leaked(configured, smtp, exception, status):
    smtp.error = exception
    result = mail.send_test("sample", 8001)
    assert result.status == status
    assert "private response" not in result.detail and "synthetic-password" not in result.detail
    assert sum(isinstance(c, tuple) and c[0] == "send" for c in smtp.calls) == 1
    assert smtp.calls[-1] == "close"


def test_partial_acceptance(configured, smtp):
    smtp.refused = {"two@example.com": (550, b"refused")}
    assert mail.send_test("sample", 8001).status == "partial"


def test_tls_failure_never_logs_in_or_submits(configured, smtp, monkeypatch):
    def fail(**kwargs):
        raise smtplib.SMTPNotSupportedError("private response")
    monkeypatch.setattr(smtp, "starttls", fail)
    assert mail.send_test("sample", 8001).status == "failed"
    assert not any(isinstance(c, tuple) and c[0] in {"login", "send"} for c in smtp.calls)


@pytest.mark.parametrize("extra", [
    'port = true', 'port = 0', 'timeout_seconds = 0', 'security = "plain"',
    'unknown_secret = "private"',
])
def test_invalid_settings_make_no_connection(configured, smtp, extra):
    configured.write_text(configured.read_text() + extra + "\n")
    with pytest.raises(ValueError):
        mail.send_test("sample", 8001)
    assert smtp.calls == []


@pytest.mark.parametrize("address", ['a@example.com\r\nBcc: b@example.com', 'Name <a@example.com>', '', 'a@b,other@c'])
def test_header_injection_and_address_lists_are_refused(address):
    with pytest.raises(ValueError):
        mail._address(address)


def test_disabled_missing_credentials_and_repository_settings(configured, smtp):
    password = configured.parent / "secrets" / "smtp_password.txt"
    password.unlink()
    with pytest.raises(ValueError):
        mail.send_test("sample", 8001)
    configured.write_text('[smtp]\nenabled = false\n')
    assert mail.send_test("sample", 8001).status == "disabled"
    (configured.parent / ".git").mkdir()
    with pytest.raises(ValueError, match="outside repositories"):
        mail.send_test("sample", 8001)
    assert smtp.calls == []


def test_missing_settings_send_nothing(tmp_path, monkeypatch, smtp):
    monkeypatch.setenv(paths.ENV, str(tmp_path))
    assert mail.send_test("sample", 8001).status == "disabled"
    assert smtp.calls == []


def test_notification_preferences_are_explicit_and_strict(configured):
    assert mail.load_settings("sample").reports == ()
    configured.write_text(configured.read_text() + 'decisions = true\nreports = ["daily", "weekly", "monthly"]\n')
    settings = mail.load_settings("sample")
    assert settings.decisions and settings.reports == ("daily", "weekly", "monthly")
    configured.write_text(configured.read_text().replace('"monthly"', '"hourly"'))
    with pytest.raises(ValueError):
        mail.load_settings("sample")


def test_login_disconnect_is_reported_as_login_failure(configured, smtp, monkeypatch):
    def disconnected(*args):
        raise smtplib.SMTPServerDisconnected("private response")
    monkeypatch.setattr(smtp, "login", disconnected)
    result = mail.send_test("sample", 8001)
    assert result.status == "failed" and "login" in result.detail and not result.retryable
    assert "private response" not in result.detail
