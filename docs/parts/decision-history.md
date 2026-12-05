# Decision history

An instance keeps a record of each of its decisions and what came of it, and consults it for the next one.
History is evidence, not authority: on its own it can only make Bounded Response more careful. Each system's
history stays in its own instance's store.

> **In the example.** You lift the rate limit on `198.51.100.7` a minute after it was applied, because it is
> your own test. Ten minutes later the client is flagged again, and the Response agent proposes the same limit.
> Your undo counts for a day, so nothing runs: the request waits for you, and says why.

```mermaid
flowchart LR
    P["Proposal"] --> R[("Record")]
    G["Policy Gate and<br/>automatic checks"] --> R
    A["Your answer"] --> R
    O["Outcome, follow-up,<br/>undo"] --> R
    R --> V["Precedents:<br/>shown, and given as data"]
    R --> C["Caution:<br/>the next one waits for you"]
```

## What it does

- It records every decision, whoever made it, and every step that followed.
- It shows what came of the same option on the same unit before, wherever you answer a request.
- It keeps an option that went wrong from running automatically again on the same unit for a day.

## How it works, step by step

1. **Record.** Before the Policy Gate judges a proposal, trusted code writes its record: the units, flags and
   anomalies of its capture, every option with its checked fields, and who chose it. Continued monitoring is a
   decision too. The newest 50 decisions keep their capture.
2. **Settle.** Each later step is added to the record: the gate's and the automatic checks' answer; yours, with
   where from and why; the outcome; the follow-up's finding; an undo.
3. **Watch for a return.** When the same unit is flagged after the control, within an hour of its verification
   (of its end, for a temporary one), the record says that it came back. Bounded Response's own events (its
   controls', and the Execution agent's probes, such as an undo's check that runs the path once) never count,
   and are never a record's flags.
4. **Look up.** For the next comparison, trusted code scores each record: its units' attributes weigh most (0.6),
   then its flags (0.25), then the options that were eligible (0.15). At most five that reach 0.3 are precedents.
5. **Give and show.** The Response agent reads them through `get_decision_precedents`, a read-only tool that answers
   only for that view, and no model call is added. You see the same in words.
6. **Check.** Before an automatic action, the records are read again, and one that counts against it stops it.

## What counts against an option

The same action on the same unit, within the policy's window:

| What happened | Counts |
| --- | --- |
| You rejected it | Yes |
| It failed its verification, or the Execution agent rolled it back | Yes |
| Its outcome couldn't be confirmed, even after a restart reconciled it | Yes |
| You approved its undo after a follow-up found a side effect | Yes |
| You asked for its undo before Bounded Response proposed one | Yes |
| You approved the undo Bounded Response proposed after the quiet period | No: that is how a lasting control ends |
| You undid it while disabling or detaching | No |
| It was denied, expired, replaced or never sent | No |

A cautioned option waits for you, and you may still approve it. That doesn't end the caution: only time does. The
comparison's ranks don't change, so a cautioned option still counts as the less disruptive one, and a heavier
option never runs automatically in its place. It is listed after the others, and trusted code's own pick takes
it last.

## Policy suggestions

When people approved the same action at least five times, in at least three incidents, and each was verified, with
nothing against it in 30 days, the dashboard's Policy view suggests a policy change: listing it as eligible to run
automatically, with the decisions it rests on. An action whose kind the code doesn't let run automatically (D23) is
shown as needing a decision. Only a person's approval counts, so activity alone can't build a suggestion, and
nothing changes until a person edits the policy, reviews it and pins it.

## Incident reports

`bounded-agent report <system> [<incident>]`, or an incident's drawer (*Report (Markdown)*, *Report (JSON)*), writes
one incident as a report to pass on (USE-3): its flagged events, flags, anomalies and techniques; the business
functions the pinned map ties to the flagged units; what the Investigation agent found; each decision's options,
the chosen one and its Policy Gate outcome; who approved or rejected it, from where and why, or what the automatic
checks said; what the Execution agent did and verified; the follow-up's finding; and what is still in effect, with
the command that undoes it. It is built from the records here and the incident's timeline only, never a capture, a
prompt, a raw model reply, a grant or a token, and a value that looks like a secret or names a scenario is replaced
(threat-model T44).

## Replay and scorecard

A kept capture can be analyzed again (`product/replay.py`): the connector rebuilds its evidence only if its digest,
its manifest and its reviewed reference are the same, and the analysis reads nothing else. `dev/scorecard.py` replays
the recorded runs W01–W09, the warehouse's and the portal's matrices and, with `--export FILE`, the decisions of an
export. Each row is decided without precedents and with the other rows' records, and scored against the answer keys
under `tests/`. The results are in [the scorecard](../evaluation/scorecard.md).

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| Proposals, gate results, answers, outcomes, findings and undos, as trusted code has them | One record per decision, in the store |
| The records, and the current comparison | Precedents for the Response agent and for you; the `history_clear` check; policy suggestions |

## Settings and limits

| What | Value |
| --- | --- |
| The policy's `history.caution_seconds` | 86400 (24 hours) when absent; 24 hours to 30 days |
| The policy's `history.counts` | All six kinds; a policy that leaves one out is refused |
| Records | 1,000 (200 of continued monitoring), at most 180 days; one that still counts is never pruned |
| Captures | The newest 50 decisions', 256 KiB each, compressed |
| Reasons for the Response agent | 3, of 120 characters each |

The caution is counted by the computer's clock (RUN-5). A clock set back only makes it last longer: a record from
"the future" still counts. A clock set forward past the caution's length ends it early, which no record can tell;
keep the computer's clock synchronized.

## What it never does

- It never makes a check pass, an option eligible, or a limit wider. A success changes nothing.
- It never reaches another system's instance.
- It never keeps a value that looks like a secret, a grant, or a model's trace. A value that names a lab scenario
  or an answer never reaches the model or an export.
- It never fails open: when a record can't be written or read, nothing runs automatically.

## Where to see it

- The Proposal card, the inbox, `bounded-agent requests` and the hub: what came of it before.
- The dashboard's **History** tab: every decision and its record. The **System** tab: policy suggestions.
- `bounded-agent history <system>`, and `--export FILE` for JSONL.
- `bounded-agent report <system> [<incident>]` and an incident's drawer: its report (USE-3).

## Code and tests

| Part | Code |
| --- | --- |
| Records, precedents and cautions | `product/decision_history.py` |
| The Response agent's read | `product/precedents.py` |
| Recording and the routes | `webapp/history.py` |
| The store's tables | `product/agent_store.py` |
| The command | `bounded_agent/history.py` |
| Replay and scorecard | `product/replay.py`; `dev/scorecard.py`, `tests/support/scorecard.py` |
| Incident reports | `product/report.py`; `webapp/overview.py`, `bounded_agent/terminal_views.py`; `tests/core/test_report.py`, `tests/program/test_report_command.py` |
| Tests | `tests/core/test_decision_history.py`, `tests/webapp/test_history.py`, `tests/webapp/test_precedents.py`, `tests/program/test_history_command.py`, `tests/systems/test_scorecard.py` |

## Related docs

[Response](response.md) · [Policy Gate](policy-gate.md) · [Storage](storage.md) ·
[Decision 0005](../decisions/0005-revisions-8-to-14.md#section-u-2026-11-24)
