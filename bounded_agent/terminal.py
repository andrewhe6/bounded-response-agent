"""Answer and steer the instances from the terminal (Q20, Z2; decisions D39 and D47).

    bounded-agent requests [SYSTEM] [--dismiss ID]      what waits for a person, in each running instance, and
                                                        what expired unanswered until it is dismissed
    bounded-agent approve ACTION-ID [--yes]             approve one exactly, then its real outcome
    bounded-agent reject ACTION-ID [--reason TEXT]      reject one, with an optional reason (data, never an
                                                        instruction)
    bounded-agent undo ACTION-ID                        ask for the undo of a verified control; it then waits
                                                        for the same approval as any undo
    bounded-agent undo SYSTEM [EVENT-ID]                what can be undone or repaired there, or ask for one
    bounded-agent choose SYSTEM [ACTION] [--target T]   the other eligible options, or choose one; it then
                                                        waits for approval
    bounded-agent analyze SYSTEM [--no-wait]            start an analysis (Analyze now), then its outcome
    bounded-agent map SYSTEM [--yes]                    map the system again, then the draft's outcome
    bounded-agent mode SYSTEM [bounded|approval|observe]  its mode, or switch it
    bounded-agent watch SYSTEM [on|off]                 whether its watch is on, or switch it
    bounded-agent relearn SYSTEM [--yes]                learn the counters' rates again
    bounded-agent follow SYSTEM [--no-ask]              its loop, one line per step, asking when a request waits

Each attached system's instance listens on loopback. The terminal reaches it with the per-run local API
token Bounded Response wrote in its runtime folder (`agent.token`, readable by this user alone, removed when
it stops) and names itself (`X-Bounded-Source: terminal`). It sends only what the dashboard's buttons
send, so the policy gate and the review run again before any grant, and the grant never leaves Bounded
Response. A request is named by its action ID (`OP-...`, the operations journal's ID), an undo by its
own (`RBK-...`). Nothing here prints a token or calls a model.

This module is the commands. Reaching an instance is `terminal_client.py`; what waits in it, an answer and its
outcome, and an undo asked for are `terminal_requests.py` (CODE-4).
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Callable

from bounded_agent import agents, systems
from bounded_agent.ask import Asker
from bounded_agent.systems import Attached
from product.paths import SYSTEM_NAME
# Reaching an instance, and what waits in it with its answers, are in modules of their own (CODE-4); what this module
# and its callers use of them is imported here, as before. `connect` stays here, where the tests replace it.
from bounded_agent.terminal_client import SOURCE, Agent, Unreachable, http_transport, token_of
from bounded_agent.terminal_requests import (MONITORING, _find, _values, answer, answerable, dismiss_expired,
                                             refusal, request_undo, show, undo_key, undoable, waiting, waiting_in)
from bounded_agent.terminal_requests import send as send

POLL_SECONDS = 2.0
ANALYSIS_SECONDS = 600       # how long analyze and map wait for theirs


def connect(record: Attached, *, source: str = SOURCE) -> Agent | None:
    """The system's instance, if it runs on this computer and left its token; else None."""
    if record.mode == "container" or not agents.status(record).running:
        return None
    token = token_of(record)
    if token is None:
        return None
    return Agent(record, http_transport(agents.status(record).port or record.port or 0), token, source)


def running(system: str | None = None, say: Callable[[str], None] = print) -> list[Agent]:
    """The running instances of every attached system, or of one."""
    records = [systems.load(system)] if system else systems.attached()
    found = []
    if not records:
        say("No system is attached yet: bounded-agent attach.")
    for record in records:
        if record is None:
            say(f"{system} isn't attached (bounded-agent list).")
            continue
        agent = connect(record)
        from bounded_agent.pausing import paused
        if agent is None:
            say(f"{record.system}: its instance isn't running here (bounded-agent start {record.system})"
                + (", and it is disabled." if paused(record) else "."))
        elif paused(record):
            say(f"{record.system}: disabled, so nothing waits (bounded-agent enable {record.system}).")
        else:
            found.append(agent)
    return found


# ----- what waits -----


def requests(system: str | None, say: Callable[[str], None] = print, *, found: list[Agent] | None = None,
             dismiss: str | None = None) -> int:
    """`bounded-agent requests [SYSTEM] [--dismiss ID]`: what waits for you in each running instance, and what
    expired unanswered (Z1d) until you dismiss it."""
    found = running(system, say) if found is None else found
    if dismiss is not None:
        return dismiss_expired(dismiss, found, say)
    rows, expired = [], []
    for agent in found:
        try:
            rows += waiting_in(agent)
            expired += [(agent.system, item) for item in agent.get("/api/inbox").get("expired") or []]
        except Unreachable as problem:
            say(str(problem))
    ready = answerable(rows)
    for row in ready:
        show(row, say)
        say(f"  answer: bounded-agent approve {row['id']}  |  bounded-agent reject {row['id']}"
            + (" [--reason TEXT]" if row["where"] != "undo" else ""))
    if len(rows) > len(ready):  # D69: it shows once the Response agent is done deciding its incident
        say(f"{len(rows) - len(ready)} more request(s) show here once the Response agent is done deciding their incident.")
    if found and not rows:
        say("Nothing waits for you.")
    for name, item in expired:
        say(f"{name}  {item['action_id']}  {item['action']} -> {item['target']}  expired unanswered at "
            f"{item['ended_at'][:19].replace('T', ' ')} UTC ({item['reason']})")
        say(f"  seen it: bounded-agent requests --dismiss {item['action_id']}  |  look again: bounded-agent analyze {name}")
    return 0


# ----- answering -----


def approve(action_id: str, asker: Asker, say: Callable[[str], None] = print, *, found: list[Agent] | None = None,
            sleep: Callable[[float], None] = time.sleep, no_undo: bool = False) -> int:
    """Approve one waiting request. A change that can't be undone (D74) also takes `no_undo` (`--no-undo`): the
    person's acknowledgement, which `--yes` never gives."""
    hit = _find(action_id, running(None, say) if found is None else found, say)
    if hit is None:
        return 1
    agent, row = hit
    show(row, say)
    if row.get("no_undo") and not no_undo:
        say("Left it waiting: this change can't be undone. Approve it with --no-undo once you understand that.")
        return 1
    if not asker.yes("approve", f"Approve {row['action']} on {row['target']} exactly as shown?",
                     default=asker.assume_yes):
        say("Left it waiting.")
        return 1
    return answer(agent, row, "approve", say, sleep=sleep, acknowledged=bool(row.get("no_undo")))


def reject(action_id: str, asker: Asker, say: Callable[[str], None] = print, *, reason: str | None = None,
           found: list[Agent] | None = None) -> int:
    hit = _find(action_id, running(None, say) if found is None else found, say)
    if hit is None:
        return 1
    agent, row = hit
    show(row, say)
    if reason is None and row["where"] != "undo":
        reason = asker.text("reason", "Why? (optional; Bounded Response reads it as your note, never as an instruction)",
                            default="") or None
    if not asker.yes("reject", f"Reject {row['action']} on {row['target']}?", default=asker.assume_yes):
        say("Left it waiting.")
        return 1
    return answer(agent, row, "reject", say, reason=reason)


def undo(action_id: str, say: Callable[[str], None] = print, *, found: list[Agent] | None = None,
         key: str | None = None) -> int:
    """Ask for the undo of the verified control an action ID applied; it then waits for approval. A system's
    name lists what can be undone there, and with an event ID asks for that one (Z2)."""
    if SYSTEM_NAME.fullmatch(action_id):
        hits = running(action_id, say) if found is None else [agent for agent in found if agent.system == action_id]
        if not hits:
            if found is not None:
                say(f"No running instance is named {action_id[:40]} (bounded-agent list).")
            return 1
        return undo_key(hits[0], key, say) if key else undoable(hits[0], say)
    found = running(None, say) if found is None else found
    for agent in found:
        row, error = request_undo(agent, action_id)
        if row is None:
            if not error.startswith("no control it applied"):
                say(f"Refused: {error}")
                return 1
            continue
        say(f"The undo {row['id']} ({row['action']} on {row['target']}) waits for your approval: "
            f"bounded-agent approve {row['id']}")
        return 0
    if found:
        say(f"No control the instances applied with the ID {action_id[:40]} can be undone now.")
    return 1


# ----- steering one instance (Z2): what a dashboard's buttons do, over the same routes -----

MODES = {"bounded_autonomy": "the controls the policy lets run automatically may run without your approval, within its "
                             "limits; everything else, and every undo, waits for you",
         "approval_only": "every control, undo and repair waits for your approval",
         "observe_only": "it watches, analyzes and proposes, and nothing is approved or applied; what waits is withdrawn"}


def one(system: str, say: Callable[[str], None], agent: Agent | None = None) -> Agent | None:
    """One attached system's running instance, or None with why."""
    if agent is not None:
        return agent
    found = running(system, say)
    return found[0] if found else None


def mode(system: str, wanted: str | None, asker: Asker, say: Callable[[str], None] = print, *,
         agent: Agent | None = None) -> int:
    """`bounded-agent mode SYSTEM [MODE]`: the mode, or switch it, as the dashboard's header does: a mode that
    allows more applies only once it is recorded."""
    agent = one(system, say, agent)
    if agent is None:
        return 1
    now = agent.get("/api/autonomy")
    if wanted is None:
        say(f"{system}: {words(now['mode'])}: {MODES.get(now['mode'], '')}.")
        if now.get("eligible_actions"):
            say(f"  may run automatically by the policy: {', '.join(now['eligible_actions'])}; "
                f"{now.get('used')} of {now.get('limit')} used")
        return 0
    wanted = next(name for name in MODES if name.startswith(wanted))  # the command offers these three
    if wanted == now["mode"]:
        say(f"{system} is already in {words(wanted)}.")
        return 0
    say(f"{words(wanted)}: {MODES[wanted]}.")
    if not asker.yes("mode", f"Switch {system} from {words(now['mode'])} to {words(wanted)}?", default=asker.assume_yes):
        say("Left as it is.")
        return 1
    status, reply = agent.call("POST", "/api/autonomy", {"mode": wanted})
    if status != 200:
        say(f"Not switched: {refusal(reply)}")
        return 1
    say(f"{system} is in {words(wanted)}." + ("" if reply.get("recorded", True) else " It couldn't be recorded in the audit."))
    return 0


def words(name: str) -> str:
    return name.replace("_", " ").capitalize()


def options(response: dict[str, Any]) -> list[dict[str, Any]]:
    """The other eligible options of the proposal that waits, one row for each target an option may take."""
    proposal = response.get("proposal")
    if response.get("status") != "completed" or not proposal or response.get("operator_choice"):
        return []
    rows = []
    for item in (proposal.get("observed_comparison") or {}).get("candidates") or []:
        if item.get("action") == MONITORING or not item.get("preconditions_hold") or not item.get("executable"):
            continue
        for target in item.get("targets") or [item.get("target")]:
            if (item["action"], target) != (proposal.get("action"), proposal.get("target")):
                rows.append({"action": item["action"], "target": target,
                             "stops": bool(item.get("would_stop_observed_activity")),
                             "disruption": item.get("disruption_rank")})
    return rows


def choose(system: str, action: str | None, target: str | None, say: Callable[[str], None] = print, *,
           agent: Agent | None = None) -> int:
    """`bounded-agent choose SYSTEM [ACTION] [--target TARGET]`: the other eligible options of the proposal that
    waits, or choose one. Trusted code builds its proposal, the Policy Gate judges it, and it waits for approval."""
    agent = one(system, say, agent)
    if agent is None:
        return 1
    response = agent.get("/api/response")
    rows = options(response)
    if not rows:
        say(f"{system}: no proposal waits with another option to choose (bounded-agent requests {system}).")
        return 1
    proposal = response["proposal"]
    if action is None:
        say(f"{system} proposes {proposal['action']} -> {proposal['target'] or 'no target'}. You may choose instead:")
        for row in rows:
            say(f"  {row['action']} -> {row['target']}  ({'stops the activity' if row['stops'] else 'stops part of it'}, "
                f"disruption {row['disruption']})")
        say(f"  choose: bounded-agent choose {system} ACTION [--target TARGET]")
        return 0
    hits = [row for row in rows if row["action"] == action and target in (None, row["target"])]
    if len(hits) != 1:
        say(f"Name one option{' and its --target' if len(hits) > 1 else ''}: "
            + ("; ".join(f"{row['action']} -> {row['target']}" for row in (hits or rows))) + ".")
        return 1
    status, reply = agent.call("POST", "/api/response/choose", {
        "proposal_id": proposal["proposal_id"], "action": hits[0]["action"], "target": hits[0]["target"]})
    if status != 200 or not (reply or {}).get("proposal"):
        say(f"Refused: {refusal(reply)}")
        return 1
    made = reply["proposal"]
    say(f"Chosen: {made['action']} -> {made['target']} ({_values(made)}). It waits for your approval: "
        f"bounded-agent approve {made['action_id']}")
    return 0


# OPT-5 (D82): what a person may end of the choices that change nothing, and what each says once ended.
OBSERVE_ENDS = {"end_closer": "Watching closer ended.", "end_wait": "The wait ended; the analysis runs again.",
                "clear_escalation": "The escalation is cleared; its flags are analyzed again."}


def observe(system: str, end: str | None, incident: str | None = None, say: Callable[[str], None] = print, *,
            agent: Agent | None = None) -> int:
    """`bounded-agent observe SYSTEM [--end WHAT] [--incident ID]`: what is being observed (watching closer, a wait,
    escalations), or end one."""
    agent = one(system, say, agent)
    if agent is None:
        return 1
    if end is None:
        observing = (agent.get("/api/overview?log_after=0").get("watch") or {}).get("observing") or {}
        closer, wait = observing.get("closer"), observing.get("wait")
        if closer:
            say(f"Watching closer until {closer.get('until')}: {', '.join(closer.get('subjects') or []) or 'the flagged '
                'units'} flag at {closer.get('percent')}% of their rules' thresholds (end it: --end end_closer).")
        if wait:
            say(f"Waiting for new evidence until {wait.get('until')} (end it now: --end end_wait).")
        for item in observing.get("escalated") or []:
            say(f"Escalated: {item.get('incident') or 'an incident'}: {item.get('reason')} "
                f"(clear it: --end clear_escalation --incident {item.get('incident')}).")
        if not (closer or wait or observing.get("escalated")):
            say(f"{system}: nothing is being watched closer, waited for or escalated.")
        return 0
    status, reply = agent.call("POST", "/api/observe", {"end": end, **({"incident": incident} if incident else {})})
    if status != 200:
        say(f"Not ended: {refusal(reply)}")
        return 1
    say(f"{system}: {OBSERVE_ENDS[end]}")
    return 0


def analyze(system: str, say: Callable[[str], None] = print, *, wait: bool = True, agent: Agent | None = None,
            sleep: Callable[[float], None] = time.sleep, seconds: float = ANALYSIS_SECONDS) -> int:
    """`bounded-agent analyze SYSTEM`: Analyze now, within its own model budget, then how it ended."""
    agent = one(system, say, agent)
    if agent is None:
        return 1
    overview = agent.get("/api/overview?log_after=0")
    status, reply = agent.call("POST", "/api/analysis/start", {
        "minutes": (overview.get("watch") or {}).get("window_minutes", 60),
        "mode": (overview.get("connector") or {}).get("id", "")})
    if status != 202:
        say(f"Not started: {refusal(reply)}")
        return 1
    say(f"{system}: an analysis started: Investigation, then Response.")
    if not wait:
        return 0
    deadline = time.monotonic() + seconds
    while True:
        data = agent.get("/api/overview?log_after=0")
        if not (data.get("analysis") or {}).get("running"):
            break
        if time.monotonic() > deadline:
            say(f"Still running after {seconds:.0f} s: bounded-agent follow {system} shows how it ends.")
            return 1
        sleep(1.0)
    stopped = data["analysis"]["investigation"]
    report = stopped.get("report")
    if not report:
        say(f"Investigation: {stopped.get('status')}: {stopped.get('message', '')}")
        return 1
    say(f"Investigation: {words(report['risk_level'])} ({report['confidence']} confidence): {report['assessment']}")
    response = data.get("response") or {}
    made = response.get("proposal")
    if not made:
        say(f"Response: {response.get('status')}: {response.get('message', '')}")
        return 1
    say(f"Response: {made['action']}" + (f" -> {made['target']}" if made.get("target") else "")
        + (f"; the gate: {made['gate']['outcome']}" if made.get("gate") else ""))
    for row in waiting(system, response, data.get("inbox") or {}, data.get("restore") or {}):
        show(row, say)
        say(f"  answer: bounded-agent approve {row['id']}  |  bounded-agent reject {row['id']}")
    return 0


def map_again(system: str, asker: Asker, say: Callable[[str], None] = print, *, agent: Agent | None = None,
              sleep: Callable[[float], None] = time.sleep, seconds: float = ANALYSIS_SECONDS) -> int:
    """`bounded-agent map SYSTEM`: one mapping, within the Mapper agent's own budget, then what it drafted."""
    agent = one(system, say, agent)
    if agent is None:
        return 1
    if not asker.yes("map", f"Map {system} again? It may spend up to 4 model calls and 100,000 tokens, and changes nothing",
                     default=asker.assume_yes):
        say("Nothing was mapped.")
        return 1
    status, reply = agent.call("POST", "/api/map/start", {"map": True})
    if status != 202:
        say(f"Not started: {refusal(reply)}")
        return 1
    deadline = time.monotonic() + seconds
    while True:
        mapper = agent.get("/api/map").get("mapper") or {}
        if not mapper.get("running"):
            break
        if time.monotonic() > deadline:
            say(f"Still mapping after {seconds:.0f} s: the System tab shows how it ends.")
            return 1
        sleep(1.0)
    say(f"{system}: {mapper.get('status')}: {mapper.get('message', '')}")
    if mapper.get("draft"):
        say(f"  {mapper['draft']}; {review_hint(system)}")
    return 0 if mapper.get("status") == "completed" else 1


def review_hint(system: str) -> str:
    """Where a drafted map is pinned: the review, or, for a manifest this build ships, a pull request (found
    live with the range, section L: the review refuses a shipped manifest)."""
    try:
        record = systems.load(system)
    except ValueError:
        record = None
    if record is not None and record.manifest == "committed":
        return (f"{system} uses a manifest this build ships, so its map is pinned the same way: in a pull request "
                f"that adds it as manifests/{system}/map.json, with its digest in manifests/lock.json")
    return f"review it: bounded-agent review {system}"


def watch(system: str, switch: str | None, say: Callable[[str], None] = print, *, agent: Agent | None = None) -> int:
    """`bounded-agent watch SYSTEM [on|off]`: whether its watch is on, or switch it (audited)."""
    agent = one(system, say, agent)
    if agent is None:
        return 1
    if switch is not None:
        status, reply = agent.call("POST", "/api/watch", {"enabled": switch == "on"})
        if status != 200:
            say(f"Not switched: {refusal(reply)}")
            return 1
    state = agent.get("/api/watch")
    say(f"{system}: the watch is {'on' if state.get('enabled') else 'off'}. {state.get('message', '')}")
    return 0


def notify(system: str, test: bool, say: Callable[[str], None] = print, *, agent: Agent | None = None) -> int:
    """`bounded-agent notify SYSTEM [test]` (FINAL-03): the channels its `[notify]` table sets up, what each sent and
    what failed, or one test notification through each, with each channel's real outcome."""
    agent = one(system, say, agent)
    if agent is None:
        return 1
    if test:
        status, reply = agent.call("POST", "/api/notify/test", {})
        say(f"{system}: {reply.get('message') or refusal(reply)}")
        return 0 if status == 200 else 1
    view = agent.get("/api/notify")
    if not view.get("on"):
        say(f"{system}: no channel is set up. Add a [notify] table to its integrations.toml (a webhook, email or the "
            "desktop); see the settings reference.")
        return 0
    say(f"{system}: batched every {view.get('batch_seconds')} seconds, at most {view.get('per_hour')} messages a channel "
        f"an hour; {view.get('queued', 0)} to send. Of: {', '.join(view.get('events') or [])}.")
    for item in view.get("channels") or []:
        last = (f"last failed: {item['last_error']}" if item.get("last_error")
                else f"last sent {item['last_sent_at']}" if item.get("last_sent_at") else "nothing sent yet")
        say(f"  {item.get('channel')}: to {item.get('to')}; {item.get('sent', 0)} sent, {item.get('failed', 0)} failed"
            + (f", {item['dropped']} dropped" if item.get("dropped") else "") + f"; {last}")
    for item in view.get("reports") or []:
        last = (f"{item.get('period')}'s failed: {item.get('error')}" if item.get("error")
                else f"{item.get('period')}'s sent {item.get('sent_at')}" if item.get("sent_at")
                else "none sent yet: the first is of the period after the one under way")
        say(f"  {item.get('kind')} report by email: {last}")
    return 0


def notify_report(system: str, kind: str | None, say: Callable[[str], None] = print, *, current: bool = False,
                  agent: Agent | None = None) -> int:
    """`bounded-agent notify SYSTEM report daily|weekly|monthly [--current]`: one report by email now, marked as a test,
    of the latest period that ended (or, with `--current`, of today so far); the schedule is unchanged."""
    if kind not in {"daily", "weekly", "monthly"} or (current and kind != "daily"):
        say("Name the report: daily, weekly or monthly; --current goes with daily only.")
        return 1
    agent = one(system, say, agent)
    if agent is None:
        return 1
    status, reply = agent.call("POST", "/api/notify/report", {"kind": kind, "current": current})
    say(f"{system}: {reply.get('message') or refusal(reply)}")
    return 0 if status == 200 else 1


def relearn(system: str, asker: Asker, say: Callable[[str], None] = print, *, agent: Agent | None = None) -> int:
    """`bounded-agent relearn SYSTEM`: the detector forgets the rates it learned and learns them again (audited)."""
    agent = one(system, say, agent)
    if agent is None:
        return 1
    if not asker.yes("relearn", f"Learn {system}'s rates again? Until it is ready, only the reviewed limits and the rules flag",
                     default=asker.assume_yes):
        say("The learned rates stay.")
        return 1
    status, reply = agent.call("POST", "/api/detection", {"relearn": True})
    if status != 200:
        say(f"Refused: {refusal(reply)}")
        return 1
    say(f"{system}: the detector learns the rates again.")
    return 0


# ----- one line per system (Q22b) -----

def stage_words(stage: str) -> str:
    """A loop stage's value in words; `paused` is a disabled instance."""
    return "disabled" if stage == "paused" else stage.replace("_", " ")


def status(say: Callable[[str], None] = print, *, connect: Callable[[Attached], Agent | None] | None = None) -> int:
    """`bounded-agent status`: each attached system's name, whether its instance is enabled, disabled or not
    running, its mode, how many requests wait, its dashboard link and the loop's stage, and, while it runs, today's
    model use against its daily budget (FINAL-02)."""
    from bounded_agent import consent_command
    from bounded_agent.hub import describe
    from product import consent
    from product.model_calls import day_line

    records = systems.attached()
    if not records:
        say("No system is attached yet: bounded-agent attach.")
        return 0
    connect = connect or connect_terminal
    for record in records:
        row = describe(record, connect(record))
        state = {"watching": "enabled", "paused": "disabled"}.get(row["state"], row["state"])
        parts = [record.system, state]
        if row["mode"]:
            parts.append(f"mode {row['mode'].replace('_', ' ').capitalize()}")
        if row["state"] in {"watching", "paused"}:
            parts.append(f"{len(row['waiting'])} waiting")
            if row["expired"]:
                parts.append(f"{len(row['expired'])} expired unanswered")
            if row.get("stage"):
                parts.append(f"stage {stage_words(row['stage'])}")
            if row.get("headless"):
                parts.append("analyzes with no dashboard open")
            if row.get("window", 60) != 60:
                parts.append(f"compares {row['window']} minutes")
        parts.append(row["link"] or "no dashboard")
        say("  ".join(parts))
        standing = consent_command.standing_of(record)
        if standing.kind == consent.REAL:  # REAL-1 (D78): where a real system stands, such as its observation's day
            say(f"  {consent.line(standing)}")
        if row["notice"]:
            say(f"  {row['notice']}")
        for item in row.get("blockers") or []:  # USE-2: what keeps it from acting, and the one command that fixes it
            say(f"  not {item['stops']}: {item['words']}. Fix: {item['fix']}")
        today = day_line(row.get("model_today"))  # FINAL-02: today's model use against the system's daily budget
        if today:
            say(f"  model {today}")
        for line in health_lines(row):  # FINAL-04: the instance's own health, or how its last run ended
            say(f"  {line}")
        timed = timing_line(row.get("timing"))
        if timed:
            say(f"  {timed}")
        kept = records_line(record)
        if kept:
            say(f"  {kept}")
        stored = storage_line(record)
        if stored:
            say(f"  {stored}")
    return 0


def health_lines(row: dict) -> list[str]:
    """FINAL-04: the instance's health as `status` prints it, from `/api/health`; or, for one that isn't running, that
    its last run ended without a clean stop."""
    if row.get("unclean"):
        return [f"its last run ended without a clean stop: start it again (bounded-agent start {row.get('system')})"]
    health = row.get("health")
    if not isinstance(health, dict) or "version" not in health:  # an older instance, or none
        return []
    watch, analysis, store = health.get("watch") or {}, health.get("analysis") or {}, health.get("store") or {}
    since = watch.get("seconds_since_tick")
    parts = [f"health: version {health.get('version')}, up {int(health.get('uptime_seconds') or 0) // 60} min",
             (f"last scan {since} s ago" if since is not None else "no scan yet") + f" (every {watch.get('scan_seconds')} s)",
             f"last analysis {analysis.get('last_report_at')}" if analysis.get("last_report_at") else "no analysis yet",
             "store can't be written" if not store.get("available") or store.get("problem") else "store ok"]
    journals = health.get("journals") or {}
    size = sum(int((item or {}).get("bytes") or 0) for item in journals.values())
    if journals:
        parts.append(f"journals {size / 1_048_576:.1f} MB")
    lines = ["; ".join(parts)]
    lines += [f"problem: {item.get('words')}" for item in health.get("problems") or []]
    forward = health.get("forward") or {}
    for item in forward.get("destinations") or [] if forward.get("on") else []:  # FINAL-06: where the records go
        lines.append(f"records out to {item.get('to')}: {item.get('seq') or 0} sent in all"
                     + (", a batch in flight" if item.get("in_flight") else "")
                     + (f"; failing: {item['last_error']}" if item.get("last_error") else ""))
    if forward.get("problem"):
        lines.append(f"records out: {forward['problem']}")
    return lines


def storage_line(record: Attached) -> str | None:
    """RUN-1: what the instance keeps in its runtime folder, by part; none before it first ran."""
    from product import integration_settings, storage
    folder = agents.runtime(record.system)
    if not (folder / storage.STORE).exists():
        return None
    return "storage: " + storage.usage_line(storage.usage(folder, integration_settings.storage_settings(record.folder)))


STEP_AGENTS = {"detection": "Detection", "investigation": "Investigation", "response": "Response",
               "gate": "Policy Gate", "executor": "Execution"}


def step_lines(view: Any, shown: dict[str, set[tuple[Any, ...]]]) -> list[str]:
    """DASH-2 (D70): the incident's steps not printed yet, one line each: its time, its agent and its words."""
    incident = view.get("incident_id")
    if not incident:
        return []
    seen = shown.setdefault(incident, set())
    lines = []
    for item in view.get("items") or []:
        key = (item.get("at"), item.get("agent"), item.get("text")) if type(item) is dict else None
        if key is None or key in seen:
            continue
        seen.add(key)
        lines.append(f"{str(item.get('at', ''))[11:19]}  {STEP_AGENTS.get(item.get('agent'), 'Bounded Response')}: "
                     f"{item.get('text', '')}")
    return lines


def timing_line(timed: Any) -> str | None:
    """SPEED-1: the newest incident's totals, in one line (the overview's words)."""
    lines = [line for line in (timed or {}).get("lines") or [] if line.startswith("flag to ")]
    return f"{timed['incident_id']}: {'; '.join(lines)}" if lines and timed.get("incident_id") else None


def records_line(record: Attached) -> str | None:
    """H4: a line when the system's journals or decision history were edited outside Bounded Response."""
    from bounded_agent.check_setup import check_records
    result = check_records(agents.runtime(record.system))
    return f"records: {result.detail} (bounded-agent check {record.system})" if result.status == "FAIL" else None


def connect_terminal(record: Attached) -> Agent | None:
    return connect(record)


# ----- following one instance's loop (Q20c) -----

class Folded:
    """DASH-12: the log's lines as `follow` prints them, as the dashboard's terminal folds them: a line names its
    incident; of a stretch of the watch's per-scan lines with one kind, status and incident, the first prints, and
    once the stretch ends, how long it ran and how many checks it held. A quiet stretch ends at any other line; a wait
    or a stage goes on through the lines that happen during it."""

    def __init__(self) -> None:
        self.key: tuple[Any, ...] | None = None
        self.first = ""
        self.last = ""
        self.count = 0

    @staticmethod
    def line(entry: dict[str, Any]) -> str:
        incident = entry.get("incident")
        return f"{str(entry.get('time', ''))[11:19]}  {f'{incident}  ' if incident else ''}{entry.get('text', '')}"

    def close(self) -> list[str]:
        done = self.count > 1
        out = [f"{self.last[11:19]}  ... {self.count} checks, {span(self.first, self.last)}"] if done else []
        self.key, self.count = None, 0
        return out

    def add(self, entries: list[dict[str, Any]]) -> list[str]:
        out: list[str] = []
        for entry in entries:
            tick = entry.get("tick")
            key = (entry.get("kind"), tick.get("base"), entry.get("incident")) if isinstance(tick, dict) else None
            if key is not None and key == self.key:
                self.count += 1
                self.last = str(entry.get("time", ""))
                continue
            if key is None and self.key is not None and self.key[0] != "scan":
                out.append(self.line(entry))  # a wait or a stage goes on through what happens during it
                continue
            out += self.close()
            out.append(self.line(entry))
            if key is not None:
                self.key, self.count = key, 1
                self.first = self.last = str(entry.get("time", ""))
        return out


def span(first: str, last: str) -> str:
    """The seconds from one log time to another, in the page's words (`1m 42s`)."""
    try:
        seconds = max(0, round((datetime.fromisoformat(last) - datetime.fromisoformat(first)).total_seconds()))
    except ValueError:
        return "?"
    return f"{seconds} s" if seconds < 60 else f"{seconds // 60}m {seconds % 60:02d}s"


def follow(system: str, asker: Asker, say: Callable[[str], None] = print, *, ask: bool = True,
           agent: Agent | None = None, polls: int | None = None, sleep: Callable[[float], None] = time.sleep,
           steps: bool = False) -> int:
    """One line for each new step of Bounded Response's loop; when a request starts waiting, it shows it and
    asks "approve, reject or leave it [a/r/L]" (`ask=False`: only prints). Ctrl+C leaves."""
    if agent is None:
        record = systems.load(system)
        if record is None:
            say(f"{system} isn't attached (bounded-agent list).")
            return 1
        agent = connect(record)
        if agent is None:
            say(f"{system}: its instance isn't running here (bounded-agent start {system}).")
            return 1
    say(f"Following {agent.system}'s instance; Ctrl+C leaves.")
    after: int | None = None
    was_paused: bool | None = None
    stage: str | None = None
    proposals: set[str] = set()
    asked: set[str] = set()
    execution: tuple[Any, Any] | None = None
    timed: tuple[Any, ...] | None = None
    shown: dict[str, set[tuple[Any, ...]]] = {}  # DASH-2: each incident's steps already printed
    fold = Folded()  # DASH-12: a stretch of the watch's own scans prints once, and its length when it ends
    try:
        while polls is None or polls > 0:
            polls = None if polls is None else polls - 1
            try:
                data = agent.get("/api/overview" + (f"?log_after={after}" if after is not None else ""))
            except Unreachable as problem:
                say(str(problem))
                return 1
            if after is not None:
                for line in fold.add(data.get("log") or []):
                    say(line)
            after = data.get("log_next", after)
            if data.get("paused") != was_paused:
                if data.get("paused"):
                    say(f"{agent.system} is disabled: nothing is scanned, analyzed or sent "
                        f"(bounded-agent enable {agent.system}).")
                elif was_paused:
                    say(f"{agent.system} runs again.")
                was_paused = bool(data.get("paused"))
            if data.get("stage") and data.get("stage") != stage:
                stage = data["stage"]
                say(f"stage: {stage_words(stage)}")
            response = data.get("response") or {}
            proposal = response.get("proposal")
            if proposal and proposal.get("proposal_id") not in proposals:
                proposals.add(proposal["proposal_id"])
                judged = proposal.get("gate") or {}
                say(f"proposal: {proposal.get('action')} -> {proposal.get('target')}"
                    + (f"; the gate: {judged.get('outcome')} ({judged.get('reason')})" if judged else ""))
            if steps:
                for line in step_lines(data.get("steps") or {}, shown):
                    say(line)
            times = data.get("timing") or {}
            totals = (times.get("incident_id"), (times.get("summary") or {}).get("to_decision"),
                      (times.get("summary") or {}).get("to_verified"))
            if timed is None:  # the first poll: an incident's times already there aren't new
                timed = totals
            elif totals != timed and any(value is not None for value in totals[1:]):
                say(f"times: {'; '.join(times.get('lines') or [])}")  # SPEED-1: at a decision, and at a verified control
                timed = totals
            ran = data.get("execution") or {}
            if ran.get("status") not in (None, "idle") and (ran.get("status"), ran.get("message")) != execution:
                execution = (ran.get("status"), ran.get("message"))
                say(f"control: {ran.get('status')}: {ran.get('message', '')}")
            for row in answerable(waiting(agent.system, response, data.get("inbox") or {}, data.get("restore") or {})):
                if row["id"] in asked:
                    continue
                asked.add(row["id"])
                say("A request waits for you:")
                show(row, say)
                if not ask:
                    continue
                choice = asker.choose(f"answer_{row['id']}", "approve, reject or leave it [a/r/L]",
                                      [("a", "approve"), ("r", "reject"), ("l", "leave it")], default="l")
                if choice == "a" and row.get("no_undo") and not asker.yes(
                        f"no_undo_{row['id']}", "This change can't be undone. Approve it anyway?", default=False):
                    say("Left it waiting.")
                elif choice == "a":
                    answer(agent, row, "approve", say, sleep=sleep, acknowledged=bool(row.get("no_undo")))
                elif choice == "r":
                    reason = None if row["where"] == "undo" else asker.text(
                        f"reason_{row['id']}", "Why? (optional; Bounded Response reads it as your note, never as an "
                                               "instruction)", default="") or None
                    answer(agent, row, "reject", say, reason=reason)
            if polls is None or polls > 0:
                sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        say("Left.")
    return 0
