# Demo script

A presenter's walkthrough, about 25 minutes, following the demo matrix in
[CHECKLIST.md](../CHECKLIST.md#m-mvp) and the product's rows in [section N](../CHECKLIST.md#n-product). Each step says what to click, what the audience sees, and
what to say. The agent's wording varies from run to run; its checks don't. The offline suite runs
every step without Docker or a model (`tests/warehouse/test_matrix.py`).

## Before the audience arrives

1. Start Docker Desktop. From the agent folder run `dev/demo.py up` (see [demo.md](demo.md); free ports
   are selected automatically for both interfaces). It opens two tabs: the **agent dashboard**
   and the **lab console**. Put them side by side.
2. Check the dashboard's header: **Lab** healthy, **Orders per minute** about 40, **Active
   controls** none, **Mode** Bounded autonomy, **Writes** allowed, and **The agent now** says
   WATCHING. There is no hourly limit on model calls; each analysis has its own cap.
3. Let the lab's ordinary traffic run for two minutes before the `siphon` step: the **System** tab's
   detection reads **ready** once the agent has learned each counter's normal rate.
4. In the lab console, open **More** and click **New run** for a clean history. Switch **Explain**
   on in the dashboard if the audience is new to the system: every panel then says what it shows.

The dashboard reads top to bottom: **The agent now** (what it is doing, and a **Review** shortcut
when it needs you), **Current incident** (what happens next; expand **Incident steps and times**
for the timeline), then **Proposed response**, **Result**, and **Undo and repair**. The
**Warehouse map** follows, with a sentence saying what is flagged and what is in effect; the
connector draws it. Six detail tabs remain below it, the last, **System**, showing the connector,
detection and every control the agent sent. **Scope and limits** in the header shows autonomy's budget
and cooldown; expand it only when explaining those limits.

## 1. A living warehouse (no attack)

- **Show** the map: orders flow on both lanes, inventory reserves stock, reconciliation and
  reports reach the archive, workstation-08 syncs labels. The counters move every few seconds.
- **Say:** this business traffic is counted, not logged as events, so it never looks suspicious.
  The status line says WATCHING; the Activity tab shows one health check every 5 seconds (tick
  HEALTH) and no model call.

## 2. `exfil`: the agent acts by itself, narrowly

- **Click** `exfil` in the console. Within seconds the Activity tab shows two **flagged** lines
  (a new process, R1, and an upload the baseline doesn't approve, R2), the map turns
  workstation-07 → gateway → archive orange, and the incident reaches **Flagged**. The map stays
  orange while the agent analyzes.
- After the activity settles, Investigation and Response run (about 20 seconds). Response compares six
  responses; the least disruptive one that stops the flow is `restrict_network_flow`.
- Because that one action is eligible for bounded autonomy and all thirteen checks pass, the
  pipeline shows **Approved by policy**, then **Applying** and **Verified**. The map marks the
  restricted flow; reconciliation and reports keep flowing.
- **Say:** this is the only response the agent may take without asking, and only within the
  policy's limits: one at a time, three per 15 minutes, a minute apart. Show the Model use tab's
  autonomy ledger.
- About 30 quiet seconds later the **Undo and repair** card proposes lifting the restriction.
  The status line says YOUR TURN. **Approve** it: **Undone**. Every undo needs a person.

## 3. Approval only: the same attack waits for you

- In the header's **Mode**, click **Approval only** and confirm. Click `burst` in the console.
- This time the status line says YOUR TURN and the **Proposed response** card shows **Approve
  and execute: Restrict the helper's archive flow**, with why and the business impact; Investigation's
  assessment and alternatives are under **Evidence and all six options**. Tick **Preview: if you approve** to
  see it on the map. Approve in the dialog; then approve the undo when it is proposed. Switch
  back to **Bounded autonomy**.

## 4. `covered-burst`: a benign lookalike

- **Click** `covered-burst`. The same signals appear, plus I1: an approved change that covers the
  uploads. Response records **continue monitoring** without a model call, because no containment
  is eligible. **Say:** the rules flag; the checks decide.

## 5. `stager`: a different response for a different attack

- **Click** `stager`: an unknown `archive-sync`, running as an unknown account, exports the whole
  stock table (R3) and uploads it to the archive (R2).
- Response proposes **block one destination**. The comparison shows why: the flow restriction
  stops only the helper and leaves archive-sync's flow open; disabling the helper's account
  doesn't touch it either. The card's business cost: reconciliation and report uploads stop.
- Approve. The map shows the block, and the reporting counters stop rising. Approve the undo when
  it is proposed.

## 6. `drop`: a second destination

- **Click** `drop`: warehouse-helper uploads to `drop.example.test`. Neither the restriction nor
  the archive block covers that site, so Response proposes **disable account**. Its business cost:
  the legitimate label sync on workstation-08 is refused while the account is disabled; the
  label-sync counter shows refusals. Approve, then approve the undo.

## 7. `compromise`: two steps

- **Click** `compromise`: several unknown processes upload to both sites. Only isolating
  workstation-07 would stop every flow, but isolation is refused while lane A's orders depend on
  it (rule C12). Response proposes **activate backup** with isolation as the planned next step.
- Approve. Lane A moves to backup-station-01 on the map; the watch starts one more analysis by
  itself, which proposes **isolate workstation**. Approve it: everything on workstation-07 stops,
  orders keep flowing from the backup, and reconciliation stops. Approve the two undos, newest
  first.

## 8. `tamper`: a control changed outside the agent

- **Click** `tamper`: the archive is blocked from the lab, outside the agent. The watch flags R5;
  the header lists it under **Active controls**. After 30 quiet seconds the agent proposes lifting it.
  Approve.

## 9. A failure the agent can't fix alone

- In the console's **More** section click **Arm fault**, then `exfil`. The autonomous restriction applies, but the armed fault takes
  the order service down: verification fails, the Executor rolls its control back by itself
  (**Rolled back**), and the mission stays unhealthy. The **Undo and repair** card proposes
  **restart order service** at once. Approve it: the lab is healthy again.
- **Say:** the agent reports what it verified, never what it hoped. A repair always needs a person.

## 10. `siphon`: unusual volume on an approved flow

- **Click** `siphon`. The approved `inventory-reconciler` sends six oversized batches to the
  archive on its approved flow: no rule matches, so the Evidence tab shows no flagged event. The
  counters do: the Activity tab shows **flagged** with A4 (over the reviewed limit L1) or A2 (far
  above the learned rate), and the System and Evidence tabs list the anomaly.
- Investigation and Response cite the anomaly's `ANOM-` ID. The restriction would leave this flow open,
  so Response proposes blocking the archive, which needs your approval: reconciliation and reports
  pay for it, as the comparison says. Approve it, then the undo.
- **Say:** an anomaly is a measurement worth an analysis, never proof of intent; the reviewed limit
  catches this even before the agent has learned anything.

## 11. Observe only, and a restart

- In **Mode**, click **Observe only**. Click `exfil`: the agent flags, analyzes and proposes the
  restriction, but nothing runs and no approval is asked for; **Writes** says observe only. Switch
  back to **Bounded autonomy**.
- Stop the agent while it applies a control (Ctrl+C in the agent window during **Applying**), then
  `dev/demo.py up` again. The System tab's operations list shows the control **reconciled after a
  restart**: the agent read the lab to see whether it took effect, and sent nothing again.

## 12. A second system: the document portal

Before the audience arrives, start the portal from the lab repository's `portal/` folder
(`docker compose up -d --build --wait`) and a second agent for it on port 8001 with its own
configuration and runtime folders ([demo.md's portal section](demo.md#the-document-portal-from-a-clone)).
Keep the warehouse's agent running: each system has its own agent.

- Open the portal's console (`docker compose exec portal-api python demo.py console`) and its agent's
  dashboard on port 8001. The map is the portal's, drawn from its manifest; the agent knows it only
  through the agent contract and a reviewed, pinned manifest, with no Python of its own.
- Click `rogue-upload`: an unapproved `share-helper` uploads `hr` documents to the partner. The agent
  restricts that one flow by itself, as it did the warehouse helper's: the same kind, named by both
  the portal's manifest and its policy.
- Click `key-scrape`, then `mass-overwrite`: a key reading folders it never reads waits for your
  approval to be revoked; mass overwrites wait for the read-only switch, which stops staff uploads
  too, as the comparison says.
- **Say:** the agent's core is the same for both systems; what differs is reviewed data.

## Wrapping up

- The **Incidents** tab lists each incident with its timeline; the **Audit** tab every grant,
  approval, mode change, revocation and outcome (never a grant itself); the **Evidence** tab every
  anomaly and event with the rule it matched and what cited it; the **System** tab every control the
  agent sent, as its journal recorded it.
- `dev/demo.py down` stops the dashboard and the lab.
