# Answering requests

Some requests need you: a control the policy doesn't let run automatically, every undo and every repair.
They wait in the **inbox**. You can answer from a dashboard, the terminal or the hub. Every answer passes the
same Policy Gate, the same review and the same one-use grant.

> **In the example.** Three clients attack at once, so the Response agent proposes to disable `dana`. That
> needs you. While the request waits, new activity on `bob` is still analyzed. You answer it with
> `bounded-agent approve OP-...`, and the Execution agent applies and verifies it.

```mermaid
flowchart LR
    P["Proposal that<br/>needs you"] --> C["Proposal card"]
    C -- "new activity" --> I["Inbox"]
    C & I --> A{"Your answer"}
    A -- "dashboard, terminal<br/>or hub" --> G["Policy Gate again,<br/>fresh evidence"]
    G -- "still holds" --> X["Execution"]
    G -- "changed" --> E["Expired"]
    A -- "reject, with a reason" --> R["Response re-thinks"]
```

## What it does

- A request stays on its card under Your turn until new activity needs an analysis. Then it moves to the inbox, and
  the loop goes on.
- Every answer records where it came from: the dashboard, the terminal or the hub.
- A request says what came of the same option on the same unit before ("approved twice, verified twice; rejected
  once"), with the reasons people gave. The dashboard's Decision history has every decision.

## How it works, step by step

1. **A proposal needs approval.** It is offered once, and recorded.
2. **New activity comes.** The request moves to the inbox with everything its approval needs.
3. **You approve.** The gate runs again: the policy, the target, the limits and the repeats. The evidence
   must still be current. A human grant, bound to that exact request, goes to the Execution agent. If another
   stage is running, your approval waits for it, at most five minutes (enough for a whole analysis), and is
   then sent again; past that, nothing is approved and you are told so. While it waits, the watch starts no new
   analysis or follow-up, so it goes as soon as that stage ends, and the request shows it as approved instead of
   offering Approve and Reject again. A refusal says what it means: nothing was sent, and why.
4. **Or you reject**, with an optional reason. The Response agent [re-thinks](response.md#after-you-reject-a-proposal);
   when it can't (another stage runs, the system changed, no model call is left), the incident says why.
5. **Or it expires**: after its 15 minutes, when the system changes under it, when the reference changes, on a
   restart, when you switch to **Observe only**, when you disable the instance, or when its incident closes (the
   follow-up found the activity contained, say): what it answered is over.
6. **What expired unanswered is listed** until you dismiss it, at most 24 hours: on the dashboard, in
   `requests` and on the hub. An undo that expired is listed too, and you can ask for it again.

You can also choose another eligible option from the comparison. Trusted code builds that proposal from the
same evidence, records `selected_by: operator`, and it needs the same approval.

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| Your answer, with its exact ID and where it came from | A human grant for the Execution agent, or a rejection |
| The request, its capture and the policy, fresh | An audit entry, and the request's new state |

## The three places to answer

| Where | How |
| --- | --- |
| **Dashboard**, one system | *Your turn*, at the top: the proposal, the inbox's requests, an undo or a repair (DASH-4) |
| **Terminal** | `bounded-agent requests [--dismiss ID]`, `approve <id>`, `reject <id> [--reason TEXT]`, `undo <id>`, `choose <system>`, `follow <system>`; and `mode`, `analyze`, `map`, `watch` and `relearn` |
| **Hub**, every system | `bounded-agent dashboard`: what waits in each system, Approve, Reject, Choose, Dismiss, Undo, Analyze now, Map again, the mode, Disable and Enable |

The terminal and the hub reach an instance on loopback with its local API token (a new one at each start, in
the runtime folder, for your user alone). They name themselves, and they never hold a grant.

## Requests and their IDs

| ID | What it is |
| --- | --- |
| `OP-...` | An action request. It is also the operation ID the system sees |
| `RBK-...`, `RPR-...` | An undo; a repair |
| `DEC-...` | A proposal |
| `INC-...`, `RPT-...`, `AUD-...` | An incident; a report; an audit entry |

## Settings and limits

| What | Value |
| --- | --- |
| Requests waiting at once | 5 an instance; a newer one for the same action and target replaces the older |
| Request lifetime | 15 minutes, with its proposal |
| A rejection's reason | At most 300 characters |
| Answers | One at a time, each by its exact ID |
| A request whose incident is being decided | Can't be answered from any place while the Response agent decides its incident (a round, a correction or a re-think, trusted code's answer, the gate): each place shows it greyed out with why, the routes answer `deciding`, and its lifetime doesn't run meanwhile (D69). Other incidents' requests stay answerable |
| A request of an analysis beside the running one | Separate activity (another rule, client, account or host) flagged while an analysis runs gets one of its own beside it, in an incident of its own, up to `[watch] parallel_analyses` (SPEED-4). Its request joins Your turn with its own approval request and is answered on its incident; it never holds up an approval of another |
| An approval while another stage runs | Waits for it, at most 5 minutes; meanwhile no new analysis or follow-up starts. A running analysis holds after its Investigation stage for it, and an undo or a repair too (SPEED-4): the approval goes there, and the analysis then reads the system again if the control changed it |

## What it never does

- It never sends anything because you answered: the gate and the review run again first.
- It never shows a grant to a browser, a terminal or a model.
- It never treats a reason as an instruction.

## Where to see it

- `bounded-agent status` counts what waits and what expired unanswered. The dashboard says YOUR TURN, and its
  title and the hub's count what waits.
- The dashboard's Audit keeps every answer with its source.

## Code and tests

| Part | Code |
| --- | --- |
| Review, choosing another option, re-thinks | `webapp/review.py` |
| Inbox | `webapp/inbox.py` |
| Approval requests and the control desk | `product/approvals.py` |
| Terminal and hub | `bounded_agent/terminal.py`, `bounded_agent/hub.py` |
| Dashboard | `webapp/static/`, `webapp/routes.py` |
| Tests | `tests/webapp/test_inbox.py`, `test_expired.py`; `tests/program/test_terminal.py`, `test_hub.py` |

## Related docs

[Policy Gate](policy-gate.md) · [Modes and safety](modes-and-safety.md) ·
[Commands](../reference/commands.md) · [API](../reference/api.md)
