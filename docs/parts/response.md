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
    V -- "refused" --> X["Trusted code picks,<br/>for your approval"] --> P
    P --> G["Policy Gate"]
    G -- "you reject it" --> T["Re-think, at most twice"] --> M
```

## What it does

- It compares the options with the evidence, the baseline, the mission and the pinned map.
- It proposes the **least disruptive** option that stops every suspicious unit, and whose preconditions hold.
- Each option has a kind (D82): **observe** (keep monitoring, gather evidence, watch closer, wait) and **escalate**
  change nothing and run on the pick within the policy's limits; a **control** or a **repair** changes the system.
- After a rejection, it re-thinks without the options you rejected.

## The comparison

Trusted code computes it from one capture, before any model reads it. Each option has the same fields:

| Field | Meaning |
| --- | --- |
| `action`, `target` | What would be done, to exactly what |
| `disruption_rank` | Lower is less disruptive; monitoring is lowest |
| `would_stop_observed_activity`, `leaves_open` | Whether it stops every suspicious unit, and what it leaves |
| `preconditions_hold`, `failed_preconditions`, `executable` | Whether its own checks pass now, and this build can run it |
| `category`, `scope`, `same_as` | Its kind; how much it covers, and the narrower option it widens, listed just before it |
| `affected_functions`, `mission_disruption`, `could_stop` | Its business impact, in words |
| `enables` | The next step of a plan, if it makes one possible |
| `supporting_event_ids` | The events a proposal must cite |

A contract system's comparison comes from its manifest's `comparison` model. With none, the options are
continued monitoring and the targeted controls whose target the flagged events (`target_when`) name. A [pinned
map](mapping.md) can change the business functions and the ranks, and an unreviewed flow adds caution.

### Activity already answered

A client that was limited and found contained no longer counts as activity to stop. The comparison leaves
out a unit's flagged events when they all came before a verified control that stopped it, its follow-up
found it contained, and nothing has flagged it since. The card, the model's input and the record name what
is left out, and the capture's digest binds it. One new flag, and the unit counts again.

### What came before, and what it counters

Beside the comparison, trusted code finds the closest past decisions ([decision history](decision-history.md)),
and what each option counters of the techniques seen, with plans it works out and what the system doesn't offer
([attack knowledge](attack-knowledge.md)). The Response agent reads both as data, never as authority.

## How it works, step by step

1. **Compare.** Trusted code builds the comparison, and simulates each option's effect on the mission.
2. **Ask the model**, within the analysis's budget, with the report, the comparison, the policy, the saved
   options and, after a rejection, your reason as quoted data.
3. **Check the pick**: its rationale (what it stops, on its events, and leaves open), every other option once
   with why not, its open questions, its exact target and values, the citations and the plan's next step; trusted
   code writes `reason`, `alternatives` and `uncertainties` from them. An invalid citation gets one correction; any
   other reply that can't be used is answered by trusted code instead ([below](#when-the-reply-cant-be-used)). Two
   things are mended, never refused, and said: a policy or baseline left uncited is cited for it (Y10), and of more
   than eight open questions the first eight are kept and the rest dropped (FINAL-05), so the model's pick stands;
   its steps and the decision's record (`questions_dropped`) say how many.
4. **Make the proposal**, bound to the run, the capture's digest, the policy's digest and the report. It
   expires after 15 minutes, or when the system changes under it.
5. **Hand it on** to the Policy Gate.

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| The capture, the report, the comparison, the precedents, the policy, the saved options, the rejections | One proposal (`DEC-...`), an action request, and the incident's *Proposed* status |
| Nothing else: no live system, no grant | Saved options and recommendations, as drafts |

## Own options, plans and recommendations

- **An own option** is a plan of up to four steps from the operations the system declares, its own or one
  trusted code worked out. It needs your approval the first time, even when a step could run automatically. It
  is then saved as a draft, and `bounded-agent review` can pin it as a listed option.
- **A plan** of two or more steps runs one step at a time. Each step is a new proposal, from fresh evidence,
  through the Policy Gate again.
- **A recommendation** names an operation no connector offers (and may name its D3FEND technique): never sent.

## When the reply can't be used

Trusted code proposes, from the same comparison: the least disruptive eligible option that stops the
activity, with its usual values. When none stops all of it, the least disruptive one that stops part of it,
saying what it leaves open. A protected target is never picked. The proposal says that trusted code chose it
and why, passes the Policy Gate, and always needs your approval. With nothing eligible, nothing is proposed,
and the card says so. A model that can't be reached is another case: the flags wait for
[the next try](investigation.md#when-an-analysis-fails).

## After you reject a proposal

1. The Response agent re-thinks on the same capture if it is current, or after a fresh analysis.
2. It may not repeat a rejected option, nor pick one more disruptive than the least disruptive one rejected,
   whatever it says (D65). A pick as disruptive must say why.
3. Your reason (at most 300 characters) reaches it only as data in its input, a preference and never an order.
4. The new proposal passes the Policy Gate like any other; within the automatic limits it runs on its own.
5. At most two re-thinks an incident. After the third rejection, Bounded Response stops proposing, and watches.

Without a model, or with the budget spent, trusted code answers instead, in a fixed order: the next less
disruptive eligible option, then the same one once more, then it stops proposing.

You can also choose another option of the comparison, with its usual values and, for a targeted one, any
target the evidence names. The Policy Gate judges it like any request, and it waits for your approval.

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

- The Proposal card (the option and its kind, its impact, the comparison, why); `bounded-agent requests`, `follow`.

## Code and tests

| Part | Code |
| --- | --- |
| The Response agent and its checks; its skills | `product/response.py`; `product/skills.py` |
| The comparison | `product/comparison.py`; `integrations/warehouse/response.py`, `impact.py` |
| Re-thinks and choosing another option | `webapp/review.py` |
| Precedents | `product/decision_history.py`, `product/precedents.py`, `webapp/history.py` |
| Tests | `tests/core/test_comparison_engine.py`, `test_options.py`, `test_structured.py`; `tests/webapp/test_rethink.py`, `test_fixed_order.py`, `test_precedents.py`; `tests/warehouse/test_warehouse_response*.py` |

## Related docs

[Investigation](investigation.md) · [Policy Gate](policy-gate.md) ·
[Action catalog](../reference/action-catalog.md) · [Mapping](mapping.md)
