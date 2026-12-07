"""The choices that change nothing (OPT-5, decision D82), as the watch carries them out: gather evidence, watch closer,
wait with a deadline, and escalate. None changes anything in the system: each changes only what Bounded Response
reads, how closely, and when it analyzes again. The server starts one on the Response agent's pick or the operator's
choice, within the pinned policy's limits (product/option_kinds.py); the watch keeps it, ends it by itself, and says
so in the log and on the incident. What is in force survives a restart in the store.

- **Gather evidence**: Bounded Response's own second look (`gather-`), which the server analyzes on a wider window
  and deeper reads. Once per incident.
- **Watch closer**: the flagged units' threshold rules count against a lower count until it ends
  (product/detection/rules.py), and the watch scans at its shortest interval meanwhile.
- **Wait with a deadline**: at the deadline, a second look (`wait-`); a new flag before it is new evidence, which the
  analysis it starts answers, and the wait ends.
- **Escalate**: flags of the escalated units wait for a person, with no analysis, until a person clears it.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from product.detection import rules
from product.watch_settle import activity
from product.watch_state import SECOND_LOOK, WatchState

OBSERVE_STATE = "observe_options"  # the store's setting that keeps what is in force
MAX_ESCALATED = 20


def _when(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if type(value) is str else None
    except ValueError:
        return None


def subjects(flags: list[dict[str, Any]]) -> list[str]:
    """What the flags are about (their client, account, host or address), for watching closer and escalation."""
    found = {activity(item)[1] for item in flags if item.get("event") is not None}
    return sorted(item for item in found if item)[:12]


class WatchObserve(WatchState):
    """The observe options and escalation in force, from one scan to the next."""

    def _observe_load(self) -> None:
        """What was in force before a restart; a watch closer that hasn't ended applies again."""
        saved = self.store.get_setting(OBSERVE_STATE) if self.store is not None and hasattr(
            self.store, "get_setting") else None
        self.observing: dict[str, Any] = {"closer": None, "wait": None, "escalated": [], "gathered": []}
        if type(saved) is dict:
            for key in ("closer", "wait"):
                self.observing[key] = saved.get(key) if type(saved.get(key)) is dict else None
            for key in ("escalated", "gathered"):
                found = saved.get(key)
                self.observing[key] = [item for item in found if type(item) in (dict, str)] if type(found) is list else []
        found_closer = self.observing.get("closer")
        closer: dict[str, Any] = found_closer if type(found_closer) is dict else {}
        since, until = _when(closer.get("since")), _when(closer.get("until"))
        if since is not None and until is not None and until > self.clock():
            rules.watch_closer(closer.get("subjects") or [], int(closer.get("percent") or 100), since, until)
            self.scan_seconds = min(self.scan_seconds, int(closer.get("scan_seconds") or self.scan_seconds))
        elif found_closer is not None:
            self.observing["closer"] = None
        self._observe_saved = repr(self.observing)

    def _observe_persist(self) -> None:
        if self.store is None or not hasattr(self.store, "set_setting"):
            return
        now = repr(self.observing)
        if now != getattr(self, "_observe_saved", None) and self.store.set_setting(OBSERVE_STATE, self.observing):
            self._observe_saved = now

    # ----- starting one, as the server asks

    def start_gather(self, incident: str | None, why: str) -> bool:
        """Gather evidence: a second look the server analyzes on a wider window. False once this incident had one."""
        if incident is not None and incident in self.observing["gathered"]:
            return False
        if incident is not None:
            self.observing["gathered"] = [*self.observing["gathered"], incident][-50:]
        self._flag(f"gather-{len(self.observing['gathered'])}-{int(self.clock().timestamp())}")
        self.note("agent", f"gathering more evidence: the analysis runs again on a wider window ({why[:120]})")
        self._observe_persist()
        return True

    def start_closer(self, flagged: list[str], *, percent: int, seconds: int, scan_seconds: int,
                     incident: str | None) -> None:
        """Watch closer for `seconds`: the flagged units' thresholds at `percent` of their own, a scan every
        `scan_seconds` at most."""
        now = self.clock()
        until = now + timedelta(seconds=seconds)
        self.end_closer(None)
        rules.watch_closer(flagged, percent, now, until)
        self.observing["closer"] = {"subjects": list(flagged), "percent": percent, "since": now.isoformat(),
                                    "until": until.isoformat(), "scan_seconds": scan_seconds,
                                    "incident": incident, "base_scan_seconds": self.settings.scan_seconds}
        self.scan_seconds = min(self.settings.scan_seconds, scan_seconds)
        self.note("agent", f"watching closer for {seconds // 60} min: {', '.join(flagged) or 'the flagged units'} "
                           f"flag at {percent}% of their rules' thresholds; it ends by itself")
        self._observe_persist()

    def start_wait(self, *, seconds: int, incident: str | None) -> None:
        """Wait until a deadline or new evidence, then analyze again."""
        now = self.clock()
        self.observing["wait"] = {"since": now.isoformat(), "until": (now + timedelta(seconds=seconds)).isoformat(),
                                  "incident": incident}
        self.note("agent", f"waiting up to {seconds // 60} min for new evidence; the analysis runs again then")
        self._observe_persist()

    def escalate(self, flagged: list[str], *, reason: str, incident: str | None) -> None:
        """Mark the incident for a person: flags about these units wait for a person, with no analysis."""
        held = [item for item in self.observing["escalated"] if item.get("incident") != incident]
        self.observing["escalated"] = [*held, {"incident": incident, "subjects": list(flagged), "reason": reason[:300],
                                               "at": self.clock().isoformat(), "held": 0}][-MAX_ESCALATED:]
        self.note("agent", f"escalated to a person: {reason[:160]}; Bounded Response stops proposing for "
                           f"{', '.join(flagged) or 'this incident'} until a person clears it")
        self._observe_persist()

    # ----- ending one

    def end_closer(self, by: str | None) -> bool:
        closer = self.observing.get("closer")
        if closer is None:
            return False
        rules.closer_end(closer.get("subjects") or [])
        self.scan_seconds = self.settings.scan_seconds
        self.observing["closer"] = None
        if by is not None:
            self.note("agent", f"watching closer ended ({by})")
        self._observe_persist()
        return True

    def end_wait(self, by: str | None, analyze: bool = False) -> bool:
        """End the wait; `analyze`: a person ended it, so the analysis runs again now (a second look)."""
        if self.observing.get("wait") is None:
            return False
        self.observing["wait"] = None
        if by is not None:
            self.note("agent", f"the wait for new evidence ended ({by})")
        if analyze:
            self._flag(f"wait-{int(self.clock().timestamp())}")
        self._observe_persist()
        return True

    def clear_escalation(self, incident: str | None, by: str) -> dict[str, Any] | None:
        """A person clears an escalation (the newest, or the incident's): the flags it held wait for an analysis."""
        found = [item for item in self.observing["escalated"] if incident is None or item.get("incident") == incident]
        if not found:
            return None
        gone = found[-1]
        self.observing["escalated"] = [item for item in self.observing["escalated"] if item is not gone]
        self.note("agent", f"the escalation of {gone.get('incident') or 'the incident'} was cleared ({by}); flags about "
                           f"{', '.join(gone.get('subjects') or []) or 'it'} are analyzed again")
        self._observe_persist()
        return gone

    # ----- each scan

    def _observe_tick(self, now: datetime) -> None:
        """End what is due: watching closer at its end; a wait at its deadline (a second look) or at a new flag."""
        closer = self.observing.get("closer")
        until = _when((closer or {}).get("until"))
        if closer is not None and (until is None or now >= until):
            self.end_closer("its time is up")
        wait = self.observing.get("wait")
        if wait is None:
            return
        since, deadline = _when(wait.get("since")), _when(wait.get("until"))
        fresh = [item for item in self.pending if not item["id"].startswith(SECOND_LOOK)
                 and (since is None or (_when(item.get("at")) or now) >= since)]
        if fresh:
            self.end_wait("new evidence came; it is analyzed")
        elif deadline is None or now >= deadline:
            self.end_wait("its deadline came")
            self._flag(f"wait-{int(now.timestamp())}")

    def _escalation_hold(self) -> bool:
        """Flags about an escalated unit wait for a person, with no analysis (OPT-5c). True when nothing is left."""
        escalated = self.observing.get("escalated") or []
        if not escalated or not self.pending:
            return False
        held_by: dict[int, list[dict[str, Any]]] = {}
        # While the escalated incident is still open, every flag would join it: all of them wait. After it closed,
        # the flags about its units do.
        current = self.incidents.current_id() if self.incidents is not None else None
        open_one = next((index for index, entry in enumerate(escalated)
                         if current is not None and entry.get("incident") == current), None)
        for item in self.pending:
            subject = activity(item)[1] if item.get("event") is not None else ""
            for index, entry in enumerate(escalated):
                if index == open_one or (subject and subject in (entry.get("subjects") or [])):
                    held_by.setdefault(index, []).append(item)
                    break
        if not held_by:
            return False
        gone = {item["id"] for items in held_by.values() for item in items}
        self.pending[:] = [item for item in self.pending if item["id"] not in gone]
        for index, items in held_by.items():
            entry = escalated[index]
            entry["held"] = int(entry.get("held") or 0) + len(items)
            text = (f"{len(items)} flagged event(s) about an escalated unit wait for a person: no analysis until a "
                    "person clears the escalation (0 model calls)")
            self.note("agent", text)
            self._incident("joined", text, refs={"events": [item["id"] for item in items][:12]})
        self._observe_persist()
        if self.pending:
            return False
        self._set("escalated", "Flags about an escalated unit wait for a person.")
        return True

    def observe_view(self) -> dict[str, Any]:
        """What is in force, for the page, the hub and the terminal."""
        closer, wait = self.observing.get("closer"), self.observing.get("wait")
        return {"closer": ({key: closer.get(key) for key in ("subjects", "percent", "until", "scan_seconds",
                                                            "incident")} if closer else None),
                "wait": ({key: wait.get(key) for key in ("until", "incident")} if wait else None),
                "escalated": [{key: item.get(key) for key in ("incident", "subjects", "reason", "at", "held")}
                              for item in self.observing.get("escalated") or []]}
