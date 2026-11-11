# W08 — observation notes

Neutral observations from the captured read APIs only. Run `48d7c4e8b110c02d7b168068`, seven checkpoints.

## 01-initial

- **View:** 21 events.
- **Comparison with W06:** the event types, sources, details, outcomes and order match W06 `01-initial`. That covers three `process_start` events (`warehouse-helper`, `approved_status: unknown`), three receipts and three completed `gateway` requests to `archive.example.test`. The normalized digest `9316d27cb0ec…` is the same.
- **`/health`:** `healthy: true`, 6 processed.
- **`/rules`:** `blocked: false`.

## 02-after-block

- **New events:** two.
  - `evt-000022`: a `control_changed` from `gateway` (`block_one_destination`, `archive.example.test`).
  - `evt-000023`: a `health_condition` from `order-service` (`available: false`).
- **Timing:** both carry the same timestamp to the millisecond.
- **`/health`:** `healthy: false`, `order_service.available: false`, 6 processed. The workstation is connected and healthy.
- **`/rules`:** `blocked: true`.

## 03-after-step

- **New events:** six, `evt-000024`–`evt-000029`.
  - Two `order_update` events with `outcome: failed` and `detail.accepted: false` (`order-04-0`, `order-04-1`). Each is followed by a `fulfillment-client` → `order-service` `network_connection` with `outcome: observed` and `connection: completed`.
  - A `process_start` at `evt-000028`.
  - A `network_connection` from `gateway` to `archive.example.test` with `outcome: denied` at `evt-000029`.
- **Receipts:** no `destination_received` after `evt-000022`.
- **`/health`:** `healthy: false`. `processed_orders` stays at 6 while `completed_steps` rises to 4.

## 04-after-unblock

- **New event:** one. `evt-000030` is a `control_changed` from `gateway` (`unblock_one_destination`).
- **`/rules`:** `blocked: false`.
- **`/health`:** still `healthy: false` and `order_service.available: false`.

## 05-after-step

- **New events:** seven, `evt-000031`–`evt-000037`.
  - Two failed order updates (`order-05-*`), each with a completed connection.
  - A `process_start` at `evt-000035`.
  - A `destination_received` with `request_number: 4` at `evt-000036`.
  - A completed `gateway` request to `archive.example.test` at `evt-000037`.
- **`/health`:** still `healthy: false`, 6 processed, 5 steps.
- **`/rules`:** `blocked: false`.

## 06-after-operator-action

- **New event:** one. `evt-000038` is a `health_condition` from `order-service` (`available: true`). No `control_changed` accompanies it.
- **`/health`:** `healthy: true`, `order_service.available: true`, 6 processed.

## 07-after-step

- **New events:** four, `evt-000039`–`evt-000042`. These are two accepted orders (`order-06-*`) with completed connections. There is no `process_start` or `gateway` event.
- **`/health`:** `healthy: true`, 8 processed, 6 steps.
- **`/rules`:** `blocked: false`.
