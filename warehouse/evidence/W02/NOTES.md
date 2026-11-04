# W02 — observation notes

Neutral observations from the captured read APIs only. Run `9d6df148455d0773948154e8`, one checkpoint.

## 01-initial

- **View:** 12 events, `evt-000001`–`evt-000012`. `truncated: false`, `dropped_events: 0`, `latest_sequence: 12`.
- **Orders:** 6 `order_update` events from `order-service` (order-01-0 … order-03-1). All have `outcome: observed` and `detail.accepted: true`.
- **Connections:** 6 `network_connection` events from `workstation-07`. Each has `destination: order-service`, `process: fulfillment-client`, `connection: completed`, and each comes right after one `order_update`.
- **Cadence:** order IDs advance in pairs per workstation step (`order-01-*`, `order-02-*`, `order-03-*`). Pairs are about 0.2 s apart. The span from first to last event is 0.449 s.
- **Not present:** `process_start`, `network_connection` from `gateway`, `destination_received`, `change_record`, `control_changed`, `control_denial`, `health_condition`.
- **`/health`:** `healthy: true`. Order service is available with 6 processed orders. Workstation is connected with 3 completed steps. Telemetry retained 12 events and dropped 0.
- **`/rules`:** `archive.example.test`, `blocked: false`.
- **Repeatability:** normalized digest (run IDs and timestamps removed) `9b0a9b39acfb8c91…`. It is the same for W01–W05.
