"""SMTP notification transport (FINAL-03, D60). No model, evidence, or approval authority.

Settings are per system, outside repositories; the worker supplies fixed summaries and decision notices.
TLS is mandatory. A timeout during submission is uncertain and is never retried here.
"""

from __future__ import annotations

import re
import smtplib
import ssl
import tomllib
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

from product import paths


@dataclass(frozen=True)
class SMTPSettings:
    host: str
    port: int
    security: str
    sender: str = field(repr=False)
    recipients: tuple[str, ...] = field(repr=False)
    username: str = field(repr=False)
    password: str = field(repr=False)
    timeout_seconds: int = 10
    decisions: bool = False
    reports: tuple[str, ...] = ()


@dataclass(frozen=True)
class Delivery:
    status: str
    detail: str
    retryable: bool = False


def _private_file(path: Path, root: Path, limit: int) -> str:
    resolved = path.resolve()
    if not resolved.is_relative_to(root) or any((p / ".git").exists() for p in (resolved, *resolved.parents)):
        raise ValueError("SMTP settings and credentials must stay in the private folder, outside repositories.")
    with resolved.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("An SMTP settings or credential file is too large.")
    return raw.decode("utf-8")


def _address(value: object) -> str:
    # Deliberately accept only a plain ASCII mailbox, never display names or header fragments.
    if (type(value) is not str or len(value) > 254
            or not re.fullmatch(r"[A-Za-z0-9_+.!#$%&'*=/^`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", value)
            or value.startswith(".") or ".." in value or ".@" in value):
        raise ValueError("SMTP addresses must be plain ASCII mailboxes without display names.")
    return value


def load_settings(system: str) -> SMTPSettings | None:
    """Absent or explicitly disabled settings send nothing. Errors never include private values."""
    if not paths.SYSTEM_NAME.fullmatch(system):
        raise ValueError("Name an attached system with a short lowercase name.")
    root = paths.config_dir().resolve()
    folder = root / "systems" / system
    try:
        raw = _private_file(folder / "notifications.toml", root, 16384)
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError):
        raise ValueError("SMTP settings could not be read.") from None
    try:
        data = tomllib.loads(raw)
    except ValueError:
        raise ValueError("notifications.toml must contain valid TOML.") from None
    if set(data) != {"smtp"} or type(data["smtp"]) is not dict:
        raise ValueError("notifications.toml must contain only an smtp table.")
    table = data["smtp"]
    if set(table) - {"enabled", "host", "port", "security", "sender", "recipients", "username", "timeout_seconds", "decisions", "reports"}:
        raise ValueError("The smtp table contains an unknown setting.")
    if type(table.get("enabled", False)) is not bool:
        raise ValueError("SMTP enabled must be true or false.")
    if not table.get("enabled", False):
        return None
    host = table.get("host")
    if type(host) is not str or len(host) > 253 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", host):
        raise ValueError("SMTP host must be a hostname or IPv4 address, without a URL or port.")
    security = table.get("security", "starttls")
    if security not in ("starttls", "tls"):
        raise ValueError("SMTP security must be starttls or tls; plaintext is not supported.")
    port = table.get("port", 587 if security == "starttls" else 465)
    timeout = table.get("timeout_seconds", 10)
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("SMTP port must be an integer from 1 to 65535.")
    if type(timeout) is not int or not 1 <= timeout <= 30:
        raise ValueError("SMTP timeout_seconds must be an integer from 1 to 30.")
    recipients = table.get("recipients")
    if type(recipients) is not list or not 1 <= len(recipients) <= 20:
        raise ValueError("SMTP recipients must list between 1 and 20 mailboxes.")
    sender = _address(table.get("sender"))
    addresses = tuple(dict.fromkeys(_address(item) for item in recipients))
    username = table.get("username", "")
    if type(username) is not str or len(username) > 254 or any(ord(c) < 32 or ord(c) == 127 for c in username):
        raise ValueError("SMTP username must be a single line of at most 254 characters.")
    password = ""
    if username:
        try:
            password = _private_file(folder / "secrets" / "smtp_password.txt", root, 4096).rstrip("\r\n")
        except (OSError, UnicodeError):
            raise ValueError("SMTP authentication needs a readable secrets/smtp_password.txt file.") from None
        if not password or any(ord(c) < 32 or ord(c) == 127 for c in password):
            raise ValueError("SMTP password must be one nonempty line.")
    decisions = table.get("decisions", False)
    reports = table.get("reports", [])
    if type(decisions) is not bool:
        raise ValueError("SMTP decisions must be true or false.")
    if type(reports) is not list or any(type(item) is not str or item not in ("daily", "weekly", "monthly") for item in reports):
        raise ValueError("SMTP reports must list daily, weekly or monthly.")
    return SMTPSettings(host, port, security, sender, addresses, username, password, timeout, decisions, tuple(dict.fromkeys(reports)))


def send_summary(settings: SMTPSettings, subject: str, body: str, key: str) -> Delivery:
    """Send trusted code's bounded, aggregate-only content with a stable message ID."""
    import hashlib
    message = EmailMessage()
    message["From"] = settings.sender
    message["To"] = "undisclosed-recipients:;"
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = f"<{hashlib.sha256(key.encode()).hexdigest()}@bounded-response.invalid>"
    message.set_content(body)
    return _deliver(settings, message)


def send_test(system: str, port: int) -> Delivery:
    """Send one fixed message. The operator chooses recipients in private settings, never in browser input."""
    settings = load_settings(system)
    if settings is None:
        return Delivery("disabled", "SMTP is disabled or not configured; no email was sent.")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("The attached system needs a valid dashboard port.")
    message = EmailMessage()
    message["From"] = settings.sender
    message["To"] = "undisclosed-recipients:;"
    message["Subject"] = "Bounded Response: test notification"
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid(domain="bounded-response.invalid")
    message.set_content(f"This is a test notification for {system}. No decision is requested.\n\n"
                        f"Dashboard: http://127.0.0.1:{port}/\n"
                        "Open this link on the computer running Bounded Response, or use your SSH tunnel.\n"
                        "Notifications never approve a request.\n")
    return _deliver(settings, message)


def _deliver(settings: SMTPSettings, message: EmailMessage) -> Delivery:
    client: smtplib.SMTP | None = None
    submitting = False
    authenticating = False
    try:
        context = ssl.create_default_context()
        if settings.security == "tls":
            client = smtplib.SMTP_SSL(settings.host, settings.port, timeout=settings.timeout_seconds, context=context)
        else:
            client = smtplib.SMTP(settings.host, settings.port, timeout=settings.timeout_seconds)
            client.ehlo()
            client.starttls(context=context)
        client.ehlo()
        if settings.username:
            authenticating = True
            client.login(settings.username, settings.password)
            authenticating = False
        submitting = True
        refused = client.send_message(message, from_addr=settings.sender, to_addrs=list(settings.recipients))
        if refused:
            return Delivery("partial", "SMTP accepted the message for some recipients and refused others; no retry was made.")
        return Delivery("accepted", "SMTP accepted the message for all recipients; inbox delivery is not confirmed.")
    except smtplib.SMTPAuthenticationError:
        return Delivery("failed", "SMTP authentication failed; check the private credentials.")
    except smtplib.SMTPRecipientsRefused:
        return Delivery("failed", "SMTP refused all recipients; check recipient settings.")
    except (smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as error:
        return Delivery("failed", "SMTP refused the message; check the sender and recipient settings.", 400 <= error.smtp_code < 500)
    except (OSError, smtplib.SMTPException, ValueError):
        if submitting:
            return Delivery("uncertain", "SMTP submission was interrupted; acceptance is unknown. No retry was made.")
        if authenticating:
            return Delivery("failed", "SMTP login was interrupted; check the account and App Password.")
        return Delivery("failed", "SMTP connection or TLS negotiation failed; no message was submitted.", True)
    finally:
        if client is not None:
            try:
                client.close()
            except OSError:
                pass  # Closing a socket doesn't change the server's recorded acceptance.
