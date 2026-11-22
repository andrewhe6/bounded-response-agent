# Response

The Response agent proposes what to do. Trusted code first compares every option: what it would stop, and
what it would cost. The model then picks and explains one, and trusted code checks the pick. A proposal
changes nothing by itself; the [Policy Gate](policy-gate.md) judges it next.

> **In the example.** The comparison has three options: keep monitoring, limit one client, disable one
> account. Limiting `198.51.100.7` stops the activity and costs no one else anything, so the Response agent
> proposes it: 3 attempts a minute for 5 minutes.

```mermaid
flowchart LR
    R["Report and capture"] --> C["Comparison<br/>(trusted code)"]
    C --> M["Model picks one option<br/>and explains it"]
    M --> V{"Trusted code<br/>checks the pick"}
    V -- "valid" --> P["Proposal"]
    V -- "a citation: one correction" --> M
    V -- "refused" --> X["Nothing proposed"]
    P --> G["Policy Gate"]
    G -- "you reject it" --> T["Re-think, at most twice"] --> M
```

## What it does

- It compares the options with the evidence, the baseline, the mission and the pinned map.
- It proposes the **least disruptive** option that stops every suspicious unit, and whose preconditions
  hold.
- After a rejection, it re-thinks without the options you rejected.

## The comparison

Trusted code computes it from one capture, before any model reads it. Each option has the same fields:

| Field | Meaning |
| --- | --- |
| `action`, `target` | What would be done, to exactly what |
| `disruption_rank` | Lower is less disruptive; monitoring is lowest |
| `would_stop_observed_activity`, `leaves_open` | Whether it stops every suspicious unit, and what it leaves |
| `preconditions_hold`, `failed_preconditions` | Whether its own checks pass now |
| `executable` | Whether this build can run it |
| `affected_functions`, `mission_disruption`, `could_stop` | Its business impact, in words |
| `enables` | The next step of a plan, if it makes one possible |
| `supporting_event_ids` | The events a proposal must cite |

A contract system's comparison comes from its manifest's `comparison` model. With none, the options are
continued monitoring and the targeted controls whose target the evidence names. A [pinned map](mapping.md) can
change the business functions and the ranks, and an unreviewed flow adds caution.

## How it works, step by step

1. **Compare.** Trusted code builds the comparison, and simulates each option's effect on the mission.
2. **Ask the model**, within the analysis's budget, with the report, the comparison, the policy, the saved
   options and, after a rejection, your reason as quoted data.
3. **Check the pick.** The action and its exact target, its values within their bounds, the citations, the
   comparison of every other option, and the plan's next step. An invalid citation gets one correction. A pick
   that the checks refuse isn't tried again, and nothing is proposed. A reply in the wrong shape is analyzed
   once more after 30 seconds.
4. **Make the proposal**, bound to the run, the capture's digest, the policy's digest and the report. It
   expires after 15 minutes, or when the system changes under it.
5. **Hand it on** to the Policy Gate.

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| The capture, the report, the comparison, the policy, the saved options, the rejections | One proposal (`DEC-...`), an action request, and the incident's *Proposed* status |
| Nothing else: no live system, no grant | Saved options and recommendations, as drafts |

## Own options, plans and recommendations

- **An own option** is a plan of up to four steps from the operations the system declares. It needs your
  approval the first time, even when a step could run automatically. It is then saved as a draft, and
  `bounded-agent review` can pin it as a listed option.
- **A plan** of two or more steps runs one step at a time. Each step is a new proposal, from fresh evidence,
  through the Policy Gate again.
- **A recommendation** names an operation no connector offers. It is shown and saved, and never sent.

## After you reject a proposal

1. The Response agent re-thinks on the same capture if it is current, or after a fresh analysis.
2. It may not repeat a rejected option. A pick that is no less disruptive must say why.
3. Your reason (at most 300 characters) reaches it only as data in its input, never in its instructions.
4. The new proposal passes the Policy Gate like any other; within the automatic limits it runs on its own.
5. At most two re-thinks an incident. After the third rejection, Bounded Response stops proposing and keeps
   watching.

Without a model, or with the budget spent, trusted code answers instead, in a fixed order: the next less
disruptive eligible option, then the same one once more, then it stops proposing.

## Settings and limits

| What | Value |
| --- | --- |
| Model calls and tokens | Shared with the Investigation agent: 8 calls, 150,000 tokens |
| Proposal lifetime | 15 minutes |
| Cited events | 1 to 12 |
| Steps in an own option; recommendations | 4; 4 |
| Re-thinks | 2 an incident |
| Options in a plan | `limits.plans` in the policy |

## What it never does

- It never sets a tier, approves, or holds a grant. A tier comes from the policy.
- It never picks a target the evidence doesn't show for that action.
- It never turns a name, a path or an unfamiliar process into proof of intent.

## Where to see it

- The dashboard's Proposal card: the option, its business impact, the comparison, and why.
- `bounded-agent requests` and `follow`.

## Code and tests

| Part | Code |
| --- | --- |
| The Response agent and its checks | `product/response.py` |
| The comparison | `product/comparison.py`; `integrations/warehouse/response.py`, `impact.py` |
| Re-thinks and choosing another option | `webapp/review.py` |
| Tests | `tests/core/test_comparison_engine.py`, `test_options.py`; `tests/webapp/test_rethink.py`; `tests/warehouse/test_warehouse_response*.py` |

## Related docs

[Investigation](investigation.md) · [Policy Gate](policy-gate.md) ·
[Action catalog](../reference/action-catalog.md) · [Mapping](mapping.md)
