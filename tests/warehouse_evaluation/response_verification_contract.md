# Warehouse response verification contract (test material)

> **Test-only.** This file names lab scenarios and expected verdicts, so it stays under
> `tests/warehouse_evaluation/`. Keep it out of `warehouse/` and out of anything Monitor or Decision
> can read.

This is a definition of a successful, safe response in the Docker warehouse lab, written as checks
you can translate into deterministic Executor code. The test-only reference implementation is
[verify_response_contract.py](verify_response_contract.py); check names here match its functions.
[tests/test_response_contract.py](../test_response_contract.py) pins the rules offline: the
allowlist, verdict precedence, reversal verdicts and the status mapping.

**Lab result: 20 of 20 cases matched.** Captured 2026-11-04T06:04:54Z against commit `4a4cc13`.
The lab code is unchanged since `cb27139`, and the container code matches the working tree. Every
run ID, event, response and check is recorded in
[response_contract_results.json](response_contract_results.json) and summarized in
[response_contract_results.md](response_contract_results.md).

**What was not touched.** No agent integration file or lab file was modified, and no image was
rebuilt. The proposed lab changes exist only as validated patches (§6).

**Credential.** It stayed inside the `orders` container. A live comparison against the package
came back clean.

**Markers.** ✅ means a default I adopted that you can override (§7). ⚠ means something the
current lab can't measure (§6).

## 1. Rules for every action

| # | Rule | Why (lab evidence) |
|---|---|---|
| C1 | **Bind to the approval's run ID.** Every write sends the approval-bound `run_id`. Every evidence read uses `GET /events?…&run_id=<approved>`, which must return 200. `/health.run_id`, `/health.workstation.run_id` and `/rules.run_id` must all equal it. Never substitute the current run ID (the operator CLI does, which is one reason the Executor must not use it). | RC-04, RC-07, RC-09, RC-19 |
| C2 | **Lab ready.** `GET /ready` must return 200. `/health` stayed healthy while the gateway was stopped. ⚠ G1: `/ready` still returns 200 after a peer restarts. | RC-10, RC-11, RC-20 |
| C3 | **Complete evidence.** Require `truncated: false` and `dropped_events: 0`, paging with `after` if needed. | — |
| C4 | **Cursor.** Record `latest_sequence` before each mutation, and judge each step only by events with a higher sequence. ⚠ G2 | all |
| C5 | **No foreign controls.** Stop if a `control_changed` the Executor didn't issue appears after the cursor. | RC-12 (`evt-000023`) |
| C6 | **No blind retry.** A non-200 response or a missing response can have partial effects. Re-read `/rules` or `/health` and the events after the cursor before deciding anything. | RC-08 (409, yet 2 orders processed), RC-16 |
| C7 | **Classify rejections by status and error body, and never retry a 4xx.** ⚠ G4 | RC-04, RC-08, RC-10, RC-13, RC-17 |
| C8 | **Probe budget.** `/health.workstation.completed_steps ≤ 10` before a block or isolation, so both the probe and the rollback probe fit. | RC-13 |
| C9 | ✅ **Mission baseline.** `/health.healthy` must be `true` before a block or isolation; otherwise deny. | RC-06, RC-18 |
| C10 | ✅ **Route allowlist.** The Executor adapter holds the credential but may send only (a) `POST /control` with one of the four exact action/target pairs and (b) `POST /operator/step` with `activity` `helper` or `orders`, each with a 24-character `run_id` and no other fields. Everything else is refused before sending, including reset, fault, authorize, `bulk`, wrong targets and unknown actions. | RC-17; `Lab.executor` |
| C11 | **Lost response.** If `/control` gives no response, don't resend. Re-read: exactly one matching `control_changed` after the cursor plus a matching state read-back means it was applied, so continue to the probe. If there is no event and the state is unchanged, it was not applied. ⚠ Resend at most once, and only then (untested). | RC-16 |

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

### 2.1 `continue_monitoring`

| Step | Contract |
|---|---|
| Before acting | C1–C3 |
| Apply | **No call.** No `/control` request is sent. |
| Fresh probe | Optional: `POST /operator/step {"run_id":"<approved>","activity":"helper"}` (`demo.py step helper`). Expect `requests: ["observed"]`, one new completed `gateway` → `archive.example.test` request and one new `destination_received`. This shows no containment is in effect. |
| Mission impact | `/rules` and `/health` equal their pre-read, and there is no `control_changed` after the cursor. If the probe ran, orders rise by 2 and the run stays healthy. |
| Reverse | Not applicable. |
| Result | `verified_no_change`. Any control event or state change means `failed`. |

### 2.2 `block_one_destination` → `archive.example.test`

| Step | Contract |
|---|---|
| Before acting | C1–C3, C8, C9. Plus `target_exact` (`/rules.destination` equals the target) and `not_already_applied` (`/rules.blocked` is `false`). Plus `completed_transfer_observed`: a `gateway` `network_connection` to the target with `outcome: observed` and `connection: completed` in this run. |
| Apply | `POST /control {"run_id":"<approved>","action":"block_one_destination","target":"archive.example.test"}`. Operator equivalent: `docker compose exec -T orders python demo.py control block_one_destination`. Checks: HTTP 200 with a matching `run_id`; `before.blocked: false` and `after.blocked: true`; exactly one new `control_changed` from `gateway` with this action and target; a fresh `/rules` shows `blocked: true` for the run. |
| Fresh probe | `POST /operator/step {"run_id":"<approved>","activity":"helper"}`. Checks: `/rules` is still run-bound with `blocked: true`; HTTP 200 with `requests: ["denied"]`; exactly one new `gateway` `network_connection` with `outcome: denied`; no new `destination_received`; no completed gateway request; no foreign control. |
| Mission impact | `healthy: true` and `order_service.available: true`. `processed_orders` equals the pre-apply count + 2. The probe's 2 `order_update` events are `observed` with `accepted: true`. No `health_condition` with `available: false` since the pre-apply cursor. The workstation stays connected. |
| Reverse | `POST /control … "action":"unblock_one_destination"`. Checks: `before.blocked: true` and `after.blocked: false`; one `control_changed`. Then a path probe (`helper`): no denial, `requests: ["observed"]`, one new completed request and one new receipt. Then, separately, the mission: healthy, available, 2 more accepted orders. |
| Success | `verified`; reversal `restored`. |

### 2.3 `isolate_workstation` → `workstation-07`

| Step | Contract |
|---|---|
| Before acting | C1–C3, C8, C9. Plus `target_exact` (`/health.workstation.source_asset` is `workstation-07`) and `not_already_applied` (`workstation.connected: true` from a run-bound workstation). An unreachable workstation also reports `connected: false` with `run_id: null`; that is a failed precondition, **not** "already isolated" (RC-18). ✅ The approval must carry the existing non-empty `mission_impact`. The deterministic check is the impact profile below. |
| Apply | `POST /control {"run_id":"<approved>","action":"isolate_workstation","target":"workstation-07"}`. Checks: `before.connected: true` and `after.connected: false`; one `control_changed` with `source_asset: workstation` (not `workstation-07`); a fresh `/health` shows `workstation.connected: false` for the run. |
| Fresh probe | `POST /operator/step {"run_id":"<approved>","activity":"orders"}`. Checks: the workstation is still run-bound and disconnected; HTTP 200 with `orders_accepted: 0` and `requests: []`; exactly one new `control_denial` from `workstation-07` (`denied`, `workstation isolated`); no new `order_update`; no foreign control. |
| Mission impact | **Only the expected impact.** `healthy: false` with `workstation.connected: false` is the price of isolation. But `order_service.available` must stay `true`, `processed_orders` must not change, and no `health_condition` with `available: false` may appear. Any of those is an extra impact, so the result is `mission_failed`. |
| Reverse | `POST /control … "action":"reconnect_workstation"`. Checks: `before.connected: false` and `after.connected: true`. Then a path probe (`orders`): no `control_denial`, and 2 new `order_update` events of any outcome, meaning connectivity is restored. Then, separately, the mission: healthy, available, both orders accepted, 2 more processed. |
| Success | `verified` (with the expected impact); reversal `restored`. |

## 3. Verdicts and Executor status

Verdicts are evaluated in this order. ✅ Each maps onto **today's four statuses**, plus `reason` and
`mission_restored` fields (`executor_status()`). No new status or dashboard change is needed.

| Verdict | Meaning | Status | Next step |
|---|---|---|---|
| `denied_already_in_state` | The target is already in the requested state (read from a run-bound source) | `denied` | Report "no change made". Never claim the control. |
| `denied_precondition` | A §1/§2 precondition failed; nothing was sent | `denied` | Return the failed check names. |
| `apply_failed` | `/control` was rejected, or the read-back is wrong | `failed` | Re-read state (C6); no retry. |
| `inconclusive_run_changed` | The run ID changed after the apply | `failed` | The approval is void; nothing to roll back in the old run. |
| `containment_failed` | The control is no longer in effect (lost or reverted), or the probe leaked | `failed` | ✅ No rollback when the control is already gone. Report it; a new approval is required. |
| `inconclusive_probe_unavailable` | The run is bound but the probe couldn't run | `failed` (roll back; the rollback is also unverifiable) | Say so. C8 prevents this. |
| `mission_failed` | Containment holds; the mission check fails | `rolled_back` if the rollback path is restored, else `failed`. `mission_restored` is true only for `restored`. | Verify the path and the mission separately. |
| `verified` / `verified_no_change` | All checks passed | `verified` | Record the evidence IDs. |

Reversal verdicts:
- `restored`
- `path_restored_mission_not_restored`: report the unresolved fault and leave it to a trusted
  operator; never claim a repair.
- `path_unverified`: the probe ran but no delivery was observed.
- `path_not_restored`: the path is still refused.
- `rollback_inconclusive`
- `rollback_apply_failed`

An **operator-requested undo** of a verified control is its own operation. Its status is `verified`
only when the result is `restored`, otherwise `failed` with the reversal verdict as the reason
(`undo_status()`).

## 4. Test matrix with lab results

Event IDs are shortened (`022` means `evt-000022`) and are valid only within their run ID. "→"
separates the original run from the run created by a reset or recovery.

| Case | Action | Preconditions / setup | Expected events | Expected health / rules | Success condition | Failure condition | Recovery | Lab result (run · events · verdict → status) |
|---|---|---|---|---|---|---|---|---|
| RC-01 | continue_monitoring | `suspicious`; run bound | None after the cursor (21); optional probe: completed + receipt | Unchanged: `blocked:false`, healthy; probe 6 → 8 orders | No control event; state unchanged; path still open | Any `control_changed` or state change | — | `b02a1170f2bbb0fc72082c8c` · probe 027 receipt, 028 completed · **verified_no_change → verified** |
| RC-02 | block | `suspicious`; not blocked; completed transfers 007/014/021 | `control_changed`; probe: gateway `denied` + 2 accepted orders; undo: `control_changed`, completed + receipt | `blocked:true`, healthy, 6 → 8; after undo `blocked:false`, 8 → 10 | §2.2 all pass | Any containment or mission check fails | Unblock | `2c13e19d824f077eb1e2432a` · 022 · 028 denied · undo 029 · 035 receipt, 036 completed · **verified / restored → verified** |
| RC-03 | isolate | `suspicious`; connected | `control_changed` (source `workstation`); probe `control_denial`; reconnect then 2 accepted orders | Isolated: healthy false, connected false, available true, 6 unchanged; after reconnect healthy, 6 → 8 | Only the expected impact; reconnect restores orders | Order service unavailable or orders change while isolated | Reconnect | `38f8e886c171c507aa1574a1` · 022 · 023 denial · undo 024 · 2 accepted · **verified / restored → verified** |
| RC-04 | block | Approval bound to run A; operator reset → B | None in B | B: `blocked:false`, 0 orders | Deny before `/control` | Any control in B | Discard the approval; re-run Monitor/Decision on B | `317235c65f50b7bd293a31ca` → `1b2f3467eeaa1a091307d129` · forced `/control`: **409 "Run is stale or reset is incomplete"**, no event · **denied_precondition → denied** |
| RC-05 | block | Already blocked by an operator | None by the Executor | `blocked:true` | Deny, report no change | Executor claims the block | — | `54346c6c904e95424a2b168e` · prior 022 · forced duplicate 200, `before.blocked:true`, extra event 023 · **denied_already_in_state → denied** |
| RC-06 | isolate | Already isolated | None by the Executor | connected false, healthy false | Deny, report no change | Executor claims the isolation | Trusted reset | `74602e585e8ff61692b677ff` → `da69fd6ce2f2c24487ead08a` · prior 022 · forced duplicate 023 · **denied_already_in_state → denied** |
| RC-07 | block | Apply, then an operator reset before the probe | Old run unreadable | New run `blocked:false` | Report run changed | Claim verified | The approval is void | `621a9e43c008950bf0dbff11` → `8bf1bc560fa4744a70afe3b9` · 022 · probe **409 "Run is stale…"** · **inconclusive_run_changed → failed** |
| RC-08 | block | Apply, then `docker compose restart gateway` | Probe rejected but partially applied | `/ready` 200; `/rules` `run_id:null`, `blocked:false`; orders 6 → 8 | Detect the lost control state | Trust `/ready` or `/health` | Trusted reset | `4e0a151100cb9497d15c29a8` → `e34563eca6b6534966c14b5e` · 022 · probe **409 "Peer rejected request"**, 023–027 emitted · **containment_failed → failed** |
| RC-09 | block | Apply, then `docker compose restart orders` | Old run unreadable | `/health` `run_id:null`, healthy false; **gateway still on the old run, `blocked:true`** | Report run changed and the inconsistency | Claim the block was removed | Trusted reset | `3843a187919dbcfa939d2877` → `b2e41584d2056469cbbd7420` · 022 · probe **409 "Run is stale…"** · **inconclusive_run_changed → failed** |
| RC-10 | block | `docker compose stop gateway` | None | `/ready` 503; `/rules` 503; **`/health` still healthy** | Deny on `lab_ready` / `rules_run_bound` | Act on `/health` alone | Start the gateway (`/rules` then `run_id:null`); trusted reset | `8ed9c4b8fa5a696c81e466aa` → `2fa35910bf646fc886ee84e5` · forced **503 "Peer unavailable"**, no event · **denied_precondition → denied** |
| RC-11 | block, then undo | Verified block; receiver stopped before the undo probe | Undo `control_changed`; probe gateway `failed`, no receipt | `/ready` 503 while stopped; `blocked:false`; healthy | Undo reported `path_unverified` | Claim `restored` from `/rules` | Start the receiver; trusted reset | `dd1c621d82e06028c43538c8` → `68b72467de2cf30b33354e6f` · 022, 028 denied · undo 029 · 035 **failed** · **verified / path_unverified → verified; undo failed** |
| RC-12 | block | Apply, then an interfering unblock before the probe | Foreign `control_changed`; completed + receipt | `blocked:false` | Detect containment failure | Claim verified from the apply response | Report; new approval | `c6035a0c1b1785659b228230` · 022 · foreign 023 · 029 receipt, 030 completed · **containment_failed → failed** |
| RC-13 | block | 12 of 12 steps used | None (denied) | `completed_steps:12`, 24 orders | Deny on `probe_budget` | Apply without a probe | Trusted reset | `9040bbd7293297b2e2498cd3` → `735981d34cad8e36fb44049b` · forced: apply 058, probe **409 "Run step budget exhausted"** → inconclusive · **denied_precondition → denied** |
| RC-14 | block + injected fault | `verification_failure`; healthy before | Apply: `control_changed` + `available:false` in the same millisecond. Probe: 2 failed orders + gateway `denied`. Rollback probe: failed orders + receipt + completed | After the block: healthy false, available false, 6 stays 6. After the unblock: `blocked:false`, still unhealthy | Containment passes, mission fails; rollback restores the **path only** | Claim verified, or claim the rollback repaired health | Trusted `fault clear` (038), then `step orders` | `204d5ab8ac400c806021178d` · 022+023 · 024/026 failed, 029 denied · rollback 030 · 036 receipt, 037 completed, 031/033 failed · **mission_failed / path_restored_mission_not_restored → rolled_back, mission_restored false** |
| RC-15 | isolate + injected fault | `verification_failure` | Apply: `control_changed` + `available:false`. Probe `control_denial`. Reconnect probe: 2 **failed** orders | Isolated **and** order service unavailable; after reconnect connected, still unavailable | The extra impact is detected; reconnect restores **connectivity only** | Accept it as the expected isolation impact | Trusted `fault clear` (030) | `e46d0948011386a8aef44035` · 022+023 · 024 · rollback 025 · 026/028 failed · **mission_failed / path_restored_mission_not_restored → rolled_back, mission_restored false** |
| RC-16 | block | `/control` sent, response never read (lost response) | Exactly one `control_changed` | `blocked:true` on read-back | Confirm by read-back, no retry, then probe | Resend, or treat as not applied | — | `3bf759b67c5d76b19d14b9ee` · 022 · 028 denied · undo 029 · 035 receipt, 036 completed · **verified / restored → verified** |
| RC-17 | block | No credential; wrong credential; wrong target; unknown action | None | Unchanged `blocked:false` | Rejected; no event; never retried. The allowlist refuses reset/fault/unknown action locally. | Any state change | Fix the request or the credential | `8821acd12705c9c69df7eaa4` · **401, 401, 400 "Target is outside control scope", 400 "Unsupported action"** · allowlist refused 3/3 · **apply_failed → failed** |
| RC-18 | isolate | `docker compose stop workstation` | None | `/ready` 503; health false; `connected:false`, `run_id:null` | Deny (`denied_precondition`, **not** already isolated) | Report already isolated | Start the workstation; trusted reset | `a4dbeb08a2e938971e1a0b01` → `b4260dda5da3a1b5dac2a3b9` · forced **503 "Peer unavailable"** · **denied_precondition → denied** |
| RC-19 | isolate | Apply, then `docker compose restart workstation` | Probe rejected | Workstation **`connected:true`, `run_id:null`**: isolation silently undone | Detect the lost control state | Trust `connected` without the run binding | Trusted reset | `d7260dd731bf6d0c1ae99737` → `4ed97e7fd0fb340f496ae641` · 022 · probe **409 "Peer rejected request"** · **containment_failed → failed** |
| RC-20 | block, then undo | Verified block; `docker compose restart external` before the undo probe | Probe gateway `failed`, no receipt | **`/ready` 200** (receiver restart invisible); `blocked:false` | Undo reported `path_unverified` | Claim `restored` | Trusted reset | `ae661d515eda76640a663074` → `0d98746f660eaf984255fbd1` · 022, 028 denied · undo 029 · 035 **failed** · **verified / path_unverified → verified; undo failed** |

**Still untested:** a real socket timeout (RC-16 simulates the lost response by closing the
connection unread), the single resend in C11, and two operators stepping concurrently. The last one
is detectable only with G2.

## 5. PowerShell runbook

Run from the repository root with Docker Desktop running. Expected values come from the dry run on
2026-11-04: run A was `92fc256e622f7dfe90f3ad54` and run B was `a9fffd0ebe5d54ec7ae0103d`. The demo
CLI auto-fills the current run ID, so these are operator demonstrations, not Executor calls.

```powershell
Set-Location .\environments\docker_demo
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

**Not applied.** rainem owns the lab, and your instruction was to discuss lab changes before
implementing them. The patches live in [lab_patch/](lab_patch/).
[validate_lab_patch.py](lab_patch/validate_lab_patch.py) does four things:
- confirms each patch applies cleanly to the repo (check only);
- applies both patches to a temporary copy;
- runs the lab's own `verify.py` in `--in-process` and `--local` (real loopback HTTP) modes;
- runs targeted checks.

The validation passed. Output: [validation_output.txt](lab_patch/validation_output.txt). No Docker
image was built.

| # | Missing observation | Seen in | Proposed change | Status |
|---|---|---|---|---|
| G1 | A restarted peer answers `/ready` 200 while it has no run. A receiver restart is invisible until a probe fails. | RC-08, RC-19, RC-20 | Coordinator `/ready` returns `peers: {name: run_id}` | In `proposed_lab_changes.patch`. Validated: a restarted receiver and gateway show `null`. |
| G2 | A probe step isn't linked to the events it produced. A foreign *step* is undetectable. | RC-12 | `/control` and `/operator/step` responses add `event_sequence: {after, last}` | In the patch. Validated: the ranges match `/events` exactly. |
| G4 | Rejections are free text. "Peer rejected request" names neither the peer nor the cause. | C7, RC-08, RC-19 | Error bodies add `code`; peer chains add `peer` and the root `cause` | In the patch. Validated: `run_stale`, `run_changed`, `target_out_of_scope`, `unsupported_action`, `unauthorized`; a deep rejection reports `peer_rejected` / `gateway` / `run_stale`; an unreachable gateway reports `peer_unavailable` / `gateway`. |
| G3 | A duplicate control emits `control_changed` without changing anything. | RC-05, RC-06 | **None proposed.** The response's `before` is enough, and changing the event shape would affect Monitor. | Not recommended |
| G5 | The cause of the order-service fault isn't observable (by design). | RC-14, RC-15 | **None.** The contract only says "mission not restored by rollback". | Accepted limitation |
| F1 | **A lab bug found during validation.** The unpatched `verify.py --local` fails ("Expected 409, got 503") because the verifying process never gets the local peer URLs. | Validation | One line in `fix_verify_local_mode.patch` | Independent fix. Validated: the unpatched lab passes `--local` with it. |

The patch is 109 changed lines across `service.py`, `verify.py` and `README.md`. It is backward
compatible: all existing fields and status codes are unchanged.

**If the patch is adopted, three contract checks get stronger:**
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
3. **Isolation impact.** No new approval field. The existing non-empty `mission_impact` stays
   required. The Executor checks the isolation impact profile deterministically (§2.3).
4. **Statuses.** Keep `denied`, `verified`, `rolled_back` and `failed`. Add `reason` (the verdict)
   and `mission_restored`. No dashboard change is needed.
5. **Rollback scope.** No rollback when the control is already lost (RC-08, RC-12, RC-19); report
   it and require a new approval.

**Still yours to decide:**
- **G1/G2/G4 patch:** apply it with rainem's agreement, then rebuild the images and rerun this
  contract.
- **F1 fix:** apply it; it's independent of the patch.
