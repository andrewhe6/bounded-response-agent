# The Policy Gate

Every action request passes one gate before any connector sees it. The Policy Gate is trusted code, not an
agent. It reads the pinned policy and answers with one of four outcomes: automatic, approval, denied or
recommendation. Nothing here makes a request more permissive than the policy.

> **In the example.** The request is a rate limit on `198.51.100.7`, 3 a minute, for 300 seconds. The policy
> lists `rate_limit_logins` as eligible, `198.51.100.0/24` as its automatic range, and 300 seconds and 1 to
> 10 a minute as its automatic bounds. The gate says *automatic*. The automatic checks then all pass.

```mermaid
flowchart TD
    Q["Action request:<br/>action, target, values"] --> K{"Does a connector<br/>declare it?"}
    K -- "no" --> REC["Recommendation:<br/>saved, never sent"]
    K -- "yes" --> D{"Allowed? Target fits,<br/>not protected, within<br/>hard limits and repeats?"}
    D -- "no" --> DEN["Denied"]
    D -- "yes" --> A{"Within the policy's<br/>automatic limits?"}
    A -- "no" --> APP["Approval: it waits for you"]
    A -- "yes" --> C{"Do the automatic<br/>checks all pass?"}
    C -- "no" --> APP
    C -- "yes" --> AUT["Automatic: a policy grant"]
```

## What it does

- It judges each exact request: the action, the target, the values and the evidence behind it.
- It caps repeats on one target, and how far a plan may go.
- It judges every request the same way: the Response agent's pick, trusted code's, and the option you choose.
- It runs again when you approve a request, so an approval can't outlive its evidence or a limit.
- It says why a request waits, in the same words on the dashboard, in the terminal and on the hub.

## How it works, step by step

1. **Build the request.** The action, its exact target, its values, the evidence it cites, and the plan it
   belongs to. Its action ID becomes the operation ID the system sees.
2. **Check what is declared.** The connector's catalog must list the action, or it is a recommendation.
3. **Check what is allowed.** The policy, the target, the protected targets, the bounds, the hard limits, the
   repeats so far and the plan's combined disruption. Any miss is a denial.
4. **Check what is automatic.** Every automatic limit the policy names must hold. What the policy doesn't
   name needs you.
5. **Record the outcome** on the request, with the reasons, before anything runs.
6. **Run the automatic checks** for an automatic request, and hand a policy grant to the Execution agent.

## The four outcomes

| Outcome | When | What happens |
| --- | --- | --- |
| **Automatic** | Within the policy's automatic limits, for an action that code, the manifest and the policy all list as eligible | The automatic checks run. If they all pass, a policy grant applies it. Otherwise it waits for you |
| **Approval** | Anything else the policy allows | It waits for you. The gate runs again before it does |
| **Denied** | Not allowed, not a target the action takes, a protected target, past a hard limit, acted on too often, or a plan that is too disruptive | Recorded with the reason, never sent |
| **Recommendation** | No connector declares the operation | Saved for you, never sent |

## The automatic checks

An automatic request must pass all sixteen. One failure leaves it waiting for you, with the reason shown.

| Check | It passes when |
| --- | --- |
| `mode` | The mode is **Bounded autonomy**, and the store works |
| `policy_pinned`, `review_due` | The policy is the pinned one, and its review date hasn't passed |
| `action_eligible` | The code's kinds and the policy both list the action |
| `within_limits` | The Policy Gate judged the request automatic |
| `eligible_now` | Its preconditions hold, and it is executable |
| `stops_activity` | It stops every observed suspicious unit |
| `least_disruptive` | No less disruptive eligible option would, by the pinned map's ranking and the manifest's |
| `flows_reviewed` | It cuts no flow that neither the baseline nor a pinned map covers |
| `history_clear` | The decision is on record, and [nothing counts against it](decision-history.md#what-counts-against-an-option) for the same unit |
| `investigation_needs_review` | The report says *needs review* |
| `evidence_current` | The evidence is current and covers the [whole window](investigation.md#on-a-long-run) |
| `mission_healthy` | The mission holds |
| `nothing_executing` | Nothing else runs |
| `budget`, `cooldown` | The policy's budget and cooldown allow it |

## The policy

A policy is reviewed data in the system's reference. Its automatic part:

```json
{"autonomy": {"eligible_actions": ["rate_limit_logins"], "max_in_flight": 1, "max_per_window": 5,
              "window_seconds": 900, "cooldown_seconds": 0, "review_due": "2027-05-20"},
 "limits": {
   "protected": {"client": ["127.0.0.1", "::1"], "account": ["admin"]},
   "actions": {"rate_limit_logins": {
     "automatic": {"targets": ["198.51.100.0/24"], "max_duration_seconds": 300,
                   "parameters": {"per_minute": {"minimum": 1, "maximum": 10}}},
     "hard": {"max_duration_seconds": 3600, "max_per_target": {"count": 3, "window_seconds": 900}}}},
   "plans": {"automatic_steps": 1, "max_disruption": 6}},
 "history": {"caution_seconds": 86400, "counts": ["rejected", "failed", "rolled_back", "unknown", "side_effect",
                                                  "operator_undo"]}}
```

- A target pattern is exact, an address range (`198.51.100.0/24`) or a prefix ending in `*`. A protected one also
  takes the other spellings a system may read the same: an IPv4 address in its IPv4-mapped IPv6 form
  (`::ffff:127.0.0.1`), an account in any case (`Admin`). An automatic target matches exactly, so another spelling
  waits for you.
- The code allows two kinds to run automatically: `restrict_flow` (one exact flow) and `rate_limit` (one
  target, lifted by the system itself).
- `hard` limits stop everyone, you included.
- A request that trusted code or you chose always waits for your approval, whatever its limits, except trusted
  code's pick for a flag of a rule the policy names in `autonomy.contain_first_rules` (D73, contain first: at most
  eight rule IDs; none in any shipped policy), which the gate judges as any request.

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| The request, the connector's catalog, the pinned policy, the requests already applied, the time | An outcome with its reasons, saved on the request's record and shown on the card |

## Settings and limits

| What | Where |
| --- | --- |
| Eligible actions, automatic limits, hard limits, protected targets, plans | The policy, pinned in a lock |
| The mode | The dashboard's header ([modes and safety](modes-and-safety.md)) |
| Grants | One use, 5 minutes |

## What it never does

- It never reads a model's confidence or wording. A tier comes only from the policy.
- It never lets a budget, a missing policy or an unreadable file become a yes.
- An undo and a repair are never automatic.

## Where to see it

- The Proposal card: *Within the policy's automatic limits*, *Needs your approval under the policy* or
  *Denied*, with the reasons, and *Why it did not run automatically*.
- The inbox's *Denied and recommended* list.

## Code and tests

| Part | Code |
| --- | --- |
| The gate | `product/gate.py` |
| The automatic checks | `product/autonomy.py`, `webapp/autonomy_wiring.py` |
| Grants | `product/grants.py`; each connector's grant checks |
| Reading the policy | `product/reference_store.py` |
| Tests | `tests/core/test_gate.py`, `test_autonomy.py`, `test_autonomy_kinds.py`; `tests/webapp/test_fixed_order.py` |

## Related docs

[Action catalog](../reference/action-catalog.md) · [Modes and safety](modes-and-safety.md) ·
[Decision 0002](../decisions/0002-autonomy-policy.md) · [Execution](execution.md)
