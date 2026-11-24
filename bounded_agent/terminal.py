"""Answer the instances from the terminal (Q20, decision D39): `requests`, `approve`, `reject`, `undo`, `follow`.

    bounded-agent requests [SYSTEM] [--dismiss ID]      what waits for a person, in each running instance, and
                                                        what expired unanswered until it is dismissed
    bounded-agent approve ACTION-ID [--yes]             approve one exactly, then its real outcome
    bounded-agent reject ACTION-ID [--reason TEXT]      reject one, with an optional reason (data, never an
                                                        instruction)
    bounded-agent undo ACTION-ID                        ask for the undo of a verified control; it then waits
                                                        for the same approval as any undo
    bounded-agent follow SYSTEM [--no-ask]              its loop, one line per step, asking when a request waits

Each attached system's instance listens on loopback. The terminal reaches it with the per-run local API
token Bounded Response wrote in its runtime folder (`agent.token`, readable by this user alone, removed when
it stops) and names itself (`X-Bounded-Source: terminal`). It sends only what the dashboard's buttons
send, so the policy gate and the review run again before any grant, and the grant never leaves Bounded
Response. A request is named by its action ID (`OP-...`, the operations journal's ID), an undo by its
own (`RBK-...`). Nothing here prints a token or calls a model.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from bounded_agent import agents, systems
from bounded_agent.ask import Asker
from bounded_agent.systems import Attached
from product.gate import why_waiting

TOKEN_FILE = "agent.token"
SOURCE = "terminal"
POLL_SECONDS = 2.0
OUTCOME_SECONDS = 90         # how long approve waits for the control's verified outcome
MONITORING = "continue_monitoring"
Transport = Callable[[str, str, dict[str, str], bytes | None], tuple[int, Any]]


class Unreachable(Exception):
    """Bounded Response didn't answer as it should."""


def http_transport(port: int) -> Transport:
    """Loopback HTTP to one instance's port, no proxy, bounded."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(method: str, path: str, headers: dict[str, str], body: bytes | None) -> tuple[int, Any]:
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method=method, headers=headers)
        try:
            with opener.open(request, timeout=15) as response:
                return response.status, json.loads(response.read(2 * 1024 * 1024) or b"null")
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read(64 * 1024) or b"null")
            except ValueError:
                return error.code, None
        except (OSError, ValueError):
            return 0, None
    return call


@dataclass
class Agent:
    """One running instance, reached with its local API token (never shown)."""
    record: Attached
    transport: Transport
    token: str
    source: str = SOURCE

    @property
    def system(self) -> str:
        return self.record.system

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
        headers = {"X-Dashboard-Token": self.token, "X-Bounded-Source": self.source}
        if body is not None:
            headers["Content-Type"] = "application/json"
        return self.transport(method, path, headers, json.dumps(body).encode() if body is not None else None)

    def get(self, path: str) -> Any:
        status, data = self.call("GET", path)
        if status != 200 or type(data) is not dict:
            raise Unreachable(f"{self.system}'s instance didn't answer {path.split('?')[0]} ({status or 'no answer'}).")
        return data


def token_of(record: Attached) -> str | None:
    """The running instance's local API token, from its runtime folder; None when it isn't there."""
    try:
        token = (agents.runtime(record.system) / TOKEN_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return token if 16 <= len(token) <= 200 and token.isprintable() and " " not in token else None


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

def _values(item: dict[str, Any]) -> str:
    parts = [f"{name} {value}" for name, value in sorted((item.get("parameters") or {}).items())]
    if item.get("duration_seconds"):
        parts.append(f"for {item['duration_seconds']} s")
    return ", ".join(parts) or "no values"


def waiting(system: str, response: dict[str, Any], inbox: dict[str, Any], restore: dict[str, Any]
            ) -> list[dict[str, Any]]:
    """What waits for a person in one instance: the card's proposal, the inbox and an undo."""
    rows = []
    proposal = response.get("proposal")
    if (response.get("status") == "completed" and proposal and proposal.get("approval_required")
            and response.get("operator_choice") is None and proposal.get("action") != MONITORING
            and proposal.get("action_id")):
        rows.append({"system": system, "id": proposal["action_id"], "where": "card", "proposal": proposal,
                     "action": proposal["action"], "target": proposal["target"], "values": _values(proposal),
                     "why": "; ".join(why_waiting(proposal, response.get("autonomy")))
                     or "it needs your exact approval",
                     "events": [*proposal.get("event_ids", []), *proposal.get("anomaly_ids", [])][:5],
                     "expires_at": proposal.get("expires_at")})
    for item in inbox.get("waiting") or []:
        rows.append({"system": system, "id": item["action_id"], "where": "inbox", "proposal": item,
                     "action": item["action"], "target": item["target"], "values": _values(item),
                     "why": "; ".join(item.get("why") or []) or "it needs your exact approval",
                     "events": list(item.get("event_ids") or [])[:5], "expires_at": item.get("expires_at")})
    undo = restore.get("proposal")
    if restore.get("status") == "proposed" and undo:
        rows.append({"system": system, "id": undo["rollback_id"], "where": "undo", "proposal": undo,
                     "action": undo["action"], "target": undo["target"], "values": "no values",
                     "why": "every undo needs your exact approval", "events": [],
                     "expires_at": undo.get("expires_at")})
    return rows


def waiting_in(agent: Agent) -> list[dict[str, Any]]:
    return waiting(agent.system, agent.get("/api/response"), agent.get("/api/inbox"), agent.get("/api/rollback"))


def show(row: dict[str, Any], say: Callable[[str], None]) -> None:
    say(f"{row['system']}  {row['id']}  {row['action']} -> {row['target']}  ({row['values']})")
    say(f"  why you: {row['why']}")
    say(f"  evidence: {', '.join(row['events']) or 'none named'}; expires {row['expires_at'] or 'with its evidence'}")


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
    for row in rows:
        show(row, say)
        say(f"  answer: bounded-agent approve {row['id']}  |  bounded-agent reject {row['id']}"
            + (" [--reason TEXT]" if row["where"] != "undo" else ""))
    if found and not rows:
        say("Nothing waits for you.")
    for name, item in expired:
        say(f"{name}  {item['action_id']}  {item['action']} -> {item['target']}  expired unanswered at "
            f"{item['ended_at'][:19].replace('T', ' ')} UTC ({item['reason']})")
        say(f"  seen it: bounded-agent requests --dismiss {item['action_id']}  |  look again: bounded-agent analyze {name}")
    return 0


def dismiss_expired(action_id: str, found: list[Agent], say: Callable[[str], None]) -> int:
    """You have seen an expired request (or `all` of them): it leaves the list, and nothing else changes."""
    done = False
    for agent in found:
        status, reply = agent.call("POST", "/api/inbox/dismiss", {"action_id": action_id})
        if status == 200:
            done = True
            say(f"{agent.system}: dismissed; {len((reply or {}).get('expired') or [])} expired request(s) still listed.")
        elif status != 409:
            say(f"{agent.system}: {(reply or {}).get('error', 'refused') if type(reply) is dict else 'no answer'}")
    if found and not done:
        say(f"No expired request has the ID {action_id[:40]}.")
    return 0 if done else 1


def _find(action_id: str, found: list[Agent], say: Callable[[str], None]) -> tuple[Agent, dict[str, Any]] | None:
    for agent in found:
        try:
            row = next((item for item in waiting_in(agent) if item["id"] == action_id), None)
        except Unreachable as problem:
            say(str(problem))
            continue
        if row is not None:
            return agent, row
    if found:
        say(f"Nothing waits with the ID {action_id[:40]}: it was answered, replaced or expired (bounded-agent requests).")
    return None


# ----- answering -----

def send(agent: Agent, row: dict[str, Any], choice: str, reason: str | None = None) -> tuple[int, Any]:
    """What the dashboard's buttons send, for one waiting request."""
    item = row["proposal"]
    if row["where"] == "card":
        body = {"proposal_id": item["proposal_id"], "action": item["action"], "target": item["target"],
                "choice": choice, **({"execute": True} if choice == "approve" else {}),
                **({"reason": reason} if reason and choice == "reject" else {})}
        return agent.call("POST", "/api/response/review", body)
    if row["where"] == "inbox":
        return agent.call("POST", "/api/inbox/review", {"action_id": row["id"], "choice": choice,
                                                        **({"reason": reason} if reason and choice == "reject" else {})})
    return agent.call("POST", "/api/rollback/review", {"rollback_id": item["rollback_id"], "action": item["action"],
                                                        "target": item["target"], "choice": choice})


def outcome(agent: Agent, row: dict[str, Any], say: Callable[[str], None], *, sleep: Callable[[float], None],
            seconds: float = OUTCOME_SECONDS) -> int:
    """The approved control's real outcome: applied and verified, failed, or still unknown."""
    path = "/api/rollback" if row["where"] == "undo" else "/api/executor"
    deadline = time.monotonic() + seconds
    while True:
        state = agent.get(path)
        if state.get("status") not in {"ready", "running", "proposed"}:
            break
        if time.monotonic() > deadline:
            say(f"Still running after {seconds:.0f} s: bounded-agent follow {agent.system} shows its outcome.")
            return 1
        sleep(0.5)
    status, message = state.get("status"), state.get("message", "")
    if status in ("verified", "restored"):
        say(f"{'Undone' if status == 'restored' else 'Applied'} and verified: {message}")
        return 0
    say(f"{str(status).replace('_', ' ').capitalize()}: {message}")
    return 1


def answer(agent: Agent, row: dict[str, Any], choice: str, say: Callable[[str], None], *,
           reason: str | None = None, sleep: Callable[[float], None] = time.sleep) -> int:
    status, reply = send(agent, row, choice, reason)
    if status not in (200, 202):
        say(f"Refused: {(reply or {}).get('error', 'Bounded Response refused it') if type(reply) is dict else 'no answer'}")
        return 1
    if choice == "approve":
        return outcome(agent, row, say, sleep=sleep)
    say("Rejected: nothing changes." if row["where"] != "undo" else "Rejected: the control stays in effect.")
    if row["where"] == "card" and type(reply) is dict and (reply.get("proposal") or {}).get("proposal_id") \
            not in (None, row["proposal"]["proposal_id"]) and reply.get("status") == "completed":
        again = reply["proposal"]
        say(f"Bounded Response proposes instead: {again['action']} -> {again['target']} (bounded-agent requests).")
    return 0


def approve(action_id: str, asker: Asker, say: Callable[[str], None] = print, *, found: list[Agent] | None = None,
            sleep: Callable[[float], None] = time.sleep) -> int:
    hit = _find(action_id, running(None, say) if found is None else found, say)
    if hit is None:
        return 1
    agent, row = hit
    show(row, say)
    if not asker.yes("approve", f"Approve {row['action']} on {row['target']} exactly as shown?",
                     default=asker.assume_yes):
        say("Left it waiting.")
        return 1
    return answer(agent, row, "approve", say, sleep=sleep)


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


def request_undo(agent: Agent, action_id: str) -> tuple[dict[str, Any] | None, str]:
    """Ask one instance for the undo of the verified control an action ID applied: the waiting undo's
    row, or None and why. The undo then waits for an exact approval, like any undo."""
    try:
        state = agent.get("/api/rollback")
    except Unreachable as problem:
        return None, str(problem)
    candidates = state.get("candidates") or []
    candidate = next((item for item in candidates if item.get("action_id") == action_id), None)
    if candidate is None:
        return None, "no control it applied with that ID can be undone now"
    pending = state.get("proposal") if state.get("status") == "proposed" else None
    if pending and pending.get("source_proposal_id") == candidate.get("proposal_id"):
        # Bounded Response proposed this undo itself after its quiet period (found live, revision 12): that one waits.
        return waiting(agent.system, {}, {}, state)[0], ""
    status, reply = agent.call("POST", "/api/rollback/request", {key: candidate[key] for key in
                                                                ("key", "action", "target")})
    if status != 200 or type(reply) is not dict or not reply.get("proposal"):
        return None, (reply or {}).get("error", "no undo could be proposed") if type(reply) is dict else "no answer"
    return waiting(agent.system, {}, {}, reply)[0], ""


def undo(action_id: str, say: Callable[[str], None] = print, *, found: list[Agent] | None = None) -> int:
    """Ask for the undo of the verified control an action ID applied; it then waits for approval."""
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


# ----- one line per system (Q22b) -----

def stage_words(stage: str) -> str:
    """A loop stage's value in words; `paused` is a disabled instance."""
    return "disabled" if stage == "paused" else stage.replace("_", " ")


def status(say: Callable[[str], None] = print, *, connect: Callable[[Attached], Agent | None] | None = None) -> int:
    """`bounded-agent status`: each attached system's name, whether its instance is enabled, disabled or not
    running, its mode, how many requests wait, its dashboard link and the loop's stage."""
    from bounded_agent.hub import describe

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
        parts.append(row["link"] or "no dashboard")
        say("  ".join(parts))
        if row["notice"]:
            say(f"  {row['notice']}")
    return 0


def connect_terminal(record: Attached) -> Agent | None:
    return connect(record)


# ----- following one instance's loop (Q20c) -----

def follow(system: str, asker: Asker, say: Callable[[str], None] = print, *, ask: bool = True,
           agent: Agent | None = None, polls: int | None = None, sleep: Callable[[float], None] = time.sleep) -> int:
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
    try:
        while polls is None or polls > 0:
            polls = None if polls is None else polls - 1
            try:
                data = agent.get("/api/overview" + (f"?log_after={after}" if after is not None else ""))
            except Unreachable as problem:
                say(str(problem))
                return 1
            if after is not None:
                for entry in data.get("log") or []:
                    say(f"{str(entry.get('time', ''))[11:19]}  {entry.get('text', '')}")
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
            ran = data.get("execution") or {}
            if ran.get("status") not in (None, "idle") and (ran.get("status"), ran.get("message")) != execution:
                execution = (ran.get("status"), ran.get("message"))
                say(f"control: {ran.get('status')}: {ran.get('message', '')}")
            for row in waiting(agent.system, response, data.get("inbox") or {}, data.get("restore") or {}):
                if row["id"] in asked:
                    continue
                asked.add(row["id"])
                say("A request waits for you:")
                show(row, say)
                if not ask:
                    continue
                choice = asker.choose(f"answer_{row['id']}", "approve, reject or leave it [a/r/L]",
                                      [("a", "approve"), ("r", "reject"), ("l", "leave it")], default="l")
                if choice == "a":
                    answer(agent, row, "approve", say, sleep=sleep)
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
