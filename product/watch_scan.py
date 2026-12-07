"""The scan (CODE-4, from product/watch.py): one read of the system, its new events in the common format, flagged by
the reviewed rules and the counters' anomalies, the run they belong to, and what Bounded Response's own writes left
out."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from product.events import common
from product.flowgraph import FlowGraph
from product.integration import served_system
from product import integration_settings, techniques
from product.watch_state import GRAPH_SAVE, _after
from product.watch_state import WatchState


def _sequence(event_id: str) -> tuple[int, str]:
    """An event ID's place in its run (`prefix-000123`), for keeping the newest."""
    tail = event_id.rsplit("-", 1)[-1]
    return (int(tail) if tail.isdigit() else -1, event_id)


class WatchScan(WatchState):
    """One scan of the system and the flags it brings."""

    def _observe_flows(self, scan: dict[str, Any], new: list[dict[str, Any]], now: datetime) -> None:
        """S1: add this scan's new events, counters and container reads to the run's flow graph,
        model-free, and store it at most every 30 seconds. A restarted watch that resumes the same
        run continues the stored graph. Evidence the connector can't give is noted once and changes
        nothing."""
        run = scan["run_id"]
        if self.graph is None or self.graph.run_id != run:
            stored = (FlowGraph.restore(self.store.load_graph(run))
                      if self.store is not None and not scan["run_changed"] else None)
            self.graph = stored if stored is not None and stored.run_id == run else FlowGraph(
                served_system(self.connector), run)
            self._graph_dirty = True
        if scan.get("metrics") is not None:
            self.last_metrics = scan["metrics"]
        if scan.get("runtime") is not None:
            self.last_runtime = scan["runtime"]
        try:
            changed = self.graph.observe(self.connector.flow_evidence(new, scan.get("metrics"), scan.get("runtime")),
                                         at=now)
        except (ValueError, KeyError, TypeError, AttributeError):
            if self.graph_problem is None:
                self.note("warn", "the flow graph couldn't read this scan's flows; it keeps what it had")
            self.graph_problem = "The flow graph couldn't read the latest scan's flows."
            return
        self.graph_problem = None
        self._graph_dirty = self._graph_dirty or changed
        if (self.store is not None and self._graph_dirty
                and (self._graph_saved_at is None or now - self._graph_saved_at >= GRAPH_SAVE)):
            if self.store.save_graph(self.graph.snapshot()):
                self._graph_saved_at, self._graph_dirty = now, False

    def _count(self, key: str) -> None:
        """USE-6: one more of `key` in today's counts, which RUN-1's pruning leaves in place."""
        count = getattr(self.store, "count_day", None)
        if count is not None:
            count(key, 1, self.clock())

    def _flag(self, identifier: str, event: dict[str, Any] | None = None, **fields: Any) -> None:
        """Flagged activity, or Bounded Response's own second look, waits for an analysis."""
        self.pending.append({"id": identifier, "event": event, "at": self.clock().isoformat(), **fields})

    def reraise(self, items: list[dict[str, Any]], words: str) -> None:
        """FIX-13 (D75): the flags that joined a request that was then rejected or expired wait for one analysis
        together; they never join a request again."""
        have = {item["id"] for item in self.pending}
        back = [{**item, "reraised": True} for item in items if item.get("id") not in have]
        if back:
            self.pending.extend(back)
            self.note("agent", words)

    def look_again(self, identifier: str, words: str) -> None:
        """DASH-11: Bounded Response's own second look, asked by the server (a request whose approval found the system
        changed under it); once for each request."""
        if not any(item["id"] == identifier for item in self.pending):
            self._flag(identifier)
            self.note("agent", words)

    def _step_flag(self, rule: str, summary: str) -> None:
        """DASH-2: the Detection agent's flag, as a step on its incident."""
        if self.incidents is not None:
            try:
                self.incidents.step("detection", f"flagged by rule {rule}: {summary}; it waits for the activity to "
                                                 "settle")
            except Exception:
                pass

    def _time_flag(self, happened: Any, now: datetime, rule: str) -> None:
        """SPEED-1: from the incident's first flagged event to its flag, once per incident."""
        if self.incidents is not None and not self.incidents.timed("flagged"):
            self._time("flagged", happened or now, now, rule)

    def _reconcile_held(self, scan: dict[str, Any], new: list[dict[str, Any]], mine: dict[str, int],
                        applied: list[str]) -> None:
        """REAL-2 (D79): an own control that held at the last scan and no longer does, though no `control_changed`
        event lifted or ended it (as after the app's own restart), was dropped by the system. It is named, put on the
        open incident and counted as not in effect; it is never sent again by itself. One the system still shows
        applied after a restart of its run counts as applied outside Bounded Response, as any other."""
        held, self.held_own = self.held_own, {name: scan["run_id"] for name in mine}
        changed = {(event.get("detail") or {}).get("action") for event in new if event.get("event_type") == "control_changed"}
        for name, run in held.items():
            if name in mine:
                continue
            entry = self.connector.catalog.forward(name)
            reversal = getattr(entry, "reversal", None)
            if run == scan["run_id"] and ({name, reversal} & changed or name in applied):
                continue  # lifted, ended or changed by the system's own record, or applied by someone else since
            label = self.label(name)
            if run != scan["run_id"] and name in applied:
                text = (f"{label} still holds on the {self.words.system} after it started a new run; it counts as applied "
                        "outside Bounded Response now, and its undo waits for a person")
                self.note("warn", text)
            elif run != scan["run_id"]:
                text = (f"the {self.words.system} started a new run and no longer shows {label} in effect; Bounded "
                        "Response counts it as not in effect and doesn't apply it again by itself")
                self.note("warn", text)
            else:
                text = (f"{label} no longer holds on the {self.words.system}, though nothing lifted it (did the app "
                        "restart?); Bounded Response counts it as not in effect and doesn't apply it again by itself")
                self.note("warn", text)
            if self.incidents is not None:
                try:
                    self.incidents.step("executor", text)
                except Exception:
                    pass

    def mark_resync(self) -> None:
        """Bounded Response is about to write to the system: its probe events are its own, even across a restart."""
        self.resync = True
        self._persist()

    def mark_own(self, events: Any) -> None:
        """FIX-2: the event IDs a write and its probes made, which the next scan leaves out; anything else in that
        window is read and flagged as usual. None (they can't be named) leaves the whole window out, as before."""
        if events is None:
            self.own = None
        elif self.own is not None:
            self.own.update(item for item in events if type(item) is str)
        self.named = True

    async def _read(self) -> dict[str, Any] | None:
        """One scan of the system; None when it couldn't be read, which the status and the log say."""
        system = self.words.system
        try:
            scan = await asyncio.to_thread(self.scanner.scan, self.reader)
        except Exception as error:
            self.failures += 1
            # Classify known read errors and keep unexpected diagnostics private.
            problem = (self.connector.read_problem(error)
                       if isinstance(error, (ValueError, OSError, KeyError, TypeError)) else None)
            if problem is None or (problem.kind in self.connector.transient_problems and self.failures < 2):
                message = f"{system.capitalize()} read failed. Retrying on the next scan."
                self.note("scan", message)
                self._set("retrying", message)
                return None
            self.note("scan", f"{system} read failed ({problem.kind.replace('_', ' ')})")
            if problem.kind != self.problem:
                self.problem = problem.kind
                self.note("warn", f"{str(problem)} No analysis until the {system} is ready.")
            self._set(problem.kind, str(problem))
            return None
        self.failures = 0
        if self.problem is not None:
            self.note("info", f"{system} ready again")
            self.problem = None
        if self.status in self.connector.problem_kinds:
            self._set("watching", f"The {system} answers again.")
        return scan

    def _take(self, scan: dict[str, Any], snap: dict[str, Any], now: datetime) -> tuple[list[dict[str, Any]], Any]:
        """What one scan brings: its new events, flagged by the reviewed rules and the counters' anomalies, the
        run they belong to, the health check's line, and what the dashboard reads. Returns the new events and the
        baseline's view the rules read."""
        words, system = self.words, self.words.system
        # The common event format (Q10a): every event with its source ID, whatever the connector; one
        # that isn't in that shape is left out and said so, never guessed at.
        self._carry(scan)
        source = getattr(self.connector, "system", None) or self.connector.id
        new = [record for record in (common(source, event) for event in scan["new"]) if record is not None]
        if len(new) < len(scan["new"]):
            self.note("warn", f"{len(scan['new']) - len(new)} event(s) from the {system} weren't in the common event "
                              "format and were left out")
        rebased = False  # Bounded Response's own writes ran since the last scan: its counters aren't judged
        if self.quiet_since is None:
            self.quiet_since = now
        if self.resumed is not None:
            if not scan["run_changed"]:
                self.note("info", f"back on {system} run {scan['run_id'][:8]}… after a restart, from event "
                                  f"{self.resumed['sequence']}: what came before is not analyzed again"
                                  + (f"; {len(self.pending)} flagged event(s) still wait" if self.pending else ""))
            self.resumed = None
        if scan["run_changed"]:
            open_run = (self.incidents.current or {}).get("run_id") if self.incidents is not None else None
            if open_run not in (None, scan["run_id"]):
                self._close_incident("run_changed", f"the {system} started a new run")
            self.pending.clear()
            self.analyzed = []
            self.offered.clear()  # restore keys are event IDs, which a new run reuses
            self.skipped.clear()
            self.named_own.clear()
            self.resync = False
            self.quiet_since = now
            self.note("info", f"watching {system} run {scan['run_id'][:8]}… ({scan['latest_sequence']} events)")
        elif self.resync:
            self.resync = False
            self.quiet_since = now  # a control just changed: the quiet period starts over
            # Found live (revision 12): a control that ended just before a disable left this skip for the
            # first scan after the enable, which then skipped what happened while the instance was
            # disabled. The Execution agent's probe events are older than that; anything later is read.
            paused_at, self.paused_at = self.paused_at, None
            later = [event for event in new if paused_at is not None and _after(event, paused_at)]
            own = self.own if self.named else None
            self.own, self.named = set(), False
            if own is None:  # the connector couldn't name its own events: the whole window is left out, as before
                left = [event for event in new if event not in later]
                self.note("info", f"scanning goes on from event {scan['latest_sequence']}; the Execution agent's own probe "
                                  "events were not scanned" + (f"; the {len(later)} event(s) since it was disabled are read"
                                                               if later else ""))
            else:  # FIX-2: only its own control and probe events are left out; what else happened is read
                left = [event for event in new if event["event_id"] in own]
                self.note("info", f"scanning goes on from event {scan['latest_sequence']}: Bounded Response's own "
                                  f"{len(left)} control and probe event(s) are left out, and the "
                                  f"{len(new) - len(left)} other event(s) since are read")
            self.skipped.update(event["event_id"] for event in left)  # the evidence view says so
            if own is not None:  # FIX-15: named by the executor, so a capture may say they are no activity
                self.named_own.update(event["event_id"] for event in left)
            kept = integration_settings.storage_settings().seen_events_kept
            if len(self.skipped) > kept:  # RUN-1: a run that lasts weeks keeps only the newest of its own events
                self.skipped = set(sorted(self.skipped, key=_sequence)[-kept:])
            if len(self.named_own) > kept:
                self.named_own = set(sorted(self.named_own, key=_sequence)[-kept:])
            new = [event for event in new if event not in left]
            self.detector.rebaseline(scan["run_id"], scan.get("metrics"), now)
            rebased = True
            if scan["healthy"] is False and snap.get("mission_failed"):
                # The execution or rollback that just finished reported this; an analysis can't restore it.
                if self.healthy is not False:
                    self.note("agent", "the mission is unhealthy after Bounded Response's own control, as the Execution agent "
                                       "reported; nothing is analyzed while it is down (0 model calls)")
                self.healthy = False
        if self.resume_note:
            self.resume_note, self.paused_at = False, None
            lost = scan.get("lost") or 0
            self.note("info", f"enabled at event {scan['latest_sequence']}: "
                      + (f"{lost} event(s) left the system's retained log while the instance was disabled, unread"
                         if lost else "nothing was lost while the instance was disabled"))
        if scan["gap"] and new:
            self.note("warn", words.tail_gap)
        self._observe_flows(scan, new, now)
        record = self.baseline()
        view = self.connector.baseline_view(record)
        matches = [(event, self.connector.classify(event, view)) for event in new]
        # Section T (D50): what each flag is consistent with, from the reviewed rules' and limits' lists.
        tags = techniques.tag_map(self.connector, record)
        anomalies = [] if rebased else self.detector.observe(
            scan["run_id"], scan.get("metrics"), now, self.connector.metric_limits(record))
        alerts = (sum(1 for _, match in matches if match and match[1] == "alert")
                  + sum(1 for item in anomalies if item["kind"] == "alert"))
        # One line per tick: the health check, under what Bounded Response was doing when it ran.
        applied = self.connector.applied_controls(scan["controls"])
        # Applied controls this instance did not apply and verify itself: it can't propose their undo.
        mine = self.connector.own_controls(self.agent_controls, scan, tuple(applied))
        outside = [name for name in applied if name not in mine]
        self._reconcile_held(scan, new, mine, applied)
        outside_events = {name: scan["control_events"].get(name) for name in outside}
        health = words.health(scan)
        doing = self.activity(snap)
        if doing["kind"] in {"busy", "wait"}:
            self.note(doing["kind"], f"{doing['text']} · {health}",
                      tick={"base": f"{doing['text']} · {health}", "new": len(new), "flagged": alerts})
        else:
            status = words.status_line(scan, [self.label(name) for name in applied])
            # DASH-12: a quiet scan belongs to no incident, even while one stays open
            self.note("scan" if scan["healthy"] else "down",
                      f"{status} · {len(new)} new event{'' if len(new) == 1 else 's'}"
                      + (f", {alerts} flagged" if alerts else ""),
                      tick={"base": status, "new": len(new), "flagged": alerts}, tagged=not scan["healthy"])
        if alerts:
            self.quiet_since = now
        self.unflagged_scans = 0 if alerts else self.unflagged_scans + 1
        if alerts:
            self.last_flagged = now
        for event, match in matches:
            if match is None:
                continue
            rule, kind, summary = match
            tagged = techniques.rule_tags(tags, rule) if kind == "alert" else []
            line = (f"{'flagged' if kind == 'alert' else 'noted'}: {summary}"
                    + (f" (consistent with {', '.join(tagged)})" if tagged else "") + f" · {rule}, {event['event_id']}")
            self.note(kind, line)
            # A failed service is answered by the repair, not by an analysis (no control fits).
            if kind == "alert" and rule not in self.connector.repair_rules:
                self._flag(event["event_id"], event, rule=rule, techniques=tagged)
                self._count(f"flag:{rule}")
                self._incident("flagged", line, stage="detected", run_id=scan["run_id"],
                               open_as="activity", title=f"Flagged: {summary}",
                               refs={"events": [event["event_id"]], "rules": [rule], "techniques": tagged})
                self._time_flag(event.get("timestamp"), now, rule)
                self._step_flag(rule, summary)
        for anomaly in anomalies:
            # An anomaly in the counters (N5c): an alert waits for an analysis like a flagged event;
            # a note (a drop) is only logged.
            tagged = techniques.clean(anomaly.get("techniques")) if anomaly["kind"] == "alert" else []
            line = (f"{'flagged' if anomaly['kind'] == 'alert' else 'noted'}: {anomaly['summary']}"
                    + (f" (consistent with {', '.join(tagged)})" if tagged else "")
                    + f" · {anomaly['rule']}, {anomaly['anomaly_id']}")
            self.note(anomaly["kind"], line)
            if anomaly["kind"] == "alert":
                self._flag(anomaly["anomaly_id"], anomaly=anomaly, rule=anomaly["rule"], techniques=tagged)
                self._count(f"anomaly:{anomaly.get('series') or anomaly['rule']}")
                self._incident("flagged", line, stage="detected", run_id=scan["run_id"],
                               open_as="activity", title=f"Flagged: {anomaly['summary']}",
                               refs={"anomalies": [anomaly["anomaly_id"]], "rules": [anomaly["rule"]],
                                     "techniques": tagged})
                self._time_flag(anomaly.get("at") or anomaly.get("timestamp") or now, now, anomaly["rule"])
                self._step_flag(anomaly["rule"], anomaly["summary"])
        if self.healthy is not False and scan["healthy"] is False:
            # Not analyzed: with the mission down no control is eligible. The restore below answers it.
            self.note("alert", words.mission_unhealthy)
            self._incident("mission_unhealthy", words.mission_unhealthy, run_id=scan["run_id"])
        elif self.healthy is False and scan["healthy"]:
            self.note("info", words.mission_healthy)
        self.healthy = scan["healthy"]
        self.last_events = scan["events"]
        self._sample_rate(now, scan)
        self.last_scan = {"time": now.isoformat(), "run_id": scan["run_id"], "sequence": scan["latest_sequence"],
                          "healthy": scan["healthy"], "business": scan.get("business"), "new_events": len(new),
                          "alerts": alerts, "complete": scan["complete"], "applied": applied, "outside": outside,
                          "outside_events": outside_events, "service_down_event": scan["service_down_event"],
                          "controls": {key: value for key, value in scan["controls"].items() if key != "run_id"}}
        return new, view
