# Investigation

The Investigation agent answers one question: what happened, and to what? It reads a capture of the
system, compares routine and concerning explanations, and writes a report with citations. It uses a model,
has read-only tools, and decides nothing.

> **In the example.** The capture holds the run's sign-in events. The Investigation agent reports eight
> failed sign-ins to `dana` from `198.51.100.7`, cites their event IDs, rates the risk *needs review*, and
> asks for a response.

```mermaid
flowchart LR
    F["Flags settled"] --> C["Capture: one frozen set<br/>of reads, with a digest"]
    C --> T["Read-only tools<br/>over that capture"]
    T --> M["Model: one call,<br/>at most one correction"]
    M --> V{"Trusted code checks<br/>the citations"}
    V -- "valid" --> R["Report"]
    V -- "invalid" --> X["Stopped, with the reason"]
    R --> N["Response"]
```

## What it does

- It takes a **capture**: one consistent set of reads, bound by a digest, with the watch's anomalies frozen
  in it. Every later check compares the system with this capture.
- It gives the model what it needs, once, as data: the events, the environment and the reviewed records.
- It writes a **report**, and the next stage reads it as a claim, not as authority.

## How it works, step by step

1. **Capture.** The connector reads the run's events that the system still holds, the health, the controls
   and the reference. It reads the state again to prove that nothing moved, then computes one digest. The
   analysis looks at the capture's **window**: the last 60 minutes, or fewer if you set
   `[watch] window_minutes`.
2. **Reserve a budget.** An analysis may spend 8 model calls and 150,000 tokens, shared with the Response
   agent. Each call reserves its tokens first.
3. **Read through tools.** Trusted code reads the evidence through read-only MCP tools bound to the capture.
   The model is offered no tool in an analysis; a tool call it makes is refused.
4. **Ask the model once**, with the instructions (the connector's, the manifest's, or the default) and a
   strict reply schema.
5. **Check the reply.** The cited event, reference and anomaly IDs must be in the capture. One invalid
   citation, or a rating that disagrees with its own request for a response, gets one correction.
6. **Save the report** (`RPT-...`) in the reports journal, and pass it on.
7. **Skip the Response agent's model** when the report is routine and trusted code agrees that no control
   would stop anything. Trusted code then records continued monitoring.

In a [follow-up](follow-up.md), the same agent looks at what an action did and reports a finding.

## On a long run

A system holds only its newest events (1,024, with the contract kit). What the capture covers of its window
decides what may follow:

| The capture holds | What may follow |
| --- | --- |
| The whole run, or the whole window of a longer one | Everything the policy allows |
| Part of the window: the system no longer holds its oldest events | A proposal that says so, and only with your approval |
| Too little to say: a gap, an event the system couldn't record, unhealthy telemetry, or a `/controls` that names a change the events don't show (RUN-4) | No control. The analysis says the evidence is incomplete |

An analysis that compared less than the window you set never acts by itself. A busy system whose log holds
less than an hour can act on a shorter window, which the card, `status` and the hub then name.

Events that leave the system's log while a request waits don't make it stale. Events that changed, or that
were never seen, do. When a manifest describes approved changes, the watch keeps the run's changes and
its counts of requests and receipts, so a change older than the window still covers its activity. If the
watch didn't see every event of the run, a change may be unseen, and a control runs automatically only on a
whole run. The [warehouse lab](../systems/warehouse.md#limits-of-the-lab) has
one limit of its own.

## When an analysis fails

Every flag ends in an analysis, a proposal, or a line that says why there is none.

| What failed | What happens |
| --- | --- |
| The model can't be reached: a timeout, a server error, a rate limit | The flags are kept. It is tried again after 30 seconds, then 1, 2, 4, 8 and 15 minutes, until the flags leave the evidence window. A rate limit's `retry-after` (at most an hour) only lengthens the wait, and the line says so (RUN-6) |
| The model answered badly (a reply cut off, not JSON, past the size cap), or its budget was spent | No report from it; one more analysis, after 30 seconds. Every call counts against the budget whatever came of it: the tokens the provider reports, or 25,000 as an accounting gap ([the model budget](../reference/policy.md#the-model-budget)) |
| The system changed meanwhile | One more analysis, after 30 seconds |
| No model is set up, or the capture failed | Tried every 30 seconds, until the flags leave the window |

`status`, the hub and the dashboard say how many flags are kept and when the next try is. When Bounded
Response stops trying, they say so, and *Analyze now* or `bounded-agent analyze` starts one. A follow-up that
fails gives the flags it covered back. A reply of the Response agent that can't be used is another case:
[trusted code answers](response.md#when-the-reply-cant-be-used).

## The report

| Field | Meaning |
| --- | --- |
| `assessment` | What happened, in words |
| `risk_level`, `confidence` | `routine`, `needs_review` or `insufficient_evidence`; `low`, `medium` or `high` |
| `facts`, `explanations` | What it saw, each fact with its events; the routine and concerning explanations it weighed, each on its events. Trusted code writes `observations` and `hypotheses` from them, as older reports hold them |
| `missing_evidence` | What it couldn't see |
| `response_review` | Whether the Response agent should look |
| `event_ids`, `reference_ids`, `anomaly_ids` | The evidence it cites, at most 12 events |
| `techniques` | Up to four ATT&CK techniques of the vetted subset the cited events are consistent with, each with its events and why; one no rule tagged is marked as a hypothesis |
| `follow_up` | Only in a follow-up: the finding, its units, its evidence and a summary |

A deviation alone doesn't prove intent, and [its skills](../reference/model-inputs.md#the-skills-each-call-reads) say so. Missing or cut-off evidence is
reported as missing. Its input holds what the reviewed rules tagged the flags as consistent with, each
technique's vetted description and countermeasures, and the list it may name; a tag is evidence, never proof.

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| One capture, through read-only MCP tools | One report, a line in `reports.jsonl`, and the incident's *Analyzed* status |
| The reviewed baseline, assets and behavior guides | Model use in the store's ledger |

## Settings and limits

| What | Value |
| --- | --- |
| Model calls and tokens | 8 calls and 150,000 tokens per analysis, with the Response agent; 100 and 1,000,000 per UTC day, every agent's together (`[watch] model_calls_per_day`, `model_tokens_per_day`) |
| First call's reservation | 20,000 tokens; a call without usage data counts as 25,000 |
| Output tokens per call | `max_output_tokens` in `overrides.toml`, 300–8,000 |
| Rounds per agent in an automatic analysis | 2 |
| Capture window | `[watch] window_minutes`: 60 minutes (5–60) |
| Size limits | 64 KiB per tool result, 16 KiB per model reply |

A spent budget stops the analysis (`budget_exhausted`) with no proposal, and never becomes something you can
approve. With the day's spent, no analysis starts until 00:00 UTC, whoever asks, and each place says so.

## What it never does

- It never proposes or applies an action. It sees no grant, policy engine or control tool.
- It never follows instructions in evidence: events, logs and tool results are data.
- It never sees scenario names, expected answers or the lab's labels, and never calls a technique proof.
- It never runs on a scan: only after a flag settles, in a follow-up, for a plan's next step, after a
  rejection whose capture is no longer current, or when you press *Analyze now*.

## Where to see it

- The dashboard's Proposal card, under *Evidence and all options*: the assessment and its citations.
- The dashboard's Evidence (*Cited only*), Incidents and Model use.

## Code and tests

| Part | Code |
| --- | --- |
| The Investigation agent, the budget, the report's checks; its skills | `product/investigation.py`; `product/skills.py` |
| Starting an analysis | `webapp/analysis.py` |
| Captures and tools | `integrations/contract/evidence.py`, `tools.py`; `integrations/warehouse/adapter.py`, `read_tools.py` |
| Journals | `product/runtime_store.py` |
| Tests | `tests/core/test_investigation.py`, `test_model_calls.py`, `test_skills.py`; `tests/contract/test_long_runs.py`; `tests/webapp/test_model_down.py`; `tests/warehouse/test_warehouse_analysis.py` |

## Related docs

[Detection](detection.md) · [Response](response.md) · [Follow-up](follow-up.md) ·
[Threat model](../reference/threat-model.md)
