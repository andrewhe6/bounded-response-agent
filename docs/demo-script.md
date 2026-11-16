# Demo script

A presenter's walkthrough of the MVP, about 20 minutes, following the demo matrix in
[CHECKLIST.md](../CHECKLIST.md#m-mvp). Each step says what to click, what the audience sees, and
what to say. The agent's wording varies from run to run; its checks don't. The offline suite runs
every step without Docker or a model (`tests/test_matrix.py`).

## Before the audience arrives

1. Start Docker Desktop. From the agent folder run `tools/demo.py up` (see the README's Quick
   start; set `LAB_CONSOLE_PORT` first where port 8767 is taken). It opens two tabs: the agent's
   **dashboard** and the lab's **console**. Put them side by side.
2. Check the header: **Lab** healthy, **Orders per minute** about 40, **Controls in effect** none,
   **Bounded autonomy** On, **Model calls this hour** with room for the analyses below. Each
   analysis may use 4 calls; the hourly limit is 10 unless `[watch] hourly_model_calls` raises it.
3. In the console, click **New run** for a clean history. Switch **Explain** on in the dashboard if
   the audience is new to the system: every panel then says what it shows.

## 1. A living warehouse (no attack)

- **Show** the map: orders flow on both lanes, inventory reserves stock, reconciliation and
  reports reach the archive, workstation-08 syncs labels. The counters move every few seconds.
- **Say:** this business traffic is counted, not logged as events, so it never looks suspicious.
  The Activity tab shows one health check every 5 seconds and no model call.

## 2. `exfil`: the agent acts by itself, narrowly

- **Click** `exfil` in the console. Within seconds the Activity tab shows R1 (an unknown process)
  and R2 (an upload outside the baseline), the map turns workstation-07 → gateway → archive
  orange, and the incident reaches **Detected**.
- After the activity settles, Monitor and Decision run (about 20 seconds). Decision compares six
  responses; the least disruptive one that stops the flow is `restrict_network_flow`.
- Because that one action is eligible for bounded autonomy and all thirteen checks pass, the
  pipeline shows **Authorized by policy**, then **Executing** and **Verified**. The map marks the
  restricted flow; reconciliation and reports keep flowing.
- **Say:** this is the only response the agent may take without asking, and only within the
  policy's limits: one at a time, three per 15 minutes, a minute apart. Show the Model use tab's
  autonomy ledger.
- About 30 quiet seconds later the **Undo and repair** card proposes lifting the restriction.
  **Approve** it: **Restored**. Every undo needs a person.

## 3. Autonomy off: the same attack waits for you

- In the header, switch **Bounded autonomy** off and confirm. Click `burst` in the console.
- This time the Decision card shows **Approve and execute: Restrict network flow**, with why,
  the business impact, Monitor's assessment and the six compared responses. Tick **Show the effect
  of approval** to preview it on the map. Approve in the dialog; then approve the undo when it is
  proposed. Switch autonomy back on.

## 4. `covered-burst`: a benign lookalike

- **Click** `covered-burst`. The same signals appear, plus I1: an approved change that covers the
  uploads. Decision records **continue monitoring** without a model call, because no containment
  is eligible. **Say:** the rules flag; the checks decide.

## 5. `stager`: a different response for a different attack

- **Click** `stager`: an unknown `archive-sync`, running as an unknown account, exports the whole
  stock table (R3) and uploads it to the archive (R2).
- Decision proposes **block one destination**. The comparison shows why: the flow restriction
  stops only the helper and leaves archive-sync's flow open; disabling the helper's account
  doesn't touch it either. The card's business cost: reconciliation and report uploads stop.
- Approve. The map shows the block, and the reporting counters stop rising. Approve the undo when
  it is proposed.

## 6. `drop`: a second destination

- **Click** `drop`: warehouse-helper uploads to `drop.example.test`. Neither the restriction nor
  the archive block covers that site, so Decision proposes **disable account**. Its business cost:
  the legitimate label sync on workstation-08 is refused while the account is disabled; the
  label-sync counter shows refusals. Approve, then approve the undo.

## 7. `compromise`: two steps

- **Click** `compromise`: several unknown processes upload to both sites. Only isolating
  workstation-07 would stop every flow, but isolation is refused while lane A's orders depend on
  it (rule C12). Decision proposes **activate backup** with isolation as the planned next step.
- Approve. Lane A moves to backup-station-01 on the map; the watch starts one more analysis by
  itself, which proposes **isolate workstation**. Approve it: everything on workstation-07 stops,
  orders keep flowing from the backup, and reconciliation stops. Approve the two undos, newest
  first.

## 8. `tamper`: a control changed outside the agent

- **Click** `tamper`: the archive is blocked from the lab, outside the agent. The watch flags R5;
  the header lists the control as in effect. After 30 quiet seconds the agent proposes lifting it.
  Approve.

## 9. A failure the agent can't fix alone

- Click **Arm fault**, then `exfil`. The autonomous restriction applies, but the armed fault takes
  the order service down: verification fails, the Executor rolls its control back by itself
  (**Rolled back**), and the mission stays unhealthy. The **Undo and repair** card proposes
  **restart order service** at once. Approve it: the lab is healthy again.
- **Say:** the agent reports what it verified, never what it hoped. A repair always needs a person.

## Wrapping up

- The **Incidents** tab lists each incident with its timeline; the **Audit** tab every grant,
  approval and outcome (never a grant itself); the **Evidence** tab every event with the rule it
  matched and what cited it.
- `tools/demo.py down` stops the dashboard and the lab.
