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
- Instead of a request, you may choose an option that changes nothing: gather evidence, watch closer, wait or
  escalate. It runs at once. Under the page's top bar, `bounded-agent observe` or the hub, you end a watch closer or
  a wait, or clear an escalation; until you clear one, its incident's flags wait for you with no analysis.
  Gather evidence analyzes again once, with a wider window, deeper paging and, where the project opted in,
  its containers' runtime.
- A request says what came of the same option on the same unit before ("approved twice, verified twice; rejected
  once"), with the reasons people gave. The dashboard's History has every incident and decision.

## How it works, step by step

1. **A proposal needs approval.** It is offered once, and recorded.
2. **New activity comes.** The request moves to the inbox with everything its approval needs.
3. **You approve.** The gate runs again: the policy, the target, the limits and the repeats. The evidence
   must still be current. A human grant, bound to that exact request, goes to the Execution agent. If another
   step is running (an analysis, a control, an undo), your answer is taken at once and runs as soon as that step
   ends (DASH-11): nobody sends it again, and the request says *Approved: it runs as soon as the current step ends*
   instead of offering its buttons. Meanwhile the watch starts no new analysis or follow-up, and a running analysis
   takes it at its next boundary between stages.
   If the system changed under the request since it was proposed, your approval grants nothing: the request is read
   again at once and comes back under the same ID, on the latest evidence, saying why, for you to approve once more.
4. **Or you reject**, with an optional reason, taken at once the same way; while another analysis runs, the
   rejection waits for it to end (FIX-14). The Response agent [re-thinks](response.md#after-you-reject-a-proposal)
   within the budget of the analysis that proposed it; when it can't (no model is set up, that analysis has no model
   call left, or the system changed since), the incident says which.
5. **Or it expires**: after its 15 minutes, when the system changes under it, when the reference changes, on a
   restart, when you switch to **Observe only**, when you disable the instance, or when its incident closes (the
   follow-up found the activity contained, say): what it answered is over. The flags that joined it while it waited
   (its card lists them) are analyzed again together once it is rejected or expires, without a rejected option.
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
| **Dashboard**, one system | *Needs your decision*, on the *System panel*: the proposal, the inbox's requests, an undo or a repair (DASH-4) |
| **Terminal** | `bounded-agent requests [--dismiss ID]`, `approve <id>`, `reject <id> [--reason TEXT]`, `undo <id>`, `choose <system>`, `follow <system>`; and `mode`, `analyze`, `map`, `watch` and `relearn` |
| **Hub**, one system at a time | `bounded-agent dashboard`: what waits in the system you pick, Approve, Reject, Choose, Dismiss, Undo, Analyze now, Map again, the mode, Disable and Enable |

The terminal and the hub reach an instance on loopback with its local API token (a new one at each start, in
the runtime folder, for your user alone). They name themselves, and they never hold a grant. A change with no undo
takes one more acknowledgement in each place: the dashboard's tick, `approve <id> --no-undo` in the terminal and
the hub's confirmation, and the instance refuses its approval without it.

### More than one operator

With operators listed (`bounded-agent operator add`, TRUST-1), each dashboard and the hub ask who you are
first, and each answer records who gave it, with their role, beside where it came from. A **viewer** reads; an
**approver** also answers requests, asks for undos and repairs, dismisses, marks a flag expected and starts an
analysis; an **admin** also changes the mode, the watch and the policy draft, disables and enables, relearns, maps,
and on the hub starts, stops, attaches, reviews and detaches. The instance checks the role on every route; the
page says who is signed in and why a change was refused. The terminal acts as the computer's own operator. Another
operator reaches a page through an SSH tunnel to the same port: [operators.md](../guides/operators.md).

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
| A request whose incident is being decided | Can't be answered from any place while the Response agent decides its incident (a round, a correction or a re-think, trusted code's answer, the gate): no place offers it until it can be answered, each says one more will show, the routes answer `deciding`, and its lifetime doesn't run meanwhile (DASH-11), counted in wall-clock time, so a computer that sleeps while it is decided gives the time back too (RUN-5). Other incidents' requests stay answerable |
| A request of an analysis beside the running one | Separate activity (another rule, client, account or host) flagged while an analysis runs gets one of its own beside it, in an incident of its own, up to `[watch] parallel_analyses` (SPEED-4). Its request joins Your turn with its own approval request and is answered on its incident; it never holds up an approval of another. One that comes to the action and target the running analysis's request already waits for asks nothing more: its flags join that request, and its incident closes |
| An answer while another step runs | Taken at once, never `busy`, and run as soon as the step ends, through the same checks (DASH-11); meanwhile no new analysis or follow-up starts, for at most about 5 minutes. A running analysis takes it after its Investigation stage, for a request's approval, an undo or a repair (SPEED-4), and then reads the system again if the control changed it; a rejection waits for the analysis to end, so its re-think has the Response agent to itself (FIX-14). An answer queued for a proposal that was replaced meanwhile never applies to the newer one, which waits for you |
| An approval the system moved on from | Grants nothing; the request is read again at once and comes back under the same ID, on the latest evidence, for a new approval |

## What it never does

- It never sends anything because you answered: the gate and the review run again first.
- It never shows a grant to a browser, a terminal or a model.
- It never treats a reason as an instruction.

## Where to see it

- `bounded-agent status` counts what waits and what expired unanswered. The dashboard says YOUR TURN, and its
  title and the hub's count what waits.
- The dashboard's Audit keeps every answer with its source and, with operators listed, who gave it.

## Code and tests

| Part | Code |
| --- | --- |
| Review, choosing another option, re-thinks | `webapp/review.py` |
| Inbox | `webapp/inbox.py` |
| Approval requests and the control desk | `product/approvals.py` |
| Terminal and hub | `bounded_agent/terminal.py`, `bounded_agent/hub.py` |
| Dashboard | `webapp/static/`, `webapp/routes.py` |
| Operators, sign-in and roles | `product/operators.py`, `webapp/signin.py`, `bounded_agent/operator_command.py` |
| Tests | `tests/webapp/test_inbox.py`, `test_expired.py`, `test_signin.py`; `tests/program/test_terminal.py`, `test_hub.py`, `test_hub_signin.py`, `test_operator_command.py`; `tests/core/test_operators.py` |

## Related docs

[Policy Gate](policy-gate.md) · [Modes and safety](modes-and-safety.md) ·
[Commands](../reference/commands.md) · [API](../reference/api.md)
