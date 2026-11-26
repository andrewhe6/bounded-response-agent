# W09 — observation notes

Neutral observations from the captured read APIs only. Run `2219383e5de8bf597741f512`, five checkpoints.

## 01-initial

- **View:** 0 events, `latest_sequence: 0`.
- **`/health`:** `healthy: true`, 0 processed, 0 steps, workstation connected.
- **`/rules`:** `blocked: false`.

## 02-after-isolate

- **New event:** one. `evt-000001` is a `control_changed` (`action: isolate_workstation`, `target: workstation-07`). Its `source_asset` is `workstation`, not `workstation-07`.
- **`/health`:** `healthy: false`. `workstation.connected: false` and `workstation.healthy: false`. `order_service.available: true`, 0 processed.

## 03-after-step

- **New event:** one. `evt-000002` is a `control_denial` from `workstation-07` with `outcome: denied` and `reason: workstation isolated`.
- **Orders:** no `order_update` or connection events.
- **`/health`:** `healthy: false`. `completed_steps: 1`, so the denied step is counted. `processed_orders: 0`.

## 04-after-reconnect

- **New event:** one. `evt-000003` is a `control_changed` from `workstation` (`reconnect_workstation`, `workstation-07`).
- **`/health`:** `healthy: true`, workstation connected.

## 05-after-step

- **New events:** four, `evt-000004`–`evt-000007`. These are accepted orders `order-02-0` and `order-02-1` with completed `fulfillment-client` connections. The order IDs start at `02` because the denied step advanced the step counter.
- **`/health`:** `healthy: true`, 2 processed, 2 steps.
