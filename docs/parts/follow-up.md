# Follow-up

Applying a control isn't the end. After each verified control or undo, a follow-up looks at what it did.
The Investigation agent reports a finding, and trusted code checks it against what the Detection agent sees
now. The finding closes the incident, or lets the loop go on.

> **In the example.** Thirty seconds after the rate limit, the follow-up runs. No more sign-ins from
> `198.51.100.7` get past the limit, so the finding is *contained*, and the incident closes. The limit is
> temporary, so nothing needs an undo.

```mermaid
flowchart LR
    V["Verified control<br/>or undo"] --> W["Wait until it settles<br/>(30 seconds)"]
    W --> I["Investigation agent:<br/>what did it do?"]
    I --> C{"Trusted code checks<br/>the finding"}
    C -- "contained" --> K["Close the incident"]
    C -- "continuing" --> R["Response agent:<br/>the next step"]
    C -- "side effect" --> U["Propose the undo"]
    K --> D["Detect"]
    R --> D
    U --> D
```

## What it does

- It asks whether the activity stopped, goes on, or whether the action hurt something else.
- It keeps a model's answer honest: a claim that the evidence doesn't support is refused.
- It closes the loop: the watch goes on from here.

## How it works, step by step

1. **Schedule.** When a control or an undo is verified, its follow-up is due after `follow_up_seconds`.
2. **Start.** The watch starts it on a later scan, with nothing else running. It runs with no dashboard
   open, too.
3. **Investigate.** The Investigation agent gets a fresh capture and the action, its values and its
   verification, and the events Bounded Response made itself: its controls' events and the Execution
   agent's probes. It reports one finding with the units and events that show it.
4. **Check the finding** against the Detection agent's view of the events since the action. Bounded
   Response's own events are never "since the action": a probe that runs a path again to check it (the
   warehouse's undo uploads once to see the flow open) is the action, not the activity.
   - *contained* is refused while the action's target is still flagged;
   - *side effect* is refused without another unit and an event of the capture;
   - *continuing* is refused when nothing is flagged since the action and it cites no event since.

   A refused *contained* or *side effect* becomes *continuing*, with the reason. A refused *continuing*
   becomes *contained*, as the Detection agent's check alone would decide.
5. **Act on it**, as the table below says, and note it on the incident.

| Finding | What happens next |
| --- | --- |
| **contained** | The incident closes. A lasting control is offered for undo after the quiet period. What was flagged there before the control is [answered](response.md#activity-already-answered) |
| **continuing** | The Response agent proposes the next step, through the Policy Gate |
| **side effect** | The undo is proposed at the watch's next scan, without the quiet period, and waits for your approval |
| **unchecked** | Its evidence couldn't be captured, so nothing is said of the action. The incident stays open |

Without a model, or with the budget spent, the Detection agent's check alone decides, and the record says
so. A contained finding is about the action's target alone: what was flagged elsewhere meanwhile gets an
analysis of its own, and so does all of it when the follow-up gave no report.

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| A fresh capture, the action and its verification, the events since it | A finding on the incident, and a log line |
| The Detection agent's flags since the action | A closed incident, a new proposal, or a proposed undo |

## Settings and limits

| What | Value |
| --- | --- |
| `[watch] follow_up_seconds` | 30 (10–600) |
| Follow-ups per action | 1 |
| Follow-ups per incident | 3 |
| Model calls | One analysis's budget: 8 calls, 150,000 tokens |

## What it never does

- It never applies an undo by itself. An undo always waits for your approval.
- It never chains actions without end: three follow-ups an incident, and the Policy Gate's repeat cap on
  each target.
- It never runs while an instance is disabled or in **Observe only**: nothing was applied. Disabling drops a
  due follow-up, with a note.

## Where to see it

- The dashboard's **Stage** says *following up its last action*; the incident's drawer, from the System panel or History, shows the finding.
- `bounded-agent follow <system>`.

## Code and tests

| Part | Code |
| --- | --- |
| Scheduling, checks and what comes next | `webapp/follow_up.py` |
| The follow-up's report | `product/investigation.py` |
| When it starts | `product/watch.py` |
| Tests | `tests/webapp/test_follow_up.py`, `tests/systems/test_loop.py` |

## Related docs

[Investigation](investigation.md) · [Response](response.md) · [Execution](execution.md) ·
[Detection](detection.md)
