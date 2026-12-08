"""`bounded-agent consent <system>`: synthetic or real, the owner's consent, and each step a real system earns
(REAL-1, decisions D58 and D78).

    bounded-agent consent <system>                  where it stands; with no record yet, ask and record one
    bounded-agent consent <system> record           ask again: synthetic or real (a real one starts observing anew)
    bounded-agent consent <system> review           a real system's observation period reviewed: Approval only
    bounded-agent consent <system> automatic KIND   one action kind opted in to run automatically, within REAL_LIMITS
    bounded-agent consent <system> withdraw         the owner's consent withdrawn: Observe only, at once

Attach asks the first question itself (`ask`), before it starts or changes anything. Each answer is written to the
private folder's `consent.json`, signed with the local lock's key (product/consent.py); a running instance reads it
on every check, so a step applies at its next one and a withdrawal at once. The record holds who answered and when;
the questions are asked at the terminal, or answered from `--answers` (`system_data`, `owner`, `owner_agrees`,
`flags_reviewed`, `changes`, `drill_system`, `replace`). A review that agrees to any action names the copy, with
synthetic data, it was drilled on (REAL-2, D79): its decision history must show each one applied, verified and then
undone or ended. Nothing here runs a command or reaches the system.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from bounded_agent import private, review, systems
from bounded_agent.ask import Asker
from bounded_agent.systems import Attached
from product import consent, paths
from product.autonomy import AUTONOMY_KINDS

ACTIONS = ("show", "record", "review", "automatic", "withdraw")
DATA = [("synthetic", "a lab, a test copy or a demo: every record in it is made up"),
        ("real", "a system run for real: its records are about real people, accounts or business")]


def manifest_synthetic(record: Attached) -> bool:
    """Whether the system's manifest says its data is synthetic (this build's shipped manifests do; a draft never)."""
    from integrations.contract.manifest import load

    try:
        return load(record.system, local=record.manifest == "local").synthetic
    except ValueError:
        return False


def standing_of(record: Attached) -> consent.Standing:
    return consent.read(record.system, lab_manifest=manifest_synthetic(record))


def stamp(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")


def step(name: str, by: str, now: datetime | None = None, **fields: Any) -> dict[str, Any]:
    return {"step": name, "at": stamp(now), "by": by, **fields}


def write(system: str, entry: dict[str, Any]) -> dict[str, Any]:
    """The system's entry, signed with the local lock's key and written in place of any earlier one."""
    folder = paths.config_dir()
    entry = {name: value for name, value in entry.items() if name != "signature"}
    problem = consent.shape({**entry, "signature": ""})
    if problem is not None:
        raise ValueError(f"That record isn't one consent writes: {problem}.")
    entry["signature"] = consent.sign(review.key(folder), system, entry)
    entries = {name: value for name, value in consent.raw(folder).items() if name != system}
    entries[system] = entry
    private.write(folder / consent.FILE, consent.serialize(entries), replace=True)
    return entry


def remove(system: str) -> bool:
    """Remove the system's entry (detach does); False when it had none."""
    folder = paths.config_dir()
    entries = consent.raw(folder)
    if system not in entries:
        return False
    del entries[system]
    private.write(folder / consent.FILE, consent.serialize(entries), replace=True)
    return True


def reads_of(record: Attached) -> str:
    """What Bounded Response reads of the system, in one line the owner agrees to."""
    if record.adapter:
        services = ", ".join(record.log_services) or "its services"
        text = f"the output of {services} in Compose project {record.project}, through the adapter attach generates"
    else:
        text = f"the agent contract's reads at {record.read_url}: its events, health, counters and controls"
    return text[:300]


def _owner(value: str) -> str:
    value = value.strip()
    if not 0 < len(value) <= 80 or any(mark in value for mark in "\r\n"):
        raise ValueError("A name of up to 80 characters.")
    return value


def agreed(asker: Asker, question: str) -> bool:
    """The owner's agreement, as the person states it: never a default, so `--yes` can't give it; `owner_agrees` in
    `--answers` (true or false), typed at the terminal, or answered on the hub's page."""
    def check(value: str) -> str:
        if value.strip().lower() in {"y", "yes", "true"}:
            return "yes"
        if value.strip().lower() in {"n", "no", "false"}:
            return "no"
        raise ValueError("Answer yes or no.")
    return asker.text("owner_agrees", f"{question} (yes or no)", check=check) == "yes"


def ask(record: Attached, asker: Asker, say: Callable[[str], None], *, again: bool = False,
        now: datetime | None = None, noted: bool = False) -> str:
    """Attach's question (REAL-1a): is the system's data synthetic or real? For a real system, who owns it and whether
    they agree, after saying that real-system support is experimental (FINAL-07), unless that was `noted` already.
    Asked only when the system has no entry, unless `again`. Returns the kind recorded or kept; raises ValueError,
    recording nothing, when a real system's owner doesn't agree or it uses a shipped manifest."""
    folder = paths.config_dir()
    existing = consent.raw(folder).get(record.system)
    if existing is not None and not again:
        say(f"{record.system}: {consent.line(standing_of(record), now)}.")
        return str(existing.get("kind"))
    shipped = record.manifest == "committed"
    kind = asker.choose("system_data", f"Is {record.system}'s data synthetic or real?", DATA,
                        default="synthetic" if shipped else None)
    by = review.reviewer_name(asker, None)
    if kind == consent.SYNTHETIC:
        write(record.system, {"kind": consent.SYNTHETIC, "steps": [step("recorded", by, now)]})
        say(f"Recorded {record.system}'s data as synthetic, as stated by {by}.")
        return kind
    if shipped:
        raise ValueError(f"The manifest this build ships for {record.system} describes a lab whose data is synthetic: "
                         "a real system can't use it. Attach it under another name (--name) so Bounded Response drafts "
                         "a manifest from it. Nothing was recorded.")
    if not noted:
        say(consent.EXPERIMENTAL)  # FINAL-07 (D84)
    owner = asker.text("owner", "Who owns this system and agrees that Bounded Response watches it", check=_owner)
    reads = reads_of(record)
    say(f"Bounded Response reads {reads}. It observes only, changing nothing, for at least {consent.OBSERVATION_DAYS} "
        "days; then a person reviews what it flagged, and only the actions the owner agrees to may run, each after "
        "approval. Evidence a hosted model reads is redacted first, with aliases for every client, account and "
        "document.")
    if not agreed(asker, f"Has {owner} agreed to that?"):
        raise ValueError(f"Attach a real system only with its owner's consent: nothing was recorded for {record.system}.")
    write(record.system, {"kind": consent.REAL, "owner": owner, "reads": reads, "steps": [step("recorded", by, now)]})
    say(f"Recorded {owner}'s consent for {record.system}, as stated by {by}: Observe only from now, day 1 of "
        f"{consent.OBSERVATION_DAYS}.")
    return kind


def show(record: Attached, say: Callable[[str], None], now: datetime | None = None) -> None:
    standing = standing_of(record)
    say(f"{record.system}: {consent.line(standing, now)}.")
    if standing.reason:
        say(f"  {standing.reason}.")
    if standing.owner:
        say(f"  Owner: {standing.owner}.")
    if standing.changes:
        say(f"  May change: {', '.join(sorted(standing.changes))}.")
    if standing.kinds:
        limits = consent.REAL_LIMITS
        say(f"  Automatic: {', '.join(sorted(standing.kinds))}, at most {limits['max_per_window']} an hour, "
            f"{limits['cooldown_seconds'] // 60} minutes apart, each for at most {limits['max_duration_seconds']} s.")
    for item in standing.steps:
        detail = (f": {', '.join(item['changes']) or 'nothing'} may change" if item["step"] == "reviewed" else
                  f": {item['kind']}" if item["step"] == "automatic" else "")
        say(f"  {item['at']}  {item['step']} by {item['by']}{detail}")


def _entry(record: Attached) -> dict[str, Any] | None:
    entry = consent.raw(paths.config_dir()).get(record.system)
    return dict(entry) if type(entry) is dict else None


def _actions(record: Attached) -> list[dict[str, Any]]:
    from integrations.contract.manifest import load

    try:
        manifest = load(record.system, local=record.manifest == "local")
    except ValueError:
        return []
    return list(manifest.actions)


def drilled(record: Attached, picked: list[str], copy_name: str, *, now: datetime | None = None) -> list[str]:
    """REAL-2 (D79): what keeps `copy_name` from counting as the drill of `picked` on `record`, or nothing. The copy is
    an attached system whose standing is synthetic, whose manifest declares each picked action with the same kind,
    and whose decision history shows each one applied and verified, then undone or ended by its own clock."""
    from bounded_agent import agents, history

    copy = systems.load(copy_name)
    if copy is None or copy.system == record.system:
        return [f"{copy_name} isn't another attached system"]
    if not standing_of(copy).synthetic:
        return [f"{copy_name}'s data isn't recorded as synthetic (bounded-agent consent {copy_name})"]
    kinds = {action["name"]: action.get("kind") for action in _actions(record)}
    theirs = {action["name"]: action.get("kind") for action in _actions(copy)}
    try:
        decisions = history.records(agents.runtime(copy.system) / history.STORE)
    except (history.Unreadable, ValueError):
        decisions = []
    now = now or datetime.now(timezone.utc)
    missing = []
    for name in picked:
        if theirs.get(name) != kinds.get(name):
            missing.append(f"{copy_name} doesn't declare {name} as {record.system} does")
            continue
        if not any(_drilled(item, name, now) for item in decisions):
            missing.append(f"{copy_name}'s history has no {name} applied, verified and then undone or ended")
    return missing


def _drilled(item: dict[str, Any], name: str, now: datetime) -> bool:
    outcome, undo = item.get("outcome") or {}, item.get("undo") or {}
    if item.get("action") != name or outcome.get("status") != "verified":
        return False
    if undo.get("status") == "restored":
        return True
    try:
        ends = datetime.fromisoformat(str(outcome.get("ends_at")))
    except ValueError:
        return False
    return ends.tzinfo is not None and ends <= now


def _real_entry(record: Attached, say: Callable[[str], None]) -> tuple[dict[str, Any], consent.Standing] | None:
    """The real system's entry, verified and not withdrawn; None (having said why) otherwise."""
    standing = standing_of(record)
    entry = _entry(record)
    if entry is None or standing.kind != consent.REAL:
        say(f"{record.system}: {consent.line(standing)}. Only a real system's steps are recorded here"
            + (f" ({standing.reason})." if standing.reason else "."))
        return None
    if any(item["step"] == "withdrawn" for item in standing.steps):
        say(f"{record.system}'s consent was withdrawn: record it again first (bounded-agent consent {record.system} "
            "record).")
        return None
    return entry, standing


def review_step(record: Attached, asker: Asker, say: Callable[[str], None], *, now: datetime | None = None,
                trends: Callable[..., int] | None = None) -> int:
    """REAL-1b: a real system's observation period reviewed. It must have lasted `OBSERVATION_DAYS` days, the
    manifest and its baseline must be pinned, the person says they reviewed its flags, and names what the owner
    agrees may be changed. Then Approval only."""
    from bounded_agent.detach import pin_state

    found = _real_entry(record, say)
    if found is None:
        return 1
    entry, standing = found
    now = now or datetime.now(timezone.utc)
    opens = consent.review_opens(standing)
    if opens is None or now < opens:
        say(f"{record.system}: {consent.line(standing, now)}; its review opens on "
            f"{opens.date().isoformat() if opens else '?'}.")
        return 1
    pinned = pin_state(record)
    if not pinned.startswith("pinned"):
        say(f"Pin {record.system}'s manifest and its baseline first: bounded-agent review {record.system}.")
        return 1
    days = min(90, max(1, (now - standing.since).days + 1)) if standing.since else consent.OBSERVATION_DAYS
    say(f"What {record.system}'s watch flagged in the last {days} days:")
    if trends is None:
        from bounded_agent import terminal_views
        trends = terminal_views.trends
    if trends(record.system, days, say) != 0:
        say("  (its instance isn't running: its dashboard's History shows the same once it is)")
    if not asker.yes("flags_reviewed", "Have you reviewed every flag of its observation period, and pinned the "
                     "baseline additions you meant to?", default=False):
        say("Nothing was recorded: review its flags first (its dashboard's History, or bounded-agent trends).")
        return 1
    actions = _actions(record)
    say("What it may change, once a person approves each request (none, until the owner agrees):")
    for action in actions:
        say(f"  {action['name']}: {action['label']}" + (f" (undone by {action['reversal']})" if action.get("reversal")
                                                          else ""))
    names = {action["name"]: action for action in actions}

    def chosen(value: str) -> str:
        picked = [part.strip() for part in value.replace(";", ",").split(",") if part.strip()]
        if picked in ([], ["none"]):
            return ""
        unknown = [name for name in picked if name not in names]
        if unknown:
            raise ValueError(f"Not an action of {record.system}: {', '.join(unknown)}.")
        return ",".join(dict.fromkeys(picked))

    picked = [name for name in asker.text("changes", "Which actions does its owner agree may change it (names, "
                                          "separated by commas, or none)", check=chosen).split(",") if name]
    drill = None
    if picked:  # REAL-2 (D79): each agreed action drilled on a copy with synthetic data first
        drill = asker.text("drill_system", f"Which attached copy of {record.system}, with synthetic data, were "
                           f"{', '.join(picked)} drilled on (applied, verified and undone there)?",
                           check=lambda value: value.strip())
        missing = drilled(record, picked, drill, now=now)
        if missing:
            say("Nothing was recorded. Drill each action on a copy with synthetic data first: "
                + "; ".join(missing) + ".")
            return 1
    if picked and not agreed(asker, f"Has {standing.owner} agreed that {', '.join(picked)} may change "
                                    f"{record.system}, each after a person's approval?"):
        say("Nothing was recorded.")
        return 1
    changes = list(dict.fromkeys(picked + [names[name]["reversal"] for name in picked if names[name].get("reversal")]))
    entry["steps"] = [*entry["steps"], step("reviewed", review.reviewer_name(asker, None), now, changes=changes,
                                            flags_reviewed=True, **({"drill": drill} if drill else {}))]
    write(record.system, entry)
    say(f"Recorded the review of {record.system}'s observation period: Approval only from its next check; "
        + (f"only {', '.join(picked)} (and their undos) may change it, each after approval."
           if picked else "nothing may change it yet."))
    return 0


def automatic_step(record: Attached, kind: str | None, asker: Asker, say: Callable[[str], None], *,
                   now: datetime | None = None) -> int:
    """REAL-1b: one action kind opted in to run automatically on a real system, within REAL_LIMITS."""
    if kind not in AUTONOMY_KINDS:
        say(f"Name an action kind that may run automatically: {', '.join(sorted(AUTONOMY_KINDS))}.")
        return 1
    found = _real_entry(record, say)
    if found is None:
        return 1
    entry, standing = found
    if not any(item["step"] == "reviewed" for item in standing.steps):
        say(f"{record.system}'s observation period isn't reviewed yet: bounded-agent consent {record.system} review.")
        return 1
    if kind in standing.kinds:
        say(f"{kind} already runs automatically on {record.system}.")
        return 0
    eligible = [action["name"] for action in _actions(record)
              if action.get("kind") == kind and action["name"] in (standing.changes or frozenset())]
    if not eligible:
        say(f"None of the actions its owner agreed to is of the kind {kind}: review it again to add one "
            f"(bounded-agent consent {record.system} review).")
        return 1
    limits = consent.REAL_LIMITS
    say(f"{', '.join(eligible)} may then run without a person's approval when every automatic check passes and the "
        f"pinned policy names it, at most {limits['max_per_window']} an hour, {limits['cooldown_seconds'] // 60} "
        f"minutes apart, each for at most {limits['max_duration_seconds']} s; every other control still waits.")
    if not agreed(asker, f"Has {standing.owner} agreed to that?"):
        say("Nothing was recorded.")
        return 1
    entry["steps"] = [*entry["steps"], step("automatic", review.reviewer_name(asker, None), now, kind=kind)]
    write(record.system, entry)
    say(f"Recorded: {kind} may run automatically on {record.system} from its next check, once its mode is Bounded "
        "autonomy.")
    return 0


def withdraw_step(record: Attached, asker: Asker, say: Callable[[str], None], *, now: datetime | None = None) -> int:
    """The owner's consent withdrawn: Observe only at the instance's next check, until consent is recorded again."""
    found = _real_entry(record, say)
    if found is None:
        return 1
    entry, _ = found
    entry["steps"] = [*entry["steps"], step("withdrawn", review.reviewer_name(asker, None), now)]
    write(record.system, entry)
    say(f"Recorded the withdrawal: {record.system} is Observe only from its instance's next check, and no grant is "
        "issued or used for it, an undo's included. A control it applied stays until its time is up or someone undoes "
        "it in the system itself.")
    return 0


def main(system: str, action: str, kind: str | None, asker: Asker, say: Callable[[str], None] = print) -> int:
    record = systems.load(system)
    if record is None:
        say(f"{system} isn't attached: bounded-agent attach.")
        return 1
    noted = (_entry(record) or {}).get("kind") == consent.REAL or str(asker.answers.get("system_data")) == consent.REAL
    if noted:  # FINAL-07 (D84): a real system's steps are said to be experimental first
        say(consent.EXPERIMENTAL)
    try:
        if action == "show":
            if _entry(record) is None:
                ask(record, asker, say, noted=noted)
            show(record, say)
            return 0
        if action == "record":
            if _entry(record) is not None and not asker.yes(
                    "replace", f"Replace {system}'s record? A real system starts its observation period again.",
                    default=False):
                return 1
            ask(record, asker, say, again=True, noted=noted)
            return 0
        if action == "review":
            return review_step(record, asker, say)
        if action == "automatic":
            return automatic_step(record, kind, asker, say)
        return withdraw_step(record, asker, say)
    except ValueError as problem:
        say(str(problem))
        return 1
