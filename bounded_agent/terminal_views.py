"""What only the page showed, in the terminal (decision D71, task DASH-6b): the incidents, the evidence, the audit, the
model use, the map, a proposal's whole comparison and the policy suggestions. Each reads the same route the dashboard
reads, over the instance's local API token, and prints lines; nothing here changes anything."""

from __future__ import annotations

import json
from typing import Any, Callable

from bounded_agent import systems
from bounded_agent.terminal_client import Agent, Unreachable

Say = Callable[[str], None]
MAX_LINES = 200


def _agent(system: str, say: Say, agent: Agent | None) -> Agent | None:
    if agent is not None:
        return agent
    record = systems.load(system)
    if record is None:
        say(f"{system} isn't attached (bounded-agent list).")
        return None
    from bounded_agent.terminal import connect
    found = connect(record)
    if found is None:
        say(f"{system}: its instance isn't running here (bounded-agent start {system}).")
    return found


def _read(agent: Agent, path: str, say: Say) -> dict[str, Any] | None:
    try:
        return agent.get(path)
    except Unreachable as problem:
        say(str(problem))
        return None


def incidents(system: str, incident: str | None = None, say: Say = print, *, agent: Agent | None = None) -> int:
    """`incidents <system> [<incident>]`: the newest incidents, or one with its timeline, its steps and its times."""
    agent = _agent(system, say, agent)
    data = _read(agent, f"/api/incidents/{incident}" if incident else "/api/incidents", say) if agent else None
    if data is None:
        return 1
    if incident is None:
        listed = data.get("incidents") or []
        if not listed:
            say("No incident yet.")
        for item in listed[:50]:
            ended = item.get("outcome") or "open"
            say(f"{str(item.get('opened_at', ''))[:19].replace('T', ' ')}  {item.get('incident_id')}  {ended}: "
                f"{item.get('title', '')}")
        return 0
    say(f"{data.get('incident_id')}  {data.get('status')}{', ' + data['outcome'] if data.get('outcome') else ''}: "
        f"{data.get('title', '')}")
    for entry in data.get("timeline") or []:
        say(f"  {str(entry.get('at', ''))[11:19]}  {entry.get('role', '')}: {entry.get('text', '')}")
    steps = data.get("steps") or []
    if steps:
        say("  steps:")
        for item in steps[-MAX_LINES:]:
            say(f"    {str(item.get('at', ''))[11:19]}  {item.get('agent')}: {item.get('text')}")
    summary = data.get("timing_summary") or {}
    for key, words in (("to_decision", "flag to a decision"), ("to_verified", "flag to a verified control")):
        if key in summary:
            say(f"  {words}: {summary[key]:.1f} s")
    return 0


def evidence(system: str, event_id: str | None = None, say: Say = print, *, agent: Agent | None = None) -> int:
    """`evidence <system> [<event-id>]`: the run's events as the watch last read them (flagged ones marked), or one."""
    agent = _agent(system, say, agent)
    data = _read(agent, "/api/evidence", say) if agent else None
    if data is None:
        return 1
    events = data.get("events") or []
    if event_id:
        found = next((item for item in events if item.get("event_id") == event_id), None)
        if found is None:
            say(f"No event {event_id} in what the watch last read.")
            return 1
        say(json.dumps(found, indent=2, ensure_ascii=False))
        return 0
    say(f"run {str(data.get('run_id') or '')[:12]}, through sequence {data.get('sequence')}"
        + ("" if data.get("complete") else " (incomplete)"))
    for item in events[-MAX_LINES:]:
        mark = f"  [{item['rule']}]" if item.get("flag") == "alert" else ""
        say(f"{str(item.get('timestamp', ''))[11:19]}  {item.get('event_id')}  {item.get('event_type')}  "
            f"{item.get('source_asset')}  {item.get('outcome')}{mark}")
    for item in data.get("anomalies") or []:
        say(f"anomaly {item.get('anomaly_id')} [{item.get('rule')}]: {item.get('summary')}")
    return 0


def audit(system: str, say: Say = print, *, agent: Agent | None = None) -> int:
    """`audit <system>`: the newest audit entries."""
    agent = _agent(system, say, agent)
    data = _read(agent, "/api/audit", say) if agent else None
    if data is None:
        return 1
    entries = data.get("entries") or []
    if not entries:
        say("No audit entry yet." if data.get("available", True) else "The audit journal can't be read.")
    for item in entries[:MAX_LINES]:
        say(f"{str(item.get('created_at', ''))[:19].replace('T', ' ')}  {item.get('audit_id')}  "
            f"{item.get('event_type')}  {item.get('subject_id')}: {str(item.get('details', ''))[:160]}")
    return 0


def usage(system: str, say: Say = print, *, agent: Agent | None = None) -> int:
    """`usage <system>`: the model use the Model use tab shows: today's against the system's daily budget, this
    analysis, the last hour, automatic actions."""
    from product.model_calls import day_line
    agent = _agent(system, say, agent)
    data = _read(agent, "/api/model-use", say) if agent else None
    if data is None:
        return 1
    today = day_line(data.get("today"))  # FINAL-02
    if today:
        say(today)
    analysis = data.get("analysis") or {}
    used = analysis.get("usage")
    say(f"this analysis: {used['calls']} of {used['call_limit']} calls, {used['tokens']} of {used['token_limit']} tokens"
        + (f", {used['cached_tokens']} from the prompt cache" if used.get("cached_tokens") else "")
        if used else "this analysis: none since the server started")
    hour = data.get("last_hour") or {}
    say(f"last {hour.get('window_minutes', 60)} minutes: {hour.get('used', 0)} call(s)"
        + (f" of {hour['cap']} an hour" if hour.get("cap") else ""))
    automatic = data.get("autonomy") or {}
    say(f"automatic actions: {automatic.get('used', 0)} of {automatic.get('limit', 0)} in "
        f"{int(automatic.get('window_seconds', 0)) // 60} minutes")
    return 0


def map_show(system: str, say: Say = print, *, agent: Agent | None = None) -> int:
    """`map <system> --show`: the flows and business functions, the pinned map and its draft."""
    agent = _agent(system, say, agent)
    data = _read(agent, "/api/map", say) if agent else None
    if data is None:
        return 1
    for key, value in data.items():
        if key in {"draft", "pinned", "map"} and isinstance(value, dict):
            functions = value.get("functions") or []
            say(f"{key}: {len(functions)} business function(s)")
            for item in functions[:40]:
                say(f"  {item.get('label') or item.get('id')} ({item.get('criticality', '?')}): "
                    f"{len(item.get('flows') or [])} flow(s)")
        elif not isinstance(value, (dict, list)):
            say(f"{key}: {value}")
    return 0


def details(system: str, say: Say = print, *, agent: Agent | None = None) -> int:
    """`requests <system> --details`: the waiting proposal's whole comparison, every option with what it would stop."""
    agent = _agent(system, say, agent)
    data = _read(agent, "/api/response", say) if agent else None
    if data is None:
        return 1
    proposal = data.get("proposal") or {}
    comparison = proposal.get("observed_comparison") or {}
    if not comparison:
        say("No proposal with a comparison waits.")
        return 0
    say(f"{proposal.get('proposal_id')}: {proposal.get('action')} -> {proposal.get('target')}")
    for item in comparison.get("candidates") or []:
        stops = "stops it" if item.get("would_stop_observed_activity") else "stops part of it"
        mark = " (proposed)" if item.get("action") == proposal.get("action") else ""
        say(f"  {item.get('action')} -> {item.get('target')}{mark}: {stops}; rank {item.get('disruption_rank', '?')}; "
            f"preconditions {'hold' if item.get('preconditions_hold') else 'fail'}")
    return 0


def suggestions(system: str, say: Say = print, *, agent: Agent | None = None) -> int:
    """`suggestions <system>`: the policy suggestions from the decision history; a person reviews each."""
    agent = _agent(system, say, agent)
    data = _read(agent, "/api/overview?log_after=0", say) if agent else None
    if data is None:
        return 1
    found = ((data.get("history") or {}).get("suggestions")) or []
    if not found:
        say("No policy suggestion: nothing in the decision history calls for one.")
    for item in found[:40]:
        say(f"{item.get('action')}: {item.get('words', '')}; to consider: {item.get('change', '')}"
            + (" (needs a decision)" if item.get("decision") else ""))
    additions(system, data.get("expected") or {}, say)
    return 0


def additions(system: str, view: dict[str, Any], say: Say) -> None:
    """USE-5: the baseline additions the flags marked expected suggest; a person's review pins one."""
    found = view.get("suggestions") or []
    if not view.get("available", True):
        say(view.get("why") or "The marks can't be read.")
        return
    if not found:
        say("No baseline addition: no flag is marked expected (bounded-agent expected <system> <event-id>).")
        return
    for item in found[:20]:
        fields = ", ".join(f"{path}={value}" for path, value in (item.get("except") or {}).items())
        marked = len(item.get("marks") or [])
        if item.get("refused"):
            say(f"{item.get('rule')}: not suggested, {item['refused']} ({fields}; {marked} mark(s))")
            continue
        say(f"{item.get('rule')}: add the exception {fields}; it would have left out {item.get('left_out', 0)} flag(s) "
            f"in the last {item.get('window_minutes')} minutes; {marked} mark(s)")
        say(f"  to the rule's except list in its reviewed baseline: {json.dumps(item.get('change'))}; then "
            f"bounded-agent review {system}")


def expected(system: str, event_id: str | None = None, reason: str | None = None, say: Say = print, *,
             asker: Any = None, agent: Agent | None = None) -> int:
    """USE-5: `expected <system> [<event-id>] [--reason TEXT]`: mark one flag of the run's evidence as expected, or list
    the marks and the baseline additions they suggest. A mark changes nothing by itself."""
    agent = _agent(system, say, agent)
    if agent is None:
        return 1
    if event_id is None:
        data = _read(agent, "/api/expected", say)
        if data is None:
            return 1
        for item in (data.get("marks") or [])[:40]:
            say(f"{str(item.get('created_at', ''))[:19].replace('T', ' ')}  {item.get('mark_id')}  {item.get('event_id')} "
                f"({item.get('rule')}) from the {item.get('source')}: {item.get('reason')}")
        additions(system, data, say)
        return 0
    if reason is None and asker is not None:
        reason = asker.text("reason", f"Why is {event_id} normal?", default="") or None
    if not reason:
        say("Give a reason: --reason TEXT (why this flag is normal).")
        return 1
    status, reply = agent.call("POST", "/api/expected", {"event_id": event_id, "reason": reason})
    if status != 200 or type(reply) is not dict:
        say(f"Not marked: {(reply or {}).get('error', 'Bounded Response refused it.') if type(reply) is dict else status}")
        return 1
    mark = reply.get("mark") or {}
    say(f"{mark.get('event_id')} ({mark.get('rule')}) marked expected as {mark.get('mark_id')}. {reply.get('message', '')}")
    additions(system, reply, say)
    return 0


NUMBERS = {"max_per_window", "window_seconds", "cooldown_seconds"}
LISTS = {"eligible_actions", "contain_first_rules"}


def policy_changes(current: dict[str, Any], sets: list[str]) -> dict[str, Any]:
    """`--set FIELD=VALUE` as the editor's changes: a number, a date, a comma-separated list, `protected.TYPE=a,b`, or
    `automatic.ACTION.max_duration_seconds=N` and `automatic.ACTION.targets=a,b`. ValueError on anything else."""
    changes: dict[str, Any] = {}
    for item in sets:
        field, _, value = item.partition("=")
        parts = field.split(".")
        listed = [part.strip() for part in value.split(",") if part.strip()]
        if field in NUMBERS:
            changes[field] = int(value)
        elif field == "review_due":
            changes[field] = value
        elif field in LISTS:
            changes[field] = listed
        elif parts[0] == "protected" and len(parts) == 2:
            changes.setdefault("protected", dict(current.get("protected") or {}))[parts[1]] = listed
        elif parts[0] == "automatic" and len(parts) == 3 and parts[2] in {"max_duration_seconds", "targets"}:
            entry = changes.setdefault("automatic", {}).setdefault(parts[1], {})
            entry[parts[2]] = int(value) if parts[2] == "max_duration_seconds" else listed
        else:
            raise ValueError(f"{field} can't be set: see bounded-agent policy <system> for what can")
    return changes


def policy(system: str, sets: list[str] | None = None, say: Say = print, *, agent: Agent | None = None) -> int:
    """`policy <system> [--set FIELD=VALUE ...]` (DASH-8): the pinned policy's editable values and the draft beside it;
    with `--set`, a new draft, checked against the code's limits. Only `bounded-agent review` pins it."""
    agent = _agent(system, say, agent)
    data = _read(agent, "/api/policy", say) if agent else None
    if data is None or agent is None:
        return 1
    if sets:
        try:
            changes = policy_changes((data.get("draft") or data.get("editable") or {}), sets)
        except ValueError as error:
            say(str(error))
            return 1
        status, reply = agent.call("POST", "/api/policy", {"changes": changes})
        if status != 200 or type(reply) is not dict:
            say((reply or {}).get("error", "Bounded Response refused it.") if type(reply) is dict else "No answer.")
            return 1
        data = reply
        say(reply.get("message", ""))
    if not data.get("editable"):
        say(data.get("why") or "No policy to show.")
        return 1
    for key, value in data["editable"].items():
        if key != "choices":
            say(f"{key}: {json.dumps(value)}")
    say(f"may run automatically: {', '.join(data['editable']['choices']['eligible_actions']) or 'nothing here'}")
    if data.get("why"):
        say(data["why"])
    if data.get("difference"):
        say(f"the draft changes (bounded-agent review {system} pins it):")
        for line in data["difference"]:
            say(f"  {line}")
    return 0


def report(system: str, incident: str | None = None, say: Say = print, *, as_json: bool = False,
           output: Any = None, agent: Agent | None = None) -> int:
    """USE-3: `report <system> [<incident>] [--json] [--output FILE]`: an incident's report (the newest incident's when
    none is named), as Markdown or JSON, printed or written to FILE. The same route as the dashboard's download."""
    from pathlib import Path

    from product import report as reports

    agent = _agent(system, say, agent)
    if agent is None:
        return 1
    if incident is None:
        listed = (_read(agent, "/api/incidents", say) or {}).get("incidents") or []
        if not listed:
            say("No incident yet.")
            return 1
        incident = str(listed[0].get("incident_id"))
    data = _read(agent, f"/api/incidents/{incident}/report?format=json", say)
    if data is None:
        return 1
    text = reports.as_json(data) if as_json else reports.markdown(data)
    if output is None:
        for line in text.rstrip("\n").splitlines():
            say(line)
        return 0
    path = Path(output)
    try:
        path.write_text(text, encoding="utf-8", newline="\n")
    except OSError as error:
        say(f"Not written: {path} ({type(error).__name__}).")
        return 1
    say(f"{data['incident']['incident_id']}'s report: {path}")
    return 0


def trends(system: str, days: int = 7, say: Say = print, *, agent: Agent | None = None) -> int:
    """USE-6: `trends <system> [--days N]`: over the last N days (7 by default, at most 90), flags by rule and series,
    how requests ended, the times, the follow-ups, the model's use and the flags marked expected; the numbers the
    dashboard and the hub show."""
    from product import trends as found_trends

    if not 1 <= days <= found_trends.MAX_DAYS:
        say(f"--days is from 1 to {found_trends.MAX_DAYS}.")
        return 1
    agent = _agent(system, say, agent)
    data = _read(agent, f"/api/trends?days={days}", say) if agent else None
    if data is None:
        return 1
    if not data.get("available"):
        say(data.get("why") or "The trends can't be read.")
        return 1
    for line in found_trends.lines(data):
        say(line)
    return 0
