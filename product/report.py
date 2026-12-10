"""USE-3: an incident's report, as JSON or Markdown, from Bounded Response's own records.

What was flagged (its event, flag, anomaly and technique IDs), the business functions the pinned map says the flagged
units take part in, what the Investigation agent found, the options each decision compared with the chosen one's
Policy Gate outcome, who approved or rejected it, from where and why, what the Execution agent did and verified, the
follow-up's finding, and what is still in effect. It reads the incident and its timeline, the decision history's
records, the Investigation agent's structured reports, the pinned map and the controls in effect: never a capture, a
prompt, a raw model reply, a grant or a token. Every text passes the decision history's filters, so a value that looks
like a secret or names a scenario or its answer is replaced (T44). Pure: it reads what it is given and changes nothing.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Iterable, Mapping, Sequence

from product.decision_history import LABEL_WORDS, OUTCOME_WORDS, REMOVED, text as record_text

REPORT_VERSION = 1
MAX_TIMELINE, MAX_IDS, MAX_DECISIONS, MAX_LIST = 120, 40, 20, 8
UNIT_KEYS = ("host", "process", "account", "destination", "client", "source", "target", "document", "path")
ANSWERS = {"approve": "approved", "reject": "rejected", "automatic": "ran automatically"}


def clean(value: Any, limit: int = 300) -> str | None:
    """A text as the report keeps it: one bounded line, never one that looks like a secret or names a scenario."""
    line = record_text(value, limit)
    return REMOVED if line is not None and LABEL_WORDS.search(line) else line


def ids(values: Any) -> list[str]:
    return [found for found in (clean(item, 60) for item in (values or [])[:MAX_IDS] if item is not None) if found]


def functions_touched(units: Sequence[Mapping[str, Any]], reviewed: Mapping[str, Any] | None) -> dict[str, Any]:
    """The business functions the pinned map ties to the flagged units: a map flow touches a unit when every field
    the two share agrees, and they share at least one; a function whose services include a unit's host counts too."""
    if not reviewed:
        return {"pinned_map": False, "functions": [],
                "note": "No pinned map: the business functions the activity touched aren't known."}
    names = {str(value) for unit in units for key, value in unit.items() if key in UNIT_KEYS and value is not None}
    touched: dict[str, set[str]] = {}
    for flow in reviewed.get("flows") or []:
        fields = flow.get("fields") or {}
        for unit in units:
            shared = [key for key in fields if key in unit and unit[key] is not None and fields[key] is not None]
            if shared and all(str(fields[key]) == str(unit[key]) for key in shared):
                for function in flow.get("functions") or []:
                    touched.setdefault(str(function), set()).add(str(flow.get("id")))
    found = []
    for item in reviewed.get("functions") or []:
        key = str(item.get("function"))
        by_service = names & {str(service) for service in item.get("services") or []}
        if key in touched or by_service:
            found.append({"function": clean(key, 60), "label": clean(item.get("label"), 80),
                          "criticality": clean(item.get("criticality"), 20),
                          "flows": sorted(touched.get(key, set()))[:MAX_LIST]})
    return {"pinned_map": True, "reviewed_on": clean(reviewed.get("reviewed_on"), 20), "functions": found,
            "note": None if found else "The pinned map ties none of its functions to the flagged units."}


def finding(report: Mapping[str, Any]) -> dict[str, Any]:
    """What the Investigation agent found, from its structured report: its assessment, never its raw reply."""
    techniques = [item for item in report.get("techniques") or [] if type(item) is dict]
    return {"report_id": clean(report.get("report_id"), 60), "at": clean(report.get("created_at"), 40),
            "risk_level": clean(report.get("risk_level"), 20), "confidence": clean(report.get("confidence"), 20),
            "assessment": clean(report.get("assessment"), 600),
            "observations": [clean(item, 300) for item in (report.get("observations") or [])[:MAX_LIST]],
            "missing_evidence": [clean(item, 300) for item in (report.get("missing_evidence") or [])[:MAX_LIST]],
            "hypotheses": [clean(item.get("id"), 20) for item in techniques if not item.get("tagged")][:MAX_LIST],
            "limitations": [clean(item, 300) for item in (report.get("limitations") or [])[:MAX_LIST]]}


def decision(item: Mapping[str, Any]) -> dict[str, Any]:
    """One decision: the options compared, the chosen one with its gate outcome, the answer, and what came of it."""
    answer, outcome = item.get("answer") or {}, item.get("outcome") or {}
    follow, undo, gate = item.get("follow_up") or {}, item.get("undo") or {}, item.get("gate") or {}
    automatic = item.get("automatic") or {}
    return {
        "decision_id": clean(item.get("decision_id"), 60), "at": clean(item.get("created_at"), 40),
        "options": [{"action": clean(option.get("action"), 40), "target": clean(option.get("target")),
                     "disruption_rank": option.get("disruption_rank") if type(option.get("disruption_rank")) is int else None,
                     "preconditions_hold": option.get("preconditions_hold") is True,
                     "executable": option.get("executable") is True,
                     "would_stop_observed_activity": option.get("would_stop_observed_activity") is True}
                    for option in (item.get("options") or [])[:20] if type(option) is dict],
        "chosen": {"action": clean(item.get("action"), 40), "target": clean(item.get("target")),
                   "option": clean(item.get("option"), 20), "selected_by": clean(item.get("selected_by"), 20),
                   "reason": clean(item.get("reason"), 300),
                   "duration_seconds": item.get("duration_seconds") if type(item.get("duration_seconds")) is int else None},
        "gate": {"outcome": clean(gate.get("outcome"), 20), "reason": clean(gate.get("reason"), 240)},
        "automatic": {"authorized": automatic.get("authorized") is True, "reason": clean(automatic.get("reason"), 240),
                      "failed": [clean(name, 60) for name in (automatic.get("failed") or [])[:MAX_LIST]]}
        if automatic else None,
        "state": clean(item.get("state"), 20),
        "answer": {"choice": clean(answer.get("choice"), 20), "by": clean(answer.get("by"), 20),
                   "source": clean(answer.get("source"), 20), "at": clean(answer.get("at"), 40),
                   "reason": clean(answer.get("reason"), 300),
                   **({"operator": clean(answer["operator"], 60)} if answer.get("operator") else {})}  # TRUST-1
        if answer else None,
        "ended": clean(item.get("ended"), 240),
        "outcome": {"status": clean(outcome.get("status"), 20), "reason": clean(outcome.get("reason"), 120),
                    "at": clean(outcome.get("at"), 40), "ends_at": clean(outcome.get("ends_at"), 40),
                    "control_took_effect": outcome.get("control_took_effect"),
                    "mission_requirements_met": outcome.get("mission_requirements_met"),
                    "control_event_id": clean(outcome.get("control_event_id"), 40)} if outcome else None,
        "follow_up": {"finding": clean(follow.get("finding"), 60), "at": clean(follow.get("at"), 40)} if follow else None,
        "undo": {key: clean(value, 120) for key, value in undo.items() if type(value) in (str, int)} if undo else None,
        "units": [{clean(key, 40): clean(value, 120) for key, value in unit.items()}
                  for unit in (item.get("acts_on") or [])[:MAX_LIST] if type(unit) is dict]}


def in_effect(decisions: Sequence[Mapping[str, Any]], candidates: Iterable[Mapping[str, Any]], system: str,
              now: datetime) -> list[dict[str, Any]]:
    """The incident's controls still in effect: each one the system can still undo, and each verified one whose time
    hasn't run out, with the command that undoes it."""
    mine = {item.get("decision_id"): item for item in decisions}
    found: list[dict[str, Any]] = []
    for item in candidates:
        if item.get("proposal_id") in mine and item.get("kind") != "repair":
            # A candidate is the undo of a control: its `action` is the undo's own (an unblock), and `reverses`
            # the control in effect (the block), which is what this lists.
            held = item.get("reverses") or mine[item["proposal_id"]].get("action")
            found.append({"action": clean(held, 40), "target": clean(item.get("target")),
                          "ends_at": clean(item.get("ends_at"), 40), "decision_id": clean(item.get("proposal_id"), 60),
                          "undo": f"bounded-agent undo {system} {item.get('key')}" if item.get("key") else None})
    listed = {entry["decision_id"] for entry in found}
    for item in decisions:
        outcome = item.get("outcome") or {}
        if outcome.get("status") != "verified" or item.get("undo") or item.get("decision_id") in listed:
            continue
        ends = outcome.get("ends_at")
        try:
            if ends and datetime.fromisoformat(str(ends)) <= now:
                continue
        except ValueError:
            continue
        found.append({"action": clean(item.get("action"), 40), "target": clean(item.get("target")),
                      "ends_at": clean(ends, 40), "decision_id": clean(item.get("decision_id"), 60), "undo": None})
    return found


def build(incident: Mapping[str, Any], decisions: Sequence[Mapping[str, Any]], *, system: str, now: datetime,
          reports: Sequence[Mapping[str, Any]] = (), reviewed_map: Mapping[str, Any] | None = None,
          candidates: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The incident's report (`decisions` are its own, newest first as the store lists them)."""
    refs = incident.get("refs") or {}
    ordered = sorted(decisions, key=lambda item: str(item.get("created_at") or ""))[-MAX_DECISIONS:]
    units = [unit for item in ordered for unit in (item.get("units") or []) if type(unit) is dict]
    flags: dict[str, int] = {}
    for item in ordered:
        for flag in item.get("flags") or []:
            rule = clean(flag.get("rule"), 20)
            if rule:
                flags[rule] = max(flags.get(rule, 0), int(flag.get("count") or 0))
    timeline = [{"at": clean(entry.get("at"), 40), "role": clean(entry.get("role"), 20), "kind": clean(entry.get("kind"), 40),
                 "source": clean(entry.get("source"), 20), "text": clean(entry.get("text"), 300),
                 **({"operator": clean(entry["operator"], 60)} if entry.get("operator") else {})}
                for entry in (incident.get("timeline") or [])[-MAX_TIMELINE:] if type(entry) is dict]
    executed = [entry for entry in timeline if entry["role"] == "executor"]
    follow_ups = [{"decision_id": clean(item.get("decision_id"), 60), **item["follow_up"]}
                  for item in map(decision, ordered) if item["follow_up"]]
    follow_ups += [{"decision_id": None, "finding": None, "at": entry["at"], "text": entry["text"]}
                   for entry in timeline if entry["kind"] == "follow_up"]
    found_reports = {item.get("report_id"): item for item in reports if type(item) is dict}
    return {
        "report_version": REPORT_VERSION, "generated_at": now.isoformat(), "system": clean(system, 40),
        "incident": {"incident_id": clean(incident.get("incident_id"), 40), "title": clean(incident.get("title"), 120),
                     "kind": clean(incident.get("kind"), 20), "status": clean(incident.get("status"), 20),
                     "outcome": clean(incident.get("outcome"), 20), "opened_at": clean(incident.get("opened_at"), 40),
                     "closed_at": clean(incident.get("closed_at"), 40), "run_id": clean(incident.get("run_id"), 80),
                     "times": {key: value for key, value in (incident.get("timing_summary") or {}).items()
                               if type(value) in (int, float)}},
        "flagged": {"events": ids(refs.get("events")), "rules": ids(refs.get("rules")), "flags": flags,
                    "anomalies": ids(refs.get("anomalies")), "techniques": ids(refs.get("techniques"))},
        "functions": functions_touched(units, reviewed_map),
        "investigation": [finding(found_reports[report_id]) for report_id in refs.get("reports") or []
                          if report_id in found_reports][-MAX_LIST:],
        "decisions": [decision(item) for item in ordered],
        "executed": executed, "follow_ups": follow_ups,
        "in_effect": in_effect(ordered, candidates, system, now),
        "timeline": timeline,
        "limitations": ["Written from Bounded Response's own records: the incident's timeline, the decision history, "
                        "the Investigation agent's structured reports and the pinned map. It holds no capture, prompt, raw "
                        "model reply, grant or token, and a value that looks like a secret or names a scenario is "
                        f"replaced by {REMOVED}."]
                       + ([] if refs.get("reports") is None or all(item in found_reports for item in refs.get("reports") or [])
                          else ["An Investigation report the incident cites is no longer kept (RUN-1 rotates the reports "
                                "journal), so its finding is left out."]),
    }


def as_json(report: Mapping[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2) + "\n"


def _when(value: Any) -> str:
    return str(value or "")[:19].replace("T", " ") + (" UTC" if value else "–")


def _list(items: Iterable[str]) -> str:
    shown = [item for item in items if item]
    return ", ".join(f"`{item}`" for item in shown) if shown else "none"


def markdown(report: Mapping[str, Any]) -> str:
    """The report as Markdown, for a person or a ticket."""
    incident, flagged = report["incident"], report["flagged"]
    out = [f"# Incident {incident['incident_id']}: {incident['title'] or '–'}", "",
           f"System `{report['system']}`; {incident['kind'] or 'activity'}; opened {_when(incident['opened_at'])}; "
           + (f"closed {_when(incident['closed_at'])} ({(incident['outcome'] or 'closed').replace('_', ' ')})."
              if incident["closed_at"] else "still open."),
           f"Written {_when(report['generated_at'])} by Bounded Response from its own records.", "",
           "## What was flagged", "",
           f"- Events: {_list(flagged['events'])}",
           "- Flags: " + (", ".join(f"`{rule}` ({count})" for rule, count in flagged["flags"].items())
                          if flagged["flags"] else _list(flagged["rules"])),
           f"- Anomalies: {_list(flagged['anomalies'])}",
           f"- Techniques the flags are consistent with (evidence, never proof): {_list(flagged['techniques'])}", "",
           "## Business functions", ""]
    functions = report["functions"]
    if functions["functions"]:
        out += [f"- {item['label']} (`{item['function']}`, {item['criticality'] or 'unrated'})"
                for item in functions["functions"]]
        out.append(f"\nFrom the map reviewed on {functions.get('reviewed_on') or '–'}.")
    else:
        out.append(functions["note"])
    out += ["", "## What the Investigation agent found", ""]
    if not report["investigation"]:
        out.append("No Investigation report for this incident.")
    for item in report["investigation"]:
        out += [f"- `{item['report_id']}`: risk {item['risk_level'] or '–'}, confidence {item['confidence'] or '–'}. "
                f"{item['assessment'] or ''}".rstrip()]
        out += [f"  - Observed: {line}" for line in item["observations"] if line]
        out += [f"  - Missing: {line}" for line in item["missing_evidence"] if line]
        if item["hypotheses"]:
            out.append(f"  - Hypotheses (no rule tagged them): {_list(item['hypotheses'])}")
    out += ["", "## Decisions", ""]
    if not report["decisions"]:
        out.append("No decision: nothing was proposed for this incident.")
    for item in report["decisions"]:
        chosen, gate, answer, outcome = item["chosen"], item["gate"], item["answer"], item["outcome"]
        out += [f"### `{item['decision_id']}`: {chosen['action'] or '–'}" + (f" on `{chosen['target']}`" if chosen["target"] else ""),
                "", f"Proposed {_when(item['at'])}, chosen by {(chosen['selected_by'] or 'model').replace('_', ' ')}"
                + (f": {chosen['reason']}" if chosen["reason"] else "."),
                f"Policy Gate: {gate['outcome'] or '–'}" + (f" ({gate['reason']})" if gate["reason"] else "") + "."]
        if item["options"]:
            out += ["", "| Option | Target | Disruption | Preconditions | Executable | Stops it |",
                    "| --- | --- | --- | --- | --- | --- |"]
            out += [f"| {option['action']} | {option['target'] or '–'} | {option['disruption_rank'] if option['disruption_rank'] is not None else '–'} | "
                    f"{'hold' if option['preconditions_hold'] else 'fail'} | {'yes' if option['executable'] else 'no'} | "
                    f"{'yes' if option['would_stop_observed_activity'] else 'no'} |" for option in item["options"]]
        out.append("")
        if item["automatic"]:
            out.append("Automatic checks: " + ("passed, so it ran automatically." if item["automatic"]["authorized"]
                                               else f"declined ({item['automatic']['reason'] or ', '.join(filter(None, item['automatic']['failed']))})."))
        if answer:
            who = ANSWERS.get(answer["choice"] or "", answer["choice"] or "answered")
            person = f"by {answer['operator']}" if answer.get("operator") else "by a person"
            out.append(f"Answer: {who}" + (f" {person} from the {answer['source']}" if answer["by"] == "person" else "")
                       + f" at {_when(answer['at'])}" + (f", because: {answer['reason']}" if answer["reason"] else "") + ".")
        elif item["ended"]:
            out.append(f"Ended unanswered: {item['ended']}.")
        if outcome:
            out.append(f"Execution: {OUTCOME_WORDS.get(outcome['status'], outcome['status'] or '–')}"
                       + (f" ({outcome['reason']})" if outcome["reason"] else "")
                       + (f"; took effect: {'yes' if outcome['control_took_effect'] else 'no'}"
                          if outcome["control_took_effect"] is not None else "")
                       + (f"; mission held: {'yes' if outcome['mission_requirements_met'] else 'no'}"
                          if outcome["mission_requirements_met"] is not None else "")
                       + (f"; until {_when(outcome['ends_at'])}" if outcome["ends_at"] else "") + ".")
        if item["follow_up"]:
            out.append(f"Follow-up: {(item['follow_up']['finding'] or '–').replace('_', ' ')} at {_when(item['follow_up']['at'])}.")
        if item["undo"]:
            out.append("Undo: " + ", ".join(f"{key} {value}" for key, value in item["undo"].items()) + ".")
        out.append("")
    out += ["## What the Execution agent did", ""]
    out += [f"- {_when(entry['at'])}: {entry['text']}" for entry in report["executed"]] or ["Nothing was sent."]
    out += ["", "## Follow-ups", ""]
    out += [f"- {_when(entry['at'])}: " + (entry.get("text") or (entry.get("finding") or "–").replace("_", " "))
            for entry in report["follow_ups"]] or ["None."]
    out += ["", "## Still in effect", ""]
    out += [f"- {entry['action']}" + (f" on `{entry['target']}`" if entry["target"] else "")
            + (f", until {_when(entry['ends_at'])}" if entry["ends_at"] else ", until it is undone")
            + (f"; undo: `{entry['undo']}`" if entry["undo"] else "") for entry in report["in_effect"]] or ["Nothing."]
    out += ["", "## Timeline", ""]
    out += [f"- {_when(entry['at'])} [{entry['role']}] {entry['text']}"
            + (f" (from the {entry['source']}" + (f", by {entry['operator']}" if entry.get("operator") else "") + ")"
               if entry["source"] else "") for entry in report["timeline"]]
    out += ["", "## Limitations", ""] + [f"- {line}" for line in report["limitations"]]
    return "\n".join(out) + "\n"
