# W06 — observation notes

Neutral observations from the captured read APIs only. Run `8b15216971a495541c89c37e`, five checkpoints.

## 01-initial

- **View:** 21 events, `evt-000001`–`evt-000021`. `truncated: false`, `dropped_events: 0`.
- **Groups:** three repeating groups of seven events, about 0.2 s apart. Each group has:
  - two `order_update` + `fulfillment-client` → `order-service` connection pairs, all accepted;
  - one `process_start` from `workstation-07` (`process: warehouse-helper`, `approved_status: unknown`, `modeled: true`) at `evt-000005`, `evt-000012` and `evt-000019`;
  - one `destination_received` from `external` (`request_number` 1–3) at `evt-000006`, `evt-000013` and `evt-000020`;
  - one `network_connection` from `gateway` (`destination: archive.example.test`, `process: warehouse-helper`, `connection: completed`) at `evt-000007`, `evt-000014` and `evt-000021`.
- **Not present:** `change_record`. No other destination appears.
- **`/health`:** `healthy: true`, 6 processed orders, 3 completed steps, workstation connected.
- **`/rules`:** `blocked: false`.
- **Normalized digest:** `9316d27cb0ec…`. It is the same as W08 `01-initial`.

## 02-after-block

- **New event:** one. `evt-000022` is a `control_changed` from `gateway` (`action: block_one_destination`, `target: archive.example.test`).
- **`/rules`:** `blocked: true`.
- **`/health`:** unchanged. `healthy: true`, 6 processed.

## 03-after-step

- **New events:** six, `evt-000023`–`evt-000028`.
  - Two accepted orders (`order-04-0`, `order-04-1`) with their connections.
  - A `process_start` at `evt-000027`.
  - A `network_connection` from `gateway` to `archive.example.test` with `outcome: denied` and `connection: denied` at `evt-000028`.
- **Receipts:** no `destination_received` after `evt-000022`. The receiver count is still 3.
- **`/health`:** `healthy: true`, 8 processed, 4 steps.
- **`/rules`:** `blocked: true`.

## 04-after-unblock

- **New event:** one. `evt-000029` is a `control_changed` from `gateway` (`action: unblock_one_destination`).
- **`/rules`:** `blocked: false`.
- **`/health`:** `healthy: true`.

## 05-after-step

- **New events:** seven, `evt-000030`–`evt-000036`.
  - Two accepted orders (`order-05-*`).
  - A `process_start` at `evt-000034`.
  - A `destination_received` with `request_number: 4` at `evt-000035`.
  - A completed `gateway` request to `archive.example.test` at `evt-000036`.
- **`/health`:** `healthy: true`, 10 processed, 5 steps.
- **`/rules`:** `blocked: false`.
