# RC: course deliverable, live verification record

Plan task P2.7c. This page records the P2.7b live runs on 2026-11-13 with their real outcomes,
including the attempts that failed. It also serves as R1's live record. It holds identifiers and
outcomes only: no model text, traces, credentials, gateway address or personal paths.

## What ran

| Item | Value |
| --- | --- |
| Agent | Fresh clones of branch `andrew-changes`: `b70f575` (P2.7a) for runs 1–3 and 5, and `e857cdb` for run 4's final attempt. In between, the review commits blocked new runs while a rollback runs, accepted byte-order marks in the private files and rewrote the README; none changes a control path |
| Lab | Fresh clones of `andrewhe6/bounded-response-docker`, branch `andrew-changes`, commit `7adb097`: contract 2.1.0, the tree that `warehouse-v2.1.0` will name. The tag goes on the merge commit of lab PR #7, after it merges |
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
- `warehouse-v2.1.0` (C3e) waits for lab PR #7 to merge: the tag goes on its merge commit, whose
  tree is the one recorded here. Until then the README's first clone command fails.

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
