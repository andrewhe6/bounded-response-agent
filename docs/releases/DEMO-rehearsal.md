# The 10-minute demo's rehearsals, record

Four live rehearsals of a 10-minute demonstration on the warehouse lab, run on the `demo` branch on 2026-11-29
from the clone (`dev/demo.py up --fresh`, the lab clone at `main`, warehouse 3.3.1), with the model the private
settings name. Person A set a cap of 60 model calls and let the coding agent answer the requests the rehearsals
raised; every answer went from the terminal's source through the same Policy Gate and grants. Attacks were sent
with the lab's CLI, which runs what the console's buttons run. Each rehearsal ran in a runtime folder of its own,
and the lab was taken down after.

The script: `exfil` (the automatic flow restriction, then its undo, approved), `stager` (the destination block,
approved; its undo rejected), `drop` (the helper's account disabled, approved; then the undo its follow-up proposed
for the side effect, approved). The presenter's version, with the screens, is a page outside the repository.

## Model use

| Rehearsal | Calls | What |
| --- | --- | --- |
| 1 | 9 | The script's three attacks, with `drop` started while the block's undo waited |
| 2 | 6 | `exfil` and its undo, stopped at the automatic restriction applied again |
| 3 | 10 | The script with the follow-up fixed, then the account's undo |
| 4 | 10 | The script with every fix in. `exfil`'s reply was refused, so its restriction waited for approval |
| 5 | 2 | `exfil` alone, for the automatic restriction's screen |
| **In all** | **37 of 60** | |

## What the final rehearsals measured

Times count from each click; ranges cover rehearsals 3 and 4.

| Step | Measured |
| --- | --- |
| `up --fresh` to the dashboard; detection ready | 13–15 s; 120 s |
| `exfil` to verified, automatically | 38–42 s (rehearsals 3 and 5) |
| Verified to the undo offered; approved to restored; restored to the undo's follow-up | 61–66 s; 2 s; 55–57 s |
| `stager` to the proposal waiting; approved to verified | 46–56 s; 2–3 s |
| Verified to the block's undo offered | 66–75 s |
| `drop` to the proposal waiting; approved to verified | 58–64 s; 2 s |
| Verified to the side effect's undo offered; approved to its end | 74–83 s; 2 s |

## Found and fixed

| Found | Fix |
| --- | --- |
| A rehearsal's decisions carried into the next run (the decision history's day of caution), and the clone's old runtime folder failed its records' seal check, which keeps every action waiting | `dev/demo.py up --fresh`: a runtime folder of its own for each run (`5b8e954`) |
| An undo offered, then new activity applied: the undo was cleared without a word, and the incident still said "Next: your answer to the undo" | Withdrawn unanswered and recorded; the next step is the stage reached last (`a7bface`) |
| After an approved undo, the undo's probe (the helper's upload, run once to check the path open) was read by its follow-up as the activity continuing, and the same restriction was applied again automatically a minute later, in no incident | Follow-ups leave Bounded Response's own events out, name them to the model, and refuse a `continuing` that cites nothing since the action (`5ae837d`). Live in rehearsals 3 and 4: the model still said `continuing`, and trusted code refused it |
| The decision history said that activity "came back" after the undo, and its records counted Bounded Response's own control events as R5 | Its own events never count (`f897d6e`) |
| The Model use tab said "There is no hourly cap" | It shows `[watch] model_calls_per_hour` (`2054138`) |
| The account's undo, with the archive still blocked, read "Rollback outcome unverified" though the lab had enabled the account | FIX-12 for the warehouse connector: verified by its own effect, naming the block that still closes the path (`1ae78d1`). Live in rehearsal 4 |

## Found, and left

- The proposal cards' "consistent with" techniques and the analyses' own inputs still count Bounded Response's own
  control events as R5 (T1685) and its probes as activity: the core works them out from the capture, which can't tell
  them apart yet.
- Activity flagged while an undo waits joins that undo's incident and its title; the undo is withdrawn when a new
  control runs (rehearsal 1). The script answers each undo first.
- The Response agent's reply was refused once in five `exfil` runs (its open questions failed their check), so
  trusted code's pick waited for approval (D46).
- A side effect's undo was proposed by the quiet period two seconds after the follow-up's own try, which logged that
  it "couldn't be proposed: Another undo or repair is pending or running".
- The map's label on a restricted flow overlaps its nodes.
