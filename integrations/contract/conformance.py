"""Check a running system against the agent contract, read-only (O12a; `bounded-agent verify-system`).

Bounded Response's counterpart of a lab's own `verify.py`: every read route against its schema, the
deployment and the run named the same everywhere, event paging (`after`, `limit`, `truncated`,
the retention fields), the listener on loopback or one Compose service, the read identity enforced
when the system says it is, no token, secret or scenario word in any answer, the contract MAJOR,
the 1.1.0 rules (targeted actions name a target format; standard events keep their shape; a
system with no actions is observed only) and the 1.2.0 one (each protected target a targeted action
declares is in its format, and none is held: read-only, the check sees that the system never applied
one, not a refusal it would have to provoke). With the system's pinned manifest, also that the
capabilities offer every action and probe the manifest names. It sends nothing but GETs, and
prints no token.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

import contract_kit

from contract_kit.system import FORMATS

from integrations.contract.client import ContractClient, ContractProblem
from integrations.contract.manifest import Manifest
from integrations.contract.scan import compatible, waits_for_events
from integrations.contract.settings import ContractSettings, read_token
from product.integration import Check

SECRET_WORDS = re.compile(r"(password|passwd|secret|api[_-]?key|private[_ ]key|BEGIN [A-Z ]*KEY|bearer\s+[A-Za-z0-9])",
                          re.IGNORECASE)
SCENARIO_WORDS = re.compile(r"\b(scenarios?|attacks?|answer[_ ]key|expected[_ ]answers?)\b", re.IGNORECASE)
ROUTES = ("/ready", "/capabilities", "/events?after=0&limit=100", "/health", "/controls", "/metrics")


def verify(settings: ContractSettings, client: ContractClient | None = None, manifest: Manifest | None = None
           ) -> list[Check]:
    client = client or ContractClient(settings)
    results: list[Check] = []
    answers: dict[str, Any] = {}
    for route in ROUTES:
        name = route.split("?")[0]
        try:
            answers[name] = client.read(route)
            results.append(Check("OK", f"GET {name}", "matches its schema"))
        except ContractProblem as problem:
            results.append(Check("FAIL", f"GET {name}", problem.kind.replace("_", " "), str(problem)))
    ready = answers.get("/ready")
    if ready is None:
        return results
    major = ready["contract_version"].split(".")[0]
    results.append(Check("OK" if major == "1" else "FAIL", "Contract", f"agent contract {ready['contract_version']}",
                         "This build speaks agent contract 1."))
    run, deployment = ready["run_id"], ready["deployment_id"]
    bound = [name for name, answer in answers.items() if name != "/ready"
             and (answer.get("deployment_id") != deployment or (run is not None and answer.get("run_id") != run))]
    results.append(Check("FAIL" if bound else "OK", "Binding", f"every read names deployment {deployment[:12]} and "
                         f"run {(run or 'none')[:8]}" if not bound else f"{', '.join(bound)} name another deployment "
                         "or run", "Every answer names the deployment and the run it describes."))
    results.append(_paging(client, run))
    waiting = _waiting(client, ready)
    if waiting is not None:
        results.append(waiting)
    host = re.sub(r"^http://|:[0-9]+$", "", settings.read_url)
    results.append(Check("OK", "Listener", f"reads on {host}") if host in {"127.0.0.1", "localhost"} or "." not in host
                   else Check("FAIL", "Listener", f"reads on {host}", "Serve the contract on loopback or a Compose network."))
    if ready["read_identity"] == "bearer":
        open_client = ContractClient(ContractSettings(settings.system, settings.read_url, settings.control_url,
                                                      None, None), client.transport)
        try:
            open_client.read("/health")
            results.append(Check("FAIL", "Read identity", "a read without the token was answered",
                                 "Refuse reads without the read token, as /ready says."))
        except ContractProblem as problem:
            results.append(Check("OK" if problem.kind == "unauthorized" else "WARN", "Read identity",
                                 "a read without the token is refused" if problem.kind == "unauthorized"
                                 else f"a read without the token failed ({problem.kind})"))
    # A standard login event's `method` names how someone signed in ("password"), never a secret.
    shown = {**answers, "/events": {**answers["/events"], "events": [
        {**event, "detail": {key: value for key, value in event["detail"].items()
                             if not (key == "method" and event["event_type"] in contract_kit.STANDARD_EVENTS)}}
        for event in answers["/events"]["events"]]}} if "/events" in answers else answers
    text = json.dumps(shown)
    tokens = [token for token in (_token(settings.read_token_file), _token(settings.control_token_file)) if token]
    leaked = any(token in text for token in tokens) or SECRET_WORDS.search(text)
    results.append(Check("FAIL" if leaked else "OK", "No secret", "an answer carries a token or a secret" if leaked
                         else "no token or secret in any answer", "Keep every credential out of the reads."))
    scenario = SCENARIO_WORDS.search(text)
    results.append(Check("FAIL" if scenario else "OK", "No scenario", "an answer names a scenario or an attack"
                         if scenario else "no scenario or attack word in any answer",
                         "Keep scenario names and expected answers out of the reads."))
    if "/capabilities" in answers:
        results.append(_actions(answers["/capabilities"]["actions"]))
        protected = _protected(answers["/capabilities"]["actions"], answers.get("/controls"))
        if protected is not None:
            results.append(protected)
    if "/events" in answers:
        standard = _standard_events(answers["/events"]["events"])
        if standard is not None:
            results.append(standard)
    if manifest is not None and "/capabilities" in answers:
        same = ready["system"] == manifest.system and compatible(manifest, answers["/capabilities"])
        results.append(Check("OK" if same else "FAIL", "Manifest", f"the capabilities offer every action and probe of "
                             f"the {manifest.system} manifest" if same else "the capabilities differ from the manifest",
                             "Review the manifest against /capabilities."))
    return results


def _token(path: Any) -> str | None:
    try:
        return read_token(path)
    except ValueError:
        return None


def _actions(actions: list[dict[str, Any]]) -> Check:
    """1.1.0: a targeted action and its reversal name a target format; a parameter's bounds are in
    order; a system with no actions is observed only."""
    if not actions:
        return Check("OK", "Actions", "none: Bounded Response observes this system only")
    forward = {action["name"]: action for action in actions if action["kind"] != "reversal"}
    problems = []
    for action in actions:
        owner = forward.get(action["reverses"]) if action["kind"] == "reversal" else action
        targeted = owner is not None and "target_type" in owner
        if targeted != ("target_type" in action) or ("target_type" in action) != ("target_format" in action):
            problems.append(action["name"])
        elif any(item["minimum"] > item["maximum"] for item in (action.get("parameters") or {}).values()):
            problems.append(action["name"])
    if problems:
        return Check("FAIL", "Actions", f"{', '.join(sorted(problems)[:4])} break the 1.1.0 rules",
                     "A targeted action and its reversal name a target type and format; a parameter's minimum is at "
                     "most its maximum.")
    with_target = sum(1 for action in forward.values() if "target_type" in action)
    temporary = sum(1 for action in forward.values() if "max_duration_seconds" in action)
    return Check("OK", "Actions", f"{len(forward)} forward action(s): {with_target} targeted, {temporary} temporary")


def _protected(actions: list[dict[str, Any]], controls: dict[str, Any] | None) -> Check | None:
    """1.2.0: each target a targeted action declares protected is in the action's target format, and
    `/controls` holds none of them in effect; None when no action declares any."""
    declared = {action["name"]: action for action in actions if action.get("protected_targets")}
    if not declared:
        return None
    problems = []
    for name, action in declared.items():
        check = FORMATS.get(action.get("target_format", ""))
        if check is None or not all(check(target) for target in action["protected_targets"]):
            problems.append(f"{name} protects a target out of its format")
            continue
        held = ((controls or {}).get("controls") or {}).get(name) or {}
        if any(item["in_effect"] and item["target"] in action["protected_targets"] for item in held.get("targets", [])):
            problems.append(f"{name} holds a target it declares protected")
    if problems:
        return Check("FAIL", "Protected targets", "; ".join(sorted(problems)[:4]),
                     "List only targets in the action's format that the system always refuses (contract 1.2.0).")
    count = sum(len(action["protected_targets"]) for action in declared.values())
    return Check("OK", "Protected targets", f"{count} declared by {len(declared)} action(s), each in its format and "
                 "none held")


def _standard_events(events: list[dict[str, Any]]) -> Check | None:
    """1.1.0: the standard events a system reports keep their shape; None when it reports none."""
    seen = [event for event in events if event["event_type"] in contract_kit.STANDARD_EVENTS]
    if not seen:
        return None
    problems = [problem for problem in map(contract_kit.standard_problem, seen) if problem]
    if problems:
        return Check("FAIL", "Standard events", problems[0], "Keep a standard event to its shape (the contract's "
                     "Standard events), or report it under another type.")
    kinds = sorted({event["event_type"] for event in seen})
    return Check("OK", "Standard events", f"{', '.join(kinds)} events keep their shape")


def _paging(client: ContractClient, run: str | None) -> Check:
    if run is None:
        return Check("WARN", "Paging", "no active run to page through")
    try:
        whole = client.read("/events?after=0&limit=100")
        if not whole["events"]:
            return Check("WARN", "Paging", "the run has no events yet")
        first = whole["events"][0]["sequence"]
        one = client.read(f"/events?after={first - 1}&limit=1")
        later = client.read(f"/events?after={first}&limit=100")
    except ContractProblem as problem:
        return Check("FAIL", "Paging", problem.kind.replace("_", " "), str(problem))
    ok = (len(one["events"]) == 1 and one["events"][0] == whole["events"][0]
          and one["truncated"] == (whole["latest_sequence"] > first)
          and all(event["sequence"] > first for event in later["events"])
          and [event["sequence"] for event in whole["events"]] == sorted(event["sequence"] for event in whole["events"])
          and whole["first_retained"] <= first)
    return Check("OK" if ok else "FAIL", "Paging", "after, limit, truncated and the retention fields hold" if ok
                 else "a page broke the paging rules", "Page oldest first, after a sequence, at most limit events.")


def _waiting(client: ContractClient, ready: dict[str, Any] | None) -> Check | None:
    """SPEED-2: a system that serves contract 1.4.0 answers a read of /events that waits, at once when an event is
    already there, and within its `wait` when none comes."""
    if not ready or not waits_for_events(ready.get("contract_version")) or ready.get("run_id") is None:
        return None
    try:
        latest = client.read("/events?after=0&limit=1")["latest_sequence"]
        began = time.monotonic()
        client.read(f"/events?after={latest}&limit=1&wait=1")  # nothing new, most likely: about one second
        waited = time.monotonic() - began
        began = time.monotonic()
        answered = client.read("/events?after=0&limit=1&wait=1") if latest else None
        at_once = time.monotonic() - began
    except ContractProblem as problem:
        return Check("FAIL", "Waiting reads", problem.kind.replace("_", " "), str(problem))
    ok = waited <= 2.5 and (answered is None or (answered["events"] and at_once < 0.9))
    return Check("OK" if ok else "FAIL", "Waiting reads",
                 f"a read that waits answers within its wait ({waited:.1f} s)" if ok else
                 "a read that waits took longer than its wait, or held back events that were there",
                 "Contract 1.4.0: answer /events?wait=S as soon as an event after `after` exists, and after S seconds "
                 "at most.")
