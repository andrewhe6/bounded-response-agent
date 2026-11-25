# Demo script

A presenter's walkthrough of the warehouse lab, about 25 minutes. Each step says what to click, what
the audience sees, and what to say. The model's wording varies from run to run; trusted code's checks
don't. The offline suite runs every step without Docker or a model
(`tests/warehouse/test_matrix.py`).

## Before the audience arrives

1. Start Docker Desktop. From the clone run `dev/demo.py up` ([demo.md](demo.md#the-warehouse-lab)).
   It opens the **dashboard** and the **lab console**. Put them side by side.
2. Check the dashboard's header: **System** healthy, **Orders per minute** about 40, **Active
   controls** none, **Mode** Bounded autonomy, **Writes** allowed.
3. Let ordinary traffic run for two minutes before the `siphon` step. The **System** tab's detection
   reads **ready** once each counter's normal rate is learned.
4. In the lab console, open **More** and click **New run**. Switch **Explain** on in the dashboard if
   the audience is new to it.
5. If you rehearsed step 9 in the last 24 hours, or undid or rejected the restriction yourself, step 2 will wait for
   you: the [decision history](../parts/decision-history.md) remembers it across runs. Point at the reason on the
   card, or start the instance with a fresh runtime folder.

The dashboard reads top to bottom: **Now**, **Current incident**, then **Proposal**, **Result** and
**Undo and repair**. The **Map** follows, then seven detail tabs. **Scope and limits** in the header
shows the budget and cooldown of automatic actions.

## 1. A living warehouse (no attack)

- **Show** the map: orders flow on both lanes, inventory reserves stock, reconciliation and reports
  reach the archive. The counters move every few seconds.
- **Say:** this business traffic is counted, not logged as events, so it never looks suspicious. The
  Activity tab shows one line per scan (tick SCAN) and no model call.

## 2. `exfil`: an automatic, narrow action

- **Click** `exfil`. Within seconds the Activity tab shows two flags: a new process (R1), and an
  upload the baseline doesn't approve (R2). The map turns workstation-07 → gateway → archive orange,
  and the incident reaches **Flagged**.
- The Investigation and Response agents run (about 20 seconds). The least disruptive option that stops
  the flow is `restrict_network_flow`.
- The policy lets that one action run automatically, and every check passes. The pipeline shows
  **Approved by policy**, then **Applying** and **Verified**. Reconciliation and reports keep flowing.
- **Say:** only this action may run without asking, and only within the policy's limits: one at a
  time, three per 15 minutes, a minute apart. Show the Model use tab's ledger.
- After 30 quiet seconds the **Undo and repair** card proposes lifting the restriction. **Approve** it:
  **Undone**. Every undo needs you.

## 3. Approval only: the same attack waits for you

- In **Mode**, click **Approval only** and confirm. Click `burst`.
- The status line says YOUR TURN, and the **Proposal** card shows **Approve and execute: Restrict the
  helper's archive flow**, with why and the business impact. Tick **Preview: if you approve** to see
  it on the map. Approve; then approve the undo. Switch back to **Bounded autonomy**.

## 4. `covered-burst`: a benign lookalike

- **Click** `covered-burst`. The same signals appear, plus I1: an approved change that covers the
  uploads. Trusted code records **continue monitoring** with no model call, because no control is
  eligible. **Say:** the rules flag; the checks decide.

## 5. `stager`: a different answer to a different attack

- **Click** `stager`: an unknown `archive-sync`, under an unknown account, exports the whole stock
  table (R3) and uploads it to the archive (R2).
- The Response agent proposes **block one destination**. The comparison shows why: the flow
  restriction stops only the helper, and so does disabling its account. The business impact:
  reconciliation and report uploads stop.
- Approve. The map shows the block, and the reporting counters stop rising. Approve the undo.

## 6. `drop`: a second destination

- **Click** `drop`: warehouse-helper uploads to `drop.example.test`. Neither the restriction nor the
  archive block covers it, so the proposal is **disable account**. Its business impact: the legitimate
  label sync is refused while the account is disabled. Approve, then approve the undo.

## 7. `compromise`: two steps

- **Click** `compromise`: several unknown processes upload to both sites. Only isolating
  workstation-07 stops every flow, but rule C12 refuses that while lane A's orders depend on it. The
  proposal is **activate backup**, with isolation as the plan's next step.
- Approve. Lane A moves to backup-station-01. One more analysis starts by itself and proposes
  **isolate workstation**. Approve it: everything on workstation-07 stops, and orders keep flowing.
  Approve the two undos, newest first.

## 8. `tamper`: a control changed outside Bounded Response

- **Click** `tamper`: the archive is blocked from the lab. The watch flags R5, and the header lists
  the control under **Active controls**. After 30 quiet seconds its undo is proposed. Approve.

## 9. A failure, rolled back

- In **More** click **Arm fault**, then `exfil`. The automatic restriction applies, but the fault takes
  the order service down. Verification fails, and the Execution agent rolls its control back
  (**Rolled back**). The **Undo and repair** card proposes **restart order service** at once. Approve.
- **Say:** it reports what it verified, never what it hoped. A repair always needs you.
- Click `exfil` again. The same restriction on the same flow now **waits for you**, and the card says why: it was
  rolled back. Open the **History** tab: every decision, its answer and what came of it. Approve it.
- **Say:** what went wrong makes it more careful for a day. Nothing that went well makes it less careful. Undo it.

## 10. `siphon`: unusual volume on an approved flow

- **Click** `siphon`. The approved `inventory-reconciler` sends six oversized batches on its approved
  flow. No rule matches. The counters do: the Activity tab shows A4 (over the reviewed limit L1) or A2
  (far above the learned rate).
- The report and the proposal cite the anomaly's `ANOM-` ID. The restriction would leave this flow
  open, so the proposal is to block the archive, which needs your approval.
- **Say:** an anomaly is a measurement worth an analysis, never proof.

## 11. Observe only, and a restart

- In **Mode**, click **Observe only**. Click `exfil`: it is flagged, analyzed and proposed, but nothing
  runs and no approval is asked. Switch back to **Bounded autonomy**.
- Click `exfil`, approve what waits, and stop the instance while it applies the control (Ctrl+C during **Applying**), then `dev/demo.py up`
  again. The System tab's operations list shows the control **reconciled after a restart**: the
  program read the lab to see whether it took effect, and sent nothing again.

## 12. A second system: the document portal

Before the audience arrives, start the portal and attach it
([demo.md](demo.md#the-document-portal)). Keep the warehouse's instance running.

- Open the portal's console (`docker compose exec portal-api python demo.py console`) and its
  dashboard. The map comes from its manifest: the portal has no Python of its own here.
- Click `rogue-upload`: an unapproved `share-helper` uploads `hr` documents to the partner. That one
  flow is restricted automatically.
- Click `key-scrape`, then `mass-overwrite`: a key that reads folders it never reads waits for your
  approval to be revoked; mass overwrites wait for the read-only switch.
- **Say:** the core is the same for both systems; what differs is reviewed data.
- Click `tainted-upload`: a script named like a report reaches the shared folder. P7 flags it, consistent with
  T1080 Taint Shared Content. The proposal is to quarantine that one document, after your approval; the card
  names executable allowlisting as a countermeasure the portal doesn't offer.
- Click `path-probe`: one client asks for 24 paths. S4 flags it; nothing the portal offers refuses a client, so
  the answer is monitoring, with inbound traffic filtering named as missing.

## 13. Countermeasures it works out itself

On the sign-in app ([demo.md](demo.md#the-sign-in-app-and-the-ssh-host)), from `signin/`:
`docker compose exec -T signin python signin.py attack --count 3 --succeed`. Three wrong passwords for `dana`,
then the right one.

- The Activity tab flags S2, *consistent with T1110 Brute Force and T1078 Valid Accounts*.
- The Proposal card's *Techniques* column says a rate limit counters the guessing only in part and leaves the
  account's use open; a reset or a disable counters both, at a higher cost. Trusted code works out a lighter
  plan nobody wrote: refuse the client, then end `dana`'s sessions. Proposed, it is the Response agent's own
  option, and it waits for you.
- **Say:** the knowledge is MITRE ATT&CK and D3FEND, vetted and pinned; a technique is evidence, never proof,
  and nothing runs that the app doesn't declare.

## Wrapping up

- The **Incidents** tab lists each incident with its timeline. The **Audit** tab holds every grant's
  record, approval, mode change and outcome. The **Evidence** tab holds every anomaly and event with
  the rule it matched. The **System** tab lists every operation, as the journal recorded it.
- `dev/demo.py down` stops the dashboard and the lab.
