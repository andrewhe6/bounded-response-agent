"""Anomalies in a connected system's counters (decision D16): learned rates, and reviewed limits.

A connector that reports labeled cumulative counters (its system's `/metrics`, say) lets
the watch see volume that no single event shows. Each scan's counters become per-series deltas, and each
series' rate is its volume over the last minute (FIX-1: one scan's change alone made one ordinary event in a
two-second scan read as a spike on a sparse system). The detector then:

- **learns** each series' normal rate during a warm-up (`[detection] warmup_seconds`), with its mean,
  spread and peak, and keeps the profile in the store, so a restart doesn't relearn; a series first seen
  after the warm-up is learned the same way, for as long, and judged after (FIX-1);
- **A1** flags a series the warm-up never saw, when the connector says new ones matter (a new flow);
- **A2** flags a spike: a rate far above the learned one, by deviations, by a ratio, by a floor, and above
  the highest rate its learning saw;
- **A3** notes a drop: a steady series that stopped (shown, never analyzed: the rules and the
  mission's health answer what stops);
- **A4** flags a reviewed hard limit exceeded over the last minute. Limits come from the reviewed
  baseline and apply during the warm-up too, so activity during learning can't hide behind it.

Series whose labels show a control's effect (denied or failed outcomes, as the connector says) are
ignored: the rules and the echo already answer those. A flag only asks for an
analysis: it is never proof of intent and never grants authority. The learned profile can be
poisoned by activity during the warm-up; the reviewed limits and the event rules stand regardless,
and the operator can ask for the profile to be learned again.
"""

from __future__ import annotations

import math
import secrets
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Iterable, Mapping, TypeGuard

STATES = ("learning", "ready")
MIN_INTERVALS = 6            # a warm-up needs at least this many scan intervals
WINDOW = timedelta(seconds=60)  # the reviewed limits' window
MAX_RECENT = 40              # alert anomalies kept per run, for the evidence and the dashboard
RULES = {"A1": "a series the warm-up never saw", "A2": "a rate far above the learned one",
         "A3": "a steady series that stopped", "A4": "a reviewed limit exceeded"}


@dataclass(frozen=True)
class SeriesRule:
    """How the detector treats one series name. `new`: a label set the warm-up never saw is an
    alert (A1). `spike_floor`: a spike (A2) must exceed the learned rate by at least this much per
    minute (None: no spikes). `drop_floor`: a learned rate of at least this much per minute that
    stops is noted (A3; None: no drops)."""
    new: bool = False
    spike_floor: float | None = None
    drop_floor: float | None = None
    # Section T (D50): the ATT&CK techniques an alert on this series is consistent with; () for an
    # explicit none, None where it isn't reviewed. Evidence to weigh, never proof or authority.
    techniques: tuple[str, ...] | None = None


@dataclass(frozen=True)
class DetectionSettings:
    """The `[detection]` table's values (product/integration_settings.py)."""
    warmup_seconds: int = 120
    spike_sigma: float = 4.0
    spike_ratio: float = 3.0
    drop_intervals: int = 4
    cooldown_seconds: int = 60


def series_key(name: str, labels: Mapping[str, str]) -> str:
    return name + "|" + ",".join(f"{key}={value}" for key, value in sorted(labels.items()))


def split_key(key: str) -> tuple[str, dict[str, str]]:
    name, _, rest = key.partition("|")
    return name, dict(part.split("=", 1) for part in rest.split(",") if part)


MAX_SERIES = 512


def fresh_profile() -> dict[str, Any]:
    return {"state": "learning", "intervals": 0, "seconds": 0.0, "series": {}, "ready_at": None, "late": {}}


def valid_profile(value: Any) -> TypeGuard[dict[str, Any]]:
    """A stored profile: each series `[sum, sum of squares, intervals, peak]` of its learned rates, or, as stored
    before FIX-1, `[sum, sum of squares]` over all the warm-up's intervals (with no `late` table then); `late`,
    the series first seen after the warm-up that are still learning, with their intervals so far."""
    if type(value) is dict and "late" not in value:
        value["late"] = {}  # a profile stored before FIX-1
    return (type(value) is dict and set(value) == set(fresh_profile()) and value["state"] in STATES
            and type(value["late"]) is dict and all(type(key) is str and type(count) is int and count >= 0
                                                    for key, count in value["late"].items())
            and type(value["intervals"]) is int and value["intervals"] >= 0
            and type(value["seconds"]) in (int, float) and value["seconds"] >= 0
            and type(value["series"]) is dict and len(value["series"]) <= MAX_SERIES
            and all(type(key) is str and type(sums) is list and len(sums) in (2, 4)
                    and all(type(item) in (int, float) and item >= 0 for item in sums)
                    for key, sums in value["series"].items()))


def unit_text(value: float, unit: str) -> str:
    """A rate in words: bytes in KiB or MiB, anything else as a count."""
    if unit == "bytes":
        if value >= 1048576:
            return f"{value / 1048576:.1f} MiB"
        return f"{value / 1024:.0f} KiB" if value >= 1024 else f"{value:.0f} bytes"
    return f"{value:.0f} {unit}" if value >= 10 or value == int(value) else f"{value:.1f} {unit}"


class AnomalyDetector:
    """One connector's counters: learning, then detecting. Not thread-safe; the watch owns it."""

    def __init__(self, *, scope: Mapping[str, SeriesRule], ignore: Mapping[str, Iterable[str]],
                 describe: Callable[[str, Mapping[str, str]], tuple[str, str]],
                 settings: DetectionSettings | None = None, store: Any = None, key: str = "default") -> None:
        self.scope, self.describe = dict(scope), describe
        self.ignore = {label: frozenset(values) for label, values in ignore.items()}
        self.settings = settings or DetectionSettings()
        self.store, self.key = store, key
        stored = store.load_profile(key) if store is not None else None
        self.profile: dict[str, Any] = stored if valid_profile(stored) else fresh_profile()
        self.run_id: str | None = None
        self.last: dict[str, int] | None = None
        self.last_at: datetime | None = None
        self.window: deque[tuple[datetime, float, dict[str, int]]] = deque()  # A4: (at, seconds, deltas)
        self.noted: set[str] = set()         # A1: new series already flagged this run
        self.empty: dict[str, int] = {}      # A3: consecutive intervals without an increment
        self.dropped: set[str] = set()       # A3: drops already noted
        self.flagged_at: dict[str, datetime] = {}  # (rule|key) -> when last flagged, for the cooldown
        self.recent: list[dict[str, Any]] = []     # this run's alert anomalies, newest last

    # ----- state -----

    @property
    def state(self) -> str:
        return self.profile["state"]

    def view(self) -> dict[str, Any]:
        """What the dashboard shows: learning or ready, the warm-up's progress, the series learned."""
        return {"state": self.state, "warmup_seconds": self.settings.warmup_seconds,
                "learned_seconds": round(self.profile["seconds"], 1), "intervals": self.profile["intervals"],
                "series_learned": len(self.profile["series"]), "ready_at": self.profile["ready_at"],
                "recent": [dict(item) for item in self.recent[-10:]]}

    def relearn(self) -> None:
        """Forget the learned rates and learn again (the operator's choice, audited by the server)."""
        self.profile = fresh_profile()  # late series too
        self.noted.clear()
        self.dropped.clear()
        self.empty.clear()
        self._save()

    def rebaseline(self, run_id: str | None, metrics: Mapping[str, Any] | None, now: datetime) -> None:
        """Take this scan's counters as the new starting point without judging them: Bounded Response's own
        control or probes ran since the last scan."""
        self._run(run_id)
        self.last = self._values(metrics) if metrics else None
        self.last_at = now if metrics else None

    def evidence(self, run_id: str) -> list[dict[str, Any]]:
        """This run's alert anomalies, oldest first, for an analysis's evidence."""
        return [dict(item) for item in self.recent if item["run_id"] == run_id]

    def _save(self) -> None:
        if self.store is not None:
            self.store.save_profile(self.key, self.profile)

    def _run(self, run_id: str | None) -> None:
        if run_id != self.run_id:
            # A new run's counters start from zero, after the last scan of the run before: its first
            # scan is judged against zero over that interval, so activity that starts a run (an
            # attack that resets the system first) is seen. With no earlier scan, as after a restart,
            # the first scan is only a starting point.
            follows = self.run_id is not None and self.last_at is not None
            self.run_id = run_id
            self.last = {} if follows else None
            self.last_at = self.last_at if follows else None
            self.window.clear()
            self.noted.clear()
            self.dropped.clear()
            self.empty.clear()
            self.recent = []

    @staticmethod
    def _values(metrics: Mapping[str, Any]) -> dict[str, int]:
        return {series_key(item["name"], item["labels"]): item["value"] for item in metrics["series"]}

    def _ignored(self, labels: Mapping[str, str]) -> bool:
        return any(labels.get(label) in values for label, values in self.ignore.items())

    def _entry(self, key: str) -> list[float]:
        """A series' learned sums as `[sum, sum of squares, intervals, peak]`; one stored before FIX-1 was learned
        over all the warm-up's intervals, with no peak."""
        sums = self.profile["series"][key]
        if len(sums) == 2:
            sums.extend([float(self.profile["intervals"]), 0.0])
        return sums

    def _stats(self, key: str) -> tuple[float, float]:
        total, squares, intervals, _peak = self._entry(key)
        intervals = max(intervals, 1)
        mean = total / intervals
        return mean, math.sqrt(max(squares / intervals - mean * mean, 0.0))

    def _needed(self) -> int:
        """FIX-1: the intervals a series needs before it is judged: as many as the warm-up's."""
        profile = self.profile
        if profile["intervals"] <= 0 or profile["seconds"] <= 0:
            return MIN_INTERVALS
        each = profile["seconds"] / profile["intervals"]
        return max(MIN_INTERVALS, math.ceil(self.settings.warmup_seconds / max(each, 0.001)))

    def _learn_one(self, key: str, rate: float) -> None:
        if key not in self.profile["series"]:
            if len(self.profile["series"]) >= MAX_SERIES:
                return
            self.profile["series"][key] = [0.0, 0.0, 0.0, 0.0]
        sums = self._entry(key)
        sums[0] += rate
        sums[1] += rate * rate
        sums[2] += 1
        sums[3] = max(sums[3], rate)

    def _rates(self, keys: Iterable[str]) -> dict[str, float]:
        """FIX-1: each series' rate per minute over the scans of the last minute (the window `_limits` keeps), or
        over as much of it as this run has seen."""
        covered = sum(entry[1] for entry in self.window)
        totals: dict[str, int] = {}
        for _at, _seconds, deltas in self.window:
            for key, delta in deltas.items():
                totals[key] = totals.get(key, 0) + delta
        return {key: totals.get(key, 0) * 60 / covered if covered > 0 else 0.0 for key in keys}

    def _cooled(self, rule: str, key: str, now: datetime) -> bool:
        last = self.flagged_at.get(rule + "|" + key)
        if last is not None and now - last < timedelta(seconds=self.settings.cooldown_seconds):
            return False
        self.flagged_at[rule + "|" + key] = now
        return True

    # ----- one scan -----

    def observe(self, run_id: str, metrics: Mapping[str, Any] | None, now: datetime,
                limits: Iterable[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
        """Judge one scan's counters; returns the anomalies found, alerts and notes alike."""
        self._run(run_id)
        if not metrics:
            return []
        values = self._values(metrics)
        if self.last is None or self.last_at is None or now <= self.last_at:
            self.last, self.last_at = values, now
            return []
        seconds = (now - self.last_at).total_seconds()
        deltas = {key: max(0, value - self.last.get(key, 0)) for key, value in values.items()}
        self.last, self.last_at = values, now
        found: list[dict[str, Any]] = []
        limited = self._limits(deltas, seconds, now, limits, found)
        watched = {key: delta for key, delta in deltas.items()
                   if split_key(key)[0] in self.scope and not self._ignored(split_key(key)[1])}
        if self.state == "learning":
            self._learn(watched, seconds, now)
        else:
            self._detect(watched, seconds, now, limited, found)
        for item in found:
            if item["kind"] == "alert":
                self.recent = (self.recent + [item])[-MAX_RECENT:]
        return found

    def _learn(self, watched: Mapping[str, int], seconds: float, now: datetime) -> None:
        profile = self.profile
        profile["intervals"] += 1
        profile["seconds"] = round(profile["seconds"] + seconds, 3)
        for key, rate in self._rates(watched).items():
            self._learn_one(key, rate)
        if profile["seconds"] >= self.settings.warmup_seconds and profile["intervals"] >= MIN_INTERVALS:
            profile["state"] = "ready"
            profile["ready_at"] = now.isoformat()
        self._save()

    def _detect(self, watched: Mapping[str, int], seconds: float, now: datetime, limited: set[str],
                found: list[dict[str, Any]]) -> None:
        settings = self.settings
        rates, needed, learning = self._rates(watched), self._needed(), False
        for key, delta in watched.items():
            name, labels = split_key(key)
            rule = self.scope[name]
            rate = rates[key]
            late = self.profile["late"]
            if key not in self.profile["series"]:
                if delta <= 0:
                    continue
                if rule.new:  # a new one matters (a new flow): flagged once a run, and never learned
                    if key not in self.noted:
                        self.noted.add(key)
                        found.append(self._record("A1", "alert", name, labels, rate, None, None, seconds))
                    continue
                # FIX-1: a series first seen after the warm-up is learned for as long, then judged like the others.
                if len(self.profile["series"]) < MAX_SERIES:
                    self._learn_one(key, rate)
                    late[key] = 1
                    learning = True
                continue
            if key in late:
                self._learn_one(key, rate)
                late[key] += 1
                if late[key] >= needed:
                    del late[key]
                learning = True
                continue
            mean, spread = self._stats(key)
            peak = self._entry(key)[3]
            if (rule.spike_floor is not None and delta > 0 and key not in limited
                    and rate > mean + settings.spike_sigma * spread and rate >= settings.spike_ratio * mean
                    and rate - mean >= rule.spike_floor and rate > peak and self._cooled("A2", key, now)):
                found.append(self._record("A2", "alert", name, labels, rate, mean, None, seconds))
        if learning:
            self._save()
        for key in list(self.profile["series"]):
            name, labels = split_key(key)
            dropping = self.scope.get(name)
            if dropping is None or dropping.drop_floor is None or key in self.profile["late"] \
                    or self._stats(key)[0] < dropping.drop_floor:
                continue
            if watched.get(key, 0) > 0:
                self.empty[key] = 0
                self.dropped.discard(key)
                continue
            self.empty[key] = self.empty.get(key, 0) + 1
            if self.empty[key] >= settings.drop_intervals and key not in self.dropped:
                self.dropped.add(key)
                found.append(self._record("A3", "info", name, labels, 0.0, self._stats(key)[0], None, seconds))

    def _limits(self, deltas: Mapping[str, int], seconds: float, now: datetime,
                limits: Iterable[Mapping[str, Any]], found: list[dict[str, Any]]) -> set[str]:
        """A4: each reviewed limit against the last minute's deltas. Returns the series keys flagged.

        The scans of the last minute may cover more than a minute (after a pause in scanning, one
        interval can be long): the volume is then spread over the time they cover, so a pause never
        looks like a burst.
        """
        self.window.append((now, seconds, dict(deltas)))
        while self.window and now - self.window[0][0] >= WINDOW:
            self.window.popleft()
        covered = max(WINDOW.total_seconds(), sum(entry[1] for entry in self.window))
        flagged: set[str] = set()
        for limit in limits:
            totals: dict[str, int] = {}
            for _at, _seconds, window_deltas in self.window:
                for key, delta in window_deltas.items():
                    name, labels = split_key(key)
                    if name == limit["series"] and all(labels.get(k) == v for k, v in limit["labels"].items()):
                        totals[key] = totals.get(key, 0) + delta
            for key, total in totals.items():
                rate = total * 60 / covered
                if rate > limit["max_per_minute"] and self._cooled("A4", limit["id"] + key, now):
                    name, labels = split_key(key)
                    found.append(self._record("A4", "alert", name, labels, rate, None, limit, covered))
                    flagged.add(key)
        return flagged

    def _record(self, rule: str, kind: str, name: str, labels: Mapping[str, str], observed: float,
                learned: float | None, limit: Mapping[str, Any] | None, seconds: float) -> dict[str, Any]:
        subject, unit = self.describe(name, labels)
        if rule == "A1":
            summary = f"{subject}, first seen since the warm-up: {unit_text(observed, unit)} a minute"
        elif rule == "A2":
            summary = (f"{subject} rose to {unit_text(observed, unit)} a minute, against a learned "
                       f"{unit_text(learned or 0.0, unit)}")
        elif rule == "A3":
            summary = f"{subject} stopped, against a learned {unit_text(learned or 0.0, unit)} a minute"
        else:
            assert limit is not None  # A4 is a limit's
            summary = (f"{subject} reached {unit_text(observed, unit)} a minute, over the reviewed limit "
                       f"{limit['id']} of {unit_text(float(limit['max_per_minute']), unit)}")
        scope = self.scope.get(name)
        tags = limit.get("techniques") if limit is not None and type(limit.get("techniques")) is list else (
            scope.techniques if scope is not None else None)
        return {"anomaly_id": "ANOM-" + secrets.token_hex(6).upper(), "rule": rule, "kind": kind,
                "run_id": self.run_id, "series": name, "labels": dict(labels),
                "observed_per_minute": round(observed, 1),
                "learned_per_minute": None if learned is None else round(learned, 1),
                "limit": None if limit is None else {"id": limit["id"], "max_per_minute": limit["max_per_minute"]},
                "interval_seconds": round(seconds, 1), "summary": summary[:240],
                "techniques": [str(item) for item in tags or ()][:6] if kind == "alert" else []}
