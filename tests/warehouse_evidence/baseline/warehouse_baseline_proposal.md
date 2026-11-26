# Warehouse baseline proposal

Version `0.1.0-proposal` · reviewed_on: **2026-11-12 (plan task P2.2b; see section 9)** · Status:
baseline proposal, with the review's answers to its open questions recorded in section 9. Nothing
here is loaded by `ReferenceStore`, Investigation, Response, MCP or the lab.

**Active reference.** Warehouse runs load
[reference/warehouse_reference.json](../../../reference/warehouse_reference.json) (schema v1, version
`0.4.0-reviewed`). Its response policy, `POL-WH-RESPONSE`, was reviewed for this synthetic demo on
2026-11-04, and plan task C4b extended it on 2026-11-13 to six response alternatives and their
reversals, with mission-dependency records. Its baseline, `BASE-WH-ORDERS`, keeps its provisional
wording (section 9), and this proposal is input to refining it. The matching reference data here,
[warehouse_reference.proposed.json](warehouse_reference.proposed.json), is an optional schema v2
draft. Its draft policy, `POL-WH-RESPONSE-01`, is superseded by `POL-WH-RESPONSE`.

Every conclusion below cites captured evidence in [../evidence](../evidence) by neutral run label
(W01–W09) and event ID. Event IDs are unique only within a run, so pair them with the run's
`run_id` from [manifest.json](../evidence/manifest.json).

## 1. Evidence base

| Label | Checkpoints | What the read APIs show (neutral) |
|---|---|---|
| W01–W05 | `01-initial` | Order activity only, three steps, captured five times |
| W06 | 5 | Helper process plus destination requests; then a block, a probe step, an unblock and another probe step |
| W07 | 1 (+ tail-5 view) | A change record followed by helper process starts and nine destination requests |
| W08 | 7 | The same opening as W06; then a block, order-service unavailability, failed orders, an unblock, an operator recovery event and accepted orders again |
| W09 | 5 | An empty run; then isolation, a denied step, reconnection and accepted orders |

All full views have `truncated: false` and `dropped_events: 0`. The predicted event counts in the
capture plan matched every checkpoint.

## 2. Repeatability (W01–W05)

**Identical across all five runs** (normalized digest `9b0a9b39acfb…`, computed without `run_id`,
`timestamp` and `detail.run_id`):

- **Events:** count (12), IDs (`evt-000001`–`evt-000012`), and type order (`order_update`, then
  `network_connection`, six times).
- **Event fields:** `source_asset`, `detail` (including the order IDs `order-01-0` … `order-03-1`),
  `outcome`, `user_id` and `workstation_id`.
- **`/health` and `/rules`:** `healthy: true`, 6 processed orders, 3 steps, connected, 0 dropped;
  `blocked: false`.

**Varies between runs:**

- `run_id`, which is random for each reset.
- Event timestamps (real UTC). The span from first to last event was 0.446–0.512 s. Events within an
  order pair are about 3 ms apart, and steps about 0.2 s apart, which is the CLI interval.

**Conclusion:** the order cadence, the process and destination set, and the health values are
deterministic in this lab. Use them as the routine baseline. Never use timestamps or `run_id` as
baseline features.

## 3. Proposed baseline conditions

| Condition | Proposed rule | Supporting fields | Observed in |
|---|---|---|---|
| **Process** | The only process observed in this modeled telemetry is `fulfillment-client`. No `process_start` events. | `events[].detail.process` where `event_type=network_connection` and `source_asset=workstation-07`; `event_type` | W01–W05 (all 6 connections); W09 `05` |
| **Destination** | The only destination is `order-service`. No `gateway` connections. No `destination_received`. | `events[].detail.destination`; `source_asset`; `event_type` | W01–W05 |
| **Order activity** | Each step has 2 `order_update` events with `outcome=observed` and `detail.accepted=true`. Each is followed by one `fulfillment-client` connection. IDs follow `order-NN-i`. `processed_orders = 2 × completed_steps`. | `detail.order_id`, `detail.accepted`, `outcome`; `/health.order_service.processed_orders`, `/health.workstation.completed_steps` | W01–W05 (6 = 2×3) |
| **Mission health** | `/health.healthy`, `order_service.available`, `workstation.connected` and `workstation.healthy` are all `true`. `workstation.run_id = run_id`. No `health_condition`, `control_denial` or `control_changed` events, and no failed `order_update`. | `/health` fields; `event_type`; `outcome` | W01–W05 |
| **Completeness** | A view supports an absence claim only if `truncated=false` and `latest_sequence` equals the returned count (with `after=0`). `run_id` must match across `/events`, `/health` and `/rules`. | `truncated`, `latest_sequence`, `dropped_events`, `run_id` | All full views; contrast: W07 tail-5 |
| **Control state** | `/rules.blocked=false` for `archive.example.test`. This is state, not activity evidence. | `/rules.destination`, `/rules.blocked` | W01–W05 |
| **Authorization context** | Treat a `change_record` as work-authorization evidence only when `source_asset=change-register`, `status=approved`, and `scope`, `process`, `destination` and `run_id` match what was observed, and observed requests do not exceed `max_requests`. | `detail.change_id`, `status`, `scope`, `process`, `destination`, `max_requests`, `run_id` | W07 `evt-000001` |

### How the contrast runs depart from the baseline

| Rule broken | Where (event IDs) |
|---|---|
| `process_start` present | W06 `evt-000005/012/019/027/034`; W07 `evt-000006/017/028`; W08 `evt-000005/012/019/028/035` |
| Destination other than `order-service`; `gateway` connections | W06 `evt-000007/014/021` (completed), `evt-000028` (denied), `evt-000036` (completed); W07 nine completed; W08 `evt-000029` (denied), `evt-000037` (completed) |
| `destination_received` present | W06 3 → 4; W07 9 (equal to `max_requests`); W08 3 → 4 |
| Failed `order_update`; health unhealthy | W08 `evt-000023` (`available:false`), `evt-000024/026/031/033` (failed); `processed_orders` stays at 6 while steps go from 3 to 5 |
| Connectivity broken; `control_denial` | W09 `evt-000001` (isolate), `evt-000002` (denied step), `/health.workstation.connected=false` |
| `control_changed` present | W06 `evt-000022/029`; W08 `evt-000022/030`; W09 `evt-000001/003` |

## 4. Mission dependencies

- **Order processing needs workstation-07 connectivity.** In W09 `02`–`03`, isolation set
  `workstation.connected=false` and `healthy=false`. The next step produced a `control_denial` and no
  orders.
- **Order processing does not need the gateway or the destination.** In W06 `03`, orders were still
  accepted and the run stayed healthy (6 → 8) while the destination was blocked.
- **The block in W08 is an exception.** Order-service became unavailable at the same millisecond as
  the block (`evt-000022`/`023`), and it stayed unavailable after the unblock (W08 `04`–`05`). It
  recovered only with an operator-side health event that had no `control_changed` (`evt-000038`).
  Together with W06, this is evidence that the outage was not produced by the block. The evidence
  alone cannot prove that, though (see A10).
- **Isolation costs more than a block.** Isolation halts order processing. A destination block did
  not affect it in W06.

## 5. Ambiguities and evidence gaps

| # | Ambiguity | Fields | Seen in | Consequence | Proposed resolution (for discussion) |
|---|---|---|---|---|---|
| A1 | `user_id` and `workstation_id` have the same values on every event, including events from `gateway`, `external`, `change-register` and `order-service`. | `user_id`, `workstation_id` | All runs | They name the subject, not the actor. They don't attribute activity to the operator account. | Adapter keeps them as the subject; actor stays `source_asset` |
| A2 | `command` always equals `event_type`. | `command` | All runs | Carries no extra information. | Ignore it in comparisons |
| A3 | `process_start` is modeled (`detail.modeled: true`). It has no PID, parent, path or hash. | `detail.modeled` | W06, W07, W08 | It is application evidence, not kernel telemetry. | Say so in the reference limitations (done) |
| A4 | The gateway labels every forwarded request `process: warehouse-helper`. | gateway `detail.process` | W06, W07, W08 | The process name is assigned, not observed. It is consistent with the `process_start` events but doesn't confirm them. | Reference limitation (done) |
| A5 | A `fulfillment-client` connection reads `connection: completed` / `outcome: observed` even when its `order_update` failed. | `detail.connection`, `outcome` | W08 `evt-000025/027/032/034` | Connection success is not business success. | Use `order_update` outcome and `/health` |
| A6 | Events are stamped in completion order: an `order_update` comes before its connection, and a `destination_received` comes before the `gateway` event that caused it. | `event_id`, `timestamp` | All runs | Sequence is not the order in which things started. Don't infer causality from adjacency. | Document this; correlate by group |
| A7 | `destination_received.request_number` is a per-run receiver counter. It has no link to a gateway event ID. | `detail.request_number` | W06, W07, W08 | Receipts and requests can be correlated only by count and adjacency. | Ask whether the lab could add a request reference |
| A8 | The change record has no approver, no expiry and no time window. Its `user_id` is the subject account. It doesn't say whether `max_requests` counts completed requests, receipts or attempts. Helper `approved_status` stays `unknown` despite the record. | `change_record.detail`; `process_start.detail.approved_status` | W07 | Response has to reconcile the record against what was observed. Ownership and approver can't be confirmed from events. | Open question Q3 |
| A9 | The change record is `evt-000001`, the first event in the run. | `event_id` | W07; W07 tail-5 | Any tail view drops it, so a partial view looks unauthorized. | `BEH-WH-INCOMPLETE-VIEW-01`; read the full view |
| A10 | `health_condition available:false` has the same millisecond timestamp as the block. | `timestamp`, `event_type` | W08 `evt-000022/023` | Timing suggests the block caused it, while the asset dependency and W06 suggest it didn't. The events can't settle it. | `BEH-WH-POST-RESPONSE-HEALTH-01`: report it as a failed mission check |
| A11 | `/health` and `/rules` carry no timestamp. `health_condition` events appear only on transitions, so routine runs have none. | `/health`, `/rules` | All runs | Health is known only at read time. A missing health event is not evidence of health. | Open question Q1 |
| A12 | There is no step event. Steps can be inferred only from `order_id` and `completed_steps`. A denied step is still counted. | `detail.order_id`, `completed_steps` | W09 `03` (steps=1, 0 orders); W09 `05` (`order-02-*`) | `processed_orders = 2 × completed_steps` holds only while connected and fault-free. | Open question Q2 |
| A13 | `control_changed` for isolation uses `source_asset: workstation`, not `workstation-07`. Neither control event names an actor or an approval reference. | `source_asset`, `detail` | W09 `evt-000001/003`; W06 / W08 | An asset alias is needed. Control events can't be tied to an approval. | Alias recorded in the draft reference; approval binding belongs to the Executor |
| A14 | `/events` returns only the newest `limit` events (at most 100) after `after`. `after` selects newer events, so no cursor can reach older ones. Steps alone can produce up to 133 events, and response controls and recovery events have no budget, so a run can exceed the read cap and also the 256-event retention. | `truncated`, `latest_sequence`, `dropped_events` | All runs (the largest had 42 events); W07 tail-5 | Once a read is truncated or `dropped_events` is above zero, the missing events can't be recovered. | Treat such a view as permanently incomplete, never as a gap to page through |
| A15 | Before any response, W08 and W06 can't be told apart (same normalized digest). | all | W06 `01`, W08 `01` | Pre-response conclusions must be the same for both. The difference shows up only in post-response verification. | Matrix rows (eval side) |

## 6. Mapping to reference schema v1

`ReferenceStore` validates schema v1 only, so this draft is standalone on purpose. The active
warehouse reference stayed on v1. `reference_store.py` now also accepts `expected_orders_per_step`
in place of `usual_report_count`, and `BASE-WH-ORDERS` gives `known_destination` a descriptive
address. The v2 column below is an optional draft.

| v1 field | Warehouse fit | Proposed v2 field |
|---|---|---|
| `assets` kinds: exactly one each of `user`, `workstation`, `business_service` | Too narrow. The warehouse also has a gateway, a change register and a destination. | Allow `network_service`, `authorization_source`, `destination`; add optional `aliases` and `established` |
| `baselines[].workflow` | Fits | Unchanged |
| `baselines[].usual_report_count` | Doesn't fit (no reports). v1 now also accepts `expected_orders_per_step`. | `order_cadence.orders_per_step` |
| `baselines[].known_destination {name, address}` | No address exists for Docker-internal names. `BASE-WH-ORDERS` uses a descriptive address. | `routine_destinations` (names) |
| none | — | `routine_processes`, `mission_health`, `absent_event_types`, `absent_patterns`, `evidence_fields`, `observed_in` |
| `behavior_guides[]` | Fits | Unchanged |
| `response_policies[]` | Fits | Optional `action_targets`, `rollback_actions` |
| top level | — | `schema_status`, `derived_from` |

The draft keeps v1's per-string limit (≤240 characters) and per-list limit (≤12 items), so a future
loader can apply the same bounds.

## 7. Comparison with the earlier draft (`stash@{0}`, `0.2.0-draft`)

This proposal was derived from the captures first and then compared with that draft.

**Agrees:**

- the routine process is `fulfillment-client` and the destination is `order-service`;
- zero process starts, zero other-destination requests and zero failed orders;
- the mission-health booleans;
- gateway-assigned process attribution;
- `approved_status` stays `unknown` despite a change record;
- a change record is not response authority;
- totals scale with steps.

**Adds, from the live captures:**

- **Evidence:** the per-step cadence and `processed = 2 × steps`; explicit JSON field paths; and the
  completeness conditions.
- **Ambiguities:** A5 (completed connection on a failed order), A6 (completion ordering), A10
  (same-millisecond timing), A12 (denied steps are counted), A13 (the `workstation` alias) and A15
  (W06 and W08 can't be told apart).
- **New reference records:** change-register and destination assets, two more behaviour guides
  (post-response health and incomplete view), and a draft response policy. The earlier draft had no
  policy.

**Changes:** `max_*` counters are replaced by `absent_event_types` and `absent_patterns`. That earlier
draft's `server_time` lab change is not assumed; it stays open as Q1.

## 8. Open questions for joint review

Questions 1–3, 6 and 7 were answered on 2026-11-12; section 9 holds the answers.

1. **Read timestamps.** *Answered (2026-11-12): no.* Should `/health` and `/rules` (and `/events`)
   carry a coordinator `server_time`, so readers can tie point-in-time state to the event timeline?
2. **Step events.** *Answered (2026-11-12): no; `event_sequence` covers the need.* Should the lab
   emit an explicit step event (`step_started` / `step_completed`, with outcome) rather than leaving
   steps to be inferred from `order_id`?
3. **Change records.** *Answered (2026-11-12): the record stays as it is.* Should the change record
   carry an approver, a validity window, and a definition of `max_requests` (completed requests or
   receipts)?
4. **Schema v2.** *Answered for now (2026-11-04).* The active reference keeps warehouse facts inside
   v1 by generalizing the baseline count (`expected_orders_per_step`, section 6). Adopting the v2
   shape later stays optional.
5. **Policy.** *Answered (2026-11-04).* Neither replace nor extend: warehouse runs use their own
   reviewed policy, `POL-WH-RESPONSE`, in a separate reference file. `POL-RESPONSE-01` stays the
   reporting demo's policy. The draft `POL-WH-RESPONSE-01` is optional and not loaded.
6. **Probe steps.** *Answered (2026-11-12): yes.* Is the trusted-harness probe step after a control
   part of the Executor verification contract? The lab README says yes. The evidence shows a probe is
   the only way to observe a fresh denial. The response verification contract adopts this as a
   default (its §7 item 1); joint review can still override it.
7. **Isolation authorization.** *Answered (2026-11-12): never by a policy field; only after order
   intake has moved to the backup.* Order processing depends on workstation-07 (section 4), so
   isolation halts it. `POL-WH-RESPONSE` settles the MVP: it doesn't allow isolation and denies it as
   an agent response. A non-empty `mission_impact` in an approval describes the cost; it does not
   authorize it. Still open: should a future version of `POL-WH-RESPONSE` authorize that disruption?
   If so, which explicit field records it, and what mission requirement applies while the
   workstation is isolated?

## 9. Review record (2026-11-12, plan task P2.2b)

**Who decided.** Person A recorded these answers while carrying out both people's plan tasks on
the `andrew-changes` branch. They are revision 4's proposals, adopted unchanged. Person B confirms
them by approving that branch's pull request; until then they stand as A's decision, like
decisions D5–D7 in the plan.

**`BASE-WH-ORDERS`.** Reviewed against W01–W05 (section 2) and accepted without a change to its
rules: two order updates per step, `order-service` as the only routine destination, and
`fulfillment-client` as the only routine process. It keeps its "provisional" wording in
model-visible text on purpose. It describes one small fixed lab, and that wording keeps a model
from treating a departure from it as proof of anything. Plan task C4b repointed its one limitation
that named the lab's retired README at its old location in this repository, and adds the mission-dependency
records that section 4 calls for.

| # | Question | Answer | What it changes |
|---|---|---|---|
| Q1 | Read timestamps | **No.** `/health`, `/rules` and the new `/controls` stay without a server time. | Nothing in the lab. The agent keeps tying state to the timeline the way it already does: it reads `/events`, then the state routes, then `/events` again, refuses a capture whose two event reads differ, and binds all of it into one evidence digest (`WarehouseEvidence.capture` and `is_current`). A missing `health_condition` event is still not evidence of health (A11). |
| Q2 | Step events | **No explicit step event.** Lab contract version 2 closed the Executor's side of this (gap G2): a step or control response carries `event_sequence`, the exact range of events it produced, and the Executor judges a probe only by that range. | Investigation and Response still infer steps from `order_id` and `completed_steps`. `processed_orders = 2 × completed_steps` holds only while the active intake station can submit and no order fault is active (A12). |
| Q3 | Change records | **The record stays as it is**: the single fixed record, with no approver and no validity window. `max_requests` bounds both counts: neither the archive requests nor the receipts in the run may exceed it. | Nothing in the lab. That stricter reading is what `warehouse_response.comparison` already checks (`request_bound`). The policy keeps saying that a record is work evidence, not independently authenticated approval, and A8's limits stay. |
| Q6 | Probe steps | **Yes.** A bounded probe step after every control is part of the Executor verification contract. The Executor may send only the `helper`, `orders` and (lab 2.1.0) `reconcile` activities, only under the grant and through the trusted control path, and never `bulk`. | A control is refused before it starts unless the run has enough step budget left for its probes and its rollback. |
| Q7 | Isolation authorization | **No policy field ever authorizes halting order intake.** Isolation may be approved only while order intake is on the backup station (`/controls.order_intake.active` is `backup-station-01`), so the mission requirement still applies in full and is verified after the isolation: two orders accepted, from the backup, with health true. While intake is on `workstation-07`, isolation is refused under contract rule C12, whatever an approval's `mission_impact` says. | Decides plan task C5f: isolation becomes executable only behind that precondition (C4e, C5f). Section 4's "isolation costs more than a block" stays true: the backup must be activated, approved and verified first. |
