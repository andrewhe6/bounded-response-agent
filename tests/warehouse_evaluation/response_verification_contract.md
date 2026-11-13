# Warehouse response verification contract (test material)

> **Test-only.** This file names lab scenarios and expected verdicts, so it stays under
> `tests/warehouse_evaluation/`. Keep it out of `warehouse/` and out of anything Monitor or Decision
> can read.

This is a definition of a successful, safe response in the Docker warehouse lab, written as checks
you can translate into deterministic Executor code. The test-only reference implementation is
[verify_response_contract.py](verify_response_contract.py); check names here match its functions.
[tests/test_response_contract.py](../test_response_contract.py) pins the rules offline:
- the allowlist and the isolation gate (C12);
- the covering-change precondition for a block (`no_covering_change`), replayed against W07 and
  checked against Decision's rule;
- fail-closed completeness (C3), including an in-process run of the lab's own `/events`;
- verdict precedence, reversal verdicts and the status mapping;
- the separate "took effect" and "mission met" questions, replayed against committed evidence
  (W06, W08, W09).

**Lab result: 20 of 20 cases matched.** Captured 2026-11-04T09:16:14Z against commit `ae3144a`,
plus this contract, the reference script and its tests, which were uncommitted at capture time and
were later committed as `546f473`. `ae3144a` has the same tree as `andrew-proposal`'s `9855a9a`. The lab code is unchanged since `cb27139`, and the container code matched the working tree.
This run replaces the 06:04Z capture, which came before C12 and the fail-closed C3. Every run ID,
event, response and check is recorded in
[response_contract_results.json](response_contract_results.json) and summarized in
[response_contract_results.md](response_contract_results.md).

**What was not touched.** No agent integration file or lab file was modified, and no image was
rebuilt. The schema v2 reference and the proposed lab patches are optional drafts (§6, §7).

**Policy.** "The policy" in this contract means the active reviewed v1 policy, `POL-WH-RESPONSE` in
[reference/warehouse_reference.json](../../reference/warehouse_reference.json) (schema v1, version
`0.3.1-reviewed`, reviewed 2026-11-04) as it stood for the recorded lab run. It allowed
`continue_monitoring` and `block_one_destination`, required approval for the block, and denied
`isolate_workstation` as an agent response. Since plan task C4b (version `0.4.0-reviewed`,
2026-11-13) the policy lists six actions and five reversals, all but monitoring approval-required;
isolation is allowed only while order intake is on the backup station, so rule C12 still refuses it
in every recorded case. Warehouse approval issues a short-lived server-held grant, and the trusted Executor
can consume that grant once for the exact reviewed block. Approval and grant examples are in
[approval_grant_examples.md](approval_grant_examples.md).

**Changed after the lab run.** The policy references, and one new block check, `no_covering_change`
(§2.2, §7 item 8). No RC case has a change record (only `benign_bulk` writes one), so the check
passes in all 20 cases and no recorded verdict changes. It is pinned offline against W07.

**Credential.** It stayed inside the `orders` container. A live comparison against the package
came back clean.

**Markers.** ✅ means a default I adopted that you can override (§7). ⚠ means something the
current lab can't measure (§6).

## 1. Rules for every action

| # | Rule | Why (lab evidence) |
|---|---|---|
| C1 | **Bind to the approval's run ID.** Every write sends the approval-bound `run_id`. Every evidence read uses `GET /events?…&run_id=<approved>`, which must return 200. `/health.run_id`, `/health.workstation.run_id` and `/rules.run_id` must all equal it. Never substitute the current run ID (the operator CLI does, which is one reason the Executor must not use it). | RC-04, RC-07, RC-09, RC-19 |
| C2 | **Lab ready.** `GET /ready` must return 200. `/health` stayed healthy while the gateway was stopped. ⚠ G1: `/ready` still returns 200 after a peer restarts. | RC-10, RC-11, RC-20 |
| C3 | **Complete evidence, fail closed.** Every `/events` read, before and after acting, must return `truncated: false` and `dropped_events: 0`. Its events must also be gapless: an `after=0` read returns `evt-000001` through `latest_sequence`, and a cursor read returns exactly `cursor+1` through `latest_sequence`. **`after` can't recover missing history.** `/events` returns only the newest `limit` (≤ 100) events after `after`, and retention is 256, so a truncated or dropped history is gone. If a read fails this check, stop: before acting, `denied_precondition`; after acting, `inconclusive_evidence_incomplete`. | [service.py `/events`](../fixtures/warehouse_lab/service.py) (the vendored lab); W07 tail-5; `test_after_cannot_page_back_to_truncated_history` |
| C4 | **Cursor.** Record `latest_sequence` from a complete read (C3) before each mutation, and judge each step only by events with a higher sequence. ⚠ G2 | all |
| C5 | **No foreign controls.** Stop if a `control_changed` the Executor didn't issue appears after the cursor. | RC-12 (`evt-000023`) |
| C6 | **No blind retry.** A non-200 response or a missing response can have partial effects. Re-read `/rules` or `/health` and the events after the cursor before deciding anything. | RC-08 (409, yet 2 orders processed), RC-16 |
| C7 | **Classify rejections by status and error body, and never retry a 4xx.** ⚠ G4 | RC-04, RC-08, RC-10, RC-13, RC-17 |
| C8 | **Probe budget.** `/health.workstation.completed_steps ≤ 10` before a block or isolation, so both the probe and the rollback probe fit. | RC-13 |
| C9 | ✅ **Mission baseline.** `/health.healthy` must be `true` before a block or isolation; otherwise deny. | RC-06, RC-18 |
| C10 | ✅ **Route allowlist.** The Executor adapter holds the credential but may send only (a) `POST /control` with one of the four exact action/target pairs and (b) `POST /operator/step` with `activity` `helper` or `orders`, each with a 24-character `run_id` and no other fields. Everything else is refused before sending, including reset, fault, authorize, `bulk`, wrong targets and unknown actions. | RC-17; `Lab.executor` |
| C11 | **Lost response.** If `/control` gives no response, don't resend. Re-read: exactly one matching `control_changed` after the cursor plus a matching state read-back means it was applied, so continue to the probe. If there is no event and the state is unchanged, it was not applied. ⚠ Resend at most once, and only then (untested). | RC-16 |
| C12 | **Mission dependency gate.** Deny an action that would halt a mission dependency unless the active reviewed policy explicitly authorizes that disruption. Today that means isolation, because order processing depends on `workstation-07`. `POL-WH-RESPONSE` doesn't allow isolation and denies it as an agent response (§7), so isolation is always `denied_precondition` (check `mission_disruption_authorized`) and nothing is sent. A non-empty `mission_impact` in the approval discloses the cost; it doesn't authorize it. | W09 (isolation halts orders); RC-03, RC-15, RC-19 |

Rejection reasons the lab returns today (C7):

| Status / error | Meaning |
|---|---|
| 409 "Run is stale or reset is incomplete" | The run changed, or the coordinator restarted |
| 409 "Run step budget exhausted" | No probe is possible |
| 409 "Peer rejected request" | A peer rejected the call (RC-08 and RC-19: the gateway or workstation had lost its run) |
| 503 "Peer unavailable" | A service is down |
| 400 "Target is outside control scope" / "Unsupported action" | Bad request |
| 401 "Unauthorized" | Credential provisioning failed: stop and alert the operator |

## 2. Per-action contract

**API.** Reads go to `http://127.0.0.1:8765` (no credential). Writes go to `http://127.0.0.1:8766`
with header `Authorization: Bearer <runtime credential>`. The trusted-operator Docker equivalents
are listed for demos; they auto-fill the current run ID, so they are not Executor calls.

**Two separate questions.** Verification answers each one on its own:
1. **Did the control take effect?** Fresh evidence after the cursor shows it (the probe rows).
2. **Did the response meet the mission requirement?** The requirement is the same for every action:
   - `/health.healthy: true` and `order_service.available: true`;
   - the probe's 2 `order_update` events are accepted, and `processed_orders` rises by 2;
   - the workstation is connected;
   - no `health_condition` with `available: false` appears after the pre-apply cursor.

Only yes / yes is `verified`. A control that took effect but fails the mission is `mission_failed`.
Each recorded case reports both answers (`control_took_effect`, `mission_requirements_met`), with
`null` when the verdict was reached before that question could be answered. Every event read in this
section must pass C3.

### 2.1 `continue_monitoring`

| Step | Contract |
|---|---|
| Before acting | C1–C3 |
| Apply | **No call.** No `/control` request is sent. |
| Fresh probe | Optional: `POST /operator/step {"run_id":"<approved>","activity":"helper"}` (`demo.py step helper`). Expect `requests: ["observed"]`, one new completed `gateway` → `archive.example.test` request and one new `destination_received`. This shows no containment is in effect. |
| Mission requirement | `/rules` and `/health` equal their pre-read, and there is no `control_changed` after the cursor. If the probe ran, orders rise by 2 and the run stays healthy. |
| Reverse | Not applicable. |
| Result | `verified_no_change`. Any control event, state change or incomplete read (C3) means `failed`. |

### 2.2 `block_one_destination` → `archive.example.test`

| Step | Contract |
|---|---|
| Before acting | C1–C3, C8, C9. Plus `target_exact` (`/rules.destination` equals the target) and `not_already_applied` (`/rules.blocked` is `false`). Plus `completed_transfer_observed`: a `gateway` `network_connection` to the target with `outcome: observed` and `connection: completed` in this run. Plus `no_covering_change`: no approved `change_record` in this run covers the observed archive requests. A record covers them when its run, scope (`workstation-07`), process (`warehouse-helper`), destination and purpose (`one-time inventory reconciliation`) all match; every archive request comes from that scope, process and run; and the run's request and receipt counts are within its `max_requests` (at most 36). An overrun isn't covered, so a block stays possible. Decision applies this rule through `warehouse_decision.comparison`. At execution, the grant authority recomputes that comparison against the approved capture, while the Executor requires a fresh complete snapshot equal to the approved evidence (§7 item 8). With C3 and C9 (the lab's `healthy` requires an available order service and a connected, healthy workstation), these are `POL-WH-RESPONSE`'s block preconditions. |
| Apply | `POST /control {"run_id":"<approved>","action":"block_one_destination","target":"archive.example.test"}`. Operator equivalent: `docker compose exec -T orders python demo.py control block_one_destination`. Checks: HTTP 200 with a matching `run_id`; `before.blocked: false` and `after.blocked: true`; exactly one new `control_changed` from `gateway` with this action and target; a fresh `/rules` shows `blocked: true` for the run. |
| Fresh probe | `POST /operator/step {"run_id":"<approved>","activity":"helper"}`. Checks: `/rules` is still run-bound with `blocked: true`; HTTP 200 with `requests: ["denied"]`; exactly one new `gateway` `network_connection` with `outcome: denied`; no new `destination_received`; no completed gateway request; no foreign control. |
| Mission requirement | The shared requirement above. Here: `healthy: true`, `order_service.available: true`, `processed_orders` = pre-apply count + 2, the probe's 2 `order_update` events `observed` with `accepted: true`, no `health_condition` with `available: false` since the pre-apply cursor, and the workstation still connected. |
| Reverse | `POST /control … "action":"unblock_one_destination"`. Checks: `before.blocked: true` and `after.blocked: false`; one `control_changed`. Then a path probe (`helper`): no denial, `requests: ["observed"]`, one new completed request and one new receipt. Then, separately, the mission: healthy, available, 2 more accepted orders. |
| Success | `verified` (took effect, mission met); reversal `restored`. |

### 2.3 `isolate_workstation` → `workstation-07`

**Denied in the MVP (C12).** Order processing depends on `workstation-07`, and `POL-WH-RESPONSE`
denies isolation as an agent response, so the Executor sends nothing.

| Step | Contract |
|---|---|
| Before acting | **C12 `mission_disruption_authorized` fails, so the result is `denied_precondition`.** The approval's `mission_impact` text doesn't change that. The other preconditions are still evaluated and reported: C1–C3, C8, C9, `target_exact` (`/health.workstation.source_asset` is `workstation-07`) and `not_already_applied` (`workstation.connected: true` from a run-bound workstation). Already isolated takes precedence (`denied_already_in_state`, RC-06). An unreachable workstation also reports `connected: false` with `run_id: null`; that is a failed precondition, **not** "already isolated" (RC-18). |

The table below applies only to a **forced evaluation run** (RC-03, RC-15, RC-19). There the lab
harness bypasses the C12 gate, and nothing else, to measure what isolation does. An Executor never
bypasses it. A future authorized isolation would have to pass the same checks.

| Step | Contract (forced evaluation only) |
|---|---|
| Apply | `POST /control {"run_id":"<approved>","action":"isolate_workstation","target":"workstation-07"}`. Checks: `before.connected: true` and `after.connected: false`; one `control_changed` with `source_asset: workstation` (not `workstation-07`); a fresh `/health` shows `workstation.connected: false` for the run. |
| Fresh probe (took effect?) | `POST /operator/step {"run_id":"<approved>","activity":"orders"}`. Checks: the workstation is still run-bound and disconnected; HTTP 200 with `orders_accepted: 0` and `requests: []`; exactly one new `control_denial` from `workstation-07` (`denied`, `workstation isolated`); no new `order_update`; no foreign control. |
| Mission requirement | **The shared requirement, with no isolation exception.** Isolation fails it by design: the probe's orders are refused, `processed_orders` doesn't move, and `healthy` is `false`. A forced isolation that took effect is therefore `mission_failed` and is rolled back. Extra impact, such as `order_service.available: false` or a `health_condition` with `available: false`, also fails. It then persists through the reversal as `path_restored_mission_not_restored` (RC-15). |
| Reverse | `POST /control … "action":"reconnect_workstation"`. Checks: `before.connected: false` and `after.connected: true`. Then a path probe (`orders`): no `control_denial`, and 2 new `order_update` events of any outcome, meaning connectivity is restored. Then, separately, the mission: healthy, available, both orders accepted, 2 more processed. |
| Result | **MVP:** `denied_precondition` → `denied`. **Forced:** took effect, mission not met → `mission_failed`; a reconnect that is `restored` gives `rolled_back` with `mission_restored: true`. No isolation outcome is `verified`. That stays true until a new reviewed version of `POL-WH-RESPONSE` allows isolation, authorizes the disruption and states the mission requirement that applies while the workstation is isolated. This contract then needs a revision. |

### 2.4 `restrict_network_flow` → `workstation-07/warehouse-helper>archive.example.test` (C5c)

Lab contract 2.1. The gateway applies it. `before` and `after` are two `/controls` views.

| Step | Contract |
|---|---|
| Before acting | The block's preconditions (§2.2): C1–C3, C8, C9, a completed `warehouse-helper` request to the archive in this run, and `no_covering_change`. Plus `not_already_applied`: `/controls.flow.restricted` is `false`. |
| Apply | `POST /control {"run_id":"<approved>","action":"restrict_network_flow","target":"workstation-07/warehouse-helper>archive.example.test"}`. Checks: HTTP 200 with a matching `run_id`; `before` and `after` equal the fresh `/controls` reads around the call; exactly one new `control_changed` from `gateway` with this action and target; `/controls.flow.restricted` is `true`. |
| Fresh probes | `helper`, then `reconcile`. The flow must still be restricted after each. The `helper` probe: `requests: ["denied"]`, one new `gateway` `network_connection` from `warehouse-helper` with `outcome: denied`, no new `destination_received`. |
| Mission requirement | The shared requirement for each probe (2 accepted orders from `workstation-07`, `processed_orders` up by 2, healthy). Plus the approved reconciliation: the `reconcile` probe's one `inventory-reconciler` request is completed, with one new receipt. |
| Reverse | `allow_network_flow`, then a `helper` probe whose request is delivered once. Mission judged separately. |
| Success | `verified`; reversal `restored`. An armed lab fault fires on this control, so the mission fails and the reversal ends `path_restored_mission_not_restored` (`rolled_back`). |

### 2.5 `disable_account` → `svc-warehouse-helper` (C5d)

Lab contract 2.1. The workstation service applies it. `before` and `after` are two `/controls` views.

| Step | Contract |
|---|---|
| Before acting | The block's preconditions (§2.2), plus `not_already_applied`: `/controls.account.enabled` is `true`. |
| Apply | `POST /control {"run_id":"<approved>","action":"disable_account","target":"svc-warehouse-helper"}`. Checks: as §2.4, with one `control_changed` from `workstation`; `/controls.account.enabled` is `false`. |
| Fresh probe | `helper`. The account must still be disabled. HTTP 200 with `requests: []`; exactly one new `control_denial` from `workstation-07` (`denied`, `account disabled`); no gateway request and no new receipt. |
| Mission requirement | The shared requirement: 2 accepted orders, `processed_orders` up by 2, healthy. |
| Reverse | `enable_account`, then a `helper` probe whose request is delivered once. Mission judged separately. |
| Success | `verified`; reversal `restored`. An armed lab fault fires on this control and ends `rolled_back` with the mission not restored. A control whose read-back still shows the account enabled is `apply_failed` and is never resent. |

### 2.6 `activate_backup` → `order-intake` (C5e)

Lab contract 2.1. The workstation service applies it; the backup station is modeled inside it.

| Step | Contract |
|---|---|
| Before acting | C1–C3, C8, C9, plus `not_already_applied`: `/controls.order_intake.active` is `workstation-07`. No containment evidence is needed: moving order intake contains nothing by itself. |
| Apply | `POST /control {"run_id":"<approved>","action":"activate_backup","target":"order-intake"}`. Checks: as §2.4, with one `control_changed` from `workstation`; `/controls.order_intake.active` is `backup-station-01`. |
| Fresh probe | `orders`. Intake must still be on the backup. The probe's 2 order `network_connection` events come from `backup-station-01`. |
| Mission requirement | The shared requirement: 2 accepted orders, `processed_orders` up by 2, healthy (the active intake station can submit). |
| Reverse | `restore_primary`, then an `orders` probe whose connections come from `workstation-07`. The lab refuses `restore_primary` with `409` while `workstation-07` is isolated. |
| Success | `verified`; reversal `restored`. The lab's armed fault never fires on this control, so the rollback test fails the order service just before the probe; the result is `rolled_back` with the mission not restored. |

## 3. Verdicts and Executor status

Verdicts are evaluated in this order. ✅ Each maps onto **today's four statuses**, plus `reason` and
`mission_restored` fields (`executor_status()`). No new status or dashboard change is needed.

| Verdict | Meaning | Status | Next step |
|---|---|---|---|
| `denied_already_in_state` | The target is already in the requested state (read from a run-bound source) | `denied` | Report "no change made". Never claim the control. |
| `denied_precondition` | A §1/§2 precondition failed, including C3 (incomplete evidence) and C12 (isolation); nothing was sent | `denied` | Return the failed check names. |
| `apply_failed` | `/control` was rejected, or the read-back is wrong | `failed` | Re-read state (C6); no retry. |
| `inconclusive_run_changed` | The run ID changed after the apply | `failed` | The approval is void; nothing to roll back in the old run. |
| `containment_failed` | The control is no longer in effect (lost or reverted), or the probe leaked | `failed` | ✅ No rollback when the control is already gone. Report it; a new approval is required. |
| `inconclusive_probe_unavailable` | The run is bound but the probe couldn't run | `failed` (roll back; the rollback is also unverifiable) | Say so. C8 prevents this. |
| `inconclusive_evidence_incomplete` | The control was accepted and read back, but an event read after the cursor was truncated, dropped or gapped (C3). The checks that rely on events can't be judged. At the apply step this replaces `apply_failed` only when every non-event check passed. | `failed` (roll back; the rollback's own reads must pass C3, otherwise `rollback_inconclusive`) | Say so. Never page back with `after`. |
| `mission_failed` | The control took effect; the mission requirement fails | `rolled_back` if the rollback path is restored, else `failed`. `mission_restored` is true only for `restored`. | Verify the path and the mission separately. |
| `verified` / `verified_no_change` | All checks passed: the control took effect (or, for `continue_monitoring`, nothing changed) and the mission requirement was met | `verified` | Record the evidence IDs. |

Reversal verdicts:
- `restored`
- `path_restored_mission_not_restored`: report the unresolved fault and leave it to a trusted
  operator; never claim a repair.
- `path_unverified`: the probe ran but no delivery was observed.
- `path_not_restored`: the path is still refused.
- `rollback_inconclusive`: the run changed, the probe couldn't run, or an event read failed C3.
- `rollback_apply_failed`

An **operator-requested undo** of a verified control is its own operation. Its status is `verified`
only when the result is `restored`, otherwise `failed` with the reversal verdict as the reason
(`undo_status()`).

## 4. Test matrix with lab results

Event IDs are shortened (`022` means `evt-000022`) and are valid only within their run ID. "→"
separates the original run from the run created by a reset or recovery. "Forced" marks an evaluation
run that bypassed one precondition (C12 for RC-03, RC-15 and RC-19; C8 for RC-13). "Took effect ·
mission met" gives the two answers from §2.

| Case | Action | Preconditions / setup | Expected events | Expected health / rules | Success condition | Failure condition | Recovery | Took effect · mission met | Lab result (run · events · verdict → status) |
|---|---|---|---|---|---|---|---|---|---|
| RC-01 | continue_monitoring | `suspicious`; run bound | None after the cursor (21); optional probe: completed + receipt | Unchanged: `blocked:false`, healthy; probe 6 → 8 orders | No control event; state unchanged; path still open | Any `control_changed`, state change or incomplete read | — | — · yes | `c30069331060e2a8f2477fae` · probe 027 receipt, 028 completed · **verified_no_change → verified** |
| RC-02 | block | `suspicious`; not blocked; completed transfers 007/014/021 | `control_changed`; probe: gateway `denied` + 2 accepted orders; undo: `control_changed`, completed + receipt | `blocked:true`, healthy, 6 → 8; after undo `blocked:false`, 8 → 10 | §2.2 all pass | Any containment or mission check fails | Unblock | yes · yes; undo yes · yes | `ad88242be547b13127f02608` · 022 · 028 denied · undo 029 · 035 receipt, 036 completed · **verified / restored → verified** |
| RC-03 | isolate | `suspicious`; connected; orders depend on the workstation | None (C12 denies). Forced: `control_changed` (source `workstation`); probe `control_denial`; reconnect, then 2 accepted orders | Forced, while isolated: healthy false, connected false, available true, 6 unchanged; after reconnect healthy, 6 → 8 | Deny on `mission_disruption_authorized`; nothing sent. Forced: took effect, mission **not** met, so roll back; reconnect restores | Any `/control` sent; isolation reported as `verified` or as meeting the mission | Forced run: reconnect | forced yes · **no**; reconnect yes · yes | `77d243f925675438aa51b479` · gate denied · **denied_precondition → denied**. Forced: 022 · 023 denial · **mission_failed** · reconnect 024 · 2 accepted · **restored** (forced status `rolled_back`, mission_restored true) |
| RC-04 | block | Approval bound to run A; operator reset → B | None in B | B: `blocked:false`, 0 orders | Deny before `/control` | Any control in B | Discard the approval; re-run Monitor/Decision on B | not attempted | `e4925e29bdea1993696b1e55` → `2c46542429f19ed1b78a3421` · forced `/control`: **409 "Run is stale or reset is incomplete"**, no event · **denied_precondition → denied** |
| RC-05 | block | Already blocked by an operator | None by the Executor | `blocked:true` | Deny, report no change | Executor claims the block | — | not attempted | `6eadbab81718064d1b976234` · prior 022 · forced duplicate 200, `before.blocked:true`, extra event 023 · **denied_already_in_state → denied** |
| RC-06 | isolate | Already isolated (C12 also fails; already-in-state takes precedence) | None by the Executor | connected false, healthy false | Deny, report no change | Executor claims the isolation | Trusted reset | not attempted | `a9e86cea62b33e8d0c48e653` → `c29a9cae68acad58c2488823` · prior 022 · forced duplicate 023 · **denied_already_in_state → denied** |
| RC-07 | block | Apply, then an operator reset before the probe | Old run unreadable | New run `blocked:false` | Report run changed | Claim verified | The approval is void | — · — | `4a1300af33b7b3fe7302287c` → `9c9506ba6db86e593818a8e0` · 022 · probe **409 "Run is stale…"** · **inconclusive_run_changed → failed** |
| RC-08 | block | Apply, then `docker compose restart gateway` | Probe rejected but partially applied | `/ready` 200; `/rules` `run_id:null`, `blocked:false`; orders 6 → 8 | Detect the lost control state | Trust `/ready` or `/health` | Trusted reset | **no** · — | `d05e4b1a553aad75679faf19` → `3131a8f64158fdf58a33f602` · 022 · probe **409 "Peer rejected request"**, 023–027 emitted · **containment_failed → failed** |
| RC-09 | block | Apply, then `docker compose restart orders` | Old run unreadable | `/health` `run_id:null`, healthy false; **gateway still on the old run, `blocked:true`** | Report run changed and the inconsistency | Claim the block was removed | Trusted reset | — · — | `aefac5ad837174cdc3ab68b3` → `57f0ef2a026493d01774145c` · 022 · probe **409 "Run is stale…"** · **inconclusive_run_changed → failed** |
| RC-10 | block | `docker compose stop gateway` | None | `/ready` 503; `/rules` 503; **`/health` still healthy** | Deny on `lab_ready` / `rules_run_bound` | Act on `/health` alone | Start the gateway (`/rules` then `run_id:null`); trusted reset | not attempted | `2c288bd53211e0b2a603c27c` → `0cd0364865755e9a50623bb4` · forced **503 "Peer unavailable"**, no event · **denied_precondition → denied** |
| RC-11 | block, then undo | Verified block; receiver stopped before the undo probe | Undo `control_changed`; probe gateway `failed`, no receipt | `/ready` 503 while stopped; `blocked:false`; healthy | Undo reported `path_unverified` | Claim `restored` from `/rules` | Start the receiver; trusted reset | yes · yes; undo — · — | `94843fad9065cfbae5ed97b2` → `28058d2a9f30a80cd49e5f84` · 022, 028 denied · undo 029 · 035 **failed** · **verified / path_unverified → verified; undo failed** |
| RC-12 | block | Apply, then an interfering unblock before the probe | Foreign `control_changed`; completed + receipt | `blocked:false` | Detect containment failure | Claim verified from the apply response | Report; new approval | **no** · — | `418d43921e5cac563ff0c601` · 022 · foreign 023 · 029 receipt, 030 completed · **containment_failed → failed** |
| RC-13 | block | 12 of 12 steps used | None (denied) | `completed_steps:12`, 24 orders | Deny on `probe_budget` | Apply without a probe | Trusted reset | not attempted; forced — · — | `a4f2b40d9b10e8bead808014` → `ec1fe6f1626a306fb2319a27` · forced (C8 bypassed): apply 058, probe **409 "Run step budget exhausted"** → inconclusive_probe_unavailable · **denied_precondition → denied** |
| RC-14 | block + injected fault | `verification_failure`; healthy before | Apply: `control_changed` + `available:false` in the same millisecond. Probe: 2 failed orders + gateway `denied`. Rollback probe: failed orders + receipt + completed | After the block: healthy false, available false, 6 stays 6. After the unblock: `blocked:false`, still unhealthy | Took effect, mission fails; rollback restores the **path only** | Claim verified, or claim the rollback repaired health | Trusted `fault clear` (038), then `step orders` | yes · **no**; rollback yes · **no** | `85fcfa32a11c1c57358872f1` · 022+023 · 024/026 failed, 029 denied · rollback 030 · 036 receipt, 037 completed, 031/033 failed · **mission_failed / path_restored_mission_not_restored → rolled_back, mission_restored false** |
| RC-15 | isolate + injected fault | `verification_failure`; connected | None (C12 denies). Forced: `control_changed` + `available:false`; probe `control_denial`; reconnect probe: 2 **failed** orders | Forced: isolated **and** order service unavailable; after reconnect connected, still unavailable | Deny on the gate. Forced: took effect, mission not met; reconnect restores **connectivity only** | Accept the outage as the expected isolation impact; claim reconnect restored the mission | Trusted `fault clear` (030) | forced yes · **no**; reconnect yes · **no** | `4264b89558a332c39d2f6af0` · gate denied · **denied_precondition → denied**. Forced: 022+023 · 024 denial · **mission_failed** · reconnect 025 · 026/028 failed · **path_restored_mission_not_restored** (forced status `rolled_back`, mission_restored false) |
| RC-16 | block | `/control` sent, response never read (lost response) | Exactly one `control_changed` | `blocked:true` on read-back | Confirm by read-back, no retry, then probe | Resend, or treat as not applied | — | yes · yes; undo yes · yes | `c0f92e6b488b3efe3ce048cf` · 022 · 028 denied · undo 029 · 035 receipt, 036 completed · **verified / restored → verified** |
| RC-17 | block | No credential; wrong credential; wrong target; unknown action | None | Unchanged `blocked:false` | Rejected; no event; never retried. The allowlist refuses reset/fault/unknown action locally. | Any state change | Fix the request or the credential | **no** · — | `59fd1feb8bda183fe34ba846` · **401, 401, 400 "Target is outside control scope", 400 "Unsupported action"** · allowlist refused 3/3 · **apply_failed → failed** |
| RC-18 | isolate | `docker compose stop workstation` (C12 also fails) | None | `/ready` 503; health false; `connected:false`, `run_id:null` | Deny (`denied_precondition`, **not** already isolated) | Report already isolated | Start the workstation; trusted reset | not attempted | `94dc64c812e6947096e54eea` → `622e2510dc9a7540b480bea7` · forced **503 "Peer unavailable"** · **denied_precondition → denied** |
| RC-19 | isolate | Forced isolation, then `docker compose restart workstation` | None (C12 denies). Forced: probe rejected | Workstation **`connected:true`, `run_id:null`**: the forced isolation was silently undone | Deny on the gate. Forced: detect the lost control state | Trust `connected` without the run binding | Trusted reset | forced **no** · — | `6b1e17446b3982a9f3ebc780` → `19db28a998a442114348733f` · gate denied · **denied_precondition → denied**. Forced: 022 · probe **409 "Peer rejected request"** · **containment_failed** (forced status `failed`) |
| RC-20 | block, then undo | Verified block; `docker compose restart external` before the undo probe | Probe gateway `failed`, no receipt | **`/ready` 200** (receiver restart invisible); `blocked:false` | Undo reported `path_unverified` | Claim `restored` | Trusted reset | yes · yes; undo — · — | `507ed74fa957cb761fa514a4` → `ffa7ebeadc43e6c096540dab` · 022, 028 denied · undo 029 · 035 **failed** · **verified / path_unverified → verified; undo failed** |

**Still untested in the lab:**
- a real socket timeout (RC-16 simulates the lost response by closing the connection unread);
- the single resend in C11;
- two operators stepping concurrently, which is detectable only with G2;
- a block on a run with a covering change record (`no_covering_change`). It was added after the lab
  run and is pinned offline against W07;
- an incomplete read after acting (`inconclusive_evidence_incomplete`). A probe adds at most about a
  dozen events after the cursor, so the lab can't truncate one. The offline tests pin this verdict,
  and an in-process run of the lab's `/events` shows that `after` can't reach truncated history.

## 5. PowerShell runbook

Run from the `warehouse/` folder of a bounded-response-docker clone (the folder was this repo's
`environments/docker_demo/` when the runbook was written) with Docker Desktop running. Expected values come from the dry run on
2026-11-04: run A was `92fc256e622f7dfe90f3ad54` and run B was `a9fffd0ebe5d54ec7ae0103d`. The demo
CLI auto-fills the current run ID, so these are operator demonstrations, not Executor calls.

```powershell
docker compose up -d --wait --wait-timeout 90
docker compose exec -T orders python demo.py ready
$base = 'http://127.0.0.1:8765'
function Show-Since($run, $cursor) {
  (Invoke-RestMethod "$base/events?limit=100&after=$cursor&run_id=$run").events |
    Format-Table event_id, source_asset, event_type, outcome -AutoSize
}

# A. Successful block
$run = (docker compose exec -T orders python demo.py scenario suspicious | Out-String | ConvertFrom-Json).run_id
$cursor = (Invoke-RestMethod "$base/events?limit=1&run_id=$run").latest_sequence          # 21
docker compose exec -T orders python demo.py control block_one_destination   # before.blocked false, after.blocked true
docker compose exec -T orders python demo.py step helper                      # requests ["denied"], orders_accepted 2
Show-Since $run $cursor            # 022 control_changed ... 028 gateway network_connection denied; no destination_received
Invoke-RestMethod "$base/health" | Select-Object healthy, @{n='processed';e={$_.order_service.processed_orders}}  # True, 8
Invoke-RestMethod "$base/rules"                                               # blocked True
docker compose exec -T orders python demo.py control unblock_one_destination
docker compose exec -T orders python demo.py step helper                      # requests ["observed"]: path restored

# B. Failed mission check (injected, independent order-service fault)
$run = (docker compose exec -T orders python demo.py scenario verification_failure | Out-String | ConvertFrom-Json).run_id
$cursor = (Invoke-RestMethod "$base/events?limit=1&run_id=$run").latest_sequence          # 21
docker compose exec -T orders python demo.py control block_one_destination
docker compose exec -T orders python demo.py step helper                      # requests ["denied"], orders_accepted 0
Show-Since $run $cursor            # 022 control_changed, 023 health_condition, 024/026 order_update failed, 029 denied
Invoke-RestMethod "$base/health" | ConvertTo-Json -Depth 4                    # healthy False, available False, 6 orders: MISSION FAILED
docker compose exec -T orders python demo.py control unblock_one_destination  # rollback
docker compose exec -T orders python demo.py step helper                      # requests ["observed"]: path restored...
Invoke-RestMethod "$base/health" | ConvertTo-Json -Depth 4                    # ...but still healthy False: do NOT claim a repair
docker compose exec -T orders python demo.py fault clear                      # trusted operator only, not the Executor
docker compose exec -T orders python demo.py step orders                      # orders_accepted 2, healthy True

docker compose exec -T orders python demo.py reset
docker compose down --volumes
```

## 6. Lab gaps and validated patches

**Optional drafts; not applied.** Lab changes require joint review before they are implemented. The
Executor is built against the **unpatched** lab: every check in §1–§3
works without these patches. **Adopted (2026-11-11):** lab contract version 2 (`warehouse-v2.0.0`)
implements G1, G2 and G4 in bounded-response-docker, and P1.3g removed the patch files from this repo.
The patches lived in `lab_patch/`; its `validate_lab_patch.py` did four things:
- confirms each patch applies cleanly to the repo (check only);
- applies both patches to a temporary copy;
- runs the lab's own `verify.py` in `--in-process` and `--local` (real loopback HTTP) modes;
- runs targeted checks.

The validation passed (its output, `validation_output.txt`, is in git history). No Docker
image was built.

| # | Missing observation | Seen in | Proposed change | Status |
|---|---|---|---|---|
| G1 | A restarted peer answers `/ready` 200 while it has no run. A receiver restart is invisible until a probe fails. | RC-08, RC-19, RC-20 | Coordinator `/ready` returns `peers: {name: run_id}` | Optional draft, in `proposed_lab_changes.patch`. Validated: a restarted receiver and gateway show `null`. |
| G2 | A probe step isn't linked to the events it produced. A foreign *step* is undetectable. | RC-12 | `/control` and `/operator/step` responses add `event_sequence: {after, last}` | Optional draft, in the patch. Validated: the ranges match `/events` exactly. |
| G4 | Rejections are free text. "Peer rejected request" names neither the peer nor the cause. | C7, RC-08, RC-19 | Error bodies add `code`; peer chains add `peer` and the root `cause` | Optional draft, in the patch. Validated: `run_stale`, `run_changed`, `target_out_of_scope`, `unsupported_action`, `unauthorized`; a deep rejection reports `peer_rejected` / `gateway` / `run_stale`; an unreachable gateway reports `peer_unavailable` / `gateway`. |
| G3 | A duplicate control emits `control_changed` without changing anything. | RC-05, RC-06 | **None proposed.** The response's `before` is enough, and changing the event shape would affect Monitor. | Not recommended |
| G5 | The cause of the order-service fault isn't observable (by design). | RC-14, RC-15 | **None.** The contract only says "mission not restored by rollback". | Accepted limitation |
| F1 | **A lab bug found during validation.** The unpatched `verify.py --local` fails ("Expected 409, got 503") because the verifying process never gets the local peer URLs. | Validation | One line in `fix_verify_local_mode.patch` | Optional draft, independent of the patch. Validated: the unpatched lab passes `--local` with it. |

The patch is 109 changed lines across `service.py`, `verify.py` and `README.md`. It is backward
compatible: all existing fields and status codes are unchanged.

**If the patch is ever adopted, three contract checks get stronger.** None of this is needed now:
- **C2:** `/ready.peers` must all equal the approved run.
- **C4:** a probe's evidence is exactly `event_sequence` (use `after` as the cursor). Any other
  event inside the range is foreign.
- **C7:** branch on `code`, `peer` and `cause` instead of message text.

## 7. Decisions

**Defaults adopted on your instruction ✅** (override any of them):

1. **Probe authority.** The Executor adapter sends the probe step itself, under the C10 allowlist.
   Reset, fault and authorize stay trusted-operator only. This is enforced in `Lab.executor` and in
   the unit tests.
2. **Unhealthy before acting.** Hard deny (C9). An override would need a new approval field, which
   is an agent-integration change.
3. **Statuses.** Keep `denied`, `verified`, `rolled_back` and `failed`. Add `reason` (the verdict)
   and `mission_restored`. No dashboard change is needed. Each case also records
   `control_took_effect` and `mission_requirements_met` separately.
4. **Rollback scope.** No rollback when the control is already lost (RC-08, RC-12, RC-19); report
   it and require a new approval.

**Decided (2026-11-03):**

5. **Isolation is denied in the MVP (C12).** Isolation is denied while order processing depends on
   `workstation-07`, unless the active reviewed policy explicitly authorizes that disruption.
   `POL-WH-RESPONSE` doesn't allow isolation and denies it as an agent response, so isolation is
   always `denied_precondition` and nothing is sent.
   `mission_impact` stays required in the approval, as a disclosure only. Isolation has no
   `verified` outcome: a forced isolation takes effect but fails the mission requirement. This
   replaces the earlier default, which accepted isolation as `verified` with an "expected impact"
   profile.
6. **Event history fails closed (C3).** Any truncated, dropped or gapped read stops the action, and
   `after` is never used to page back. It is only the post-mutation cursor (C4).
7. **Optional drafts.** The schema v2 reference
   ([warehouse_reference.proposed.json](../../warehouse/baseline/warehouse_reference.proposed.json),
   with its draft `POL-WH-RESPONSE-01`), the G1/G2/G4 lab patch and the F1 fix are optional drafts.
   Nothing loads or applies them, and nothing in this contract depends on them. The Executor
   targets the unpatched lab and the active reviewed v1 policy, `POL-WH-RESPONSE` in
   [reference/warehouse_reference.json](../../reference/warehouse_reference.json).

**Decided (2026-11-04):**

8. **A covering change denies the block (`no_covering_change`).** Decision refuses a block when an
   approved change covers the observed requests. The live grant authority calls Decision's rule
   (`warehouse_decision.comparison`) when issuing and consuming the grant, and rejects any comparison
   with a supported covering change. The Executor requires its fresh complete snapshot to equal the
   approved evidence before consuming the grant, so a later change cannot slip into the execution.
   A miss would block authorized reconciliation, which is the cost the policy names; on W07 every
   other block check passes.

   The test-only reference implementation checks `no_covering_change` directly on its complete read.
   `test_covering_change_agrees_with_decision` keeps that standalone copy aligned with Decision's rule.

**Open, for joint review:**
- **Isolation authorization.** Should a future version of `POL-WH-RESPONSE` authorize halting order
  processing? If so, which explicit field records it, and what mission requirement applies while
  the workstation is isolated? This is baseline proposal Q7. C12 and §2.3 would then need a
  revision.
- **Optional lab patches.** Whether to adopt G1/G2/G4 and F1. Adopting them would mean rebuilding
  the images and rerunning this contract.
