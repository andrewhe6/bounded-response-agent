# Section U: decision history, verification record

Each instance keeps a record of its decisions and what came of them, and consults it for the next one. Built on the
branch `history`, from `main` at `7bb63ee` (section Z's merge), on 2026-11-24. Person A made the choices before it was
built (decision D49) and approves it alone.

## What changed

| Task | Change |
| --- | --- |
| U1 | A record of every decision, written before it is judged and settled by each later step; the store's schema 7; `bounded-agent history`, its JSONL export, and the copy `detach` offers |
| U2 | Precedents: shown on the card, in the inbox, in the terminal and on the hub, and read by the Response agent as bounded data; the dashboard's History tab |
| U3 | `history_clear`, the sixteenth automatic check; the policies' `history`, pinned again |
| U4 | Policy suggestions in the System tab |
| U5 | Replay of kept captures, and the scorecard, with and without precedents |
| U6 | Threats T30 and T31, the part docs, decision 0002's eleventh amendment, the demo script, this record |

No action, limit, target, tier, rule or review date changed. An instance of an earlier version refuses a store this
one has opened, as with every schema change.

## Settled while building

| The plan said | Built, and why |
| --- | --- |
| The comparison ranks a cautioned option lower | Its disruption rank stays. Lowering it would have made a heavier option the least disruptive one, so that it could run automatically: history would have made something more permissive. The order shown, and trusted code's own pick, put a cautioned option last |
| A rollback counts | The Execution agent's own rollback, an undo for a side effect, and an undo the operator asked for first. Not the undo Bounded Response proposes after its quiet period, or every success would block the next one; nor one made while disabling or detaching |
| A replay reads exported records | A record names its capture only by a digest, so the newest 50 decisions keep the capture itself, and an export includes it only when asked |
| The comparison carries the caution | It is kept beside the comparison, as the flow review is: the grant checks compute the comparison again and compare it whole |
| Pruned within bounds | A record that still counts is never pruned, and past 5,000 records nothing runs automatically without its own |

## Offline verification

| Check | Result |
| --- | --- |
| Offline suite on `main` (`7bb63ee`), before | 2,074 passed |
| After U1, U2, U3, U4 | 2,147, 2,155, 2,174, 2,175 passed |
| After U5 and U6, and the live run's fixes | 2,192 passed |
| `ruff check .`; the dashboard's Node tests | All checks passed; 23 passed |
| The scorecard, every row, scripted models | [23 of 23 right in both arms](../evaluation/scorecard.md#offline-with-scripted-models) |
| The labs' `verify.py` | Not run: no lab change |

Tests whose expectation changed, each on purpose: the automatic checks' own inputs name the history
(`test_autonomy.py`, `test_connectors.py`, `test_pinned_map.py`), and the overview has `history`
(`test_overview.py`). Every other test passed unchanged.

## Live verification

Cap 30 calls, 28 used: 19 by the scorecard and 9 by an instance. Model `gpt-6-luna`.

The scorecard: [six rows, with and without precedents](../evaluation/scorecard.md#live-2026-11-24).

The sign-in app in Docker (the lab's branch `attach`), attached on 2026-11-22 from its draft, with an instance run from
this branch's clone on a runtime folder of its own:

| Step | Calls | Outcome |
| --- | --- | --- |
| 8 failed sign-ins from 198.51.100.7 | 3 | Flagged, analyzed, limited automatically after all 16 checks, verified; the record has its answer and outcome |
| `bounded-agent undo`, then `approve`, ten seconds later, typed by the coding agent | 0 | Lifted and verified; the record says that it counts: undone before Bounded Response proposed to |
| The limit's and the undo's follow-ups | 2 | Ran; the incident had already closed as restored |
| 8 more failed sign-ins from 198.51.100.7 | 1 | The model couldn't be reached while the computer slept, about 35 minutes; the flags were kept |
| The next try | 3 | The Response agent read the precedent and picked the same limit; **nothing ran**: `history_clear` alone failed, and the request waited, with the reason, in `requests` |
| The request, unanswered | 0 | Expired after 15 minutes, as a decision nobody answered. The first record says that the activity came back |
| The instance stopped and started | 0 | Both records kept |
| `history --export --captures`, then `dev/scorecard.py --export` with scripted models | 0 | Both captures replayed, to the same action; no secret or scenario word in the file |
| The dashboard's History tab, in Edge | 0 | Both decisions, and the newest one's record |

Found live, and fixed: the scorecard's last row was started with too few calls left, so its second arm ended at the cap
and not at the model's answer; an export of a system whose manifest a person pinned on this computer wasn't replayed;
and the automatic check gave its time to the microsecond.

Not checked live: a rejection's reason reaching the model, a rollback's caution on an instance, a suggestion, the hub's
and the inbox's lines, and `detach`'s copy. Each is tested offline.
