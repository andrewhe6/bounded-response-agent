"""USE-2: why an instance isn't watching, analyzing or acting, and the one command that fixes each.

Pure: it reads facts trusted code gathered (the instance's own state, or, while it doesn't run, the files it reads at
its start) and names what keeps it from each stage, in the order a person would fix them. `bounded-agent check
<system>`, `bounded-agent status`, the hub and the dashboard's Controls all show this one list, so a reason reads the
same in every place. It changes nothing and prints no secret.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Mapping

# What a reason keeps the instance from: each stage needs the one before it.
WATCHING, ANALYZING, ACTING, AUTOMATIC = "watching", "analyzing", "acting", "acting automatically"
STAGES = (WATCHING, ANALYZING, ACTING, AUTOMATIC)


@dataclass(frozen=True)
class Blocker:
    """One reason: its key, the stage it stops, what it is in words, and the one command (or step) that fixes it."""
    key: str
    stops: str
    words: str
    fix: str

    def view(self) -> dict[str, str]:
        return asdict(self)


def _count(value: Any) -> str:
    """A count as a person reads it, with thousands marked; anything else as it is."""
    return f"{value:,}" if type(value) is int else str(value)


def _system_problem(kind: str, system: str, start: str | None) -> Blocker | None:
    """The watch's last read failed: what kind of failure, and what fixes it."""
    started = start or f"start {system}, then: bounded-agent verify-system {system}"
    if kind == "unreachable":
        return Blocker("unreachable", WATCHING, f"{system} doesn't answer: the watch can't read it", started)
    if kind == "unauthorized":
        return Blocker("tokens", WATCHING, f"{system} refuses Bounded Response's identity: its tokens aren't mounted, "
                                           "or the system was started without the override that mounts them",
                       start or f"bounded-agent identities {system}")
    if kind == "incompatible":
        return Blocker("incompatible", WATCHING, f"{system} no longer answers as its pinned manifest says",
                       f"bounded-agent review {system}")
    if kind in {"no_run", "between_runs"}:
        return Blocker(kind, WATCHING, f"{system} has no run to read yet", f"bounded-agent verify-system {system}")
    if kind == "settings":
        return Blocker("settings", WATCHING, "the system's settings can't be read", f"bounded-agent check {system}")
    return Blocker("read", WATCHING, f"the last read of {system} failed ({kind.replace('_', ' ')})",
                   f"bounded-agent verify-system {system}")


def blockers(facts: Mapping[str, Any], system: str, *, start: str | None = None) -> list[Blocker]:
    """What keeps `system`'s instance from watching, analyzing or acting, from `facts`; [] when nothing does.

    The facts (each optional; a missing one is not a reason):
      running        False when the instance doesn't run on this computer
      disabled       True when it is disabled in place (D40)
      watch_on       False when its watch is switched off (D71)
      problem        the watch's last read failure, by kind (`unreachable`, `unauthorized`, ...)
      unhealthy      True when the system's last read said its mission isn't met: flags wait until it recovers
      pin_problem    why its manifest isn't pinned (unpinned, or edited since its review); None when pinned
      shipped        True when the manifest ships with this build (its pin is a reviewed pull request)
      control_token  False when no control token is set, so no control can be sent
      model          False when no model is set up
      calls_used, calls_cap, calls_free_at   the last hour's model calls and the hourly cap (D64)
      day_budget     today's model use against the system's budget for the day (model_calls.DayBudget.view, FINAL-02)
      headless       False when analyses start only while a dashboard is open (the terminal says so)
      mode           the mode in force (D17): the operator's, capped by the standing
      standing       the system's standing (product/consent.Standing.view, D78): synthetic or real, and its cap
      write_block    why the instance may not write: `lease`, `reconciling` or `no_store`
      chain_broken   the records whose chain is broken (H4): nothing runs automatically
      automatic_used, automatic_limit, automatic_frees_at   bounded autonomy's budget in its window
    `start` is the command that starts the system with Bounded Response's override, when it is known.
    """
    found: list[Blocker] = []

    def add(key: str, stops: str, words: str, fix: str) -> None:
        found.append(Blocker(key, stops, words, fix))

    if facts.get("running") is False:
        add("not_running", WATCHING, "its instance isn't running on this computer", f"bounded-agent start {system}")
    if facts.get("disabled"):
        add("disabled", WATCHING, "it is disabled: no scan, analysis or control, and every grant refused",
            f"bounded-agent enable {system}")
    if facts.get("watch_on") is False:
        add("watch_off", WATCHING, "its watch is switched off: nothing is scanned", f"bounded-agent watch {system} on")
    problem = facts.get("problem")
    if type(problem) is str and problem:
        blocker = _system_problem(problem, system, start)
        if blocker is not None:
            found.append(blocker)
    if facts.get("unhealthy"):
        add("unhealthy", ANALYZING, f"{system} reports its mission unmet: flagged activity waits until it recovers",
            f"recover it with the system's own tools, then: bounded-agent verify-system {system}")
    if facts.get("model") is False:
        add("no_model", ANALYZING, "no model is set up: it watches and flags, but analyzes nothing", "bounded-agent setup")
    used, cap = facts.get("calls_used"), facts.get("calls_cap")
    if type(used) is int and type(cap) is int and cap > 0 and used >= cap:
        free = facts.get("calls_free_at")
        add("budget", ANALYZING, f"the last hour's model calls reached the hourly cap ({used} of {cap}): flags are "
                                 "kept, and no analysis starts" + (f" until {str(free)[11:16]} UTC" if free else ""),
            f"bounded-agent usage {system}")
    day = facts.get("day_budget")
    if isinstance(day, Mapping) and day.get("spent"):  # FINAL-02 (D85): no model call at all until the day frees
        if day.get("known") is False:
            add("day_budget", ANALYZING, "today's model use can't be read from its store, so no model is called until "
                                         "it can", f"bounded-agent check {system}")
        else:
            add("day_budget", ANALYZING, f"today's model budget is spent ({_count(day.get('calls'))} of "
                                         f"{_count(day.get('call_limit'))} calls, {_count(day.get('tokens'))} of "
                                         f"{_count(day.get('token_limit'))} tokens): flags are kept, and no model is "
                                         "called until 00:00 UTC",
                f"wait for 00:00 UTC, or raise model_calls_per_day or model_tokens_per_day in the [watch] table of its "
                f"integrations.toml, then bounded-agent stop {system} and bounded-agent start {system}")
    if facts.get("headless") is False:
        add("headless", ANALYZING, "analyses start only while its dashboard is open (analyze_headless is off)",
            f"set analyze_headless = true in the [watch] table of its integrations.toml, then bounded-agent stop {system} "
            f"and bounded-agent start {system}")
    pin = facts.get("pin_problem")
    if type(pin) is str and pin:
        edited = "changed since" in pin
        add("edited" if edited else "unpinned", ACTING,
            "its manifest or reference changed since its review: it observes only" if edited
            else "its manifest isn't pinned: it watches and analyzes, and every grant is refused",
            "a reviewed pull request that pins manifests/" + system + " in manifests/lock.json" if facts.get("shipped")
            else f"bounded-agent review {system}")
    if facts.get("no_actions"):
        add("no_actions", ACTING, "its manifest declares no control: it watches, analyzes and recommends, and sends "
                                  "nothing", f"an admin call the app offers, through an adapter (docs/guides/attach.md), "
                                             f"then: bounded-agent attach {system}")
    elif facts.get("control_token") is False:
        add("no_control_token", ACTING, "no control token is set: no control can be sent",
            f"bounded-agent identities {system}")
    mode = facts.get("mode")
    standing = facts.get("standing")
    capped = None  # D78: a real system's standing, or one nobody recorded, caps the mode
    if type(standing) is dict and standing.get("kind") != "synthetic" and standing.get("ceiling") in (
            "observe_only", "approval_only"):
        capped = standing["ceiling"]
        add("standing", ACTING if capped == "observe_only" else AUTOMATIC,
            str(standing.get("reason") or standing.get("line") or "its standing caps its mode"),
            str(standing.get("next") or f"bounded-agent consent {system}"))
    if mode == "observe_only" and capped != "observe_only":
        add("observe_only", ACTING, "its mode is Observe only: every grant is refused", f"bounded-agent mode {system} approval")
    block = facts.get("write_block")
    if block == "lease":
        add("lease", ACTING, "another instance of this system holds its writer lease: this one observes only",
            "bounded-agent list (stop the other instance there)")
    elif block == "reconciling":
        add("reconciling", ACTING, "an operation from before a restart isn't reconciled yet: nothing new is sent until "
                                   "the system's read-only lookup settles it", f"bounded-agent follow {system}")
    elif block == "no_store":
        add("no_store", ACTING, "its store is unavailable, so no write can be recorded before it is sent",
            f"bounded-agent check {system}")
    if mode == "approval_only" and capped is None:
        add("approval_only", AUTOMATIC, "its mode is Approval only: every control waits for your approval",
            f"bounded-agent mode {system} bounded")
    broken = facts.get("chain_broken")
    if broken:
        add("chain", AUTOMATIC, "its records were edited outside Bounded Response ("
            + ", ".join(map(str, broken)) + "): every action waits for a person",
            f"bounded-agent history {system} --reseal (once you have looked at what changed)")
    used, limit = facts.get("automatic_used"), facts.get("automatic_limit")
    if mode == "bounded_autonomy" and type(used) is int and type(limit) is int and used >= limit:
        free = facts.get("automatic_frees_at")
        add("automatic_budget", AUTOMATIC, f"bounded autonomy's budget is spent ({used} of {limit} in its window)"
            + (f" until {str(free)[11:16]} UTC" if free else ""), f"bounded-agent usage {system}")
    return found


def summary(found: list[Blocker]) -> str:
    """One line: the first stage something stops, and how many reasons there are; empty when nothing does."""
    if not found:
        return ""
    first = min(found, key=lambda item: STAGES.index(item.stops))
    more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
    return f"not {first.stops}: {first.words}{more}"
