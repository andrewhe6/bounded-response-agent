"""Check a running system against the agent contract, read-only (O12a; `bounded-agent verify-system`).

The agent's counterpart of a lab's own `verify.py`: every read route against its schema, the
deployment and the run named the same everywhere, event paging (`after`, `limit`, `truncated`,
the retention fields), the listener on loopback or one Compose service, the read identity enforced
when the system says it is, no token, secret or scenario word in any answer, and the contract
MAJOR. With the system's pinned manifest, also that the capabilities offer every action and probe
the manifest names. It sends nothing but GETs, and prints no token.
"""

from __future__ import annotations

import json
import re
from typing import Any

from integrations.contract.client import ContractClient, ContractProblem
from integrations.contract.manifest import Manifest
from integrations.contract.scan import compatible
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
                         "This agent build speaks agent contract 1."))
    run, deployment = ready["run_id"], ready["deployment_id"]
    bound = [name for name, answer in answers.items() if name != "/ready"
             and (answer.get("deployment_id") != deployment or (run is not None and answer.get("run_id") != run))]
    results.append(Check("FAIL" if bound else "OK", "Binding", f"every read names deployment {deployment[:12]} and "
                         f"run {(run or 'none')[:8]}" if not bound else f"{', '.join(bound)} name another deployment "
                         "or run", "Every answer names the deployment and the run it describes."))
    results.append(_paging(client, run))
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
    text = json.dumps(answers)
    tokens = [token for token in (_token(settings.read_token_file), _token(settings.control_token_file)) if token]
    leaked = any(token in text for token in tokens) or SECRET_WORDS.search(text)
    results.append(Check("FAIL" if leaked else "OK", "No secret", "an answer carries a token or a secret" if leaked
                         else "no token or secret in any answer", "Keep every credential out of the reads."))
    scenario = SCENARIO_WORDS.search(text)
    results.append(Check("FAIL" if scenario else "OK", "No scenario", "an answer names a scenario or an attack"
                         if scenario else "no scenario or attack word in any answer",
                         "Keep scenario names and expected answers out of the reads."))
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
