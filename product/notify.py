"""Notifications that only notify (FINAL-03, D60): a person who isn't watching hears that something happened.

When a request waits, an automatic action ran, a control failed its verification, an incident was escalated, the
instance stopped or was disabled, or a record's chain broke (and, FINAL-04, when the watch stalled, the store can't be
written, the day's model budget is spent or an instance stopped without a clean stop), each channel the system's
`[notify]` table sets up hears of it: a webhook (JSON, signed with a key in the private folder), email over SMTP, or a
desktop notification on this computer. Each one says what happened, in Bounded Response's own words, and links to the
dashboard on loopback.

What a notification never does or carries, by construction:

- It answers nothing. Requests are answered only from a dashboard, the terminal or the hub (D39), so a notification
  holds no grant, no token and no button that acts; its one link is the dashboard's loopback address.
- No evidence. Its words are built here from fixed sentences, the catalog's action names and Bounded Response's own
  identifiers (`OP-`, `INC-`): never a target, an event's field, a log line, the model's text or a scenario's label,
  so a notification that leaks shows nothing of the system's data, and a real system's evidence never leaves in one.
- No secret. The webhook's key and the SMTP password stay in files in the private folder; a view of the channels
  shows each one's kind and host, never its path, query, key or password.

Notifications are batched (`batch_seconds`: what happens close together goes in one message) and rate-limited
(`per_hour` messages a channel in any hour; what is held goes in the next one allowed, counted when there are too many
to list). A send that fails is tried again at the next batch, at most three times, and the view says so. Every send
has a timeout and runs on the notifier's own thread, so a slow channel never holds the watch.

The email channel may also send reports (`reports` in `[notify.email]`): a daily, weekly or monthly summary of a
complete UTC period, from the day's counts only (how many flags, anomalies and requests, how each request ended, and
the model's calls and tokens), never a rule's name, a target or an event's text. webapp/notify.py keeps their schedule
in the store, so a restart neither skips a period nor sends one twice.

A forged notification, one that sends an operator elsewhere, is the threat this answers with: a webhook's body is
signed (`X-Bounded-Signature: t=<unix seconds>,v1=<HMAC-SHA256 of "<t>.<body>">`, with the key only the receiver and
this computer hold), every link is to `127.0.0.1`, and an operator answers only on a page they open themselves.

Standard library only: `bounded-agent check` reads the settings before Bounded Response's packages are installed.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import re
import smtplib
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urlparse

# What a notification can say happened, with its title. FINAL-03's first seven; FINAL-04's (the watch watched) after.
KINDS: dict[str, str] = {
    "request_waiting": "A request waits for a person",
    "automatic_action": "An automatic action ran",
    "verification_failed": "A control failed its verification",
    "escalated": "An incident was escalated to a person",
    "stopped": "The instance stopped",
    "disabled": "The instance was disabled",
    "chain_broken": "A record's chain is broken",
    "not_answering": "The instance stopped without a clean stop",
    "watch_stalled": "The watch stalled",
    "store_unwritable": "The store can't be written",
    "budget_spent": "The day's model budget is spent",
    "test": "A test notification",
}
CHANNELS = ("webhook", "email", "desktop")
# (default, lowest, highest)
LIMITS = {"batch_seconds": (30, 5, 600), "per_hour": (12, 1, 120)}
SECURITY = ("starttls", "tls", "none")
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
TIMEOUT = 10.0       # seconds, for each send
MAX_TRIES = 3        # a batch that fails this often is dropped, and the view says so
MAX_QUEUED = 100     # held notifications; more are counted, not kept
MAX_LISTED = 10      # notifications listed in one message; the rest are counted
MAX_WORDS = 300
SIGNATURE_HEADER = "X-Bounded-Signature"
ANSWER_NOTE = ("This notification answers nothing. Open your dashboard yourself, on this computer, to answer a "
               "request: Bounded Response's links are always to 127.0.0.1.")
_ID = re.compile(r"^(?:INC|OP|DEC|AUD|RBK|RPR)-[A-Z0-9-]{1,40}$")
_SAFE_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
REPORTS = ("daily", "weekly", "monthly")
# A report's lines: each a day's count (product/trends.py's names), summed over the period. Rules and series are summed
# into one count each, so no rule's or series' name leaves in a report.
REPORT_LINES = (("flags", "Flags raised"), ("anomalies", "Anomalies in the counters"),
                ("ended:automatic", "Requests that ran automatically"), ("ended:approved", "Requests approved"),
                ("ended:rejected", "Requests rejected"), ("ended:expired", "Requests expired unanswered"),
                ("ended:recommendation", "Recommendations"), ("ended:denied", "Requests denied by the Policy Gate"),
                ("model:calls", "Model calls"), ("model:tokens", "Model tokens"))


# ----- settings -----

@dataclass(frozen=True)
class Webhook:
    url: str
    key_file: Path


@dataclass(frozen=True)
class Email:
    host: str
    port: int
    security: str
    sender: str
    recipients: tuple[str, ...]
    user: str | None = None
    password_file: Path | None = None
    reports: tuple[str, ...] = ()  # of REPORTS


@dataclass(frozen=True)
class NotifySettings:
    """The `[notify]` table: which channels, which kinds, and how they are batched and limited. Empty: no channel."""
    webhook: Webhook | None = None
    email: Email | None = None
    desktop: bool = False
    events: tuple[str, ...] = tuple(kind for kind in KINDS if kind != "test")
    batch_seconds: int = LIMITS["batch_seconds"][0]
    per_hour: int = LIMITS["per_hour"][0]

    def channels(self) -> list[str]:
        return [name for name in CHANNELS if (getattr(self, name) if name != "desktop" else self.desktop)]


def private_file(value: Any, base: Path, what: str, private: Path) -> Path:
    """A secret's file: relative paths resolve beside the settings, and it must be in the private folder."""
    if type(value) is not str or not 1 <= len(value) <= 500:
        raise ValueError(f"[notify] {what} must name a file.")
    path = Path(value).expanduser()
    path = (path if path.is_absolute() else base / path).resolve()
    try:
        path.relative_to(private.resolve())
    except ValueError:
        raise ValueError(f"[notify] {what} must be a file in the private folder, as every secret is.") from None
    return path


def check_url(value: Any, what: str) -> str:
    """HTTPS, or HTTP to this computer only; no credentials in it, no fragment. A path and a query are kept (a
    service's webhook address may carry its own token there), and shown to no one."""
    if type(value) is not str or not 1 <= len(value) <= 2048:
        raise ValueError(f"{what} must be a URL.")
    parsed = urlparse(value)
    try:
        port = parsed.port
    except ValueError:
        raise ValueError(f"{what} has an invalid port.") from None
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname or port == 0 or parsed.username
            or parsed.password or parsed.fragment or any(ord(char) < 33 for char in value)):
        raise ValueError(f"{what} must be an http(s) URL without credentials or a fragment.")
    if parsed.scheme == "http" and parsed.hostname not in LOOPBACK_HOSTS:
        raise ValueError(f"{what} must use HTTPS unless it is on this computer (127.0.0.1): nothing leaves in "
                         "plain text.")
    return value


def shown(url: str) -> str:
    """A URL as a view shows it: its scheme and host, never its path or query (where a token may be)."""
    parsed = urlparse(url)
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{parsed.hostname}{port}"


def loopback(host: str) -> bool:
    if host in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _address(value: Any, what: str) -> str:
    if type(value) is not str or not 3 <= len(value) <= 254 or not re.fullmatch(r"[^@\s<>,;\"]+@[^@\s<>,;\"]+", value):
        raise ValueError(f"[notify.email] {what} must be one email address.")
    return value


def _host(value: Any, what: str) -> str:
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9.:\-\[\]]{1,253}", value):
        raise ValueError(f"[notify.{what}] host must be a host name or an address.")
    return value.strip("[]")


def _limit(table: Mapping[str, Any], key: str) -> int:
    default, lowest, highest = LIMITS[key]
    value = table.get(key, default)
    if type(value) is not int or not lowest <= value <= highest:
        raise ValueError(f"[notify] {key} must be a whole number from {lowest} to {highest}.")
    return value


def parse(table: Any, base: Path, private: Path) -> NotifySettings:
    """The `[notify]` table, strictly: an unknown key, a wrong type, a value out of range or a secret outside the
    private folder is refused, never guessed at."""
    if type(table) is not dict:
        raise ValueError("[notify] must be a table.")
    unknown = set(table) - set(LIMITS) - {"events", *CHANNELS}
    if unknown:
        raise ValueError(f"[notify] has unknown keys: {', '.join(sorted(unknown))}.")
    events = table.get("events", list(NotifySettings.events))
    if (type(events) is not list or not events or len(events) > len(KINDS)
            or any(type(kind) is not str or kind not in KINDS or kind == "test" for kind in events)):
        raise ValueError("[notify] events lists what to notify of: " + ", ".join(k for k in KINDS if k != "test") + ".")
    webhook = email = None
    if "webhook" in table:
        part = table["webhook"]
        if type(part) is not dict or set(part) != {"url", "key_file"}:
            raise ValueError("[notify.webhook] has exactly url and key_file.")
        webhook = Webhook(check_url(part["url"], "[notify.webhook] url"),
                          private_file(part["key_file"], base, "webhook key_file", private))
    if "email" in table:
        part = table["email"]
        allowed = {"host", "port", "security", "sender", "recipients", "user", "password_file", "reports"}
        if type(part) is not dict or set(part) - allowed or not {"host", "sender", "recipients"} <= set(part):
            raise ValueError("[notify.email] has host, sender and recipients, and may have port, security, user, "
                             "password_file and reports.")
        host = _host(part["host"], "email")
        security = part.get("security", "starttls")
        if security not in SECURITY:
            raise ValueError("[notify.email] security is starttls, tls or none.")
        if security == "none" and not loopback(host):
            raise ValueError("[notify.email] security none is only for a relay on this computer (127.0.0.1): "
                             "nothing leaves in plain text.")
        port = part.get("port", {"starttls": 587, "tls": 465, "none": 25}[security])
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("[notify.email] port must be 1-65535.")
        recipients = part["recipients"]
        if type(recipients) is not list or not 1 <= len(recipients) <= 10:
            raise ValueError("[notify.email] recipients lists one to ten addresses.")
        user = part.get("user")
        if user is not None and (type(user) is not str or not 1 <= len(user) <= 254):
            raise ValueError("[notify.email] user must be a user name.")
        if (user is None) != ("password_file" not in part):
            raise ValueError("[notify.email] user and password_file come together.")
        reports = part.get("reports", [])
        if (type(reports) is not list or len(set(map(str, reports))) != len(reports)
                or any(type(kind) is not str or kind not in REPORTS for kind in reports)):
            raise ValueError("[notify.email] reports lists daily, weekly or monthly, each at most once.")
        email = Email(host, port, security, _address(part["sender"], "sender"),
                      tuple(_address(item, "recipients") for item in recipients), user,
                      private_file(part["password_file"], base, "email password_file", private)
                      if "password_file" in part else None, tuple(kind for kind in REPORTS if kind in reports))
    desktop = False
    if "desktop" in table:
        if table["desktop"] not in ({}, {"on": True}, {"on": False}):
            raise ValueError("[notify.desktop] is an empty table, or has on = true or false.")
        desktop = table["desktop"].get("on", True)
    return NotifySettings(webhook=webhook, email=email, desktop=desktop, events=tuple(events),
                          batch_seconds=_limit(table, "batch_seconds"), per_hour=_limit(table, "per_hour"))


# ----- what a notification says -----

@dataclass(frozen=True)
class Note:
    """One thing that happened, in Bounded Response's own words."""
    kind: str
    words: str
    at: str
    incident_id: str | None = None
    key: str | None = None  # what makes two of a kind the same thing (a request's ID), so it is said once

    def view(self) -> dict[str, Any]:
        return {"kind": self.kind, "title": KINDS[self.kind], "words": self.words, "at": self.at,
                **({"incident_id": self.incident_id} if self.incident_id else {})}


def plain(text: Any, limit: int = MAX_WORDS) -> str:
    """Printable text on one line, at most `limit` characters."""
    cleaned = "".join(char if char.isprintable() else " " for char in str(text))
    cleaned = " ".join(cleaned.split())
    return cleaned if len(cleaned) <= limit else cleaned[:limit - 1] + "…"


def ident(value: Any) -> str | None:
    """One of Bounded Response's own identifiers, or None: nothing else of a record goes in a notification."""
    return value if type(value) is str and _ID.fullmatch(value) else None


def name(value: Any) -> str | None:
    """An action's catalog name (`rate_limit_logins`), or None."""
    return value if type(value) is str and _SAFE_NAME.fullmatch(value) else None


def note(kind: str, words: str, *, incident_id: Any = None, key: Any = None, now: datetime | None = None) -> Note:
    if kind not in KINDS:
        raise ValueError("Unknown notification kind.")
    at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
    return Note(kind, plain(words), at, ident(incident_id), plain(key, 120) if key else None)


def payload(system: str, link: str | None, notes: list[Note], more: int, version: str) -> dict[str, Any]:
    """The webhook's body: what happened, the dashboard's loopback link, and that it answers nothing."""
    return {"source": "bounded-response", "version": version, "system": system,
            "sent_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "link": link, "notifications": [item.view() for item in notes[:MAX_LISTED]],
            "more": more + max(0, len(notes) - MAX_LISTED), "note": ANSWER_NOTE}


def text(system: str, link: str | None, notes: list[Note], more: int) -> tuple[str, str]:
    """An email's subject and body, and a desktop notification's title and words, from the same lines."""
    extra = more + max(0, len(notes) - MAX_LISTED)
    subject = (f"Bounded Response: {system}: {KINDS[notes[0].kind]}" if len(notes) == 1 and not extra
               else f"Bounded Response: {system}: {len(notes) + more} notifications")
    lines = [f"- {item.at} {KINDS[item.kind]}: {item.words}" for item in notes[:MAX_LISTED]]
    if extra:
        lines.append(f"- and {extra} more: see the dashboard")
    lines += ["", f"Dashboard: {link}" if link else "Dashboard: bounded-agent dashboard", "", ANSWER_NOTE]
    return plain(subject, 200), "\n".join(lines)


def period(kind: str, today: date) -> tuple[date, date]:
    """The latest complete UTC period of a report's kind before `today`: its first day, and the day after its last.
    A week runs Monday to Sunday; a month is a calendar month."""
    if kind == "daily":
        return today - timedelta(days=1), today
    if kind == "weekly":
        end = today - timedelta(days=today.weekday())
        return end - timedelta(days=7), end
    if kind == "monthly":
        end = today.replace(day=1)
        return (end - timedelta(days=1)).replace(day=1), end
    raise ValueError("A report is daily, weekly or monthly.")


def report_span(start: date, end: date) -> str:
    """A period's UTC days as a report names them: one day, or its first and last."""
    last = end - timedelta(days=1)
    return start.isoformat() if start >= last else f"{start.isoformat()} to {last.isoformat()}"


def report_text(system: str, link: str | None, kind: str, daily: Mapping[str, Mapping[str, int]], start: date,
                end: date, *, test: bool = False, snapshot: datetime | None = None) -> tuple[str, str]:
    """A report's subject and body: the period's counts, summed from each day's (product/trends.py's names), and
    nothing else of the system. `test` marks one sent by hand (`notify <system> report`); `snapshot` one of the day so
    far, which says so."""
    totals: dict[str, int] = {}
    for day, counts in daily.items():
        if start.isoformat() <= day < end.isoformat():
            for key, value in counts.items():
                name = "flags" if key.startswith("flag:") else "anomalies" if key.startswith("anomaly:") else key
                if type(value) is int and value > 0:
                    totals[name] = totals.get(name, 0) + value
    span = report_span(start, end)
    subject = (("Test: " if test else "") + f"Bounded Response: {system}: {kind} report, {span} (UTC)")
    lines = [f"What {system}'s instance recorded on {span} (UTC days)"
             + (f", so far: the day isn't over (at {snapshot.astimezone(timezone.utc).isoformat(timespec='seconds')})."
                if snapshot else "."), ""]
    lines += [f"- {words}: {totals.get(name, 0)}" for name, words in REPORT_LINES]
    lines += ["", "These are counts of what was recorded. A day the instance didn't run counts nothing, so a zero "
              "doesn't prove that nothing happened."]
    if test:
        lines += ["This report was asked for by hand; the reports on their schedule are unchanged."]
    lines += ["", f"Dashboard: {link}" if link else "Dashboard: bounded-agent dashboard", "", ANSWER_NOTE]
    return plain(subject, 200), "\n".join(lines)


def sign(key: bytes, body: bytes, at: int | None = None) -> str:
    """The webhook's signature header value: `t=<unix seconds>,v1=<hex HMAC-SHA256 of "<t>.<body>">`."""
    stamp = int(at if at is not None else time.time())
    digest = hmac.new(key, f"{stamp}.".encode("ascii") + body, hashlib.sha256).hexdigest()
    return f"t={stamp},v1={digest}"


def verify(key: bytes, body: bytes, header: str, *, now: float | None = None, tolerance: int = 300) -> bool:
    """A receiver's check of a signed body (documented in docs/reference/notifications.md): the signature matches and
    is at most `tolerance` seconds old."""
    parts = dict(part.split("=", 1) for part in header.split(",") if "=" in part)
    try:
        stamp = int(parts["t"])
    except (KeyError, ValueError):
        return False
    if abs((now if now is not None else time.time()) - stamp) > tolerance:
        return False
    expected = hmac.new(key, f"{stamp}.".encode("ascii") + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), parts.get("v1", "").encode("utf-8", "surrogatepass"))


def read_secret(path: Path) -> str:
    """A secret's file: its first line. Its value is never printed or returned in a view."""
    try:
        with Path(path).open("rb") as source:
            raw = source.read(4097)
    except OSError as error:
        raise ValueError(f"its secret's file can't be read ({type(error).__name__})") from None
    found = raw.decode("utf-8-sig", errors="replace").strip().splitlines()
    if len(raw) > 4096 or not found or len(found[0].strip()) < 16:
        raise ValueError("its secret's file must hold one line of at least 16 characters")
    return found[0].strip()


# ----- the channels -----

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A webhook goes where it was set up to go, never where a redirect points."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def send_webhook(channel: Webhook, body: bytes) -> None:
    key = read_secret(channel.key_file).encode("utf-8")
    request = urllib.request.Request(channel.url, data=body, method="POST", headers={
        "Content-Type": "application/json", "User-Agent": "bounded-response", SIGNATURE_HEADER: sign(key, body)})
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(request, timeout=TIMEOUT) as reply:
            status = reply.status
    except urllib.error.HTTPError as error:
        raise ValueError(f"the webhook answered {error.code}") from None
    except (OSError, ValueError) as error:
        raise ValueError(f"the webhook can't be reached ({type(error).__name__})") from None
    if not 200 <= status < 300:
        raise ValueError(f"the webhook answered {status}")


def send_email(channel: Email, subject: str, body: str) -> None:
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = subject, channel.sender, ", ".join(channel.recipients)
    message["Date"], message["Message-ID"] = formatdate(usegmt=True), make_msgid(domain="bounded-response.invalid")
    message.set_content(body)
    context = ssl.create_default_context()
    try:
        if channel.security == "tls":
            client: smtplib.SMTP = smtplib.SMTP_SSL(channel.host, channel.port, timeout=TIMEOUT, context=context)
        else:
            client = smtplib.SMTP(channel.host, channel.port, timeout=TIMEOUT)
        with client:
            if channel.security == "starttls":
                client.starttls(context=context)
            if channel.user is not None and channel.password_file is not None:
                client.login(channel.user, read_secret(channel.password_file))
            client.send_message(message)
    except (smtplib.SMTPException, OSError) as error:
        raise ValueError(f"the mail server refused or can't be reached ({type(error).__name__})") from None


# Windows: a toast, through Windows PowerShell's own registration. The script is fixed: the title and the words reach
# it in environment variables and are escaped as XML there, so no text of a notification is ever run.
WINDOWS_TOAST = (
    "$ErrorActionPreference='Stop';"
    "[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]|Out-Null;"
    "[Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom.XmlDocument,ContentType=WindowsRuntime]|Out-Null;"
    "$t=[Security.SecurityElement]::Escape($env:BRA_NOTIFY_TITLE);$b=[Security.SecurityElement]::Escape($env:BRA_NOTIFY_BODY);"
    "$x=New-Object Windows.Data.Xml.Dom.XmlDocument;"
    "$x.LoadXml(\"<toast><visual><binding template='ToastGeneric'><text>$t</text><text>$b</text></binding></visual></toast>\");"
    "$a='{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
    "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($a).Show("
    "[Windows.UI.Notifications.ToastNotification]::new($x))")


def desktop_command(title: str, body: str, platform: str | None = None) -> tuple[list[str], dict[str, str] | None]:
    """The fixed command that shows one desktop notification, and the environment it needs: never a shell."""
    platform = platform or sys.platform
    if platform.startswith("win"):
        return (["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                 WINDOWS_TOAST], {**os.environ, "BRA_NOTIFY_TITLE": title, "BRA_NOTIFY_BODY": body})
    if platform == "darwin":  # macOS is expected to work, and untested (D86)
        return (["osascript", "-e", "on run argv", "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
                 "-e", "end run", title, body], None)
    return ["notify-send", "--app-name=Bounded Response", "--", title, body], None


def send_desktop(title: str, body: str) -> None:
    command, environment = desktop_command(title, body)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
    try:
        done = subprocess.run(command, env=environment, timeout=TIMEOUT + 5, capture_output=True, check=False,
                              creationflags=flags)
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f"the desktop can't show it ({type(error).__name__})") from None
    if done.returncode != 0:
        raise ValueError(f"the desktop can't show it (exit {done.returncode})")


# ----- the notifier -----

Sender = Callable[[str, list[Note], int], None]  # (channel, notes, how many more) -> None, or raises ValueError
Mailer = Callable[[str, str], None]  # a report's (subject, body) -> None, or raises ValueError


@dataclass
class ChannelState:
    sent: int = 0
    failed: int = 0
    dropped: int = 0
    last_sent_at: str | None = None
    last_error: str | None = None
    times: deque[float] = field(default_factory=deque)  # monotonic seconds of this hour's sends


class Notifier:
    """One system's notifications: kept, batched, rate-limited and sent on a thread of its own.

    `notify` never blocks and never raises: a step that notifies goes on whatever becomes of the notification.
    With no channel set up it keeps nothing. `send` replaces how the channels send, and `mail` how a report is sent,
    for tests."""

    def __init__(self, settings: NotifySettings, system: str, link: str | None = None, *,
                 send: Sender | None = None, mail: Mailer | None = None, clock: Callable[[], float] = time.monotonic,
                 version: str | None = None) -> None:
        self.settings, self.system, self.link = settings, system, link
        self.clock, self.version = clock, version or _version()
        self._send = send or self._send_channel
        self._mail = mail or self._send_report
        self.reports: dict[str, dict[str, Any]] = {}  # each kind's last report: its period, and when it went or why not
        self._lock = threading.Lock()
        self._queue: list[Note] = []
        self._more = 0
        self._first_at: float | None = None
        self._said: deque[str] = deque(maxlen=500)  # keys already notified, so a request is said once
        self._held: dict[str, tuple[list[Note], int, int]] = {}  # a channel's failed batch: notes, more, tries
        self.channels = {channel: ChannelState() for channel in settings.channels()}
        self._wake = threading.Event()
        self._stopping = False
        self._thread: threading.Thread | None = None

    # what the instance calls
    def on(self) -> bool:
        return bool(self.channels)

    def notify(self, kind: str, words: str, *, incident_id: Any = None, key: Any = None) -> bool:
        """Keep one notification for the next batch; False when no channel takes it (none set up, a kind not listed,
        or one already said)."""
        if not self.channels or kind not in self.settings.events:
            return False
        try:
            item = note(kind, words, incident_id=incident_id, key=key)
        except ValueError:
            return False
        with self._lock:
            if item.key is not None:
                said = f"{kind}:{item.key}"
                if said in self._said:
                    return False
                self._said.append(said)
            if len(self._queue) >= MAX_QUEUED:
                self._more += 1
            else:
                self._queue.append(item)
            if self._first_at is None:
                self._first_at = self.clock()
        self._wake.set()
        return True

    def start(self) -> None:
        if not self.channels or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="notifications", daemon=True)
        self._thread.start()

    def stop(self, *, flush: bool = True) -> None:
        """Send what is kept now (the instance's last words), then end the thread."""
        self._stopping = True
        self._wake.set()
        if self._thread is not None:
            self._thread.join(TIMEOUT * len(self.channels) + 5)
            self._thread = None
        if flush:
            self.flush(force=True)

    def test(self) -> dict[str, Any]:
        """`bounded-agent notify test`: one test notification through every channel now, and each channel's real
        outcome. It counts against `per_hour`, as any message does."""
        if not self.channels:
            return {"sent": [], "failed": [], "message": "No channel is set up: see the [notify] table."}
        item = note("test", f"A test notification from {self.system}'s instance. Nothing happened.")
        sent: list[str] = []
        failed: list[dict[str, str]] = []
        for channel in self.channels:
            outcome = self._deliver(channel, [item], 0)
            if outcome is None:
                sent.append(channel)
            else:
                failed.append({"channel": channel, "error": outcome})
        return {"sent": sent, "failed": failed,
                "message": ("Sent through " + ", ".join(sent) + "." if sent else "Nothing was sent.")
                + (" Not sent: " + "; ".join(f"{item['channel']}: {item['error']}" for item in failed) + "."
                   if failed else "")}

    def view(self) -> dict[str, Any]:
        """The channels as a page shows them: their kind and host, never a secret, a path or a query."""
        rows = []
        for channel, state in self.channels.items():
            to = {"webhook": shown(self.settings.webhook.url) if self.settings.webhook else None,
                  "email": (f"{self.settings.email.host}:{self.settings.email.port}, to "
                            f"{len(self.settings.email.recipients)} recipient(s)") if self.settings.email else None,
                  "desktop": "this computer"}[channel]
            rows.append({"channel": channel, "to": to, "sent": state.sent, "failed": state.failed,
                         "dropped": state.dropped, "last_sent_at": state.last_sent_at, "last_error": state.last_error})
        with self._lock:
            queued = len(self._queue) + self._more
        held = max((len(notes) + more for notes, more, _tries in list(self._held.values())), default=0)
        return {"on": bool(self.channels), "channels": rows, "queued": queued + held, "events": list(self.settings.events),
                "batch_seconds": self.settings.batch_seconds, "per_hour": self.settings.per_hour,
                "reports": [{"kind": kind, **self.reports.get(kind, {})} for kind in self.report_kinds()]}

    # reports (the email channel only)
    def report_kinds(self) -> tuple[str, ...]:
        return self.settings.email.reports if self.settings.email is not None and "email" in self.channels else ()

    def send_report(self, kind: str, subject: str, body: str, span: str, *, test: bool = False) -> tuple[str, str]:
        """One report by email now: ("sent", ...), ("held", why) when the hour's messages are spent (nothing was
        tried), or ("failed", why). A report counts against `per_hour`, as any message does; one sent by hand (`test`)
        isn't kept as its kind's last."""
        if self.settings.email is None or "email" not in self.channels:
            return "failed", "No email channel is set up: see the [notify] table."
        if not self._allowed("email"):
            return "held", f"the email channel sent its {self.settings.per_hour} messages this hour"
        outcome = self._attempt("email", lambda: self._mail(subject, body))
        at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if not test:
            self.reports[kind] = ({"period": span, "sent_at": at} if outcome is None
                                  else {"period": span, "failed_at": at, "error": outcome})
        return ("sent", f"Sent the {kind} report for {span} by email.") if outcome is None else ("failed", outcome)

    def _send_report(self, subject: str, body: str) -> None:
        if self.settings.email is not None:
            send_email(self.settings.email, subject, body)

    # the thread
    def _run(self) -> None:
        while not self._stopping:
            self._wake.wait(1.0)
            self._wake.clear()
            if self._stopping:
                return
            try:
                self.flush()
            except Exception:  # a notification never stops the instance
                pass

    def flush(self, *, force: bool = False) -> None:
        """Send the batch once its first notification is `batch_seconds` old (or now, with `force`), to each channel
        its hour allows; a channel that is held keeps it for its next batch."""
        with self._lock:
            due = self._first_at is not None and (force or self.clock() - self._first_at >= self.settings.batch_seconds)
            if due:
                notes, more = self._queue, self._more
                self._queue, self._more, self._first_at = [], 0, None
            else:
                notes, more = [], 0
        retry_due = force or due  # a held batch waits for the next batch's time, as new ones do
        for channel in self.channels:
            held = self._held.pop(channel, None)
            batch, extra, tries = held if held is not None and retry_due else ([], 0, 0)
            if held is not None and not retry_due:
                self._held[channel] = held
            batch, extra = batch + notes, extra + more
            if not batch:
                continue
            if not self._allowed(channel):
                self._keep(channel, batch, extra, tries)
                continue
            outcome = self._deliver(channel, batch, extra)
            if outcome is not None:
                if tries + 1 >= MAX_TRIES:
                    self.channels[channel].dropped += len(batch) + extra
                else:
                    self._keep(channel, batch, extra, tries + 1)

    def _keep(self, channel: str, notes: list[Note], more: int, tries: int) -> None:
        kept = notes[-MAX_QUEUED:]
        self._held[channel] = (kept, more + len(notes) - len(kept), tries)
        with self._lock:
            if self._first_at is None:
                self._first_at = self.clock()

    def _allowed(self, channel: str) -> bool:
        times, now = self.channels[channel].times, self.clock()
        while times and now - times[0] >= 3600:
            times.popleft()
        return len(times) < self.settings.per_hour

    def _deliver(self, channel: str, notes: list[Note], more: int) -> str | None:
        """One message to one channel; None once it went, else why not (never a secret)."""
        return self._attempt(channel, lambda: self._send(channel, notes, more))

    def _attempt(self, channel: str, send: Callable[[], None]) -> str | None:
        state = self.channels[channel]
        state.times.append(self.clock())
        try:
            send()
        except ValueError as error:
            state.failed += 1
            state.last_error = plain(error, 200)
            return state.last_error
        except Exception as error:  # an unexpected failure is said by its kind only
            state.failed += 1
            state.last_error = f"it failed ({type(error).__name__})"
            return state.last_error
        state.sent += 1
        state.last_sent_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        state.last_error = None
        return None

    def _send_channel(self, channel: str, notes: list[Note], more: int) -> None:
        if channel == "webhook" and self.settings.webhook is not None:
            body = json.dumps(payload(self.system, self.link, notes, more, self.version),
                              ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            send_webhook(self.settings.webhook, body)
        elif channel == "email" and self.settings.email is not None:
            send_email(self.settings.email, *text(self.system, self.link, notes, more))
        elif channel == "desktop":
            subject, lines = text(self.system, None, notes, more)
            first = lines.splitlines()[0][2:] if lines else ""
            extra = len(notes) + more - 1
            send_desktop(plain(subject, 120), plain(first + (f" (and {extra} more)" if extra > 0 else ""), 250))


def _version() -> str:
    try:
        from product import __version__
        return __version__
    except ImportError:  # the setup checker, before the packages are installed
        return "unknown"


def off(system: str = "") -> Notifier:
    """A notifier with no channel: it keeps and sends nothing."""
    return Notifier(NotifySettings(), system)
