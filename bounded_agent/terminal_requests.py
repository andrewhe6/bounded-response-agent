"""What waits for a person in one instance, and its answers, from the terminal (CODE-4, from bounded_agent/terminal.py;
Q20, Z2): the requests as the dashboard's cards say them, an approval or a rejection sent and its real outcome, and
an undo asked for."""

from __future__ import annotations

import time
from typing import Any, Callable

from product import countermeasures
from product.decision_history import card_lines
from product.gate import why_waiting
from bounded_agent.terminal_client import Agent, Unreachable


OUTCOME_SECONDS = 90         # how long approve waits for the control's verified outcome
TURN_SECONDS = 600           # DASH-11: how long approve waits for an answer taken while a step ran to run
MONITORING = "continue_monitoring"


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
                     "past": card_lines(proposal.get("precedents"), proposal["action"], proposal["target"]),
                     "techniques": countermeasures.lines(proposal),
                     "events": [*proposal.get("event_ids", []), *proposal.get("anomaly_ids", [])][:5],
                     "expires_at": proposal.get("expires_at"), "deciding": response.get("deciding"),
                     "joined": (response.get("joined") or {}).get("line"), "no_undo": response.get("no_undo")})
    for item in inbox.get("waiting") or []:
        rows.append({"system": system, "id": item["action_id"], "where": "inbox", "proposal": item,
                     "action": item["action"], "target": item["target"], "values": _values(item),
                     "why": "; ".join(item.get("why") or []) or "it needs your exact approval",
                     "past": list(item.get("past") or []), "techniques": list(item.get("techniques") or []),
                     "events": list(item.get("event_ids") or [])[:5], "expires_at": item.get("expires_at"),
                     "deciding": item.get("deciding"), "joined": (item.get("joined") or {}).get("line"),
                     "no_undo": item.get("no_undo")})
    undo = restore.get("proposal")
    if restore.get("status") == "proposed" and undo:
        rows.append({"system": system, "id": undo["rollback_id"], "where": "undo", "proposal": undo,
                     "action": undo["action"], "target": undo["target"], "values": "no values",
                     "why": "every undo needs your exact approval", "past": [], "techniques": [], "events": [],
                     "expires_at": undo.get("expires_at"), "deciding": None})
    return rows


def waiting_in(agent: Agent) -> list[dict[str, Any]]:
    return waiting(agent.system, agent.get("/api/response"), agent.get("/api/inbox"), agent.get("/api/rollback"))


def answerable(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """DASH-11: what a person can answer now; a request whose incident is still being decided (D69) shows once it is
    done."""
    return [row for row in rows if not row.get("deciding")]


def show(row: dict[str, Any], say: Callable[[str], None]) -> None:
    say(f"{row['system']}  {row['id']}  {row['action']} -> {row['target']}  ({row['values']})")
    say(f"  why you: {row['why']}")
    if row.get("no_undo"):  # OPT-7 (D74)
        say(f"  NO UNDO: {row['no_undo']} Approving it takes --no-undo.")
    for line in row.get("past") or []:  # U2: what came of it before
        say(f"  {line}")
    for line in row.get("techniques") or []:  # T8: what it counters, from D3FEND
        say(f"  {line}")
    say(f"  evidence: {', '.join(row['events']) or 'none named'}; expires {row['expires_at'] or 'with its evidence'}")
    if row.get("joined"):  # FIX-13 (D75): flags that joined it, analyzed again if it is rejected or expires
        say(f"  joined: {row['joined']}")
    if (row.get("proposal") or {}).get("renewed"):  # DASH-11: read again after its approval
        say(f"  note: {row['proposal']['renewed']}")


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
        if row is not None and row.get("deciding"):  # D69: it shows once the Response agent is done
            say(f"{action_id[:40]} isn't ready yet: {row['deciding']} is still deciding its incident. It shows in "
                "bounded-agent requests once you can answer it.")
            return None
        if row is not None:
            return agent, row
    if found:
        say(f"Nothing waits with the ID {action_id[:40]}: it was answered, replaced or expired (bounded-agent requests).")
    return None


def send(agent: Agent, row: dict[str, Any], choice: str, reason: str | None = None, *,
         acknowledged: bool = False) -> tuple[int, Any]:
    """What the dashboard's buttons send, for one waiting request. `acknowledged`: the person said they understand that
    this change can't be undone (D74), which approving one needs."""
    item = row["proposal"]
    ticked = {"acknowledged": True} if acknowledged and choice == "approve" else {}
    if row["where"] == "card":
        body = {"proposal_id": item["proposal_id"], "action": item["action"], "target": item["target"],
                "choice": choice, **({"execute": True} if choice == "approve" else {}),
                **({"reason": reason} if reason and choice == "reject" else {}), **ticked}
        return agent.call("POST", "/api/response/review", body)
    if row["where"] == "inbox":
        return agent.call("POST", "/api/inbox/review", {"action_id": row["id"], "choice": choice,
                                                        **({"reason": reason} if reason and choice == "reject" else {}),
                                                        **ticked})
    return agent.call("POST", "/api/rollback/review", {"rollback_id": item["rollback_id"], "action": item["action"],
                                                        "target": item["target"], "choice": choice})


def wait_for_turn(agent: Agent, action_id: str, *, sleep: Callable[[float], None],
                  seconds: float = TURN_SECONDS) -> bool:
    """DASH-11: an answer taken while a step ran runs as soon as it ends; True once it has run."""
    deadline = time.monotonic() + seconds
    while any(item.get("id") == action_id for item in agent.get("/api/inbox").get("answering") or []):
        if time.monotonic() > deadline:
            return False
        sleep(1.0)
    return True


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
           reason: str | None = None, sleep: Callable[[float], None] = time.sleep, acknowledged: bool = False) -> int:
    status, reply = send(agent, row, choice, reason, acknowledged=acknowledged)
    if status not in (200, 202):
        say(f"Refused: {(reply or {}).get('error', 'Bounded Response refused it') if type(reply) is dict else 'no answer'}")
        return 1
    if type(reply) is dict and reply.get("renewing"):  # DASH-11: the activity went on; it comes back to approve again
        say(reply.get("message", ""))
        return 0
    if type(reply) is dict and reply.get("queued"):  # DASH-11: taken now, run as soon as the current step ends
        say(reply.get("message", ""))
        if not wait_for_turn(agent, row["id"], sleep=sleep):
            say(f"It still waits for the current step: bounded-agent follow {agent.system} shows what comes of it.")
            return 0
        if choice != "approve":
            return 0
    if choice == "approve":
        return outcome(agent, row, say, sleep=sleep)
    say("Rejected: nothing changes." if row["where"] != "undo" else "Rejected: the control stays in effect.")
    if row["where"] == "card" and type(reply) is dict and (reply.get("proposal") or {}).get("proposal_id") \
            not in (None, row["proposal"]["proposal_id"]) and reply.get("status") == "completed":
        again = reply["proposal"]
        say(f"Bounded Response proposes instead: {again['action']} -> {again['target']} (bounded-agent requests).")
    return 0


def request_undo(agent: Agent, action_id: str, *, cleanup: bool = False) -> tuple[dict[str, Any] | None, str]:
    """Ask one instance for the undo of the verified control an action ID applied: the waiting undo's
    row, or None and why. The undo then waits for an exact approval, like any undo. `cleanup` says that it is
    part of disabling or detaching, so the decision history doesn't count it against the control (U3)."""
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
    status, reply = agent.call("POST", "/api/rollback/request", {
        **{key: candidate[key] for key in ("key", "action", "target")}, **({"cleanup": True} if cleanup else {})})
    if status != 200 or type(reply) is not dict or not reply.get("proposal"):
        return None, (reply or {}).get("error", "no undo could be proposed") if type(reply) is dict else "no answer"
    return waiting(agent.system, {}, {}, reply)[0], ""


def undoable(agent: Agent, say: Callable[[str], None]) -> int:
    """`bounded-agent undo SYSTEM`: what can be undone or repaired there now, and how to ask for each."""
    rows = agent.get("/api/rollback").get("candidates") or []
    if not rows:
        say(f"{agent.system}: nothing can be undone or repaired now.")
    for row in rows:
        if row["kind"] == "repair":
            what = f"a failed service: {row['action']} on {row['target']}"
        else:
            what = (f"{row['reverses']} on {row['target']}, applied "
                    + ("outside Bounded Response" if row["origin"] == "outside" else "by Bounded Response")
                    + (f" ({row['action_id']})" if row.get("action_id") else "")
                    + (f"; ends by itself at {row['ends_at']}" if row.get("ends_at") else ""))
        say(f"{agent.system}  {row['key']}  {what}")
        say(f"  not yet: {', '.join(row['needed_by'])} needs it" if row.get("needed_by") else
            f"  ask: bounded-agent undo {agent.system} {row['key']}")
    return 0


def undo_key(agent: Agent, key: str, say: Callable[[str], None]) -> int:
    """`bounded-agent undo SYSTEM EVENT-ID`: ask for that undo or repair, whoever applied the control."""
    row = next((item for item in agent.get("/api/rollback").get("candidates") or [] if item["key"] == key), None)
    if row is None:
        say(f"Nothing named {key[:40]} can be undone or repaired in {agent.system} (bounded-agent undo {agent.system}).")
        return 1
    status, reply = agent.call("POST", "/api/rollback/request", {name: row[name] for name in ("key", "action", "target")})
    made = (reply or {}).get("proposal") if type(reply) is dict else None
    if status != 200 or not made:
        say(f"Refused: {refusal(reply)}")
        return 1
    say(f"The {'repair' if made['kind'] == 'repair' else 'undo'} {made['rollback_id']} ({made['action']} on {made['target']}) "
        f"waits for your approval: bounded-agent approve {made['rollback_id']}")
    return 0


def refusal(reply: Any) -> str:
    return reply.get("error", "Bounded Response refused it") if type(reply) is dict else "no answer"
