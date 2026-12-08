"""Synthetic or real, the owner's consent, and the authority a real system has earned (REAL-1, decisions D58, D78).

    <private folder>/consent.json   {"consent_version": 1, "systems": {<system>: entry}}

Attach asks whether a system's data is synthetic or real, and `bounded-agent consent` records each later step. An
entry is signed with HMAC-SHA256 under the local lock's key (`lock.key`, D27), so an entry edited by hand or copied
from another computer doesn't verify. An entry:

    {"kind": "synthetic" | "real",
     "owner": "...", "reads": "...",            (a real system: who owns it and agreed, and what may be read)
     "steps": [{"step": "recorded", "at": ..., "by": ...},
               {"step": "reviewed", "at": ..., "by": ..., "changes": [...], "flags_reviewed": true},
               {"step": "automatic", "at": ..., "by": ..., "kind": "rate_limit"},
               {"step": "withdrawn", "at": ..., "by": ...}],
     "signature": "..."}

What a system's standing allows, at most, whatever the operator's mode (D17):

- Synthetic data: everything such a system has today. A system with no entry counts as one only when its manifest
  says its data is synthetic (`"data": "synthetic"`, as every manifest this build ships says).
- A real system: Observe only from the moment its consent is recorded. Approval only once a person has reviewed its
  observation period (at least `OBSERVATION_DAYS` days, its flags reviewed, its manifest and baseline pinned) and
  named the actions its owner agrees may be changed. An action kind runs automatically only once it has its own
  opt-in, and then under `REAL_LIMITS`, stricter than any shipped policy. A withdrawn consent is Observe only until
  a new one is recorded.
- Anything else (no entry and a manifest that doesn't say its data is synthetic; an entry that doesn't verify; a
  real system whose manifest says its data is synthetic): Observe only, with the reason.

Pure but for `read`, which reads the file. Standard library only.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterable

from product import paths
from product.autonomy import AUTONOMY_KINDS, OBSERVE, OFF, ON, REACH

FILE, KEY = "consent.json", "lock.key"
VERSION = 1
SYNTHETIC, REAL, UNKNOWN = "synthetic", "real", "unknown"
OBSERVATION_DAYS = 7
# FINAL-07 (D84): what every place a person meets real-system support says first.
EXPERIMENTAL = ("Real-system support is experimental: it is tested offline and on one drill on a copy, never on a real "
                "system. Drill each action on a copy with synthetic data first (docs/guides/real-systems.md).")
MAX_BYTES = 256 * 1024
MAX_STEPS = 50
SYSTEM = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
STEPS = ("recorded", "reviewed", "automatic", "withdrawn")
ENTRY_KEYS = {"kind", "owner", "reads", "steps", "signature"}
STEP_KEYS = {"recorded": {"step", "at", "by"}, "withdrawn": {"step", "at", "by"},
             "reviewed": {"step", "at", "by", "changes", "flags_reviewed", "drill"},
             "automatic": {"step", "at", "by", "kind"}}
# D78: a real system's automatic actions, stricter than any shipped policy: one at a time, one an hour, ten minutes
# apart at least, each for at most two minutes.
REAL_LIMITS = {"max_in_flight": 1, "max_per_window": 1, "window_seconds": 3600, "cooldown_seconds": 600,
               "max_duration_seconds": 120}


@dataclass(frozen=True)
class Standing:
    """How far Bounded Response may act on one system, at most, whatever the operator's mode."""
    kind: str                                   # SYNTHETIC, REAL or UNKNOWN
    ceiling: str                                # the most a mode may allow: ON, OFF or OBSERVE
    reason: str | None = None                   # why the ceiling is below Bounded autonomy, in one sentence
    since: datetime | None = None               # when a real system's consent was recorded
    changes: frozenset[str] | None = None       # what its owner agreed may be changed; None if synthetic
    kinds: frozenset[str] = field(default_factory=frozenset)  # the action kinds opted in to run automatically
    owner: str | None = None
    steps: tuple[dict[str, Any], ...] = ()

    @property
    def synthetic(self) -> bool:
        return self.kind == SYNTHETIC

    def allows(self, mode: str) -> bool:
        return REACH[mode] <= REACH[self.ceiling]

    def view(self, now: datetime | None = None, system: str = "<system>") -> dict[str, Any]:
        """What the dashboard, the terminal and the hub show."""
        return {"kind": self.kind, "ceiling": self.ceiling, "reason": self.reason, "line": line(self, now),
                "next": next_step(self, system, now),
                "since": self.since.isoformat() if self.since else None, "owner": self.owner,
                "changes": sorted(self.changes) if self.changes is not None else None, "kinds": sorted(self.kinds),
                "observation_day": observation_day(self, now), "observation_days": OBSERVATION_DAYS}


SYNTHETIC_STANDING = Standing(SYNTHETIC, ON)


def _text(value: Any, most: int) -> bool:
    return type(value) is str and 0 < len(value) <= most and not any(mark in value for mark in "\r\n")


def _time(value: Any) -> datetime | None:
    if type(value) is not str:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def key(folder: Path) -> bytes | None:
    """The local lock's key (D27), or None when it is missing or malformed. Only the review and setup make one."""
    try:
        text = (Path(folder) / KEY).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return bytes.fromhex(text) if re.fullmatch(r"[0-9a-f]{64}", text) else None


def payload(system: str, entry: dict[str, Any]) -> bytes:
    body = {name: value for name, value in entry.items() if name != "signature"}
    return json.dumps({"consent_of": system, **body}, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign(secret: bytes, system: str, entry: dict[str, Any]) -> str:
    return hmac.new(secret, payload(system, entry), hashlib.sha256).hexdigest()


def load(folder: Path) -> dict[str, Any] | None:
    """The file's entries as written, unchecked: {} when there is no file, None when one is there but can't be read."""
    path = Path(folder) / FILE
    if not path.exists():
        return {}
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) > MAX_BYTES:
        return None
    try:
        parsed = json.loads(data.decode("utf-8"))
    except (UnicodeError, ValueError):
        return None
    if type(parsed) is not dict or parsed.get("consent_version") != VERSION or type(parsed.get("systems")) is not dict:
        return None
    systems: dict[str, Any] = parsed["systems"]
    return systems


def raw(folder: Path) -> dict[str, Any]:
    """The file's entries as written, unchecked; {} when there is no readable file."""
    return load(folder) or {}


def serialize(systems: dict[str, Any]) -> str:
    return json.dumps({"consent_version": VERSION, "systems": dict(sorted(systems.items()))}, indent=2) + "\n"


def _step_shape(step: Any, first: bool) -> bool:
    if type(step) is not dict or step.get("step") not in STEPS:
        return False
    # REAL-2 (D79): a review that agrees to any change names the copy, with synthetic data, it was drilled on.
    keys = STEP_KEYS[step["step"]]
    if set(step) != keys and not (step["step"] == "reviewed" and not step.get("changes") and set(step) == keys - {"drill"}):
        return False
    if (step["step"] == "recorded") != first:
        return False
    if _time(step["at"]) is None or not _text(step["by"], 80):
        return False
    if step["step"] == "reviewed":
        changes = step["changes"]
        return (type(changes) is list and len(changes) <= 64 and len(set(changes)) == len(changes)
                and all(type(name) is str and NAME.fullmatch(name) for name in changes)
                and step["flags_reviewed"] is True and ("drill" not in step or bool(SYSTEM.fullmatch(str(step["drill"])))))
    if step["step"] == "automatic":
        return step["kind"] in AUTONOMY_KINDS
    return True


def shape(entry: Any) -> str | None:
    """Why an entry isn't one `bounded-agent attach` or `consent` writes, or None."""
    if type(entry) is not dict or set(entry) - ENTRY_KEYS or not {"kind", "steps", "signature"} <= set(entry):
        return "its fields aren't the ones consent writes"
    if entry["kind"] == SYNTHETIC:
        if "owner" in entry or "reads" in entry or len(entry["steps"] if type(entry["steps"]) is list else []) != 1:
            return "a synthetic system's entry has one step and no owner"
    elif entry["kind"] == REAL:
        if not _text(entry.get("owner"), 80) or not _text(entry.get("reads"), 300):
            return "a real system's entry names its owner and what may be read"
    else:
        return "its kind is neither synthetic nor real"
    steps = entry["steps"]
    if type(steps) is not list or not 0 < len(steps) <= MAX_STEPS:
        return "its steps are missing"
    if not all(_step_shape(step, number == 0) for number, step in enumerate(steps)):
        return "one of its steps isn't one consent writes"
    times = [_time(step["at"]) for step in steps]
    if any(later is None or earlier is None or later < earlier for earlier, later in zip(times, times[1:])):
        return "its steps aren't in order"
    if type(entry["signature"]) is not str:
        return "it isn't signed"
    return None


def _real(system: str, entry: dict[str, Any], lab_manifest: bool) -> Standing:
    steps = tuple(entry["steps"])
    since = _time(steps[0]["at"])
    owner = entry["owner"]
    if lab_manifest:
        return Standing(UNKNOWN, OBSERVE, f"{system} is recorded as a real system, but its manifest says its data is "
                        "synthetic: a real system needs a manifest drafted from it; it observes only",
                        since=since, owner=owner, steps=steps)
    # A withdrawn consent is Observe only for good: recording it again starts a new entry, and a new observation.
    if any(step["step"] == "withdrawn" for step in steps):
        return Standing(REAL, OBSERVE, f"{system}'s owner withdrew their consent: Bounded Response observes only "
                        f"until it is recorded again (bounded-agent consent {system} record)",
                        since=since, changes=frozenset(), owner=owner, steps=steps)
    reviewed = [number for number, step in enumerate(steps) if step["step"] == "reviewed"]
    if not reviewed:
        return Standing(REAL, OBSERVE, f"{system} is a real system in its observation period: Bounded Response "
                        f"observes only until a person reviews it (bounded-agent consent {system} review, after "
                        f"{OBSERVATION_DAYS} days)", since=since, changes=frozenset(), owner=owner, steps=steps)
    # A later review replaces the earlier one's changes, and the opt-ins made before it.
    changes = frozenset(steps[reviewed[-1]]["changes"])
    kinds = frozenset(step["kind"] for step in steps[reviewed[-1] + 1:] if step["step"] == "automatic")
    if not kinds:
        return Standing(REAL, OFF, f"{system} is a real system: every control waits for a person's approval until "
                        f"an action kind is opted in (bounded-agent consent {system} automatic <kind>)",
                        since=since, changes=changes, owner=owner, steps=steps)
    return Standing(REAL, ON, None, since=since, changes=changes, kinds=kinds, owner=owner, steps=steps)


def judge(system: str, entry: Any, secret: bytes | None, *, lab_manifest: bool) -> Standing:
    """One system's standing from its entry as written (None when it has none) and the key."""
    if entry is None:
        if lab_manifest:
            return SYNTHETIC_STANDING
        return Standing(UNKNOWN, OBSERVE, f"Nobody has recorded whether {system}'s data is synthetic or real: "
                        f"Bounded Response observes only until someone does (bounded-agent consent {system})")
    problem = shape(entry)
    if problem is None and secret is None:
        problem = "the local lock's key is missing, so it can't be checked"
    if problem is None and not hmac.compare_digest(str(entry["signature"]).encode("utf-8", "surrogatepass"),
                                                   sign(secret or b"", system, entry).encode()):
        problem = "it doesn't verify: it was changed outside bounded-agent consent, or copied"
    if problem is not None:
        return Standing(UNKNOWN, OBSERVE, f"{system}'s consent record can't be used ({problem}): Bounded Response "
                        "observes only")
    if entry["kind"] == SYNTHETIC:
        return SYNTHETIC_STANDING
    return _real(system, entry, lab_manifest)


def read(system: str, *, lab_manifest: bool, folder: Path | None = None) -> Standing:
    """The system's standing from the private folder's consent file, as it is now."""
    folder = paths.config_dir() if folder is None else Path(folder)
    entries = load(folder)
    if entries is None:
        # A file that can't be read says nothing about any system: not even a manifest that says its data is synthetic
        # stands in for it.
        return Standing(UNKNOWN, OBSERVE, f"The consent file in the private folder ({FILE}) can't be read: "
                        "Bounded Response observes only until it is fixed or removed")
    return judge(system, entries.get(system), key(folder), lab_manifest=lab_manifest)


def of(connector: Any) -> Standing:
    """A connector's standing: its own when it says, else read for the system it serves (synthetic by its manifest
    only when no entry says otherwise)."""
    own = getattr(connector, "standing", None)
    if callable(own):
        result = own()
        if isinstance(result, Standing):
            return result
    name = getattr(connector, "system", None)
    name = name if type(name) is str else str(getattr(connector, "id", ""))
    return read(name, lab_manifest=getattr(connector, "synthetic_data", False) is True)


def observation_day(standing: Standing, now: datetime | None = None) -> int | None:
    """Which day of its observation period a real system is in (1 on the day its consent was recorded)."""
    if standing.kind != REAL or standing.since is None or standing.ceiling != OBSERVE:
        return None
    if any(step["step"] in ("reviewed", "withdrawn") for step in standing.steps):
        return None
    now = now or datetime.now(timezone.utc)
    return max(1, (now - standing.since).days + 1)


def review_opens(standing: Standing) -> datetime | None:
    """When a real system's observation period may be reviewed."""
    return standing.since + timedelta(days=OBSERVATION_DAYS) if standing.since is not None else None


def line(standing: Standing, now: datetime | None = None) -> str:
    """One line: where the system stands."""
    if standing.kind == SYNTHETIC:
        return "synthetic data"
    if standing.kind == UNKNOWN:
        return "not recorded as synthetic or real: observes only" if standing.since is None else \
            "real, but its consent can't be used: observes only"
    day = observation_day(standing, now)
    if day is not None:
        return f"real: observing, day {min(day, OBSERVATION_DAYS)} of {OBSERVATION_DAYS}" + \
            (" (ready for its review)" if day > OBSERVATION_DAYS else "")
    if standing.ceiling == OBSERVE:
        return "real: consent withdrawn, observes only"
    if standing.ceiling == OFF:
        return "real: every control waits for approval"
    return "real: automatic only for " + ", ".join(sorted(standing.kinds))


def next_step(standing: Standing, system: str, now: datetime | None = None) -> str | None:
    """The one command that raises the system's standing next, or None when nothing would."""
    if standing.synthetic or standing.ceiling == ON:
        return None
    if standing.kind == UNKNOWN:
        return f"bounded-agent consent {system} record" if standing.since is not None else \
            f"bounded-agent consent {system}"
    if any(step["step"] == "withdrawn" for step in standing.steps):
        return f"bounded-agent consent {system} record (with its owner's consent)"
    if standing.ceiling == OBSERVE:
        opens = review_opens(standing)
        return f"bounded-agent consent {system} review" + (
            f" (from {opens.date().isoformat()})" if opens and (now or datetime.now(timezone.utc)) < opens else "")
    return f"bounded-agent consent {system} automatic <kind> (with its owner's consent)"


def clamp(mode: str, standing: Standing) -> str:
    """The mode in force: the operator's, or the system's ceiling where that allows less."""
    return mode if standing.allows(mode) else standing.ceiling


def stricter(policy: dict[str, Any] | None, standing: Standing, *, controls: Iterable[str],
             kind_of: Callable[[str], str | None]) -> dict[str, Any] | None:
    """The reviewed policy as a real system may use it (D78): `consented_actions` names the only actions the Policy
    Gate and the grants let change it, those its owner agreed to (with their reversals, which consent records beside
    them); automatic only for the kinds opted in and within `REAL_LIMITS`; never contain first. A synthetic system's
    policy is returned as it is.

    `controls` names every action the system declares (forward, reversal and repair); `kind_of` gives a forward
    action's kind. The policy's own lists are kept, so it still covers the registry; nothing here allows more."""
    if policy is None or standing.synthetic:
        return policy
    agreed = standing.changes or frozenset()
    declared = set(controls)
    allowed = policy.get("allowed_actions")
    result = dict(policy)
    result["consented_actions"] = [name for name in allowed if name not in declared or name in agreed] \
        if type(allowed) is list else []
    automatic = result.get("autonomy")
    if type(automatic) is dict:
        tight = dict(automatic)
        eligible = automatic.get("eligible_actions")
        tight["eligible_actions"] = [name for name in eligible if name in agreed and kind_of(name) in standing.kinds] \
            if type(eligible) is list and standing.ceiling == ON else []
        for name in ("max_in_flight", "max_per_window"):
            value = automatic.get(name)
            tight[name] = min(value, REAL_LIMITS[name]) if type(value) is int else REAL_LIMITS[name]
        for name in ("window_seconds", "cooldown_seconds"):
            value = automatic.get(name)
            tight[name] = max(value, REAL_LIMITS[name]) if type(value) is int else REAL_LIMITS[name]
        tight.pop("contain_first_rules", None)
        result["autonomy"] = tight
    limits = result.get("limits")
    if type(limits) is dict and type(limits.get("actions")) is dict:
        actions = {}
        for name, rule in limits["actions"].items():
            if type(rule) is dict and type(rule.get("automatic")) is dict:
                most = rule["automatic"].get("max_duration_seconds")
                rule = {**rule, "automatic": {**rule["automatic"], "max_duration_seconds": min(
                    most, REAL_LIMITS["max_duration_seconds"]) if type(most) is int else REAL_LIMITS[
                    "max_duration_seconds"]}}
            actions[name] = rule
        result["limits"] = {**limits, "actions": actions}
    return result


def loopback(url: Any) -> bool:
    """Whether a model's base URL keeps evidence on this computer."""
    from urllib.parse import urlparse

    try:
        host = urlparse(str(url)).hostname
    except ValueError:
        return False
    return host in {"127.0.0.1", "localhost", "::1"}


# The instance's own system's standing, as the server reads it (one system per instance, D22): the agents that call a
# model read it before each request leaves (product/aliases.py). None outside an instance.
_SERVED: Callable[[], Standing] | None = None


def serve(reader: Callable[[], Standing] | None) -> None:
    """The instance names how its system's standing is read, once, as it starts."""
    global _SERVED
    _SERVED = reader


def served() -> Standing | None:
    """The instance's system's standing now; a reader that fails counts as a system nobody recorded."""
    if _SERVED is None:
        return None
    try:
        return _SERVED()
    except Exception:  # noqa: BLE001 - whatever went wrong, the evidence is treated as real
        return Standing(UNKNOWN, OBSERVE, "the system's standing can't be read: Bounded Response observes only")


def model_settings(settings: Any, standing: Standing) -> Any:
    """REAL-1c: what a model may read of a system whose data isn't known to be synthetic. Aliases are always on
    (H2b), and a model that isn't on this computer reads evidence redacted (product/redact.py). A synthetic system's
    settings are kept as they are."""
    if settings is None or standing.synthetic:
        return settings
    redacted = not loopback(getattr(settings, "base_url", None))
    try:
        return replace(settings, aliases=True, redact=redacted)
    except TypeError:  # settings that aren't the dataclass (a test's): the same, as a namespace
        return SimpleNamespace(**{**vars(settings), "aliases": True, "redact": redacted})
