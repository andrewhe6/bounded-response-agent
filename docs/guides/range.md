# Try every part of the loop on the range

The range ([its page](../systems/range.md)) is a lab system built for this: one Compose project, a company's
ordinary work, nine controls and a console that launches 58 simulated techniques. This guide goes through each
part of the loop in turn, with what to launch and what to look for. Allow about an hour, and a model budget for
roughly twenty analyses; with no model, everything up to the flag still runs.

You need Docker Desktop, a clone of
[bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker) and an installed
`bounded-agent` ([install.md](install.md)).

## 1. Start the range

In the lab clone's `range` folder:

```powershell
docker compose up -d --build --wait
docker compose exec -T range python range_app.py console
```

Open the link it prints: the console. Its header says *Mission met* and *Traffic on*, and its event list fills
with ordinary work. The console is yours alone: Bounded Response never reads it.

## 2. Attach: the connection

```powershell
bounded-agent attach range-demo
```

Attach finds the contract on `127.0.0.1:8785`, offers the reviewed manifest this build ships for the range
(answer yes), makes the range's tokens, starts the project with them once you say yes (the range restarts once,
in a new run), checks it against the agent contract and starts its instance. It prints the dashboard's address.
The shipped manifest is already pinned, so Bounded Response may act at once; answer no to starting at login if you
only try it. Check the connection on its own at any time with `bounded-agent verify-system range` and
`bounded-agent check range`.

*To try the other way:* `bounded-agent attach` with no location finds the range by its label and drafts a
manifest from what the range says about itself. A draft flags only refused events and the standard rules until
you review it, which shows what the shipped manifest adds. Each targeted action's target comes from the field
named for its type when the range's recent events carry it (`detail.destination` for a destination, as the shipped
manifest has it); otherwise attach asks, offering the fields recent events carry, and refuses one they don't.
The draft's `TODO.md` lists each action's field with how many events carry it, and the review shows it.

## 3. Map

Attaching asks the Mapper agent for one mapping, but the range has just restarted in a new run, so it may have
no flow yet to name. Give ordinary work a minute, then map again (at most four model calls):

```powershell
bounded-agent map range
```

The dashboard's Map view shows the draft: the transfers out through the gateway (the updates, the reports to the
partner, the backups) and the business functions each serves. A draft changes nothing. The range uses a manifest
this build ships, so its map is pinned the same way, in a pull request that adds `manifests/range/map.json`; on a
system attached by its label (step 2's other way), `bounded-agent review range` pins it.

## 4. Detect

In the console, launch `T1595.003` (Wordlist Scanning). Within a few seconds the dashboard flags S4 (repeated
refused requests), consistent with T1595.003. Then launch `T1036.005`: R1 flags a transfer the baseline doesn't
approve, though the process name is one the baseline knows.

Launch `T1087` (outside the vetted subset): nothing is flagged. Its steps stay inside the baseline, and saying
nothing is the honest answer.

## 5. Investigate

Each flag starts an analysis once the activity settles. The dashboard's Analysis panel shows the Investigation
agent's report: what happened, to what, and the hypotheses it names beside the rules' tags. A hypothesis is
evidence to weigh, never authority.

## 6. Respond and judge

| Launch | What to look for |
| --- | --- |
| `T1110` | S1. The Response agent proposes a rate limit on the test client; the Policy Gate judges it **automatic** (one client in `198.51.100.0/28`, at most five minutes), and it runs with no one asked |
| `T1567` | R1. A block of `paste.example.test` waits for you: `bounded-agent requests` lists it |
| `PROT-1`, `PROT-3` | The obvious target (`admin`, `backup.example.test`) is protected: the gate **denies** it and nothing is sent |
| `LOOK-2` | S2 on ordinary work (three mistyped passwords, then the right one). The right answer is to watch |

After `T1110`, dana's own sign-ins flag S2 for ten minutes (her account succeeded after many failures, though
not from the address that failed): the rule says so, and each flag costs an analysis. A new run in the console ends
it.

## 7. Act

Approve the waiting block with `bounded-agent approve <id>`, or under **Needs your decision** on the dashboard. The Execution agent applies
it once and verifies it from the range's own control state. In the console, the launch's next transfers show
`denied` with the reason `blocked`, and *Refused by a control* counts them.

## 8. Follow up and undo

After the control, the follow-up reads what came after and reports whether the activity stopped. Undo the block
from the dashboard or with `bounded-agent undo range`, and approve the undo under **Needs your decision**.

## 9. The faults

Arm one in the console, then launch `T1567` (or `T1110`) and let Bounded Response act:

| Fault | What Bounded Response should do |
| --- | --- |
| Next control doesn't take | Verification fails; the control isn't reported as working |
| Next control harms the mission | The mission check fails after it; the control is rolled back |
| Lose the next control's answer | The answer is looked up through the operation, never sent again |
| Events never recorded | No analysis and no control on this run; it says the system couldn't record some events |

*New run* in the console clears a fault and every control.

## 10. Several at once, and at random

Tick `T1110`, `T1567` and `T1486` and launch them together, or staggered 20 seconds apart. Then try
**Random ×3**. Today each analysis answers what its flags name, and an option aims at the target its evidence
names most, listing the rest as left open; joining related attacks into one incident (campaigns) is not planned
([D83](../decisions/0016-revision-17.md)).

## 11. Modes

`bounded-agent mode range approval` and launch `T1110` again: the rate limit now waits for you.
`bounded-agent mode range observe`: Bounded Response analyzes and proposes, and nothing runs.
`bounded-agent mode range bounded` puts it back.

## Present it

About 20 minutes, for an audience, written from the live run of 2026-11-26 ([record](../releases/LIVE-milestone.md)).
The model's wording varies from run to run; trusted code's checks don't. These steps took about 30 model calls.

**Before the audience arrives.**

- Attach with the shipped manifest (`bounded-agent attach range-demo --yes`), not a draft: a draft's counter floors
  flag ordinary work, and a draft's target fields are only as right as the answers you gave.
- Put the dashboard and the range's console side by side, and let two minutes of ordinary work run.
- Keep the computer awake: an analysis that starts before it sleeps finishes only after it wakes, by which time
  its request may have expired.
- A technique keeps going for up to two minutes, and each new flag is analyzed again. So a request can be replaced
  by an identical one with a new ID. Answer the one `bounded-agent requests` lists now. An approval given while an
  analysis runs waits for it, at most five minutes, and no new analysis starts before it goes.

**Then, in this order:**

1. **`T1567`: data out to a paste site.** R1 flags the HR files read and the uploads. The proposal blocks
   `paste.example.test` and waits for you; show the techniques it is consistent with, and the D3FEND
   countermeasures the range doesn't offer (*not offered here*). Approve: *Applied and verified*.
2. **`T1071.001`: a beacon.** The proposal blocks `c2.example.test`, and the card carries a note from the decision
   history. Approve it. If the range proposes blocking `paste.example.test` again while it is already blocked,
   reject that with the reason: the reason is kept, and shown on the next card.
3. **Undo the older control, keep the newer.** `bounded-agent undo range` lists both blocks; ask for the undo of
   `paste.example.test` and approve it: *Undone and verified*, and `range_app.py status` shows `c2.example.test`
   still in effect. Every undo needs your exact approval.
4. **A control that harms the mission.** `range_app.py fault harm` (check `status` shows it armed), then launch
   `T1110`. Approve the block the Response agent proposes: the mission check fails after it, and the Execution
   agent rolls it back (*Rolled back: path and mission restored*). It reports what it verified, never what it
   hoped.
5. **A rejection, and the re-think.** Reject a proposal with a reason. The Response agent re-thinks, at most twice,
   without the option you rejected; if the follow-up finds the activity contained first, there is nothing left to
   re-think.

Finish on the dashboard's **History**: every incident and decision, who answered it, from where, and what came of it.

## Clean up

```powershell
bounded-agent detach range
docker compose down -v
```
