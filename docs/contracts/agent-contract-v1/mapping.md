# Mapping existing contracts onto the agent contract (O4c)

How the warehouse lab's contract 3.1 maps onto agent contract 1.0.0, through the adapter the lab
gains in `warehouse-v3.2.0` (O16a), where the two differ, and what the orders platform (P3, stretch)
would need. The warehouse keeps its own Python connector as well (decision D19), so the lab's
contract 3 doesn't change: the adapter translates.

## The warehouse lab, contract 3.1, through its adapter

The adapter is one more service in the lab's Compose project, built from the agent's adapter
template (`templates/adapter/`, O13b) with its own vendored `contract_kit`. It reads the
coordinator over the lab's internal network and serves the agent contract on its own loopback
port. It holds a scoped control identity inside the lab: the lab's own runtime credential never
leaves the lab, and the agent's control token is an operator-provisioned file both sides mount.

| Agent contract | Warehouse 3.1 | Translation |
| --- | --- | --- |
| `GET /ready` | `GET /ready` | `run_id` only when every peer agrees on it (else `null`, `ready: false`); `system` `warehouse`; `deployment_id` from the adapter's install; `contract_version` the agent contract's |
| `GET /capabilities` | The contract's action table | Fixed: the eleven actions with their exact targets, kinds and reversals; the probes `helper`, `reconcile` and `orders`; the event types; the `/metrics` series; the business functions of the reviewed reference's mission dependencies |
| `GET /events` | `GET /events?limit=100&after=N&order=oldest` | Events keep their `evt-NNNNNN` IDs, sequences and timestamps; `workstation_id` moves into `detail.host` (unless the detail has a `host`); an outcome outside the agent contract's reads `failed`; a `control_changed` event's outcome is `changed`, with the adapter's `operation_id` (null for a control from elsewhere) and `in_effect`; a `health_condition` names its `service` and reads `failed` or `allowed`; the per-event `run_id`, `user_id` and `command` are dropped (every page names its run); `first_retained` is derived from the dropped count; `truncated` and `dropped_events` carry over |
| `GET /health` | `GET /health` and `GET /components` | `healthy` and `mission.met` from `healthy`; `services` from `order_service.available` and the workstation; `business.count` the order service's accepted ambient orders (`/components`); `telemetry` as is |
| `GET /controls` | `GET /controls` and `GET /rules` | One entry per forward control: the destination block, the flow restriction, the account disable, the backup intake and the isolation, each with its exact target, `in_effect`, and the event that last changed it |
| `GET /metrics` | `GET /metrics` | Series and labels carry over; the series cap is the agent contract's |
| `GET /operations/{id}` | none | The adapter journals each operation ID it accepted with the control event it produced; an unknown ID is `not_found` |
| `POST /controls/{action}` | `POST /control` on the control listener | The adapter checks the exact target and the run, sends the one control with the lab's credential, and answers with the control event |
| `POST /probes/{probe}` | `POST /operator/step` with `helper`, `reconcile` or `orders` | Only those three activities, as verification probes; no other operator route is reachable |

**Where they differ, accepted.**

- The lab has no operation IDs. The adapter's journal gives them, so an adapter restart loses
  the journal and the agent's lookup falls back to the control event after the recorded sequence
  (O8). Accepted: the adapter keeps the journal in its own volume, and a lost answer is still
  never resent.
- The lab's events name the host in `workstation_id`; the agent contract's event has one
  `source_asset` and a flat `detail`. The adapter moves the host into `detail.host`, and the
  warehouse's manifest names `detail.host` among its entity keys. A change record's request scope
  drops the lab's per-event run, which a contract capture binds for every event at once.
- The lab's control state is split between `/controls` and `/rules`; the adapter merges them.
- The lab's probes are operator steps. The adapter exposes exactly the three verification
  probes, under the control identity, and nothing else of the operator surface: attacks,
  scenarios, resets, faults and traffic stay in the lab's console and CLI.
- `/health` in the lab counts itemized orders; the business count the dashboard shows is the
  ambient count from `/components`. The adapter reports the latter, as the warehouse connector does.

## The orders platform (P3, stretch)

The orders skeleton serves only a health check. To connect through the contract connector it
would need: a run model with a run ID and a reset; an event log with sequences; `/capabilities`
for its three controls (retry, pause, resume) with exact targets; `/controls`, `/health` (the
mission: orders accepted and settled) and `/metrics`; operation IDs on its management API (it
plans idempotency keys already); and separate read and control identities (P4.6a's intent). Its
retry is a repair-like control, not a containment: it would need the `repair` kind or a new kind,
which is a contract MINOR release.
