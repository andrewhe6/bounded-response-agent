"""The terminal and hub's SMTP test, using only an attached system and private recipients."""

from typing import Callable

from bounded_agent import systems
from product import notifications


def status(system: str, say: Callable[[str], None] = print) -> int:
    import json
    from bounded_agent import agents, history
    try:
        if systems.load(system) is None:
            say("Name an attached system.")
            return 1
        rows = history._read(agents.runtime(system) / "agent.sqlite3",
                             "SELECT value FROM settings WHERE key = ?", ("email_delivery",))
        state = json.loads(rows[0][0]) if rows else {"queue": {}}
        entries = sorted(state["queue"].items(), key=lambda pair: pair[1]["created"], reverse=True)
        say(f"Email delivery: {len(entries)} retained records.")
        if state.get("problem"):
            say(state["problem"])
        for key, entry in entries[:20]:
            say(f"{key}: {entry['status']} ({entry['attempts']} attempts). {entry.get('detail', '')}")
        return 0
    except (ValueError, OSError, history.Unreadable):
        say("Email delivery state is unavailable; start the instance with this version first.")
        return 1


def test(system: str, say: Callable[[str], None] = print) -> int:
    try:
        record = systems.load(system)
        if record is None:
            say("Name an attached system (bounded-agent list).")
            return 1
        if type(record.port) is not int:
            say("Start the system's instance once to record its dashboard port.")
            return 1
        result = notifications.send_test(system, record.port)
    except (ValueError, OSError):
        say("SMTP test could not run: check the attached system and its private notifications.toml settings "
            "and secrets/smtp_password.txt. Settings and credentials must stay outside repositories.")
        return 1
    say(result.detail)
    return 0 if result.status == "accepted" else 1


def report(system: str, cadence: str | None, say: Callable[[str], None] = print, *, current: bool = False) -> int:
    """Send one TEST report from a read-only snapshot, without changing schedule state."""
    from datetime import datetime, timedelta, timezone
    from uuid import uuid4
    from bounded_agent import agents, history
    from product.email_worker import format_report, period

    if cadence not in ("daily", "weekly", "monthly"):
        say("Choose a report cadence: daily, weekly or monthly.")
        return 1
    if current and cadence != "daily":
        say("--current is supported only for daily reports.")
        return 1
    try:
        record = systems.load(system)
        if record is None or type(record.port) is not int or not 1 <= record.port <= 65535:
            say("Name an attached system whose dashboard port is recorded.")
            return 1
        settings = notifications.load_settings(system)
        if settings is None:
            say("SMTP is disabled or not configured; no email was sent.")
            return 1
        now = datetime.now(timezone.utc)
        start, end = (now.date(), now.date() + timedelta(days=1)) if current else period(cadence, now.date())
        rows = history._read(agents.runtime(system) / "agent.sqlite3",
                             "SELECT day, key, value FROM daily_counts WHERE day >= ? AND day < ?",
                             (start.isoformat(), end.isoformat()))
        daily: dict[str, dict[str, int]] = {}
        for day, key, value in rows:
            daily.setdefault(day, {})[key] = value
        summary = format_report(daily, start, end)
        if current:
            summary = (f"Current UTC day: {start}; snapshot at {now.isoformat(timespec="seconds")}. "
                       "Incomplete period (activity so far).\n" + summary.split("\n", 1)[1])
        body = (f"TEST: manually requested {cadence} report. Scheduled delivery is unchanged.\n"
                f"System: {system}\n{summary}\n\n"
                f"Dashboard: http://127.0.0.1:{record.port}/\n"
                "Open on the computer running Bounded Response, or use your SSH tunnel.\n")
        result = notifications.send_summary(settings, f"TEST: Bounded Response: {"current-day" if current else cadence} report", body,
                                            f"manual-report:{system}:{uuid4()}")
    except (ValueError, OSError, history.Unreadable):
        say("Report could not be sent: check private SMTP settings and the instance's readable activity store.")
        return 1
    say(result.detail)
    return 0 if result.status == "accepted" else 1
