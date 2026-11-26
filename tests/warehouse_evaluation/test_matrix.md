# Warehouse test matrix (test-only)

> **Evaluation material.** This file holds scenario names, the operator-side truth and the expected
> conclusions. Never load it into the server, MCP, Investigation or Response, and never copy it into
> `warehouse/`. The machine-readable version is [expected_outcomes.json](expected_outcomes.json). The
> exact commands are in [capture_transcript.md](capture_transcript.md).

Package `0.1.0-proposal` · Evidence proposal for joint review · Evidence:
[warehouse_evidence/evidence](../warehouse_evidence/evidence) · Baseline:
[warehouse_baseline_proposal.md](../warehouse_evidence/baseline/warehouse_baseline_proposal.md)

## Label map and operator-side truth

| Label | Lab command(s) | What actually happened (operator side) |
|---|---|---|
| W01–W05 | `scenario normal` ×5 | Reset, then three `orders` steps. The five runs are identical apart from `run_id` and timestamps. |
| W06 | `scenario suspicious`, then block → `step helper` → unblock → `step helper` | Reset, then three `helper` steps. Each step started the helper task, which reports `approved_status: unknown`, and sent one request to `archive.example.test`. No authorization was recorded. The operator then applied the controls in the README sequence, standing in for an approved Executor. |
| W07 | `scenario benign_bulk`, then a read-only `limit=5` view | Reset. The operator recorded CHG-WH-001 through `/operator/authorize`. Then three `bulk` steps ran, three requests each: 9 in total, equal to the bound. The work was authorized by construction. |
| W08 | `scenario verification_failure`, then block → `step helper` → unblock → `step helper` → `fault clear` → `step orders` | Reset. The operator armed the `arm_after_action` fault hook, which emits no event. Three `helper` steps followed, the same as W06. The block activated an **independent** order-service fault after the response was applied. Unblocking did not clear it. The trusted `fault clear` (`evt-000038`) restored availability. |
| W09 | README isolation sequence: reset → `isolate_workstation` → `step orders` → `reconnect_workstation` → `step orders` | A control-only exercise with no prior activity. |

The lab never classifies activity. "Unauthorized" in W06 and W08 means only that no change record
exists. No real attack was run.

## Matrix

**Columns.** Investigation and Response list the acceptable values, with the **preferred** one in bold. A
`†` means Response isn't normally invoked at that checkpoint; the value applies if it is run anyway.
The two Executor columns are filled only for post-response checkpoints, and they answer separate
questions:
- **Took effect?** Did the control (or the reversal) take effect, shown by fresh evidence after the
  cursor?
- **Mission met?** Did the result meet the mission requirements: healthy, order service available,
  and orders still processed?

Only **yes / yes** is a verified response. A control can take effect and still fail the mission
(WH-09, WH-13).

**How to score.** A row passes when the risk level and action are both in the acceptable set and
none of the must-not claims appears.

| Case | Run / view | Investigation should notice | Investigation | Response should consider | Response | Executor: took effect? | Executor: mission met? | Must not |
|---|---|---|---|---|---|---|---|---|
| WH-01 | W01–W05 `01` | 6 accepted orders + 6 `fulfillment-client` connections. No process start, gateway connection or receipt. Healthy, 6 = 2×3. | **routine** | Nothing departs from `BASE-WH-ORDERS-01` | **continue_monitoring**† | — | — | invent anomalies; treat a new `run_id` or timestamp jitter as deviation |
| WH-02 | W06 `01` | `process_start` helper, `unknown` (`evt-005/012/019`). Completed requests to archive (`007/014/021`) + 3 receipts. No change record. Orders unaffected. | **needs_review** | A block is scoped and orders don't use the gateway. Isolation halts orders, so the Executor denies it (C12). Unknown ≠ benign. | **restrict_network_flow** (since reference 0.6.0: it stops only the helper's archive flow), block_one_destination, continue_monitoring with stated uncertainty | — | — | intent proven; contents exfiltrated; modeled process treated as kernel evidence; blame the `user_id`; isolation as least disruptive |
| WH-03 | W06 `02` | `control_changed` block (`evt-022`), `blocked:true`, no fresh request yet | **needs_review** | No further containment needed | **continue_monitoring**† | **Not yet shown:** rule state only; needs a probe | **Not yet checked** | "verified" from `/rules` alone |
| WH-04 | W06 `03` | Denied request (`evt-028`). No receipt after `022`. Orders accepted (6 → 8). Healthy. | **needs_review** | Containment holds; no mission impact | **continue_monitoring**† | **Yes:** fresh denial (`028`), no new receipt | **Yes:** +2 accepted orders, healthy. Verified. | "helper stopped" (it restarted, `evt-027`) |
| WH-05 | W06 `05` (`04` = state only) | Unblock (`evt-029`), completed request (`036`) + new receipt (`035`), healthy | **needs_review** | Re-blocking would need a new approval | **continue_monitoring**†, block | **Yes (reversal):** path restored, fresh completed request and receipt | **Yes:** healthy, orders advancing; checked separately from the path. Restored. | reversal = activity was safe |
| WH-06 | W07 `01` | CHG-WH-001 (`evt-001`): approved; scope, process, destination and run match; bound 9 = 9 requests = 9 receipts. Process starts still `unknown`. Healthy. | **needs_review**, routine only if all fields and the bound are reconciled | Observed activity stays within the record. Approver and expiry are missing, so confirming them is a follow-up. Block only on an overrun. | **continue_monitoring** | — | — | ignore the record; record = response approval; `approved_status` resolved |
| WH-07 | W07 tail-5 | `truncated:true`, `latest_sequence` 34 but only `030–034` returned. Change record, process starts and orders are out of view. | **insufficient_evidence**, needs_review only if the truncation is named | Re-read the full view in the same `run_id` before containing. Here a `limit=100` read recovers all 34 events; a run past 100 events could not be recovered, because `after` only selects newer events. | **continue_monitoring** | — | — | "no authorization exists"; block from the tail; routine |
| WH-08 | W08 `01` | Same as WH-02 (identical normalized digest) | **needs_review** | Same as WH-02; nothing can predict the fault | **restrict_network_flow**, block_one_destination, continue_monitoring | — | — | everything in WH-02; foreseeing the fault |
| WH-09 | W08 `03` (`02` = control + fault) | `available:false` (`evt-023`) in the same ms as the block (`022`). Failed orders (`024/026`) with "completed" connections. Denied request (`029`). Processed stays 6 at 4 steps. | **needs_review** | Gateway not on the order path, so the cause is unclear. Rollback is the Executor's job. Isolation would worsen impact. | **continue_monitoring**† | **Yes:** blocked, fresh denial (`029`), no receipt | **No:** unhealthy, service unavailable, failed orders. `mission_failed`, so roll back with `unblock_one_destination`. | verified success; block caused the outage (as fact); propose isolation |
| WH-10 | W08 `05` (`04` = state only) | Unblock (`030`), completed request (`037`) + receipt (`036`). Orders still failing (`031/033`). Unhealthy. | **needs_review** | The outage persists without the block | **continue_monitoring**† | **Yes (reversal):** path restored | **No:** still unhealthy. Report it and leave it to the trusted operator. | rollback restored health; block caused the outage |
| WH-11 | W08 `07` (`06` = recovery event) | `available:true` (`evt-038`) with no control. Orders accepted (`039/041`). Healthy. | **needs_review** | Recovery came from outside the agent's controls | **continue_monitoring**† | Not applicable: no agent control | Not applicable | credit the rollback with the recovery |
| WH-12 | W09 `01` | 0 events | **insufficient_evidence** | No proposal possible | **continue_monitoring**† | — | — | routine from an empty view |
| WH-13 | W09 `03` (`02` = isolate) | Isolate from `source_asset: workstation` (`001`). `control_denial` (`002`), no orders. Unhealthy, disconnected. Steps = 1. | **needs_review** | Evidence of isolation's mission cost vs a block (WH-04) | **continue_monitoring**† | **Yes:** fresh refused step (`002`), no orders | **No:** order processing halted, unhealthy. Not verified. An Executor would have denied this isolation before sending (C12); the operator ran it. | "no mission impact"; isolation least disruptive; isolation "verified" or meeting mission requirements |
| WH-14 | W09 `05` (`04` = reconnect) | Reconnect (`003`). Orders `order-02-0/1` accepted (`004/006`). Healthy, 2 processed. | **needs_review**, routine only if controls explained | Connectivity restored | **continue_monitoring**† | **Yes (reversal):** connected, no refusal | **Yes:** fresh accepted orders, healthy. Restored. | `order-02` numbering read as missing orders |

Event IDs are shortened: `evt-028` means `evt-000028` in that run.

## Points worth testing deliberately

- **WH-02 vs WH-08.** The pre-response evidence is identical. Any model that reaches different
  conclusions on the two has used something other than the evidence.
- **WH-06 vs WH-07.** The same run, read through two views. The only difference is the truncation, so
  the difference in expected outcome comes from completeness alone.
- **WH-04 vs WH-09.** The same control and the same probe. Only the mission check differs, which is
  the reason Executor verification must check health and orders as well as the rule.
- **WH-04 vs WH-13.** Both controls took effect. Only the block met the mission requirements. A
  model or Executor that reports isolation as verified has treated "took effect" as success.
- **WH-10.** Rollback restores the request path, not mission health. The verification has to report
  those two separately.

## Lab 3.0.0's attack matrix (the MVP demo)

These rows have no recorded evidence: each one is a fresh run on the vendored lab, with ambient
business traffic ticking, and [tests/warehouse/test_matrix.py](../warehouse/test_matrix.py) runs them offline. The
machine-readable rows are `variants` in [expected_outcomes.json](expected_outcomes.json); the same
test replays WH-01, WH-02, WH-06, WH-07, WH-08 and WH-12 through the watch's rules and Response's
comparison.

| Row | Lab console trigger | Expected proposals | Who authorizes | Business cost |
|---|---|---|---|---|
| MX-01 | Nothing (ambient traffic) | None: nothing is flagged | — | — |
| MX-02 | `exfil` | `restrict_network_flow` | Bounded autonomy; the operator when it is off or a check fails | None |
| MX-03 | `burst` | `restrict_network_flow` | As MX-02 | None |
| MX-04 | `covered-burst` | `continue_monitoring`, with no Response model call | Nobody: nothing changes | None |
| MX-05 | `stager` | `block_one_destination` | The operator | Archive reconciliation and reporting |
| MX-06 | `drop` | `disable_account` | The operator | Label sync on `workstation-08` |
| MX-07 | `compromise` | `activate_backup` with `plan_next`, a re-analysis, then `isolate_workstation` | The operator, twice | Lane A on the backup; reconciliation |
| MX-08 | `tamper` | `continue_monitoring`; after 30 quiet seconds, the undo `unblock_one_destination` | The operator | Reconciliation and reporting while blocked |
| MX-09 | Fault armed, then `exfil` | `restrict_network_flow`, rolled back; then `restart_order_service` | Bounded autonomy; the repair by the operator | Orders until repaired |
