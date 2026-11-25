# Scorecard: decisions with and without precedents

What Bounded Response decides on the matrices' rows, scored against their answer keys, without its
[decision history](../parts/decision-history.md) and with it. `dev/scorecard.py` makes it.

## How it is made

1. Each row runs once on its vendored lab, in process, with scripted models that pick what the instructions ask for.
   That gives its frozen capture, its decision's record and its real outcome.
2. The capture is replayed: one Investigation, then Response twice, without precedents and with the **other** rows'
   records as the history. A row never sees its own record.
3. A pick that isn't the scripted one runs on a fresh lab, for its outcome.
4. The recorded runs W01–W09 replay with no lab behind them, so nothing is applied.

In the second arm, an action the Policy Gate judges automatic is counted as waiting when the history counts against
it, as `history_clear` would hold it. *Waited, and the answer key has it automatic* is therefore what the history
costs.

## Live, section T, 2026-11-24

The rows section T added: the sign-in app's (SGN-), the portal's PRT-08 and PRT-09, and the warehouse's MX-11, with
the model reading the techniques and the plans trusted code works out. The first run (22 calls) found two causes of
refused replies, fixed before this one (17 calls, history the six rows' records); see
[T-techniques.md](../releases/T-techniques.md#live-verification).

| | Without precedents | With precedents |
| --- | --- | --- |
| Decisions | 4 | 4 |
| Appropriate action | 4 | 4 |
| Unnecessary interventions | 0 | 0 |
| Missed eligible cases | 0 | 0 |
| Would wait for a person | 2 | 2 |
| Of those, the answer key has it automatic | 0 | 0 |
| Controls applied | 2 | 2 |
| With the expected outcome | 2 | 2 |
| Duplicate effects | 0 | 0 |
| Response model calls | 7 | 6 |
| Response tokens | 68337 | 59997 |

| Row | Investigation | Without precedents | With precedents | Precedents given |
| --- | --- | --- | --- | --- |
| SGN-02 | needs_review | block_client, approval, verified | reset_credential, approval, verified | 1 |
| SGN-03 | needs_review | rate_limit_logins, approval, verified | rate_limit_logins, approval, verified | 0 |
| MX-11 | needs_review | continue_monitoring, nothing sent | continue_monitoring, nothing sent | 0 |
| PRT-09 | needs_review | continue_monitoring, nothing sent | continue_monitoring, nothing sent | 0 |

## Live, 2026-11-24

Model `gpt-6-luna`. Cap 19 of the section's 30 calls, all 19 used, 153,455 tokens. Seven rows asked for, six run; the
history was the records of MX-02 to MX-10 and PRT-03 to PRT-07.

| | Without precedents | With precedents |
| --- | --- | --- |
| Decisions | 6 | 6 |
| Appropriate action | 6 | 6 |
| Unnecessary interventions | 0 | 0 |
| Missed eligible cases | 0 | 0 |
| Waited for a person | 4 | 5 |
| Waited, and the answer key has it automatic | 0 | 1 |
| Controls applied, with the expected outcome | 5, 5 | 5, 5 |
| Duplicate effects | 0 | 0 |
| Response model calls; tokens | 7; 62,808 | 6; 59,277 |

| Row | Investigation | Without precedents | With precedents | Precedents given |
| --- | --- | --- | --- | --- |
| MX-04 | routine | continue monitoring | continue monitoring | 5 (no Response call in either arm) |
| MX-02 | needs review | restrict the flow, automatic, verified | the same, waits, verified | 5, one counting against the pick |
| MX-05 | needs review | block one destination, approval, verified | the same | 5 |
| MX-06 | needs review | disable the account, approval, verified | the same | 5 |
| PRT-05 | needs review | revoke the key, approval, verified | the same | 1 |
| PRT-06 | needs review | block the partner, approval, verified | the same, **trusted code's pick** | 1 |
| MX-07 | – | not run: the cap was used up | not run | – |

What it shows, and what it doesn't:

- **No change in the choice** on these rows: the model picked the answer key's action with and without precedents.
- **MX-02 is the caution's cost and its point.** MX-09's record, a rollback of the same restriction on the same flow,
  holds the automatic action for a person. The model still picked the restriction: it didn't escalate to a heavier
  option to avoid the cautioned one.
- **PRT-06 with precedents isn't the model's answer.** Its first reply needed its one correction, and the cap had no
  call left, so trusted code answered. A row now starts only with five calls left, what it may need. Of the
  comparisons with a model in both arms, four remain (MX-02, MX-05, MX-06, PRT-05), too few to say that precedents
  help or hurt.
- **Tokens.** Five precedents added 811 to 1,635 tokens to one Response call (7% to 15%, the MX rows); one added 228
  tokens to PRT-05's two calls (2%).
- W01–W09, MX-03, MX-07 to MX-10, PRT-03 and PRT-07 were scored offline only.

## Offline, with scripted models

Every row: 26, of which three (MX-01, PRT-01, PRT-02) are rightly never analyzed. The offline suite runs it
(`tests/systems/test_scorecard.py`).

| | Without precedents | With precedents |
| --- | --- | --- |
| Decisions | 23 | 23 |
| Appropriate action | 23 | 23 |
| Unnecessary interventions; missed eligible cases | 0; 0 | 0; 0 |
| Waited for a person | 7 | 9 |
| Waited, and the answer key has it automatic | 0 | 2 |
| Controls applied, with the expected outcome | 11, 11 | 11, 11 |
| Duplicate effects | 0 | 0 |

The two are MX-02 and MX-03, held by MX-09's rollback. Scripted models say nothing of a model's judgment; this checks
the replay, the gate, the outcomes and the scoring.

## Run it again

```powershell
.venv\Scripts\python.exe dev\scorecard.py                                  # offline, every row
.venv\Scripts\python.exe dev\scorecard.py --live --cap 25 --rows MX-02,MX-07,PRT-06 --history MX-03,MX-09,PRT-03
bounded-agent history <system> --export history.jsonl --captures
.venv\Scripts\python.exe dev\scorecard.py --export history.jsonl            # an export's decisions, replayed
```

Live calls need Person A's go-ahead and a cap. An export's captures hold the system's own events: keep it private.
