"""Durable decision notifications and UTC calendar summaries, using trusted counts only."""

from __future__ import annotations

import asyncio
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from product import notifications
from product.agent_store import AgentStore

KEY = "email_delivery"
ID = re.compile(r"(?:OP|RBK|RPR|INC)-[A-Za-z0-9-]{1,64}\Z")


def period(kind: str, today: date) -> tuple[date, date]:
    """Most recently completed calendar period, end exclusive."""
    if kind == "daily":
        return today - timedelta(days=1), today
    if kind == "weekly":
        end = today - timedelta(days=today.weekday())
        return end - timedelta(days=7), end
    end = today.replace(day=1)
    return (end - timedelta(days=1)).replace(day=1), end


def format_report(daily: dict[str, dict[str, int]], start: date, end: date) -> str:
    totals: dict[str, int] = {}
    for day, counts in daily.items():
        if start.isoformat() <= day < end.isoformat():
            for key, value in counts.items():
                # Only fixed aggregate names leave the computer, never rule names or event text.
                name = "flags" if key.startswith("flag:") else "anomalies" if key.startswith("anomaly:") else key
                totals[name] = totals.get(name, 0) + value
    names = ("flags", "anomalies", "ended:automatic", "ended:approved", "ended:rejected", "ended:expired",
             "ended:denied", "ended:recommendation", "model:calls", "model:tokens")
    lines = [f"UTC period: {start} to {end} (end exclusive)."]
    lines.extend(f"{name}: {totals.get(name, 0)}" for name in names)
    lines.append("Counts reflect recorded activity only. Zero counts do not prove continuous monitoring.")
    return "\n".join(lines)


class EmailWorker:
    def __init__(self, store: AgentStore, system: str, port: int,
                 waiting: Callable[[], list[dict[str, Any]]], allowed: Callable[[], bool]) -> None:
        self.store, self.system, self.port = store, system, port
        self.waiting, self.allowed = waiting, allowed
        self.stopping = asyncio.Event()
        self.problem: str | None = None
        self.recovered = False
        self.task: asyncio.Task | None = None

    def state(self) -> dict[str, Any]:
        return self.store.get_setting(KEY, {"queue": {}, "periods": {}, "last_attempt": 0})

    def save(self, state: dict[str, Any]) -> bool:
        good = self.store.set_setting(KEY, state)
        if not good:
            self.problem = "Email delivery state could not be saved."
        return good

    def active(self, now: datetime) -> dict[str, dict[str, str]]:
        found = {}
        for item in self.waiting():
            request = item.get("action_id")
            if type(request) is not str or not ID.fullmatch(request):
                continue
            try:
                expires = datetime.fromisoformat(item["expires_at"])
                if expires.tzinfo is None or expires <= now:
                    continue
            except (KeyError, TypeError, ValueError):
                continue
            incident = item.get("incident_id", "")
            found[request] = {"expires": expires.isoformat(),
                              "incident": incident if type(incident) is str and ID.fullmatch(incident) else "unavailable"}
        return found

    def report(self, start: date, end: date) -> str | None:
        daily = self.store.daily(start.isoformat())
        if daily is None:
            return None
        return format_report(daily, start, end)

    async def tick(self, now: datetime | None = None) -> None:
        now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        if not self.allowed():
            return
        settings = await asyncio.to_thread(notifications.load_settings, self.system)
        if settings is None:
            return
        state = self.state()
        queue = state["queue"]
        state["problem"] = "Email queue is full (500 retained records)." if len(queue) >= 500 else None
        if not self.recovered:
            for entry in queue.values():
                if entry["status"] == "sending":
                    entry["status"] = "uncertain"
                    entry["detail"] = "The instance stopped during delivery; acceptance is unknown."
            if not self.save(state):
                return
            self.recovered = True
        active = self.active(now)
        # Retain decision IDs until well past every request's lifetime. Bound both pending and settled records.
        for key in list(queue):
            entry = queue[key]
            if entry["created"] < now.timestamp() - 90 * 86400 and entry["status"] != "sending":
                del queue[key]
        # Keep live request IDs for deduplication, while old completed records yield space to new work.
        for key in sorted(queue, key=lambda name: queue[name]["created"]):
            if len(queue) < 450:
                break
            entry = queue[key]
            if entry["status"] not in ("pending", "sending") and entry.get("request") not in active:
                del queue[key]
        for key, entry in queue.items():
            if entry["status"] == "pending" and entry["kind"] == "decision" and (
                    not settings.decisions or entry["request"] not in active):
                entry["status"] = "cancelled"
        if settings.decisions:
            for request, item in active.items():
                key = "decision:" + request
                if key not in queue and len(queue) < 500:
                    queue[key] = {"kind": "decision", "request": request, "status": "pending", "attempts": 0,
                                  "created": now.timestamp(), "next": 0}
        for kind in settings.reports:
            start, end = period(kind, now.date())
            previous = state["periods"].get(kind)
            if previous is None:
                # Enrollment establishes a cursor, so enabling email does not send historical reports.
                state["periods"][kind] = end.isoformat()
                continue
            if previous >= end.isoformat() or len(queue) >= 500:
                continue
            key = f"{kind}:{start}"
            queue.setdefault(key, {"kind": kind, "start": start.isoformat(), "end": end.isoformat(),
                                   "status": "pending", "attempts": 0, "created": now.timestamp(), "next": 0})
            state["periods"][kind] = end.isoformat()
        # Disabling a schedule cancels its backlog and resets enrollment.
        for kind in list(state["periods"]):
            if kind not in settings.reports:
                del state["periods"][kind]
        for entry in queue.values():
            if entry["status"] == "pending" and entry["kind"] != "decision" and entry["kind"] not in settings.reports:
                entry["status"] = "cancelled"
        state["problem"] = "Email queue is full (500 retained records)." if len(queue) >= 500 else None
        if not self.save(state) or now.timestamp() - state["last_attempt"] < 60:
            return
        pending = [(key, entry) for key, entry in queue.items() if entry["status"] == "pending" and entry["next"] <= now.timestamp()]
        pending.sort(key=lambda pair: (pair[1]["kind"] != "decision", pair[1]["created"]))
        if not pending:
            return
        key, entry = pending[0]
        if entry["kind"] == "decision":
            decision = active.get(entry["request"])
            if decision is None:
                return
            subject = "Bounded Response: needs your decision"
            body = (f"System: {self.system}\nRequest: {entry['request']}\nIncident: {decision['incident']}\n"
                    f"Expires: {decision['expires']}\nReview the current request in the dashboard.\n")
        else:
            summary = self.report(date.fromisoformat(entry["start"]), date.fromisoformat(entry["end"]))
            if summary is None:
                return
            subject = f"Bounded Response: {entry['kind']} report"
            body = f"System: {self.system}\n{summary}\nOnly the latest completed period is sent after downtime.\n"
        body += (f"\nDashboard: http://127.0.0.1:{self.port}/\n"
                 "Open on the computer running Bounded Response, or use your SSH tunnel.\n")
        if not self.allowed():
            return
        entry["status"] = "sending"
        entry["attempts"] += 1
        state["last_attempt"] = now.timestamp()
        if not self.save(state):
            return
        result = await asyncio.to_thread(notifications.send_summary, settings, subject, body, self.system + ":" + key)
        entry["status"], entry["detail"] = result.status, result.detail
        if result.retryable and entry["attempts"] < 3:
            entry["status"] = "pending"
            entry["next"] = now.timestamp() + 60 * 5 ** entry["attempts"]
        self.save(state)

    async def run(self) -> None:
        while not self.stopping.is_set():
            try:
                await self.tick()
            except Exception:
                self.problem = "Email processing failed; check private settings and delivery state."
                if self.allowed():
                    state = self.state()
                    state["problem"] = self.problem
                    self.save(state)
            try:
                await asyncio.wait_for(self.stopping.wait(), timeout=5)
            except TimeoutError:
                pass

    async def stop(self) -> None:
        self.stopping.set()
        if self.task is not None:
            await self.task
