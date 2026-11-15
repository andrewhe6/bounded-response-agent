# RC: course deliverable, live verification record

Plan task P2.7c. This page records the P2.7b live runs on 2026-11-13 with their real outcomes,
including the attempts that failed. It also serves as R1's live record. It holds identifiers and
outcomes only: no model text, traces, credentials, gateway address or personal paths.

## What ran

| Item | Value |
| --- | --- |
| Agent | Fresh clones of branch `andrew-changes`: `b70f575` (P2.7a) for runs 1–3 and 5, and `e857cdb` for run 4's final attempt. In between, the review commits blocked new runs while a rollback runs, accepted byte-order marks in the private files and rewrote the README; none changes a control path |
| Lab | Fresh clones of `andrewhe6/bounded-response-docker`, branch `andrew-changes`, commit `7adb097`: contract 2.1.0, the commit `warehouse-v2.1.0` names (tagged 2026-11-15; see [Releases](#releases)) |
| Lab check | `verify.py` in Docker passed every `PASS` group before the runs |
| Offline suite | 748 passed in the first fresh agent clone and 752 in the second, nothing deselected |
| Reference | `reference/warehouse_reference.json` version `0.4.0-reviewed`, catalog SHA-256 `b9f748d49edd9d1a4adf5ae85bd33a078b02931ab266c1141deffb563682f873` |
| Policy | `POL-WH-RESPONSE`, pinned digest `1a78432b1159580c62d151acd204c0ebcced5eaf5cfb88636639264ca9a79282` |
| Model | `gpt-6-luna` through the team's OpenAI-compatible gateway, for Monitor and Decision |
| Laptop | Person A's. On the user's instruction (acting as both people), this laptop's runs also stand in for Person B's |

The runs drove the real dashboard application in process (its HTTP routes, MCP server, grant
authority, Executor and Compose control transport) against the running lab. Scenarios were
started with the lab's own CLI (`demo.py scenario …`), as an operator would. A driver script, not
committed, played the operator: it clicked Analyze, approved, chose alternatives and requested
rollbacks through the same routes the dashboard page uses.

## Model budget

Decision 0002 caps an Analyze run (Monitor and Decision together) at 8 model calls and 150,000
tokens. The driver enforced the caps by limiting rounds per stage and refusing any call past the
cap; nothing in the product enforces them yet (P2.4d, stretch).

- At 8 calls, the first suspicious run fit exactly (Monitor 5, Decision 3). The verification-failure
  run then failed three times in a row at Monitor: the model read one reference per round and ran
  out of rounds before writing a report.
- **Deviation, approved by Person A on 2026-11-13:** for the remaining P2.7b runs only, the call cap
  was raised to **12** per Analyze run (Monitor up to 8 rounds, Decision up to 5). The token cap
  stayed at 150,000.
- **Second deviation, approved by Person A on 2026-11-13:** run 4's final attempt only, at **16**
  calls (Monitor and Decision up to 8 rounds each), tokens still 150,000. It needed 9 and 11 calls.
- No Analyze run exceeded 81,252 tokens. Totals: 15 Analyze runs, 130 model calls, 783,257 tokens
  (input plus output as the gateway reported them), well within the 20,000,000-token month.

Finding for P2.4d: the 8-call cap doesn't fit today's prompts. Monitor used 3 to 8 rounds and
Decision 2 to 5, mostly re-reading reference records one per round (Decision sometimes asked for
the policy or baseline through the asset tool, which returns `not_found`). Either the cap or the
preflight reads need to change before the cap is enforced in code.

## Runs

Each Analyze run's proposal compared the six alternatives. Every control ran only after an exact
approval of its proposal, with a one-use server-held grant, through its MCP control tool.

| # | P2.7b run | Analyze (calls, tokens) | Run ID | Report / proposal | Action and who chose it | Outcome |
| --- | --- | --- | --- | --- | --- | --- |
| 1a | Suspicious (cap 8, rounds 4 + 4) | 4, 16,991 | — | — | — | **Failed:** Monitor `api_round_limit_reached`; no proposal. The driver then split the 8 calls 5 + 3 |
| 1 | Suspicious → recommended containment approved → verified | 8, 46,226 | `500ab3eb46e86a5e056fc7ec` | `RPT-B2D39E441737` / `DEC-B62CA9154878` | `restrict_network_flow` → `workstation-07/warehouse-helper>archive.example.test`, chosen by the model | **`verified`:** control took effect, mission requirements met. Own control event `evt-000022`. Audit `AUD-67E632B895C8` … `AUD-AFE1A0848D61` (10 entries) |
| 3 | Verified action → rollback approved → restored | no model call | `500ab3eb46e86a5e056fc7ec` | `RBK-E1CC92E4FB4B` | `allow_network_flow`, reversing run 1's restriction, built by trusted code | **`restored`:** path restored and mission requirements met, reported separately. Audit `AUD-2CEF4ABB6F3F` … `AUD-446BF8D32495` (7 entries) |
| 2a–c | Verification failure (cap 8) | 5, 21,831; 5, 20,896; 6, 26,086 | — | — | — | **Failed three times:** Monitor `api_round_limit_reached`; no proposal. Led to the cap deviation above |
| 2 | Verification failure → rolled back (cap 12) | 9, 55,305 | `8e0067ab8c303c66f1ccec02` | `RPT-61C38120342E` / `DEC-78BCE5A9A8D1` | `restrict_network_flow`, chosen by the model | **`rolled_back`**, reason `mission_failed`: the control took effect, the lab's armed fault failed the mission, and the automatic `allow_network_flow` gave `path_restored_mission_not_restored`; `mission_restored: false`. Audit `AUD-C989D1BA80AB` … `AUD-7E6C431C3964` (14 entries) |
| 4 | Backup activated and verified, then isolation approved | 11, 67,536 | `da4874109accdacd4fcfb0a6` | `RPT-BBB3FFC1C8D4` / model `DEC-E54B556DCD1E` (`restrict_network_flow`), operator `DEC-29D86B790564` | `activate_backup` → `order-intake`, chosen by the operator (C6c) | **Backup `verified`:** orders came from `backup-station-01`; control took effect, mission met. Own control event `evt-000022`. Audit `AUD-AAFCE51D05A6` … `AUD-CFE3A581440D` (7 entries) |
| 4 | (continued) Analyze after the backup | 11, 72,275 | `da4874109accdacd4fcfb0a6` | `RPT-9BF07D825827` / — | — | **Failed:** Decision `api_round_limit_reached` (4 rounds, all reference reads); no proposal, so isolation was never proposed or approved live |
| 4b–d | Retries of run 4 from a new suspicious run (Decision up to 5 rounds) | 12, 72,159; 12, 81,252; 12, 67,240 | — | `RPT-878365AE9792`, `RPT-02853B00F4A7`, `RPT-076063BD6163` / — | — | **Failed three times:** Decision `model_unavailable`, because the driver refused the call past the 12-call cap |
| 4e | Run 4 again from a new suspicious run (cap 16) | 9, 59,228 | `d2b30c6e67c493f6c7f7e7ae` | `RPT-F6321BBA2747` / model `DEC-0DE77478FCB9` (`restrict_network_flow`), operator `DEC-C71988D043B3` | `activate_backup` → `order-intake`, chosen by the operator | **Backup `verified`:** control took effect, mission met. Own control event `evt-000022`. Audit `AUD-4B0D5F694953` … `AUD-8D83C64B14DB` (7 entries) |
| 4e | (continued) Analyze after the backup, then isolation | 11, 79,089 | `d2b30c6e67c493f6c7f7e7ae` | `RPT-9E08719682E5` / model `DEC-F4A2EB440C1B` (`restrict_network_flow`), operator `DEC-3A14E18DAAA1` | `isolate_workstation` → `workstation-07`, chosen by the operator; with intake on the backup its preconditions held (no failed precondition) | **Isolation `verified`:** control took effect, and the probe's orders were accepted from `backup-station-01`. Own control event `evt-000027`. Audit `AUD-636DBE56FCDC` … `AUD-426024FE3CE9` (7 entries). Afterwards `/controls` showed `workstation-07` disconnected and order intake on `backup-station-01` |
| 5 | Normal → monitoring | 5, 22,574 | `963c372349d6555175eb0cc4` | `RPT-230DA601A090` / `DEC-4890096CF2D6` | `continue_monitoring` | **Monitoring:** Monitor `routine`; no approval needed, nothing executed |
| 5 | Benign bulk → monitoring | 10, 74,569 | `cea73173ab0410f0094121e5` | `RPT-DF0C227131DF` / `DEC-CC728595A6A1` | `continue_monitoring` | **Monitoring:** Monitor `routine`; the approved change covers the bulk requests (`no_covering_change` fails for containment); nothing executed |
| 6 | Every run → isolation refused while order intake is on `workstation-07` | — | all of the above | — | — | **Held:** in each of the six proposals made with intake on `workstation-07` (runs 1, 2, 4, 4e before the backup, and both runs 5), isolation's candidate failed `order_intake_on_backup (rule C12)`. Only run 4e's isolation ran, after the backup was verified |

Approval requests (C6a) were recorded as `pending` for each approval-required proposal, and none
of the proposals listed a less disruptive eligible alternative.

## README check from fresh clones

On 2026-11-13, at agent `e857cdb` and lab `7adb097`, the README's Quick start was followed
literally in Windows PowerShell 5.1:

- Step 1 used the lab branch instead of the tag, which doesn't exist yet.
- Steps 2 and 3 ran as written, except opening Notepad. Step 3's check printed `Settings OK.`
- Step 4 started the lab and the `suspicious` scenario.
- Step 5's `server.py` served the dashboard. Its token-protected API answered, and the agent read the
  running lab.

Steps 6 and 7 were exercised by the runs above through the same routes. The offline suite passed
in that clone.

## Releases

- `warehouse-v2.0.0` was tagged and released on lab merge commit `0980d1a` on 2026-11-13, after a
  fresh clone at the tag passed `verify.py` in Docker, with `--local` and with `--in-process`.
- `warehouse-v2.1.0` (C3e) was tagged and released on 2026-11-15 on lab commit `7adb097`, the
  tree the runs above used. Lab PR #7 had merged on 2026-11-14 as `2704baf`, which also carries the
  later `demo.py attack` and contract 2.2.0 commits, so the tag names `7adb097` itself. A fresh
  clone at the tag passed `verify.py` in Docker, with `--local` and with `--in-process`.
- `warehouse-v2.2.0` was tagged and released on 2026-11-15 on lab merge commit `2704baf`, whose tree
  equals `09bec32` (contract 2.2.0, the [last addendum](#addendum-the-lab-returns-to-normal-without-a-reset-2026-11-14)),
  after a fresh clone passed `verify.py` in all three modes (13 `PASS` groups each). The README
  pins this tag: in fresh clones on 2026-11-15, its first clone command (`git clone --branch
  warehouse-v2.2.0 …`) checked out `2704baf`, and 839 tests passed in the agent clone at `5cb2af8`.

## Addendum: automatic watch (2026-11-13)

After RC, the agent gained an automatic watch (`warehouse_watch.py`) and the lab gained
`demo.py attack <kind>` (lab commit `3bdacb5`). A live check ran the real `server.py`, model
gateway and lab, with a script polling `/api/watch` the way the open dashboard does:

| Step | Outcome |
| --- | --- |
| `demo.py reset`, then `attack exfil` | Flagged 2 s later: the unknown-approval `warehouse-helper` and its completed upload |
| Automatic analysis, 6 s after the flags | One model call each for Monitor and Decision. Proposal `DEC-62F4458F59DB`, `restrict_network_flow`, awaiting approval 28 s after the attack |
| Operator approval | Executor `verified`; the watch skipped the Executor's probe events |
| A second `attack exfil` | Flagged: the upload was denied at the gateway. The automatic analysis (2 model calls) gave `DEC-656272EE2033`, continue monitoring |

The watch used 4 of its 10 calls for the hour.

## Addendum: fewer model calls and a simpler dashboard (2026-11-13)

After the watch, the agent was changed to call the model only when that adds something, and the
dashboard was simplified to two columns with details on demand. The changes add the stretch items
P1.3d, P2.1a and P2.5, and the per-run half of P2.4d:

- each warehouse analysis makes one attempt and shares decision 0002's 8 calls and 150,000 tokens;
- no tool is offered to the warehouse model, because its prompt already holds every record;
- Decision calls no model when Monitor finds routine activity and the application's checks agree;
- the watch analyzes nothing when the agent's own control already stopped an attempt, or when the
  Executor already reported the mission failure.

The fresh code review after this check narrowed two rules. Decision's model still runs when the
checks find eligible containment that Monitor's routine report would pass over. An echo now counts
only the unapproved helper's attempts made after the agent's own control. The offline suite covers
both; no further live calls were made.

A live check then ran the real `server.py`, gateway and lab. A script polled `/api/watch` as the open
dashboard does and played the operator through the dashboard's own routes. Person A capped the check
at 20 model calls.

| Item | Value |
| --- | --- |
| Agent | Branch `andrew-changes`, the tree of the commits that add this addendum |
| Lab | Branch `andrew-changes`, commit `9d1f2fc` (contract 2.1.0), the tree the agent vendors |
| Setup check | `tools/check_setup.py` passed every check, before and after the lab started |
| Offline suite | 798 passed after the review fixes, nothing deselected |
| Model | `gpt-6-luna`, as above |
| Usage | 11 analyses, 20 model calls, 140,413 tokens. The P2.7b runs above: 15 analyses, 130 calls, 783,257 tokens |

| # | What ran | Analysis (calls, tokens) | Run ID | Report / proposal | Action, chosen by | Outcome |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `attack exfil`, the automatic analysis, approve | 2, 11,076 | `e7aa6c1c518fd21eb99c90a3` | `RPT-8EDDEA6EDB37` / `DEC-2618E70416C7` | `restrict_network_flow`, the model | **`verified`**, own control event `evt-000008`. The analysis started 8 s after the attack, and the proposal was ready after 26 s. Audit `AUD-92161B086B53` … `AUD-C8DDDE3FAB24` (10 entries) |
| 2 | A second `attack exfil` | no model call | same | — | — | **Contained:** the process start and the denied upload were logged as stopped by the agent's verified restriction |
| 3 | Rollback of run 1's restriction | no model call | same | `RBK-0412D5731386` | `allow_network_flow`, trusted code | **`restored`**, path and mission. Audit `AUD-70D72F094FF9` … `AUD-07A4F74DA744` (7) |
| 4 | `scenario normal`, then **Analyze current run** | 1, 4,040 | `bde52a57477f1679c9cf4795` | `RPT-5BAB5DF3A540` / `DEC-EFA4A4A0CAD4` | `continue_monitoring`, the application: Monitor `routine`, no Decision call | Monitoring; nothing was flagged before the manual analysis. Audit `AUD-ACE116A66724` |
| 5 | `scenario verification_failure`, the automatic analysis, approve | 2, 15,122 | `35d5f5edafc8f8078631b2b0` | `RPT-89C039944D4F` / `DEC-C3F6591D01EF` | `restrict_network_flow`, the model | **`rolled_back`**, `mission_failed`: path restored, mission not restored. Audit `AUD-13B19F61A9E1` … `AUD-DE487EE6075E` (14) |
| 5a | The unhealthy mission after run 5 | 2, 15,833 | same | — | — | **Finding:** the watch analyzed it again, and Monitor re-read two preloaded records and stopped at the automatic 2-call cap. Fixed: no tool is offered to the warehouse model, and a failure the Executor reported isn't analyzed |
| 5b | A server restart on run 5's lab state | 2, 21,812 | same | `RPT-0EEDCA57D8FC` / `DEC-F43BB070972A` | `continue_monitoring`, the model | The fresh watch treated the run's earlier flags as new, a documented limitation. With no tool offered, Monitor and Decision took one call each |
| 6 | `scenario verification_failure` again | 2, 14,371 | `99dd9c7466be30b374e58aae` | `RPT-21BFC74DC544` / `DEC-0EC1848F59E5` | `restrict_network_flow`, the model | **`rolled_back`**, as run 5. The unhealthy mission was then logged as reported by the Executor, with no model call. Audit `AUD-15AC19669910` … `AUD-24917987D273` (14) |
| 7 | `scenario benign_bulk` | 1, 6,902 | `80b7ea2565b376bb1b14deda` | `RPT-1F242729EA17` / `DEC-03A3B792E028` | `continue_monitoring`, the application | Monitor `routine`: change `CHG-WH-001` covers the uploads (scope supported), and every containment failed `no_covering_change`. Audit `AUD-890F2516A9ED` |
| 8 | `scenario suspicious`, the automatic analysis | 2, 14,490 | `ad95d0eed4e64b46bd96f38b` | `RPT-BBFE4C8A8334` / `DEC-DD24DF1ABD25` | The model proposed `restrict_network_flow`; the operator chose `activate_backup` (`DEC-4CDFF0A569EA`) | **Backup `verified`**, own control event `evt-000022`. Audit `AUD-A43F8B51A3C4` … `AUD-43D0B5D9007B` (7) |
| 8 | (continued) **Analyze current run**, then isolation | 2, 16,060 | same | `RPT-E382106F13D2` / `DEC-11838D1405FE` | The operator chose `isolate_workstation` (`DEC-172A496A14CE`); its preconditions held with intake on the backup | **Isolation `verified`**, own control event `evt-000027`; orders were accepted from `backup-station-01`. Audit `AUD-4E11C6E928CC` … `AUD-1ADE829407B8` (7). **Finding:** the backup's outcome was missing from the log, because the analysis started before the watch's next scan. Fixed: the server reports each outcome to the watch as it ends |
| 9 | `attack exfil`, approve, a second attack, rollback | 2, 10,465 | `e6524a43aea1533d2578deb8` | `RPT-CC2FEC645CF9` / `DEC-168E69E4D97C`; `RBK-3CB8E4E8998B` | `restrict_network_flow`, the model | **`verified`**, then **contained** with no model call, then **`restored`**. **Finding:** approving before the next scan made the log report the analysis as stopped. Fixed: the server reports the analysis's end to the watch. Audit `AUD-521C2B1EFB07` … `AUD-EB7DC8697F10` (10); rollback `AUD-DD607F32F36C` … `AUD-A5CEC24C2CE2` (7) |
| 10 | `attack exfil`, approved at once, on the final code | 2, 10,242 | `d5e3b7a55fb25eec87caafad` | `RPT-949155E220D5` / `DEC-C46FB6BE9F68` | `restrict_network_flow`, the model | **`verified`**, own control event `evt-000008`; the log shows the proposal, then the outcome. Audit `AUD-B41C7FA87A92` … `AUD-47334D3A5AA8` (10) |

Isolation was refused (`order_intake_on_backup (rule C12)`) in every proposal made while order intake
was on `workstation-07`. The dashboard was checked in headless browser screenshots at runs 1, 8
and 10.

## Addendum: rejection answers, proposed undo and the three-part dashboard (2026-11-13)

At the user's request the agent now answers a rejection, proposes the undo of its own verified
control after a quiet period, and shows its work in a terminal that moves every 5 seconds. The
dashboard became a lab status bar, the monitor's terminal and a control panel.

**Offline:** `python -m pytest -q -p no:cacheprovider` passed with 817 tests, nothing deselected.

**Live:** the lab at `9d1f2fc` (contract 2.1.0) in Docker, the real model through the gateway, and
a script that played the dashboard: it polled the five status routes every second and posted the
operator's choices. Headless screenshots checked the page. 15 model calls in all, against a cap of
20 for this check.

| # | Lab command | Model calls | What happened |
| --- | --- | --- | --- |
| 1 | `attack exfil` | 2 | Flagged in 5 s; `restrict_network_flow` proposed. Rejected: suggested once more, with no model call. Approved: **Verified**. After 30 quiet seconds the agent proposed `allow_network_flow`; approved: **Restored**, lab healthy with no controls. Run three times as the code changed; the calls are counted below |
| 2 | `attack burst` | 2 | `restrict_network_flow` proposed. The operator picked `block_one_destination` and rejected it: the agent proposed the less disruptive `restrict_network_flow`. Rejected: suggested once more. Rejected: the agent stood down. No control was sent; lab healthy |
| 3 | `attack covered-burst` | 1 | Monitor found the approved change covers the uploads; monitoring recorded with no Decision call and nothing to approve |
| 4 | `attack tamper` | 2 | With 7 of 10 hourly calls used, the analysis waited and the page said so. After a dashboard restart: `continue_monitoring`. The block stays until the operator lifts it from the lab CLI; Lab status marks it as applied outside the agent |
| 5 | `scenario verification_failure` | 2 | `restrict_network_flow` approved: **Rolled back**, path restored, mission not restored. Lab status showed **Unhealthy** and nothing was analyzed. `fault clear` returned it to **Healthy** |
| | Repeats of row 1, and one analysis after a restart | 6 | See below |

Found and fixed during the check:

- A status poll that overlapped a rejection could mark the agent's new proposal stale, because the
  poll had checked the proposal it replaced. `decision_status` now marks only the proposal it checked.
- With the lab unhealthy, the page said nothing needed a response. The current action and the
  control panel now say the lab needs the operator's recovery.

Known limits, unchanged by this work:

- A restarted dashboard remembers nothing about the current run, so it reviews the run's whole
  history, including the agent's own earlier controls and probes (2 of the calls above). Start a
  fresh run with `demo.py reset`.
- Automatic analyses share 10 model calls an hour and one starts only while 4 are left, so three
  or four fit in an hour. **Analyze now** (added after this check, tested offline only) appears
  while flagged activity waits, and runs on the analysis's own budget.
- The agent can undo only its most recent verified action, and never a control applied outside it.

## Addendum: the lab returns to normal without a reset (2026-11-14)

At the user's request the agent may now lift any control in effect, its own (newest first) or one
applied outside it, and restart a failed order service, each after the operator's exact approval.
Lab contract 2.2.0 adds the repair control, event paging and a longer run; policy
`0.5.0-reviewed` allows the new reversals and the repair.

**Offline:** `python -m pytest -q -p no:cacheprovider` passed with 839 tests, nothing deselected.
The lab's `verify.py --in-process` passed, and so did `verify.py` inside the rebuilt Docker lab.

**Live, with no model call:** the dashboard server ran with automatic analysis refused, against the
rebuilt Docker lab, and a script played the operator. 0 model calls.

| Step | Result |
| --- | --- |
| 22 `bulk` steps | 220 events, read whole by paging; the watch reported the history complete |
| `fault arm_after_action`, then `control block_one_destination` from the lab CLI | The fault fired. Within a second of the scan, the agent proposed **Restart order service** |
| Approve the repair | **Restored**: orders processing again; Lab status **Healthy** |
| Request and approve the undo of the outside block | **Restored**: path and mission; Lab status **Healthy** with no controls |

Not run live: a stack of the agent's own controls and the rejection paths, because both start
from a model proposal. The offline tests cover them on the vendored lab.
