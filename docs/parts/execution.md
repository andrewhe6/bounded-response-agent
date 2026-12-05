# Execution

The Execution agent applies one control and proves what happened. It is trusted code: no model. It holds a
one-use grant, records the operation before it sends anything, verifies the effect from fresh reads, and
rolls the control back once if verification fails. It never sends a control again when it lost the answer.

> **In the example.** The Execution agent sends `rate_limit_logins` for `198.51.100.7`, with the operation
> ID the journal recorded. It reads the app's own control event and `/controls`, checks that people can
> still sign in, and reports *verified*. The app lifts the limit itself after five minutes.

```mermaid
flowchart TD
    G["Grant: human or policy"] --> P["Fresh read, without a gap,<br/>still equals the capture?"]
    P -- "no" --> X["Denied: nothing sent"]
    P -- "yes" --> J["Journal: dispatched,<br/>under the writer lease"]
    J --> W["One write"]
    W --> V{"Verify: its event, the<br/>control state, a probe,<br/>the mission"}
    V -- "holds" --> OK["Verified"]
    V -- "fails" --> R["One rollback, verified"]
    W -- "answer lost" --> L["Look the operation up,<br/>never resend"]
```

## What it does

- It applies an approved or automatic control, an approved undo, or an approved repair.
- It answers two questions apart: did the control take effect, and does the mission still hold?
- It leaves a record of every attempt, whatever happened.

## How it works, step by step

1. **Check again.** A fresh read of the run, without a gap, must still equal the capture the proposal was
   made on, as far as the system still holds it. The control isn't in effect yet, and the mission is healthy.
2. **Use the grant.** The audit entry is written, then the grant authority consumes the grant: it checks the
   bindings (proposal, target, run, evidence digest, policy digest) and the mode one last time.
3. **Record, then send.** The operation is written as `started`, then marked `dispatched` in the same
   transaction that renews the writer lease. Only then is the one write sent.
4. **Verify.** For a contract system: its own `control_changed` event (and no one else's), the state in
   `/controls`, the manifest's probe, and the mission in `/health`. For the warehouse lab:
   [warehouse.md](../systems/warehouse.md#verification).
5. **Roll back once**, if verification fails and the control is still the Execution agent's own. The
   reversal is verified too.
6. **Settle** the operation as finished, with the outcome, and tell the incident and the watch.

## Outcomes

| Outcome | Meaning |
| --- | --- |
| `verified` | A control took effect, and the mission holds |
| `rolled_back` | Verification failed, and the rollback put the control back |
| `restored` | An undo or a repair worked, and the mission holds |
| `path_restored_mission_not_restored` | An undo worked; something else is still wrong, and needs you |
| `service_restored_mission_not_restored` | A repair worked; something else is still wrong, and needs you |
| `denied` | A check failed before anything was sent |
| `failed` | It couldn't be verified; inspect the system |

## Undo and repair

- **An undo** lifts one control in effect: one that the Execution agent applied and verified, or one
  applied outside Bounded Response (for a targeted control, target by target). Every one is listed, and you
  can ask for any (`bounded-agent undo`, or the dashboard).
- **By itself**, Bounded Response proposes the undo of each lasting control once, newest first, one at a time,
  after a quiet period of 30 seconds, or at once while the mission is down. If you keep one, the next older
  one follows after the next quiet period. One still waiting stays offered while a new control on another target
  runs; one on the same target, or one the new control then needs or hides, no longer describes the system: it is
  withdrawn unanswered, and the log, the incident and the request's record say which control ran. You can ask for
  it again. Activity flagged while an undo waits on an incident of its own opens another incident beside it (FIX-16).
- **What comes first.** An undo is refused while a later control in effect needs the control (an isolation
  needs the move to the backup), or stops everything it stops (so the undo could not be verified), or while
  the mission needs it. That is checked when it is proposed and again before the write.
- **A temporary control** ends by itself, so its undo is never proposed. You can ask to lift it early; an undo
  that comes after it ended says so, and sends nothing.
- **When another control closes the same path.** An undo is checked by its probe expecting the path open (the
  manifest's, or the warehouse connector's own). While another control in effect still closes that path (the
  archive blocked, while the helper's account is enabled again), the probe can't show it, so the undo's own
  event and the system's control state are its check, the mission is read on `/health`, and the result names
  the control that still closes it. A rollback after a failed verification is checked the same way.
- **On a long run**, the control's own event may have left the system's log. The undo then needs the
  system's control state to name that event as the control's last change. A later change refuses it.
- **A repair** restarts a failed service. It is proposed at once when the service fails.
- Both need your exact approval and their own grant, and both are verified like a control.

## After a crash

The operations journal makes a crash safe.

1. At the next start, an operation that wasn't settled is looked up through the connector, read-only:
   `/operations/{id}` for a contract system, the lab's control event for the warehouse.
2. The answer is `applied`, `reversed`, `not_applied` or `unknown`. The operation is settled as reconciled,
   or abandoned if nothing was ever sent. It is never sent again.
3. An applied but unverified control counts as one outside Bounded Response, which you may lift.
4. Until nothing is unsettled, nothing new is sent.

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| The grant it holds, the capture, the system's own events and state | One control (or none), and its verification |
| The manifest's or registry's actions, targets and probes | A row in the operations journal, an audit entry, the incident's statuses |

## Settings and limits

| What | Value |
| --- | --- |
| Writes at once | One, under the writer lease |
| Grant | One use, 5 minutes by the wall clock and by the monotonic clock since it was issued, so a clock set back or forward never lengthens it (RUN-5); held by the server only |
| Writer lease | 30 seconds, renewed every 5 |
| Operations kept | The newest 500 |
| Rollbacks | At most one per control |

## What it never does

- It never retries a write, and never guesses that a lost one worked.
- It never runs an arbitrary command, route, URL or container operation: a control is one of the actions
  the manifest or registry names, with its exact target.
- It never receives a credential from a model, and never shows one.

## Where to see it

- The dashboard's **Result** in the incident's drawer, **In effect** and **Needs your decision** for an undo, and the Connection view's operations.
- `bounded-agent approve <id>` waits for the real outcome and prints it.

## Code and tests

| Part | Code |
| --- | --- |
| Contract executor | `integrations/contract/executor.py` |
| Warehouse executor and transport | `integrations/warehouse/executor.py`, `control.py`, `operations.py` |
| Running it, undo and repair | `webapp/execution.py`, `webapp/restore.py` |
| Journal, lease, system lock | `product/operations.py` |
| Grants | `product/grants.py` |
| Tests | `tests/contract/test_contract_executor.py`, `tests/warehouse/test_warehouse_executor.py`, `tests/core/test_operations.py`, `tests/webapp/test_restart.py`, `test_undo.py` |

## Related docs

[Policy Gate](policy-gate.md) · [Follow-up](follow-up.md) · [Storage](storage.md) ·
[Action catalog](../reference/action-catalog.md)
